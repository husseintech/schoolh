"""رسائل الأهل في يوم المعلم: مفتوحة من 14/12 إلى 16/12 كل عام (ومن 13/12 في 2026)، وتُحذف يوم 17/12."""
import datetime
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import ParentMessage

EMOJIS = ['🌹', '💐', '🎉', '👏', '❤️', '🙏', '⭐', '📚', '🇵🇸']
MAX_PER_VISITOR = 3
MAX_PENDING = 500


def is_preview():
    return os.getenv('VERCEL_ENV') == 'preview'


def current_date(request=None):
    """تاريخ اليوم. في رابط المعاينة فقط يمكن تجربة يوم آخر: ?pm_date=13 أو 14 أو 17."""
    today = timezone.localdate()
    if is_preview():
        day = request.GET.get('pm_date', '14') if request else '14'
        if day in ('13', '14', '15', '16', '17'):
            return datetime.date(today.year, 12, int(day))
    return today


def is_open(day):
    first = 13 if day.year == 2026 else 14  # 2026: فُتح الإرسال مبكراً بطلب من المدير
    return day.month == 12 and first <= day.day <= 16


def purge_expired():
    """حذف رسائل المناسبة المنتهية. لا يعمل في رابط المعاينة."""
    if is_preview():
        return
    today = timezone.localdate()
    year = today.year if (today.month, today.day) >= (12, 17) else today.year - 1
    cutoff = timezone.make_aware(datetime.datetime(year, 12, 17))
    try:
        with transaction.atomic():
            ParentMessage.objects.filter(created_at__lt=cutoff).delete()
    except DatabaseError:
        pass


def home_context(request):
    if not is_open(current_date(request)):
        purge_expired()
        return None
    try:
        with transaction.atomic():
            items = list(ParentMessage.objects.filter(
                is_approved=True, is_test=is_preview(),
            ).values('sender_name', 'teacher_name', 'body', 'emoji')[:60])
    except DatabaseError:
        return None  # الجدول غير منشأ بعد: لا تتأثر الصفحة الرئيسية
    return {'items': items, 'emojis': EMOJIS, 'preview': is_preview()}


@require_POST
def send(request):
    if not is_open(current_date()):
        messages.error(request, 'انتهى استقبال رسائل التهنئة.')
        return redirect('home')
    name = request.POST.get('sender_name', '').strip()[:30]
    body = request.POST.get('body', '').strip()[:140]
    emoji = request.POST.get('emoji')
    count = request.session.get('pm_count', 0)
    if request.POST.get('website') or not name or not body:
        messages.error(request, 'يرجى كتابة الاسم والرسالة.')
    elif count >= MAX_PER_VISITOR:
        messages.error(request, 'وصلت إلى الحد الأعلى من الرسائل، شكراً لك.')
    elif ParentMessage.objects.filter(is_approved=False).count() >= MAX_PENDING:
        messages.error(request, 'تعذر استقبال رسائل جديدة الآن، حاول لاحقاً.')
    else:
        ParentMessage.objects.create(
            sender_name=name,
            teacher_name=request.POST.get('teacher_name', '').strip()[:30],
            body=body,
            emoji=emoji if emoji in EMOJIS else EMOJIS[0],
            is_test=is_preview(),
        )
        request.session['pm_count'] = count + 1
        messages.success(request, 'وصلت رسالتك، وستظهر بعد موافقة إدارة المدرسة. شكراً لك 🌹')
    return redirect('home')


@login_required
def manage(request):
    profile = getattr(request.user, 'profile', None)
    if not profile or profile.role not in ('admin', 'vice_principal'):
        raise PermissionDenied
    rows = ParentMessage.objects.filter(is_test=is_preview())
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'approve_all':
            rows.filter(is_approved=False).update(is_approved=True)
        else:
            row = rows.filter(pk=request.POST.get('id') or 0)
            if action == 'approve':
                row.update(is_approved=True)
            elif action == 'delete':
                row.delete()
        return redirect('parent_messages_manage')
    return render(request, 'school/parent_messages_manage.html', {'rows': rows.order_by('is_approved', '-created_at')})
