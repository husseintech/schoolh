"""Web Push delivery for in-system notifications."""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from urllib.parse import urlsplit

from django.conf import settings
from django.db import DatabaseError, transaction
from django.db.models.signals import post_save

from .models import Message, Notification, PushSubscription

logger = logging.getLogger(__name__)
_queue = ContextVar('push_queue', default=None)

# Only real browser push services; a subscription must never make the server call other hosts.
ALLOWED_HOSTS = ('fcm.googleapis.com', '.push.services.mozilla.com', '.push.apple.com', '.notify.windows.com')


def configured():
    return bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY)


def endpoint_allowed(endpoint):
    try:
        parts = urlsplit(endpoint)
        host = parts.hostname or ''
        if parts.scheme != 'https' or parts.port not in (None, 443) or parts.username or '\\' in endpoint:
            return False
    except ValueError:
        return False
    return any(host.endswith(h) if h.startswith('.') else host == h for h in ALLOWED_HOSTS)


def unread_total(user):
    return (Notification.objects.filter(user=user, is_read=False).exclude(link__startswith='/messages/').count()
            + Message.objects.filter(recipient=user, is_read=False).count())


def _send_one(job):
    from pywebpush import WebPushException, webpush
    info, payload = job
    try:
        webpush(subscription_info=info, data=payload, vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={'sub': settings.VAPID_SUBJECT}, ttl=86400, timeout=4,
                headers={'Urgency': 'high'})
    except WebPushException as exc:
        status = getattr(exc.response, 'status_code', None)
        if status in (404, 410):
            return info['endpoint']
        logger.warning('push failed status=%s', status)
    except Exception:
        logger.warning('push failed', exc_info=True)
    return None


def deliver(notifications):
    """Best effort: a delivery problem must never break the action that created the notification."""
    if not notifications or not configured():
        return
    try:
        subs = {}
        for sub in PushSubscription.objects.filter(user_id__in={n.user_id for n in notifications}):
            if endpoint_allowed(sub.endpoint):
                subs.setdefault(sub.user_id, []).append(sub)
        jobs, counts = [], {}
        for n in notifications:
            if n.user_id not in subs:
                continue
            if n.user_id not in counts:
                counts[n.user_id] = unread_total(n.user)
            payload = json.dumps({
                'id': n.pk, 'title': n.title[:100], 'body': (n.message or '')[:140],
                'url': f'/notifications/{n.pk}/read/' if n.pk else '/notifications/',
                'count': counts[n.user_id],
            }, ensure_ascii=False)
            jobs += [({'endpoint': s.endpoint, 'keys': {'p256dh': s.p256dh, 'auth': s.auth}}, payload)
                     for s in subs[n.user_id]]
        if not jobs:
            return
        with ThreadPoolExecutor(max_workers=16) as pool:
            dead = [e for e in pool.map(_send_one, jobs) if e]
        if dead:
            PushSubscription.objects.filter(endpoint__in=dead).delete()
    except Exception:
        logger.warning('push delivery skipped', exc_info=True)


def enqueue(notification):
    def add():
        queue = _queue.get()
        if queue is None:
            deliver([notification])
        else:
            queue.append(notification)
    transaction.on_commit(add)


def _on_created(sender, instance, created, raw=False, **kwargs):
    if created and not raw and configured():
        enqueue(instance)


post_save.connect(_on_created, sender=Notification, dispatch_uid='school_push_notification')


class PushBatchMiddleware:
    """Send all notifications created during one request together, in parallel."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _queue.set([])
        try:
            return self.get_response(request)
        finally:
            batch = _queue.get()
            _queue.reset(token)
            deliver(batch)
