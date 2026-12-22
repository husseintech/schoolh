"""تذكير المعلمين بالعلامات الناقصة: زر في لوحة الإدارة، وشاشة منبثقة عند المعلم.

- المدير يضغط الزر فيرى من سيصله التذكير، ثم يرسل. كل معلم يصله نقصه هو فقط.
- لا جدول جديد: التذكير إشعار عادي (Notification) رابطه REMINDER_LINK، ووجوده هو ما يُظهر الشاشة.
- الشاشة تظهر مع كل دخول جديد، ومرة كل يوم لمن بقي حسابه مفتوحاً، وتُحسب محتوياتها لحظة ظهورها؛
  فتختفي وحدها متى اكتملت العلامات، أو بعد REMINDER_DAYS من آخر تذكير.
"""
import logging
from datetime import timedelta

from django.contrib import messages
from django.db import DatabaseError, transaction
from django.db.models import Max
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .eschool_sync import admin_only
from .marks import AVG_TYPE, SEMESTERS, current_year
from .marks_teachers import UNASSIGNED, build, teacher_missing
from .models import Notification, StudentMark, Teacher
from .push import enqueue

logger = logging.getLogger(__name__)

REMINDER_LINK = '/dashboard/?marks_reminder=1'
REMINDER_DAYS = 7
SESSION_KEY = 'marks_reminder_shown'
TITLE = 'تذكير من مدير المدرسة: علامات لم تكتمل'


def missing_by_teacher(year):
    """{اسم المعلم: ['5أ — الرياضيات', ...]} في كل فصل بدأ رصده، بحساب واحد لكل المعلمين."""
    result = {}
    for semester in SEMESTERS:
        if not StudentMark.objects.filter(school_year=year, semester=semester).exclude(exam_type=AVG_TYPE).exists():
            continue
        for line in build(semester, year)['lines']:
            items = result.setdefault(line['teacher'], [])
            label = f"{line['class']} — {line['subject']}"
            if label not in items:
                items.append(label)
    return result


def _recipients(missing):
    teachers = Teacher.objects.filter(full_name__in=[n for n in missing if n != UNASSIGNED], user__is_active=True)
    return [{'teacher': t, 'items': missing[t.full_name]}
            for t in teachers.select_related('user').order_by('full_name')]


@admin_only
@require_http_methods(['GET', 'POST'])
def marks_remind(request):
    """GET: قائمة من سيصلهم التذكير (تُعرض داخل نافذة اللوحة). POST: إرسال."""
    year = current_year()
    missing = missing_by_teacher(year) if year else {}
    recipients = _recipients(missing)
    if request.method == 'GET':
        return render(request, 'school/_marks_remind_preview.html', {
            'recipients': recipients, 'unassigned': missing.get(UNASSIGNED, []),
            'last_sync': StudentMark.objects.aggregate(at=Max('synced_at'))['at'],
            'last_sent': Notification.objects.filter(link=REMINDER_LINK).aggregate(at=Max('created_at'))['at'],
            'days': REMINDER_DAYS,
        })
    if not recipients:
        messages.info(request, 'لا توجد علامات ناقصة على أي معلم، فلم يُرسل أي تذكير.')
        return redirect('dashboard')
    with transaction.atomic():
        # التذكير الجديد يحل محل السابق في عدّاد غير المقروء، دون حذف أي إشعار
        Notification.objects.filter(link=REMINDER_LINK, is_read=False,
                                    user__in=[r['teacher'].user_id for r in recipients]).update(is_read=True)
        created = Notification.objects.bulk_create([
            Notification(user=r['teacher'].user, title=TITLE, link=REMINDER_LINK,
                         message='بقي عليك من العلامات: ' + '، '.join(r['items'])) for r in recipients])
        for item in created:
            enqueue(item)
    from .views import log_action
    log_action(request.user, 'تذكير المعلمين بالعلامات', f'أُرسل إلى {len(created)} معلماً')
    messages.success(request, f'تم إرسال التذكير إلى {len(created)} معلماً، وستظهر لكل منهم شاشة بعلاماته الناقصة.')
    return redirect('dashboard')


def popup_for(request):
    """بيانات الشاشة المنبثقة للمعلم، أو None. لا يجوز أن يُعطّل أي خطأ هنا فتح الصفحة."""
    user = getattr(request, 'user', None)
    if (not user or not user.is_authenticated or request.method != 'GET' or request.GET.get('export')
            or getattr(getattr(user, 'profile', None), 'role', None) != 'teacher'):
        return None
    today = timezone.localdate().isoformat()
    try:
        with transaction.atomic():
            since = timezone.now() - timedelta(days=REMINDER_DAYS)
            reminder = (Notification.objects.filter(user=user, link=REMINDER_LINK, created_at__gte=since)
                        .order_by('-pk').values_list('pk', flat=True).first())
            teacher = reminder and Teacher.objects.filter(user=user).first()
            if not teacher:
                return None
            stamp = f'{reminder}:{today}'
            if request.session.get(SESSION_KEY) == stamp and 'marks_reminder' not in request.GET:
                return None
            data = teacher_missing(teacher)
    except DatabaseError:
        logger.warning('marks reminder popup skipped', exc_info=True)
        return None
    if not data or not data['has_gaps']:
        return None
    request.session[SESSION_KEY] = stamp
    return {'semesters': [s for s in data['semesters'] if s['items']], 'last_sync': data['last_sync'],
            'teacher': teacher}
