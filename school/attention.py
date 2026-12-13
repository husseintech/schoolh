"""تقرير «ما يحتاج انتباه»: قراءة فقط، ومنه يُحسب العدد الظاهر في لوحة الإدارة."""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max
from django.shortcuts import redirect, render
from django.utils import timezone

from .models import (
    Agenda,
    GuardianSummons,
    Student,
    StudentAbsence,
    StudentLateness,
    StudentWarning,
    has_perm,
)

WINDOW_DAYS = 30
REPEAT_THRESHOLD = 3


def _repeated(model, date_field, today):
    since = today - timedelta(days=WINDOW_DAYS)
    return (
        model.objects.filter(**{f'{date_field}__gte': since, f'{date_field}__lte': today})
        .values('student_id')
        .annotate(total=Count('id'), last_date=Max(date_field))
        .filter(total__gte=REPEAT_THRESHOLD)
        .order_by('-total', '-last_date', 'student_id')
    )


def attention_querysets(today):
    """نفس التعريف للعدد في اللوحة وللتفاصيل في التقرير."""
    return {
        'repeated_absence': _repeated(StudentAbsence, 'absence_date', today),
        'repeated_lateness': _repeated(StudentLateness, 'date', today),
        'warnings': StudentWarning.objects.filter(created_at__date=today),
        'summons': GuardianSummons.objects.filter(created_at__date=today),
        'overdue_agenda': Agenda.objects.filter(is_completed=False, due_date__lt=today),
    }


def _student_rows(grouped):
    grouped = list(grouped)
    students = Student.objects.select_related('student_class').in_bulk(
        [row['student_id'] for row in grouped]
    )
    return [{**row, 'student': students[row['student_id']]} for row in grouped]


@login_required
def attention_report(request):
    role = request.user.profile.role
    if role not in ('admin', 'vice_principal', 'secretary'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')

    today = timezone.localdate()
    data = attention_querysets(today)
    allowed = {
        'repeated_absence': has_perm(request.user, 'absence', 'view'),
        'repeated_lateness': has_perm(request.user, 'lateness', 'view'),
        'warnings': has_perm(request.user, 'discipline', 'view'),
        'summons': has_perm(request.user, 'discipline', 'view'),
        # صفحة الأجندة نفسها متاحة للمدير فقط
        'overdue_agenda': role == 'admin',
    }
    counts = {key: qs.count() for key, qs in data.items()}
    rows = {}
    for key in ('repeated_absence', 'repeated_lateness'):
        rows[key] = _student_rows(data[key]) if allowed[key] else []
    for key in ('warnings', 'summons'):
        rows[key] = (
            list(data[key].select_related('student__student_class')) if allowed[key] else []
        )
    rows['overdue_agenda'] = (
        list(data['overdue_agenda'].order_by('due_date')) if allowed['overdue_agenda'] else []
    )

    return render(request, 'school/attention_report.html', {
        'today': today,
        'since': today - timedelta(days=WINDOW_DAYS),
        'total': sum(counts.values()),
        'counts': counts,
        'allowed': allowed,
        'rows': rows,
    })
