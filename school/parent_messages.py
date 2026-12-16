"""رسائل الأهل (التهنئة): تُفعّل وتُعطّل يدوياً من الإعدادات، والحذف يدوي."""
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .models import ParentMessage, ParentMessageSettings

EMOJIS = ['🌹', '💐', '🎉', '👏', '❤️', '🙏', '⭐', '📚', '🇵🇸']
MAX_PER_VISITOR = 3
MAX_PENDING = 500


def is_preview():
    return os.getenv('VERCEL_ENV') == 'preview'


def settings_pk():
    return 2 if is_preview() else 1  # رابط المعاينة لا يغيّر حالة الموقع الحي


def is_enabled():
    try:
        with transaction.atomic():
            return ParentMessageSettings.objects.filter(pk=settings_pk(), enabled=True).exists()
    except DatabaseError:
        return False  # الجدول غير منشأ بعد


def home_context(request):
    if not is_enabled():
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
    if not is_enabled():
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
        if action in ('enable', 'disable'):
            ParentMessageSettings.objects.update_or_create(
                pk=settings_pk(), defaults={'enabled': action == 'enable'})
            messages.success(request, 'تم تفعيل نظام التهنئة.' if action == 'enable'
                             else 'تم تعطيل نظام التهنئة وإخفاؤه من الصفحات.')
        elif action == 'delete_all':
            rows.delete()
            messages.success(request, 'تم حذف جميع الرسائل.')
        elif action == 'approve_all':
            rows.filter(is_approved=False).update(is_approved=True)
        else:
            row = rows.filter(pk=request.POST.get('id') or 0)
            if action == 'approve':
                row.update(is_approved=True)
            elif action == 'delete':
                row.delete()
        return redirect('parent_messages_manage')
    return render(request, 'school/parent_messages_manage.html', {
        'rows': rows.order_by('is_approved', '-created_at'),
        'enabled': is_enabled(),
    })
