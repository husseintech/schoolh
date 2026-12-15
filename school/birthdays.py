"""أعياد ميلاد الطلاب لنص منشور المدرسة (للمدير فقط). لا يغير شيئاً في البيانات."""
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone

from .models import Student

SCHOOL = 'مدرسة ذكور المنصور الأساسية'


def short_name(full_name):
    parts = (full_name or '').split()
    return parts[0] if len(parts) < 2 else f'{parts[0]} {parts[-1]}'


def birthday_students(day):
    """طلاب يوافق يوم وشهر ميلادهم هذا اليوم. 29 شباط يُحتفل به 28 شباط في السنة العادية."""
    query = Q(birth_date__month=day.month, birth_date__day=day.day)
    leap = day.year % 4 == 0 and (day.year % 100 != 0 or day.year % 400 == 0)
    if day.month == 2 and day.day == 28 and not leap:
        query |= Q(birth_date__month=2, birth_date__day=29)
    students = Student.objects.filter(query).select_related('student_class').order_by(
        'student_class__name', 'display_order', 'full_name')
    return [{'student': s, 'age': day.year - s.birth_date.year, 'short': short_name(s.full_name)} for s in students]


def post_text(day, rows):
    if not rows:
        return ''
    months = ['كانون الثاني', 'شباط', 'آذار', 'نيسان', 'أيار', 'حزيران',
              'تموز', 'آب', 'أيلول', 'تشرين الأول', 'تشرين الثاني', 'كانون الأول']
    lines = [
        '🎉🎂 كل عام وأنتم بخير 🎂🎉', '',
        f'تتقدم إدارة {SCHOOL} وكادرها التعليمي بأجمل التهاني والتبريكات '
        f'لأبنائنا أصحاب أعياد الميلاد اليوم {day.day} {months[day.month - 1]}:', '',
    ]
    for r in rows:
        place = f' – {r["student"].student_class.name}' if r['student'].student_class else ''
        lines.append(f'🎈 {r["short"]}{place}')
    lines += ['', 'أدام الله عليكم الصحة والتفوق والنجاح ✨']
    return '\n'.join(lines)


@login_required
def birthdays(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get('date', ''))
    except ValueError:
        day = today
    rows = birthday_students(day)
    upcoming = []
    for offset in range(1, 8):
        later = day + timedelta(days=offset)
        found = birthday_students(later)
        if found:
            upcoming.append({'day': later, 'rows': found})
    return render(request, 'school/birthdays.html', {
        'day': day, 'today': today, 'rows': rows, 'post': post_text(day, rows), 'upcoming': upcoming,
        'without_date': Student.objects.filter(birth_date__isnull=True).count(),
    })
