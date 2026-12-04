import json
import re
import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.signals import user_logged_out
from django.db import DatabaseError, transaction
from django.db.models import Count, Max, Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import fcm
from .app_models import AppInstall
from .models import Class, Message, Notification, PushSubscription
from .push import endpoint_allowed, enqueue, unread_total

BROADCAST_PREFIX = '/notifications/?b='


def _body(request):
    try:
        data = json.loads(request.body[:5000] or b'{}')
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def installed_count():
    """Return None (hide the counter) if the table has not been migrated yet."""
    try:
        with transaction.atomic():
            return AppInstall.objects.filter(installed_at__isnull=False).count()
    except DatabaseError:
        return None


@require_POST
def app_track(request):
    data = _body(request)
    try:
        device = uuid.UUID(str(data.get('device')))
    except ValueError:
        return JsonResponse({'ok': False}, status=400)
    event = data.get('event')
    if event not in ('click', 'installed'):
        return JsonResponse({'ok': False}, status=400)
    platform = data.get('platform') if data.get('platform') in ('android', 'ios', 'desktop') else 'other'
    try:
        with transaction.atomic():
            record, _ = AppInstall.objects.get_or_create(device_id=device, defaults={'platform': platform})
            if event == 'click':
                record.clicked_at = record.clicked_at or timezone.now()
            else:
                record.installed_at = record.installed_at or timezone.now()
            record.save()
    except DatabaseError:
        return JsonResponse({'ok': False}, status=503)
    return JsonResponse({'ok': True, 'count': installed_count()})


@login_required
@require_POST
def push_subscribe(request):
    data = _body(request)
    keys = data.get('keys') if isinstance(data.get('keys'), dict) else {}
    endpoint, p256dh, auth = data.get('endpoint'), keys.get('p256dh'), keys.get('auth')
    if not all(isinstance(v, str) and v for v in (endpoint, p256dh, auth)) or not endpoint_allowed(endpoint):
        return JsonResponse({'ok': False}, status=400)
    PushSubscription.objects.update_or_create(
        endpoint=endpoint, defaults={'user': request.user, 'p256dh': p256dh[:200], 'auth': auth[:100]})
    request.session['push_endpoint'] = endpoint
    return JsonResponse({'ok': True})


@login_required
@require_POST
def push_subscribe_native(request):
    token = _body(request).get('token')
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_:\-]{20,4000}', token):
        return JsonResponse({'ok': False}, status=400)
    endpoint = fcm.PREFIX + token
    PushSubscription.objects.update_or_create(
        endpoint=endpoint, defaults={'user': request.user, 'p256dh': '', 'auth': ''})
    request.session['push_endpoint'] = endpoint
    return JsonResponse({'ok': True})


def _drop_subscription_on_logout(sender, request, user, **kwargs):
    # A shared phone must stop receiving the previous account's notifications.
    endpoint = request.session.get('push_endpoint') if request else None
    if endpoint and user:
        PushSubscription.objects.filter(user=user, endpoint=endpoint).delete()


user_logged_out.connect(_drop_subscription_on_logout, dispatch_uid='school_push_logout')


@login_required
@require_GET
@never_cache
def notification_state(request):
    unread = Notification.objects.filter(user=request.user, is_read=False).exclude(link__startswith='/messages/')
    latest = unread.order_by('-id').first()
    unread_messages = Message.objects.filter(recipient=request.user, is_read=False).order_by('-id')
    message_ids = list(unread_messages.values_list('id', flat=True)[:200])
    return JsonResponse({
        'count': unread_total(request.user),
        'unread_ids': list(unread.values_list('id', flat=True)[:200]),
        'latest_id': latest.id if latest else 0,
        'latest_title': latest.title if latest else '',
        'unread_message_ids': message_ids,
        'latest_message_id': message_ids[0] if message_ids else 0,
    })


@login_required
@require_POST
def notification_read_all(request):
    Notification.objects.filter(user=request.user, is_read=False).exclude(
        link__startswith='/messages/').update(is_read=True)
    return redirect('notification_list')


def _is_manager(user):
    profile = getattr(user, 'profile', None)
    return bool(profile and profile.role == 'admin')


@login_required
def notification_broadcast(request):
    if not _is_manager(request.user):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    classes = Class.objects.all()
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()[:200]
        text = request.POST.get('message', '').strip()[:2000]
        audience = request.POST.get('audience', '')
        users = User.objects.filter(is_active=True)
        if audience == 'students':
            users = users.filter(profile__role='student')
        elif audience == 'teachers':
            users = users.filter(profile__role='teacher')
        elif audience == 'management':
            users = users.filter(profile__role__in=('admin', 'vice_principal', 'secretary'))
        elif audience.startswith('class:') and audience[6:].isdigit():
            users = users.filter(student__student_class_id=int(audience[6:]))
        elif audience != 'all':
            users = users.none()
        users = list(users.distinct())
        if title and users:
            link = BROADCAST_PREFIX + uuid.uuid4().hex
            with transaction.atomic():
                created = Notification.objects.bulk_create(
                    [Notification(user=u, title=title, message=text, link=link) for u in users])
                for item in created:
                    enqueue(item)
            messages.success(request, f'تم إرسال الإشعار إلى {len(users)} حساباً')
            return redirect('notification_broadcast')
        messages.error(request, 'اكتب العنوان واختر فئة فيها حسابات')
    history = (Notification.objects.filter(link__startswith=BROADCAST_PREFIX)
               .values('link', 'title')
               .annotate(total=Count('id'), read=Count('id', filter=Q(is_read=True)), sent=Max('created_at'))
               .order_by('-sent')[:50])
    return render(request, 'school/notification_broadcast.html', {'classes': classes, 'history': history})


@login_required
def app_stats(request):
    if not _is_manager(request.user):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    stats = None
    try:
        with transaction.atomic():
            qs = AppInstall.objects.all()
            week = timezone.now() - timezone.timedelta(days=7)
            installed = qs.filter(installed_at__isnull=False)
            stats = {
                'clicks': qs.filter(clicked_at__isnull=False).count(),
                'installed': installed.count(),
                'active': installed.filter(last_seen__gte=week).count(),
                'android': installed.filter(platform='android').count(),
                'ios': installed.filter(platform='ios').count(),
                'desktop': installed.filter(platform='desktop').count(),
            }
    except DatabaseError:
        pass
    return render(request, 'school/app_stats.html', {
        'stats': stats,
        'subscribers': PushSubscription.objects.values('user').distinct().count(),
        'push_ready': bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY),
        'app_push_ready': fcm.configured(),
    })
