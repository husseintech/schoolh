"""شاشة تذكير المدير بمهام الأجندة التي تصادف اليوم."""
import logging

from django.db import DatabaseError, transaction
from django.utils import timezone

from .models import Agenda

logger = logging.getLogger(__name__)


def popup_for(request):
    """مهام اليوم غير المنجزة للمدير، أو None. لا يجوز أن يُعطّل أي خطأ هنا فتح الصفحة."""
    user = getattr(request, 'user', None)
    if (not user or not user.is_authenticated or request.method != 'GET'
            or request.GET.get('export') or request.GET.get('print')
            or getattr(getattr(user, 'profile', None), 'role', None) != 'admin'):
        return None
    today = timezone.localdate()
    try:
        with transaction.atomic():
            tasks = list(Agenda.objects.filter(is_completed=False, due_date=today).order_by('created_at'))
    except DatabaseError:
        logger.warning('agenda reminder popup skipped', exc_info=True)
        return None
    if not tasks:
        return None
    # يتغير المفتاح مع اليوم ومع كل دخول جديد ومع إضافة مهمة لليوم، فتظهر الشاشة من جديد
    login = int(user.last_login.timestamp()) if user.last_login else 0
    return {'tasks': tasks, 'today': today,
            'key': f"{today.isoformat()}:{user.pk}:{login}:{max(t.pk for t in tasks)}"}
