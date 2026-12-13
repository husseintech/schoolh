"""تقارير المديرية: ملخصات شهرية بأعداد إجمالية دون أسماء (قراءة فقط)."""
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.shortcuts import redirect, render
from django.utils import timezone

from . import models as m
from .supervisor_followup_models import SupervisorVisitFollowup
from .teacher_records_models import CurriculumProgressRecord, TeacherTrainingRecord

MONTH_NAMES = ['', 'كانون الثاني', 'شباط', 'آذار', 'نيسان', 'أيار', 'حزيران',
               'تموز', 'آب', 'أيلول', 'تشرين الأول', 'تشرين الثاني', 'كانون الأول']


def _label(first_day):
    return f'{MONTH_NAMES[first_day.month]} {first_day.year}'


def _next_month(first_day):
    return (first_day + timedelta(days=32)).replace(day=1)


def _selected_month(value, today):
    try:
        year, month = str(value).split('-')
        first = date(int(year), int(month), 1)
    except (TypeError, ValueError):
        return today.replace(day=1)
    if not 2000 <= first.year <= today.year + 1:
        return today.replace(day=1)
    return first


def _school_year_months(month, today):
    """أشهر العام الدراسي (من آب) حتى الشهر الحالي."""
    start_year = month.year if month.month >= 8 else month.year - 1
    current, months = date(start_year, 8, 1), []
    while current < date(start_year + 1, 8, 1) and current <= max(today, month):
        months.append(current)
        current = _next_month(current)
    return months


def _in_month(model, field, month):
    lookup = f'{field}__date' if model._meta.get_field(field).get_internal_type() == 'DateTimeField' else field
    return model.objects.filter(**{f'{lookup}__gte': month, f'{lookup}__lt': _next_month(month)})


def _by_month(model, field, months, **filters):
    qs = model.objects.filter(**filters).annotate(period=TruncMonth(field)).values('period').annotate(total=Count('pk'))
    totals = {}
    for row in qs.order_by():
        if row['period']:
            key = (row['period'].year, row['period'].month)
            totals[key] = totals.get(key, 0) + row['total']
    return [totals.get((item.year, item.month), 0) for item in months]


def _per_class(queryset):
    """لكل صف: عدد السجلات وعدد الطلبة المختلفين."""
    rows = (queryset.values('student__student_class__name')
            .annotate(total=Count('pk'), students=Count('student_id', distinct=True))
            .order_by('student__student_class__name'))
    return [[r['student__student_class__name'] or 'بدون صف', r['total'], r['students']] for r in rows]


def _by_choice(queryset, field):
    labels = dict(queryset.model._meta.get_field(field).choices)
    rows = queryset.values(field).annotate(total=Count('pk')).order_by(field)
    return [(labels.get(r[field], r[field] or 'غير محدد'), r['total']) for r in rows]


def _students_section():
    rows = (m.Student.objects.values('student_class__name')
            .annotate(total=Count('pk')).order_by('student_class__name'))
    return {
        'key': 'students', 'title': 'أعداد الطلبة والهيئة',
        'note': 'الأعداد كما هي مسجلة يوم إصدار التقرير، وليست خاصة بالشهر المختار.',
        'facts': [('عدد الطلبة', m.Student.objects.count()),
                  ('عدد المعلمين', m.Teacher.objects.count()),
                  ('عدد الشعب', m.Class.objects.count())],
        'head': ['الصف', 'عدد الطلبة'],
        'rows': [[r['student_class__name'] or 'بدون صف', r['total']] for r in rows],
    }


def _attendance_section(key, title, model, field, month, unit):
    qs = _in_month(model, field, month)
    total = qs.count()
    days = qs.values(field).distinct().count()
    return {
        'key': key, 'title': title,
        'facts': [(f'مجموع {unit}', total),
                  ('عدد الطلبة المعنيين', qs.values('student_id').distinct().count()),
                  ('أيام سُجلت فيها حالات', days),
                  ('المتوسط لكل يوم منها', round(total / days, 1) if days else 0)],
        'head': ['الصف', f'عدد {unit}', 'عدد الطلبة'],
        'rows': _per_class(qs),
    }


def _sections(month):
    leaves = _in_month(m.StudentLeave, 'leave_date', month)
    warnings = _in_month(m.StudentWarning, 'incident_date', month)
    summons = _in_month(m.GuardianSummons, 'summons_date', month)
    notes = _in_month(m.Note, 'created_at', month)
    agenda = _in_month(m.Agenda, 'due_date', month)
    loans = _in_month(m.LibraryLoan, 'loan_date', month)

    def count(model, field):
        return _in_month(model, field, month).count()

    return [
        _students_section(),
        _attendance_section('absence', 'الغياب', m.StudentAbsence, 'absence_date', month, 'أيام الغياب'),
        _attendance_section('lateness', 'التأخر الصباحي', m.StudentLateness, 'date', month, 'حالات التأخر'),
        {'key': 'leaves', 'title': 'أذونات المغادرة',
         'facts': [('مجموع الأذونات', leaves.count())] + _by_choice(leaves, 'status'),
         'head': ['الصف', 'عدد الأذونات', 'عدد الطلبة'], 'rows': _per_class(leaves)},
        {'key': 'discipline', 'title': 'الإنذارات والاستدعاءات والملاحظات',
         'facts': [('الإنذارات', warnings.count()), ('استدعاءات أولياء الأمور', summons.count()),
                   ('ملاحظات الطلبة', notes.count())],
         'head': ['نوع الملاحظة', 'العدد'], 'rows': [list(r) for r in _by_choice(notes, 'note_type')]},
        {'key': 'supervision', 'title': 'الاجتماعات والزيارات والمتابعة',
         'head': ['النشاط', 'العدد'],
         'rows': [['اجتماعات الهيئة', count(m.Meeting, 'date')],
                  ['زيارات المشرفين', count(m.SupervisorVisit, 'visit_date')],
                  ['متابعات الإدارة لتوصيات المشرفين', count(SupervisorVisitFollowup, 'followup_date')],
                  ['الزيارات الإشرافية لمدير المدرسة', count(m.InspectionVisit, 'visit_date')],
                  ['الزيارات التبادلية', count(m.ReciprocalVisit, 'visit_date')],
                  ['زيارات لمدارس أخرى', count(m.ExternalSchoolVisit, 'visit_date')],
                  ['زيارات الروضة', count(m.KindergartenVisitReport, 'visit_date')],
                  ['متابعة المعلمين', count(m.TeacherFollowup, 'follow_date')],
                  ['متابعة المنهاج', count(CurriculumProgressRecord, 'record_date')],
                  ['دورات تدريبية للمعلمين', count(TeacherTrainingRecord, 'course_date')],
                  ['حصص التعليم المساند المنفذة', count(m.SupportLessonExecution, 'execution_date')],
                  ['متابعة النظافة (الأذنة)', count(m.WardenFollowup, 'followup_date')]]},
        {'key': 'records', 'title': 'السجلات والأنشطة المدرسية',
         'head': ['السجل', 'العدد'],
         'rows': [['سجلات اللجنة الصحية', count(m.HealthCommitteeRecord, 'record_date')],
                  ['إعارات المكتبة', loans.count()],
                  ['منها أعيدت', loans.filter(returned_date__isnull=False).count()],
                  ['سجل المختبر', count(m.LabRegisterEntry, 'entry_date')],
                  ['الكتب الواردة', count(m.IncomingLetter, 'date')],
                  ['الكتب الصادرة', count(m.OutgoingLetter, 'book_date')],
                  ['الإعلانات المنشورة', count(m.Announcement, 'created_at')],
                  ['شهادات التقدير', count(m.Certificate, 'created_at')],
                  ['مهام الأجندة المستحقة', agenda.count()],
                  ['منها أُنجزت', agenda.filter(is_completed=True).count()]]},
    ]


def _overview(month, today):
    months = _school_year_months(month, today)
    columns = [
        ('أيام الغياب', m.StudentAbsence, 'absence_date'),
        ('حالات التأخر', m.StudentLateness, 'date'),
        ('أذونات المغادرة', m.StudentLeave, 'leave_date'),
        ('الإنذارات', m.StudentWarning, 'incident_date'),
        ('الاستدعاءات', m.GuardianSummons, 'summons_date'),
        ('الاجتماعات', m.Meeting, 'date'),
        ('زيارات المشرفين', m.SupervisorVisit, 'visit_date'),
    ]
    values = [_by_month(model, field, months) for _, model, field in columns]
    rows = [[_label(item)] + [column[i] for column in values] for i, item in enumerate(months)]
    rows.append(['المجموع'] + [sum(column) for column in values])
    return {
        'key': 'overview', 'title': 'ملخص العام الدراسي شهراً بشهر',
        'head': ['الشهر'] + [title for title, _, _ in columns], 'rows': rows,
    }


@login_required
def directorate_report(request):
    if request.user.profile.role not in ('admin', 'vice_principal'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')

    today = timezone.localdate()
    month = _selected_month(request.GET.get('month'), today)
    sections = [_overview(month, today)] + _sections(month)
    wanted = request.GET.get('section')
    chosen = [s for s in sections if s['key'] == wanted]

    months = sorted(set(_school_year_months(today.replace(day=1), today)
                        + _school_year_months(month, today)), reverse=True)
    return render(request, 'school/directorate_report.html', {
        'today': today,
        'month': month,
        'month_value': f'{month:%Y-%m}',
        'month_label': _label(month),
        'months': [(f'{item:%Y-%m}', _label(item)) for item in months],
        'sections': chosen or sections,
        'single': bool(chosen),
        'school': m.SchoolInfo.objects.first(),
    })
