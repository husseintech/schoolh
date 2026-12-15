"""أعياد ميلاد الطلاب لنص منشور المدرسة (للمدير فقط). لا يغير شيئاً في البيانات."""
from datetime import date

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone

from .models import Student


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


def squeeze_name(full_name):
    return ' '.join((full_name or '').split())


def studio_text(rows, limit=1000):
    """نص قصير بلا رموز تعبيرية ليدخل في تصميم استوديو الإعلانات (الحد الأقصى 1200 حرف)."""
    lines = ['تهنئة من إدارة المدرسة لأبنائنا أصحاب أعياد الميلاد:']
    shown = 0
    for r in rows:
        place = f' - {r["student"].student_class.name}' if r['student'].student_class else ''
        line = f'• {squeeze_name(r["student"].full_name)}{place}'
        if len('\n'.join(lines + [line])) > limit:
            break
        lines.append(line)
        shown += 1
    if shown < len(rows):
        lines.append(f'و{len(rows) - shown} آخرون')
    lines.append('كل عام وأنتم بخير')
    return '\n'.join(lines)


@login_required
def studio_birthdays(request):
    """بيانات مواليد يوم لاستوديو الإعلانات (JSON). لا تغير شيئاً."""
    from .ad_studio_views import _can_use_studio
    if not _can_use_studio(request.user):
        return JsonResponse({'error': 'ليس لديك صلاحية'}, status=403)
    try:
        day = date.fromisoformat(request.GET.get('date', ''))
    except ValueError:
        day = timezone.localdate()
    rows = birthday_students(day)
    return JsonResponse({
        'date': day.isoformat(), 'count': len(rows),
        'names': [{'name': squeeze_name(r['student'].full_name), 'class': r['student'].student_class.name if r['student'].student_class else ''} for r in rows],
        'title': 'كل عام وأنتم بخير', 'text': studio_text(rows) if rows else '',
        'without_date': Student.objects.filter(birth_date__isnull=True).count(),
    })
