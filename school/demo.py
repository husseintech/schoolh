"""Public demo site support.

Everything here is inert unless settings.DEMO_MODE is on. DEMO_MODE is only set on the
separate demo deployment, which uses its own database filled with fake data; the real
school site never exposes these views.
"""
import gzip
import hmac
import os
import shutil
import threading
from datetime import datetime, timezone

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.core.management import call_command
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

DEMO_ACCOUNTS = {
    'admin': 'demo_admin',
    'teacher': 'demo_teacher',
}


def _require_demo():
    if not getattr(settings, 'DEMO_MODE', False):
        raise Http404()


@require_POST
def demo_enter(request, role):
    """Sign a visitor in as one of the fixed demo accounts (no password needed)."""
    _require_demo()
    username = DEMO_ACCOUNTS.get(role)
    if not username:
        raise Http404()
    user = User.objects.filter(username=username).first()
    if user is None:
        # The demo database has not been seeded yet: seed it once, then continue.
        call_command('seed_demo')
        user = User.objects.get(username=username)
    if not user.is_active:
        user.is_active = True
        user.save(update_fields=['is_active'])
    profile = user.profile
    if profile.role != role:
        profile.role = role
        profile.save(update_fields=['role'])
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    return redirect('home')


@csrf_exempt
def demo_reset(request):
    """Nightly reset of the demo data, called by the Vercel cron with CRON_SECRET."""
    _require_demo()
    secret = os.getenv('CRON_SECRET', '')
    supplied = request.headers.get('Authorization', '') or f"Bearer {request.GET.get('token', '')}"
    if not secret or not hmac.compare_digest(supplied, f'Bearer {secret}'):
        return HttpResponse(status=401)
    call_command('seed_demo')
    return JsonResponse({'ok': True})


class DemoGuardMiddleware:
    """On the demo site, keep visitors out of Django's admin."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, 'DEMO_MODE', False) and request.path.startswith('/admin/'):
            raise Http404()
        return self.get_response(request)


_seed_lock = threading.Lock()
# Empty, fully migrated SQLite schema. Rebuild after adding migrations with:
#   DEMO_MODE=1 DEMO_DB_PATH=/tmp/s.sqlite3 python manage.py migrate
#   gzip -9 -c /tmp/s.sqlite3 > school/demo_schema.sqlite3.gz
# A stale template still works: seed_demo runs migrate, which applies any new ones.
SCHEMA_TEMPLATE = os.path.join(os.path.dirname(__file__), 'demo_schema.sqlite3.gz')


def _ensure_demo_database():
    """Build (or rebuild once a day) this instance's private SQLite demo database."""
    db_path = str(settings.DATABASES['default']['NAME'])
    marker = db_path + '.day'
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    try:
        with open(marker, encoding='utf-8') as fh:
            if fh.read().strip() == today:
                return
    except OSError:
        pass
    from django.db import connection
    with _seed_lock:
        try:
            with open(marker, encoding='utf-8') as fh:
                if fh.read().strip() == today:
                    return
        except OSError:
            pass
        if not os.path.exists(db_path) and os.path.exists(SCHEMA_TEMPLATE):
            # Start from the pre-migrated empty schema (no data in it at all) instead of
            # running every migration from scratch, which takes ~12 s on a cold start.
            connection.close()
            with gzip.open(SCHEMA_TEMPLATE, 'rb') as src, open(db_path, 'wb') as dst:
                shutil.copyfileobj(src, dst)
        with connection.cursor() as cur:
            # Throwaway database: skip disk syncing so the build takes seconds.
            cur.execute('PRAGMA journal_mode=MEMORY')
            cur.execute('PRAGMA synchronous=OFF')
        call_command('seed_demo')
        with open(marker, 'w', encoding='utf-8') as fh:
            fh.write(today)


class DemoDatabaseMiddleware:
    """Demo site only: make sure the fake data exists before any request uses it."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, 'DEMO_MODE', False) and settings.DATABASES['default']['ENGINE'].endswith('sqlite3'):
            _ensure_demo_database()
        return self.get_response(request)
