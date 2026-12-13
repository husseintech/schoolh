from django import template
from django.utils import timezone

from school.attention import attention_querysets
from school.models import (
    Agenda,
    Note,
    StudentAbsence,
    StudentLateness,
    StudentLeave,
)

register = template.Library()


@register.simple_tag
def dashboard_today():
    """Read-only aggregates for the administration dashboard.

    This tag intentionally performs no writes and requires no migration.
    """
    today = timezone.localdate()
    attention = {key: qs.count() for key, qs in attention_querysets(today).items()}

    data = {
        'absence': StudentAbsence.objects.filter(absence_date=today).count(),
        'lateness': StudentLateness.objects.filter(date=today).count(),
        'leaves': StudentLeave.objects.filter(leave_date=today).count(),
        'notes': Note.objects.filter(created_at__date=today).count(),
        'pending_agenda': Agenda.objects.filter(is_completed=False).count(),
        **attention,
    }
    data['attention_total'] = sum(attention.values())
    return data
