from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from django.conf import settings
import os
import re

import requests

from .facebook_ad_views import _can_publish, _is_school_admin, configured_page
from .models import SchoolInfo, has_perm

MAX_LOGO_BYTES = 3 * 1024 * 1024
LOGO_TYPES = ("image/png", "image/jpeg", "image/webp", "image/gif")


def _can_use_studio(user):
    try:
        return has_perm(user, "ad_studio", "view")
    except Exception:
        return False


@login_required
def school_ad_studio(request):
    """Text-to-poster ad studio. Publishing is handled by facebook_ad_views."""
    if not _can_use_studio(request.user):
        return HttpResponseForbidden("ليس لديك صلاحية الوصول إلى استوديو الإعلانات.")
    info = SchoolInfo.objects.first()
    defaults = {
        "school_name": (info.name_ar if info else "") or "مدرسة المنصور الأساسية",
        "has_logo": bool(info and info.school_logo),
    }
    defaults["meta_pages"] = [
        {"id": page.get("id"), "name": page.get("name")}
        for page in request.session.get("meta_pages", [])
        if page.get("id") and page.get("name")
    ]
    can_publish = _can_publish(request.user)
    is_admin = _is_school_admin(request.user)
    defaults["can_publish"] = can_publish
    defaults["can_link_facebook"] = is_admin
    if not is_admin:
        defaults["meta_pages"] = []
    fixed = configured_page()
    selected = fixed or request.session.get("meta_selected_page", {})
    # Only the id and name reach the template; the access token stays on the server.
    defaults["meta_selected_page"] = {key: selected[key] for key in ("id", "name") if key in selected}
    defaults["meta_page_fixed"] = bool(fixed)
    defaults["meta_publish_enabled"] = os.getenv("META_PUBLISH_ENABLED", "false").strip().lower() == "true"
    defaults["meta_configured"] = bool(
        getattr(settings, "META_APP_ID", "")
        and getattr(settings, "META_APP_SECRET", "")
        and getattr(settings, "META_OAUTH_REDIRECT_URI", "")
    )
    return render(request, "school/ad_studio.html", defaults)


def _direct_image_url(url):
    """A GitHub file page link redirects through github.com; fetch the raw file directly."""
    match = re.match(r"https://github\.com/([^/]+)/([^/]+)/blob/([^?#]+)", url)
    if match:
        return "https://raw.githubusercontent.com/%s/%s/%s" % match.groups()
    return url


@login_required
def ad_studio_logo(request):
    """Serve the saved school logo from our origin so the poster canvas stays exportable."""
    if not _can_use_studio(request.user):
        return HttpResponseForbidden("ليس لديك صلاحية الوصول.")
    info = SchoolInfo.objects.first()
    url = (info.school_logo or "") if info else ""
    if not url.startswith("https://"):
        raise Http404
    url = _direct_image_url(url)
    try:
        with requests.get(url, timeout=10, stream=True) as response:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
            data = response.raw.read(MAX_LOGO_BYTES + 1, decode_content=True)
    except requests.RequestException:
        raise Http404
    if content_type not in LOGO_TYPES or len(data) > MAX_LOGO_BYTES:
        raise Http404
    result = HttpResponse(data, content_type=content_type)
    result["Cache-Control"] = "private, max-age=3600"
    return result
