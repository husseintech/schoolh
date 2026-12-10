"""Public demo site support.

Everything here is inert unless settings.DEMO_MODE is on. DEMO_MODE is only set on the
separate demo deployment, which uses its own database filled with fake data; the real
school site never exposes these views.
"""
import hmac
import os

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
