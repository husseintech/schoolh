import logging
import os, io, csv, re
from collections import defaultdict
from datetime import date, datetime
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.http import HttpResponse, JsonResponse
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.db import DatabaseError, connection, transaction
from django.db.models import F
from django.db.models import Count, Max, Q, Sum
from django.db.models.functions import TruncMonth
from django.core.paginator import Paginator
from django.utils import timezone
from django.conf import settings
from dotenv import set_key
from .models import Profile, Student, Note, Teacher, TeacherNote, Announcement, Agenda, StudentLeave, StudentLevel, ExamAnalysis, Message, Class, Subject, UserPermission, DEFAULT_PERMISSIONS, has_perm, can_view, LessonLink, StudentLateness, SchoolInfo, Meeting, SupervisorVisit, Notification, InspectionVisit, VisitProgram, Nomination, Certificate, StudentAbsence, TeacherScheduleEntry, LoginCounter, LoginEvent, StudentSurvey, SurveyFieldFollowUp, WhatsAppGroup, IncomingLetter, OutgoingLetter, TeacherFollowup, ReciprocalVisit, ExternalSchoolVisit, NoObjection, AuditLog, StudentWarning, GuardianSummons, StudentAssistantLog, SocialCommitteePayment, SocialCommitteeExpense, Warden, WardenFollowup, VisitProgramDriveFile, ExamPaper
from .models import CurriculumConversation
from .forms import (StudentForm, NoteForm, StudentEditForm, TeacherForm, TeacherEditForm,
    TeacherNoteForm, AnnouncementForm, AgendaForm, AgendaCompleteForm,
    StudentLeaveForm, StudentLevelForm, ExamAnalysisForm, MessageForm,
    ClassForm, SubjectForm, StudentSurveyForm)
from .services import send_whatsapp_message
from .arabic_sort import arabic_sort_key
from .attendance_register import (
    MAX_REGISTER_STUDENTS,
    MIN_REGISTER_STUDENTS,
    build_school_year_months,
    build_student_rows,
    normalize_row_count,
    normalize_start_year,
)
from .grade_register import (
    BOOK_TYPE_LABELS,
    MAX_GRADE_REGISTER_ROWS,
    MIN_GRADE_REGISTER_ROWS,
    build_grade_student_rows,
    class_grade,
    grade_book_type,
    grade_label,
    grade_register_row_heights,
    normalize_book_type,
    normalize_grade_row_count,
)


def sort_students(students):
    """Keep Excel-defined student order; legacy/unlisted students follow alphabetically."""
    return sorted(students, key=lambda s: (
        s.display_order if getattr(s, 'display_order', 0) > 0 else 2147483647,
        arabic_sort_key(s.full_name),
        s.pk or 0,
    ))


def current_teacher_scope(user):
    """Return the linked teacher only when the signed-in account is a teacher."""
    if getattr(getattr(user, 'profile', None), 'role', None) != 'teacher':
        return None
    return getattr(user, 'teacher_profile', None)


def log_action(user, action, details=''):
    if not user or not user.is_authenticated:
        return
    try:
        AuditLog.objects.create(
            user=user,
            user_role=user.profile.role,
            action=action,
            details=details,
        )
    except Exception:
        pass


@login_required
def audit_log_list(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    role = request.GET.get('role', '')
    logs = AuditLog.objects.select_related('user')
    if role:
        logs = logs.filter(user_role=role)
    logs = logs.order_by('-created_at')[:2000]
    return render(request, 'school/audit_log.html', {
        'logs': logs,
        'role': role,
        'roles': ['admin', 'teacher', 'student', 'supervisor'],
    })


def sort_students_class_first(students):
    return sorted(students, key=lambda s: (
        arabic_sort_key(s.student_class.name) if getattr(s, 'student_class', None) else (0,),
        s.display_order if getattr(s, 'display_order', 0) > 0 else 2147483647,
        arabic_sort_key(s.full_name),
        s.pk or 0,
    ))


def sort_by_student_name(items):
    return sorted(items, key=lambda x: (
        x.student.display_order if getattr(x.student, 'display_order', 0) > 0 else 2147483647,
        arabic_sort_key(x.student.full_name),
        x.student_id or 0,
    ))

MODULE_KEYS = ['registers', 'library_register', 'science_lab_register', 'computer_lab_register', 'students', 'teachers', 'social_committee', 'classes', 'subjects', 'announcements', 'agenda', 'leaves', 'levels', 'exams', 'messages', 'reports', 'settings', 'notes', 'discipline', 'lateness', 'meetings', 'supervisor_visits', 'inspection_visits', 'visit_program', 'absence', 'schedule', 'survey', 'certificates', 'guardians', 'nominations', 'incoming', 'outgoing', 'teacher_followup', 'reciprocal_visits', 'no_objection', 'wardens', 'open_learning', 'school_radio', 'curriculum_assistant', 'health_committee', 'exam_writer', 'ad_studio']
ACTION_KEYS = [
    'view', 'add', 'edit', 'delete', 'import', 'export', 'print', 'notes',
    'complete', 'send', 'review', 'monitor', 'generate', 'manage_constraints',
    'manage_settings', 'whatsapp', 'accounts', 'links', 'publish',
]
MODULE_LABELS = {
    'registers': 'السجلات المدرسية (القسم العام)',
    'library_register': 'سجل المكتبة',
    'science_lab_register': 'سجل مختبر العلوم',
    'computer_lab_register': 'سجل مختبر الحاسوب',
    'students': 'الطلاب',
    'teachers': 'المعلمون',
    'social_committee': 'اللجنة الاجتماعية',
    'classes': 'الصفوف',
    'subjects': 'المواد',
    'announcements': 'الإعلانات',
    'agenda': 'الأجندة',
    'leaves': 'أذونات المغادرة',
    'levels': 'مستويات الطلاب',
    'exams': 'تحليل الامتحانات',
    'messages': 'الرسائل',
    'reports': 'التقارير',
    'settings': 'الإعدادات',
    'notes': 'الملاحظات',
    'discipline': 'المخالفات السلوكية',
    'lateness': 'تأخيرات الطلاب',
    'meetings': 'اجتماعات المعلمين',
    'supervisor_visits': 'زيارات المشرفين',
    'inspection_visits': 'الزيارات الإشرافية',
    'visit_program': 'برنامج الزيارات',
    'absence': 'غياب الطلاب',
    'schedule': 'الجدول اليومي للمعلمين',
    'survey': 'المسح الصحي والاجتماعي',
    'certificates': 'شهادات التقدير',
    'guardians': 'مربو الصفوف',
    'nominations': 'ترشيح المتفوقين',
    'incoming': 'سجل الوارد',
    'outgoing': 'سجل الصادر',
    'teacher_followup': 'متابعة المعلمين',
    'reciprocal_visits': 'الزيارات التبادلية',
    'no_objection': 'لا مانع',
    'wardens': 'الآذنة',
    'open_learning': 'التعلم المفتوح',
    'school_radio': 'ملف الإذاعة المدرسية',
    'curriculum_assistant': 'إدارة مساعد المنهاج',
    'health_committee': 'اللجنة الصحية المدرسية',
    'exam_writer': 'كتابة الاختبارات',
    'ad_studio': 'استوديو الإعلانات المدرسية',
}
ACTION_LABELS = {
    'view': 'عرض',
    'add': 'إضافة',
    'edit': 'تعديل',
    'delete': 'حذف',
    'import': 'استيراد',
    'export': 'تصدير',
    'print': 'طباعة',
    'notes': 'ملاحظات',
    'complete': 'إكمال',
    'send': 'إرسال',
    'review': 'مراجعة',
    'monitor': 'متابعة',
    'generate': 'توليد',
    'manage_constraints': 'إدارة القيود',
    'manage_settings': 'إدارة الإعدادات',
    'whatsapp': 'واتساب',
    'accounts': 'الحسابات',
    'links': 'الروابط',
    'publish': 'النشر على فيسبوك',
}




WARDEN_DEFAULT_CRITERIA = [
    'نظافة الغرف الصفية وإفراغ سلات المهملات',
    'تنظيف الساحات والملاعب والحديقة المدرسية والمظلات',
    'تنظيف غرفة المعلمين والإدارة وغرفة المعلمات',
    'تنظيف الممرات والطوابق وبيت الدرج ومتابعة سطح البناء المدرسي',
    'نظافة الروضة وباقي مرافق المدرسة الأخرى',
    'نظافة الوحدات الصحية والمشارب ومدخل المدرسة والساحات',
]

@login_required
def warden_list(request):
    if request.user.profile.role == 'warden':
        return redirect('dashboard')
    if not has_perm(request.user, 'wardens', 'view'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذا القسم')
        return redirect('dashboard')
    wardens = Warden.objects.select_related('user').all()
    return render(request, 'school/warden_list.html', {'wardens': wardens})


@login_required
def warden_add(request):
    if not has_perm(request.user, 'wardens', 'add'):
        messages.error(request, 'ليس لديك صلاحية لإضافة آذن')
        return redirect('warden_list')
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()
        full_name = request.POST.get('full_name', '').strip()
        id_number = request.POST.get('id_number', '').strip()
        specialization = request.POST.get('specialization', '').strip()
        qualification_type = request.POST.get('qualification_type', 'non_university')
        phone = request.POST.get('phone', '').strip()
        criteria = [c.strip() for c in request.POST.getlist('criteria') if c.strip()]
        if not criteria:
            criteria = list(WARDEN_DEFAULT_CRITERIA)
        if not all([username, password, full_name, id_number, specialization]):
            messages.error(request, 'الاسم ورقم الهوية والتخصص وبيانات الدخول مطلوبة')
            return render(request, 'school/warden_form.html', {'warden': None, 'default_criteria': WARDEN_DEFAULT_CRITERIA})
        if User.objects.filter(username=username).exists():
            messages.error(request, 'اسم المستخدم موجود مسبقاً')
            return render(request, 'school/warden_form.html', {'warden': None, 'default_criteria': WARDEN_DEFAULT_CRITERIA})
        if Warden.objects.filter(id_number=id_number).exists():
            messages.error(request, 'رقم الهوية مستخدم مسبقاً')
            return render(request, 'school/warden_form.html', {'warden': None})
        user = User.objects.create_user(username=username, password=password, first_name=full_name)
        Profile.objects.create(user=user, role='warden', phone=phone)
        UserPermission.objects.create(user=user, permissions=complete_permissions('warden'))
        Warden.objects.create(user=user, full_name=full_name, id_number=id_number,
                              specialization=specialization, qualification_type=qualification_type,
                              phone=phone, criteria=criteria)
        log_action(request.user, 'إضافة آذن', full_name)
        messages.success(request, f'تمت إضافة الآذن: {full_name}')
        return redirect('warden_list')
    return render(request, 'school/warden_form.html', {'warden': None})


@login_required
def warden_edit(request, warden_id):
    if request.user.profile.role == 'warden':
        return redirect('dashboard')
    warden = get_object_or_404(Warden.objects.select_related('user'), id=warden_id)
    if not has_perm(request.user, 'wardens', 'edit'):
        messages.error(request, 'ليس لديك صلاحية لتعديل الآذن')
        return redirect('warden_list')
    if request.method == 'POST':
        full_name = request.POST.get('full_name', '').strip()
        id_number = request.POST.get('id_number', '').strip()
        specialization = request.POST.get('specialization', '').strip()
        qualification_type = request.POST.get('qualification_type', warden.qualification_type)
        phone = request.POST.get('phone', '').strip()
        criteria = [c.strip() for c in request.POST.getlist('criteria') if c.strip()]
        if not criteria:
            criteria = list(warden.criteria or WARDEN_DEFAULT_CRITERIA)
        if not full_name or not id_number or not specialization:
            messages.error(request, 'الاسم ورقم الهوية والتخصص مطلوبة')
            return render(request, 'school/warden_form.html', {'warden': warden, 'default_criteria': WARDEN_DEFAULT_CRITERIA})
        if Warden.objects.exclude(id=warden.id).filter(id_number=id_number).exists():
            messages.error(request, 'رقم الهوية مستخدم مسبقاً')
            return render(request, 'school/warden_form.html', {'warden': warden, 'default_criteria': WARDEN_DEFAULT_CRITERIA})
        warden.full_name = full_name
        warden.id_number = id_number
        warden.specialization = specialization
        warden.qualification_type = qualification_type
        warden.phone = phone
        warden.criteria = criteria
        warden.save()
        warden.user.first_name = full_name
        warden.user.save(update_fields=['first_name'])
        if phone:
            warden.user.profile.phone = phone
            warden.user.profile.save(update_fields=['phone'])
        new_password = request.POST.get('password', '').strip()
        if new_password:
            warden.user.set_password(new_password)
            warden.user.save()
        messages.success(request, 'تم تحديث بيانات الآذن')
        return redirect('warden_list')
    return render(request, 'school/warden_form.html', {'warden': warden})


@login_required
def warden_delete(request, warden_id):
    if request.user.profile.role == 'warden':
        return redirect('dashboard')
    warden = get_object_or_404(Warden, id=warden_id)
    if not has_perm(request.user, 'wardens', 'delete'):
        messages.error(request, 'ليس لديك صلاحية لحذف الآذن')
        return redirect('warden_list')
    if request.method == 'POST':
        name = warden.full_name
        warden.user.delete()
        messages.success(request, f'تم حذف الآذن: {name}')
        return redirect('warden_list')
    return render(request, 'school/delete_warden.html', {'warden': warden})


@login_required
def warden_followup_list(request):
    if request.user.profile.role == 'warden':
        return redirect('dashboard')
    if not has_perm(request.user, 'wardens', 'view'):
        messages.error(request, 'ليس لديك صلاحية لعرض المتابعة')
        return redirect('dashboard')
    wardens = Warden.objects.all()
    selected_id = request.GET.get('warden')
    selected = get_object_or_404(Warden, id=selected_id) if selected_id else None
    selected_date = request.GET.get('date') or str(date.today())
    selected_followup = WardenFollowup.objects.filter(
        warden=selected, followup_date=selected_date
    ).first() if selected else None
    criteria_rows = []
    if selected:
        saved = selected_followup.evaluation_data if selected_followup else []
        for index, criterion in enumerate(selected.criteria or WARDEN_DEFAULT_CRITERIA):
            item = saved[index] if index < len(saved) else {}
            criteria_rows.append({
                'index': index,
                'criterion': criterion,
                'status': item.get('status', ''),
                'notes': item.get('notes', ''),
            })
    qs = WardenFollowup.objects.select_related('warden').all()
    if selected:
        qs = qs.filter(warden=selected)
    year = request.GET.get('year')
    month = request.GET.get('month')
    if year:
        qs = qs.filter(followup_date__year=year)
    if month:
        qs = qs.filter(followup_date__month=month)
    return render(request, 'school/warden_followup.html', {
        'wardens': wardens, 'selected': selected, 'selected_followup': selected_followup,
        'selected_date': selected_date, 'followups': qs, 'criteria_rows': criteria_rows,
        'year': year or date.today().year, 'month': month or date.today().month,
        'status_choices': WardenFollowup.STATUS_CHOICES,
    })


@login_required
def warden_followup_save(request):
    if not has_perm(request.user, 'wardens', 'monitor'):
        messages.error(request, 'ليس لديك صلاحية لتسجيل المتابعة')
        return redirect('warden_followup_list')
    if request.method != 'POST':
        return redirect('warden_followup_list')
    warden_id = request.POST.get('warden_id')
    followup_date = request.POST.get('followup_date') or str(date.today())
    warden = get_object_or_404(Warden, id=warden_id)
    criteria = warden.criteria or WARDEN_DEFAULT_CRITERIA
    evaluation_data = []
    for index, criterion in enumerate(criteria):
        evaluation_data.append({
            'criterion': criterion,
            'status': request.POST.get(f'criterion_{index}_status', ''),
            'notes': request.POST.get(f'criterion_{index}_notes', '').strip(),
        })
    defaults = {'general_notes': request.POST.get('general_notes', '').strip(), 'evaluation_data': evaluation_data}
    obj, created = WardenFollowup.objects.update_or_create(
        warden=warden, followup_date=followup_date,
        defaults={**defaults, 'created_by': request.user}
    )
    messages.success(request, 'تم حفظ المتابعة اليومية' if created else 'تم تحديث المتابعة اليومية')
    return redirect(f"{reverse('warden_followup_list')}?warden={warden.id}&year={obj.followup_date.year}&month={obj.followup_date.month}")


@login_required
def warden_followup_delete(request):
    if request.user.profile.role == 'warden':
        return redirect('dashboard')
    if not has_perm(request.user, 'wardens', 'delete'):
        messages.error(request, 'ليس لديك صلاحية لحذف المتابعة')
        return redirect('warden_followup_list')
    warden_id = request.POST.get('warden_id') or request.GET.get('warden_id')
    followup_date = request.POST.get('followup_date') or request.GET.get('followup_date')
    if request.method != 'POST':
        return redirect('warden_followup_list')
    followup = get_object_or_404(WardenFollowup, warden_id=warden_id, followup_date=followup_date)
    name, day = followup.warden.full_name, followup.followup_date
    followup.delete()
    messages.success(request, f'تم حذف متابعة {name} بتاريخ {day}')
    return redirect(f"{reverse('warden_followup_list')}?warden={warden_id}&date={date.today()}")

@login_required
def warden_followup_report(request):
    if request.user.profile.role == 'warden':
        return redirect('dashboard')
    if not has_perm(request.user, 'wardens', 'print'):
        messages.error(request, 'ليس لديك صلاحية لطباعة تقارير الآذنة')
        return redirect('warden_list')
    wardens = Warden.objects.all()
    selected_id = request.GET.get('warden')
    selected = get_object_or_404(Warden, id=selected_id) if selected_id else None
    year = int(request.GET.get('year', date.today().year))
    month = request.GET.get('month')
    qs = WardenFollowup.objects.select_related('warden').filter(followup_date__year=year)
    if selected:
        qs = qs.filter(warden=selected)
    if month:
        qs = qs.filter(followup_date__month=int(month))
    status_labels = dict(WardenFollowup.STATUS_CHOICES)
    # Report columns must come from the criteria actually configured on the
    # follow-up form for each warden, not stale historical labels or fixed fields.
    legacy_items = [
        (WARDEN_DEFAULT_CRITERIA[0], 'classrooms_status', 'classrooms_notes', 'classrooms_status'),
        (WARDEN_DEFAULT_CRITERIA[1], 'yards_status', 'yards_notes', 'yards_status'),
        (WARDEN_DEFAULT_CRITERIA[2], 'staff_rooms_status', 'staff_rooms_notes', 'staff_rooms_status'),
        (WARDEN_DEFAULT_CRITERIA[3], 'corridors_status', 'corridors_notes', 'corridors_status'),
        (WARDEN_DEFAULT_CRITERIA[4], 'kindergarten_status', 'kindergarten_notes', 'kindergarten_status'),
        (WARDEN_DEFAULT_CRITERIA[5], 'sanitary_status', 'sanitary_notes', 'sanitary_status'),
    ]
    legacy_by_criterion = {item[0]: item for item in legacy_items}
    report_records = []
    criterion_order = []

    # Use the current criteria shown on each warden's follow-up form as the
    # sole source of report headings. This prevents removed/old criteria from
    # leaking into the report through historical JSON snapshots.
    configured_by_warden = {}
    for warden in ( [selected] if selected else wardens ):
        raw_criteria = warden.criteria or WARDEN_DEFAULT_CRITERIA
        configured_by_warden[warden.id] = list(dict.fromkeys(
            str(item).strip() for item in raw_criteria if str(item).strip()
        ))
        for criterion in configured_by_warden[warden.id]:
            if criterion not in criterion_order:
                criterion_order.append(criterion)

    for followup in qs.order_by('followup_date', 'warden__full_name'):
        allowed_criteria = configured_by_warden.get(followup.warden_id, [])
        saved_items = followup.evaluation_data or []
        saved_evaluations = {
            str(item.get('criterion', '')).strip(): {
                'status': status_labels.get(item.get('status', ''), item.get('status', '')),
                'notes': item.get('notes', '') or '',
            }
            for item in saved_items
            if str(item.get('criterion', '')).strip()
        }
        evaluations = {}
        legacy_display = {
            'classrooms_status': followup.get_classrooms_status_display(),
            'yards_status': followup.get_yards_status_display(),
            'staff_rooms_status': followup.get_staff_rooms_status_display(),
            'corridors_status': followup.get_corridors_status_display(),
            'kindergarten_status': followup.get_kindergarten_status_display(),
            'sanitary_status': followup.get_sanitary_status_display(),
        }
        for criterion in allowed_criteria:
            # Prefer the saved evaluation for this exact criterion. For older
            # rows without that snapshot, use a legacy field only when its
            # criterion exactly matches one configured for this warden.
            if criterion in saved_evaluations:
                evaluations[criterion] = saved_evaluations[criterion]
                continue
            legacy = legacy_by_criterion.get(criterion)
            if legacy:
                _, status_field, notes_field, display_key = legacy
                status_value = getattr(followup, status_field)
                notes_value = getattr(followup, notes_field) or ''
                if status_value or notes_value:
                    evaluations[criterion] = {
                        'status': legacy_display[display_key] or '-',
                        'notes': notes_value,
                    }
                    continue
            evaluations[criterion] = {'status': '-', 'notes': ''}

        report_records.append({
            'date': followup.followup_date,
            'warden': followup.warden.full_name,
            'evaluations': evaluations,
            'general_notes': followup.general_notes or '',
        })
        report_records[-1]['cells'] = [
            evaluations.get(column, {'status': '-', 'notes': ''})
            for column in criterion_order
        ]

    report_columns = [{'key': f'c{i}', 'name': criterion} for i, criterion in enumerate(criterion_order)]

    return render(request, 'school/warden_report.html', {
        'wardens': wardens, 'selected': selected, 'followups': qs,
        'report_records': report_records, 'report_columns': report_columns,
        'year': year, 'month': int(month) if month else None, 'print_mode': request.GET.get('print') == '1'
    })


@login_required
def warden_dashboard(request):
    if request.user.profile.role != 'warden':
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    warden = get_object_or_404(Warden, user=request.user)
    followups = warden.followups.all()[:60]
    return render(request, 'school/warden_dashboard.html', {'warden': warden, 'followups': followups})


@login_required
def warden_messages(request):
    if request.user.profile.role != 'warden':
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    msgs = Message.objects.filter(recipient=request.user).order_by('-created_at')
    msgs.update(is_read=True)
    return render(request, 'school/warden_messages.html', {'messages_qs': msgs})

def permission_schema():
    """Return only meaningful actions for each module, in a stable UI order."""
    schema = {}
    for module in MODULE_KEYS:
        available = {
            action
            for role_permissions in DEFAULT_PERMISSIONS.values()
            for action in role_permissions.get(module, [])
        }
        schema[module] = [action for action in ACTION_KEYS if action in available]
    return schema


def complete_permissions(role, stored=None):
    """Build an explicit permission snapshot while preserving legacy fallbacks."""
    stored = stored or {}
    defaults = UserPermission.get_defaults(role)
    return {
        module: [
            action for action in actions
            if action in (stored[module] if module in stored else defaults.get(module, []))
        ]
        for module, actions in permission_schema().items()
    }


def permissions_from_post(post_data):
    """Read a complete matrix, including modules whose every action was removed."""
    result = {module: [] for module in MODULE_KEYS}
    for module, actions in permission_schema().items():
        for action in actions:
            if f'perm_{module}_{action}' in post_data:
                result[module].append(action)
    return result


def permission_sections(allowed_set=None, mixed_set=None, assignment_details=None):
    allowed_set = allowed_set or set()
    mixed_set = mixed_set or set()
    assignment_details = assignment_details or {}
    schema = permission_schema()
    return [
        {
            'key': module,
            'label': MODULE_LABELS[module],
            'actions': [
                {
                    'key': action,
                    'label': ACTION_LABELS[action],
                    'token': f'{module}_{action}',
                    'checked': f'{module}_{action}' in allowed_set,
                    'mixed': f'{module}_{action}' in mixed_set,
                    'assigned_count': assignment_details.get(f'{module}_{action}', {}).get('count'),
                    'total_count': assignment_details.get(f'{module}_{action}', {}).get('total'),
                    'assigned_users': assignment_details.get(f'{module}_{action}', {}).get('users', []),
                }
                for action in schema[module]
            ],
        }
        for module in MODULE_KEYS
        if schema[module]
    ]


def login_view(request):
    if request.user.is_authenticated:
        return redirect('home')
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            role = None
            try:
                role = user.profile.role
                if role in {'student', 'teacher'}:
                    LoginEvent.objects.create(user=user, role=role)
                if role == 'student':
                    LoginCounter.increment()
                    request.session['student_assistant_welcome_pending'] = True
            except (Profile.DoesNotExist, AttributeError):
                pass
            if role in {'student', 'warden'}:
                return redirect('dashboard')
            return redirect('home')
        messages.error(request, 'اسم المستخدم أو كلمة المرور غير صحيحة')
        return redirect('home')
    return redirect('home')


def logout_view(request):
    logout(request)
    return redirect('home')


def home(request):
    from datetime import datetime, timedelta
    from .pwa_views import installed_count
    from . import parent_messages
    announcements = Announcement.objects.filter(is_active=True)[:5]
    lesson_links = LessonLink.objects.filter(is_active=True)[:10]
    now = datetime.now()
    now_ago = now - timedelta(hours=1)
    school_info = SchoolInfo.objects.first()
    return render(request, 'school/home.html', {
        'announcements': announcements,
        'lesson_links': lesson_links,
        'now': now,
        'now_ago': now_ago,
        'school_info': school_info,
        'app_installed_count': installed_count(),
        'pm': parent_messages.home_context(request),
    })


@login_required
def dashboard(request):
    from . import parent_messages
    profile = request.user.profile
    if profile.role in ('admin', 'vice_principal', 'secretary'):
        students_count = Student.objects.count()
        notes_count = Note.objects.count()
        teachers_count = Teacher.objects.count()
        pending_agenda = Agenda.objects.filter(is_completed=False).count()
        today = timezone.localdate()
        arabic_months = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو',
                         'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']
        today_str = f'{today.day} {arabic_months[today.month - 1]} {today.year}'
        today_lateness = StudentLateness.objects.filter(date=today).count()
        today_absence = StudentAbsence.objects.filter(absence_date=today).count()
        today_visit_program = list(VisitProgram.objects.filter(visit_date=today).select_related('teacher').order_by('teacher__full_name'))
        recent_notes = list(Note.objects.select_related('student', 'created_by').order_by('-created_at')[:6])
        radio_summary = None
        if profile.role == 'admin' and has_perm(request.user, 'school_radio', 'view'):
            from open_learning.radio_reports import build_radio_participation_report
            radio_summary = build_radio_participation_report(limit=5)
        return render(request, 'school/admin_dashboard.html', {
            'students_count': students_count,
            'notes_count': notes_count,
            'teachers_count': teachers_count,
            'pending_agenda': pending_agenda,
            'today_lateness': today_lateness,
            'today_absence': today_absence,
            'today_str': today_str,
            'pm': parent_messages.home_context(request),
            'today_visit_program': today_visit_program,
            'recent_notes': recent_notes,
            'show_quick_actions': profile.role in ('admin', 'vice_principal'),
            'radio_summary': radio_summary,
        })
    elif profile.role == 'warden':
        try:
            warden = request.user.warden_profile
            unread_messages = Message.objects.filter(recipient=request.user, is_read=False).count()
            return render(request, 'school/warden_dashboard.html', {
                'warden': warden,
                'followups': warden.followups.all()[:60],
                'unread_messages': unread_messages,
            })
        except Warden.DoesNotExist:
            messages.error(request, 'لا يوجد ملف آذن مرتبط بهذا الحساب')
            return redirect('logout')
    elif profile.role == 'support_teacher':
        return redirect('support_dashboard')
    elif profile.role == 'teacher':
        try:
            teacher = request.user.teacher_profile
            classes = teacher.classes.all()
            schedule_entries = list(TeacherScheduleEntry.objects.filter(
                teacher=teacher,
            ).select_related('subject', 'student_class'))
            sent_messages = list(Message.objects.filter(
                sender=request.user, recipient__profile__role='student',
            ).select_related('recipient__student_profile').order_by('-created_at')[:10])
            teacher_notes = list(Note.objects.filter(
                created_by=request.user,
            ).select_related('student__student_class').order_by('-created_at')[:10])
            try:
                from .marks_teachers import teacher_missing
                with transaction.atomic():
                    my_missing_marks = teacher_missing(teacher)
            except DatabaseError:
                my_missing_marks = None
            return render(request, 'school/teacher_dashboard.html', {
                'teacher': teacher,
                'my_missing_marks': my_missing_marks,
                'classes': classes,
                'schedule_entries': schedule_entries,
                'schedule_days': SCHEDULE_DAYS,
                'period_range': range(1, SCHEDULE_PERIODS + 1),
                'sent_messages': sent_messages,
                'teacher_notes': teacher_notes,
                'pm': parent_messages.home_context(request),
            })
        except Teacher.DoesNotExist:
            messages.error(request, 'لا يوجد ملف معلم مرتبط بهذا الحساب')
            return redirect('logout')
    else:
        try:
            student = request.user.student_profile
            notes = student.notes.filter(is_private=False).order_by('-created_at')
            notes.update(is_read=True)
            messages_qs = Message.objects.filter(recipient=request.user, is_read=False)
            unread_messages = messages_qs.count()
            absence_count = student.absences.count()
            leaves = student.leaves.all()[:10]
            schedule_entries = []
            if student.student_class:
                schedule_entries = list(TeacherScheduleEntry.objects.filter(
                    student_class=student.student_class,
                ).select_related('subject', 'teacher'))
            has_survey = hasattr(student, 'survey')
            unread_notifications = Notification.objects.filter(
                user=request.user,
                is_read=False,
            ).exclude(link__startswith='/messages/').count()
            warnings = student.warnings.all()
            summons = student.summons.all()
            whatsapp_groups = []
            if has_survey and student.student_class:
                whatsapp_groups = [
                    group for group in student.student_class.whatsapp_groups.all()
                    if group.link and group.link.strip().startswith(('https://', 'http://'))
                ]
            from django.db import DatabaseError
            from .marks import shows_numbers, student_marks_tables
            try:
                with transaction.atomic():
                    marks_tables = student_marks_tables(student)
            except DatabaseError:
                marks_tables = None
            return render(request, 'school/student_dashboard.html', {
                'student': student,
                'marks_tables': marks_tables,
                'show_numbers': shows_numbers(student),
                'notes': notes,
                'unread_messages': unread_messages,
                'absence_count': absence_count,
                'leaves': leaves,
                'warnings': warnings,
                'summons': summons,
                'levels': student.levels.all(),
                'schedule_entries': schedule_entries,
                'schedule_days': SCHEDULE_DAYS,
                'period_range': range(1, SCHEDULE_PERIODS + 1),
                'survey_status': '✓ مكتمل' if has_survey else '(لم يملأ بعد)',
                'has_survey': has_survey,
                'whatsapp_groups': whatsapp_groups,
            })
        except Student.DoesNotExist:
            messages.error(request, 'لا يوجد ملف طالب مرتبط بهذا الحساب')
            return redirect('logout')


@login_required
def student_absence_report(request):
    if request.user.profile.role != 'student':
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    student = request.user.student_profile
    days_names = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']
    absences = list(student.absences.all().order_by('-absence_date'))
    rows = [{'date': a.absence_date, 'day': days_names[a.absence_date.weekday()]} for a in absences]
    return render(request, 'school/student_absence_report.html', {
        'student': student,
        'rows': rows,
        'total': len(rows),
        'today': date.today(),
    })


# ─── Students ─────────────────────────────────────────────────────────────────

@login_required
def add_student(request):
    if not has_perm(request.user, 'students', 'add'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    if request.method == 'POST':
        form = StudentForm(request.POST)
        if form.is_valid():
            student = form.save()
            # Allocate a position after the last student in the whole roster.
            # This keeps the existing global order stable while allowing manual
            # ordering within each class below.
            last_order = Student.objects.aggregate(last=Max('display_order'))['last'] or 0
            if student.display_order <= last_order:
                student.display_order = last_order + 1
                student.save(update_fields=['display_order'])
            username = form.cleaned_data['username']
            password = form.cleaned_data.get('password')
            if not password:
                password = form.cleaned_data['student_id'][-6:] if len(form.cleaned_data['student_id']) >= 6 else form.cleaned_data['student_id']
            log_action(request.user, 'إضافة طالب', f'{student.full_name} ({student.student_id}) - الصف: {student.student_class}')
            messages.success(request, f'تم إضافة الطالب بنجاح\nاسم المستخدم: {username}\nكلمة المرور: {password}')
            return redirect('student_list')
    else:
        form = StudentForm()
    return render(request, 'school/add_student.html', {'form': form})


@login_required
def reorder_students_manually(request):
    """Save a teacher/admin-selected order for one class, without changing student records."""
    if request.method != 'POST':
        return redirect('student_list')
    user = request.user
    role = getattr(getattr(user, 'profile', None), 'role', '')
    if role not in ('admin', 'teacher') or not has_perm(user, 'students', 'view'):
        messages.error(request, 'ليس لديك صلاحية لترتيب الطلاب')
        return redirect('dashboard')

    try:
        class_id = int(request.POST.get('class_id') or '')
    except (TypeError, ValueError):
        messages.error(request, 'اختر الصف والشعبة أولاً')
        return redirect('student_list')

    if role == 'admin':
        class_obj = get_object_or_404(Class, pk=class_id)
    else:
        teacher = getattr(user, 'teacher_profile', None)
        if not teacher or not teacher.classes.filter(pk=class_id).exists():
            messages.error(request, 'يمكنك ترتيب طلاب الصفوف المخصصة لك فقط')
            return redirect('student_list')
        class_obj = get_object_or_404(Class, pk=class_id)

    raw_ids = request.POST.getlist('student_ids')
    current_students = list(
        Student.objects.filter(student_class=class_obj).order_by('display_order', 'full_name', 'pk')
    )
    expected_ids = [student.pk for student in current_students]
    try:
        submitted_ids = [int(value) for value in raw_ids]
    except (TypeError, ValueError):
        submitted_ids = []

    if not expected_ids or len(submitted_ids) != len(set(submitted_ids)) or set(submitted_ids) != set(expected_ids):
        messages.error(request, 'تعذر حفظ الترتيب لأن القائمة تغيّرت أو لم تُرسل كاملة. حدّث الصفحة وحاول مجددًا.')
        return redirect('student_list')

    # A manual order is authoritative within the selected class. The roster's
    # other students keep their relative ordering; assign a unique full-roster
    # sequence so the existing display_order sorting remains deterministic.
    class_ids = set(expected_ids)
    global_ids = list(
        Student.objects.order_by('display_order', 'full_name', 'pk').values_list('pk', flat=True)
    )
    positions = [i for i, student_id in enumerate(global_ids) if student_id in class_ids]
    reordered_ids = list(global_ids)
    for index, student_id in zip(positions, submitted_ids):
        reordered_ids[index] = student_id

    with transaction.atomic():
        # Move all values to a temporary range first to avoid collisions during
        # the update, then write a clean sequential ordering.
        max_order = Student.objects.aggregate(last=Max('display_order'))['last'] or 0
        offset = max_order + len(reordered_ids) + 100
        Student.objects.update(display_order=F('display_order') + offset)
        for position, student_id in enumerate(reordered_ids, start=1):
            Student.objects.filter(pk=student_id).update(display_order=position)

    log_action(user, 'ترتيب الطلاب يدويًا', f'الصف: {class_obj.name} - عدد الطلاب: {len(submitted_ids)}')
    messages.success(request, f'تم حفظ الترتيب اليدوي لطلاب {class_obj.name} بنجاح.')
    return redirect('student_list')


@login_required
def student_list(request):
    user = request.user
    profile = user.profile

    if profile.role == 'admin':
        students = sort_students(Student.objects.all().select_related('student_class', 'user'))
    elif profile.role == 'teacher':
        try:
            teacher = user.teacher_profile
            classes = teacher.classes.all().order_by('name')
            students = sort_students(Student.objects.filter(student_class__in=classes).select_related('student_class', 'user'))
        except Teacher.DoesNotExist:
            students = Student.objects.none()
            classes = Class.objects.none()
    else:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    if profile.role == 'admin':
        classes = Class.objects.all().order_by('name')
    student_stats = {
        'total': len(students),
        'with_class': sum(1 for student in students if student.student_class_id),
        'without_class': sum(1 for student in students if not student.student_class_id),
        'active_accounts': sum(1 for student in students if student.user.is_active),
    }
    return render(request, 'school/student_list.html', {
        'students': students,
        'classes': classes,
        'student_stats': student_stats,
    })


@login_required
def student_exit_cards(request):
    """بطاقات خروج / دخول فارغة للطباعة، تُعبأ بخط اليد. لا تقرأ بيانات الطلاب ولا تحفظ شيئاً."""
    if request.user.profile.role not in ('admin', 'teacher'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    return render(request, 'school/student_exit_cards.html', {'info': SchoolInfo.objects.first()})


@login_required
def edit_student(request, student_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    student = get_object_or_404(Student, id=student_id)
    if request.method == 'POST':
        form = StudentEditForm(request.POST, instance=student)
        if form.is_valid():
            form.save()
            log_action(request.user, 'تعديل طالب', f'{student.full_name} ({student.student_id})')
            messages.success(request, 'تم تحديث بيانات الطالب بنجاح')
            return redirect('student_list')
    else:
        form = StudentEditForm(instance=student)
    return render(request, 'school/edit_student.html', {'form': form, 'student': student})


@login_required
def delete_student(request, student_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    student = get_object_or_404(Student, id=student_id)
    if request.method == 'POST':
        user = student.user
        log_action(request.user, 'حذف طالب', f'{student.full_name} ({student.student_id})')
        student.delete()
        user.delete()
        messages.success(request, 'تم حذف الطالب بنجاح')
        return redirect('student_list')
    return render(request, 'school/delete_student.html', {'student': student})


@login_required
def student_notes(request, student_id):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    student = get_object_or_404(Student, id=student_id)
    user = request.user
    if user.profile.role == 'admin':
        notes = Note.objects.filter(student=student).select_related('created_by').order_by('-created_at')
    else:
        notes = Note.objects.filter(student=student, is_private=False).select_related('created_by').order_by('-created_at')
    return render(request, 'school/student_notes.html', {'student': student, 'notes': notes})


@login_required
def student_detail(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    notes = Note.objects.filter(student=student, is_private=False).select_related('created_by').order_by('-created_at')
    levels = StudentLevel.objects.filter(student=student).select_related(
        'subject', 'created_by',
    ).order_by('-assessment_month', '-created_at')
    from .marks import shows_numbers, student_marks_tables
    return render(request, 'school/student_detail.html', {
        'student': student,
        'marks_tables': student_marks_tables(student),
        'show_numbers': shows_numbers(student),
        'notes': notes,
        'levels': levels,
        'warnings': student.warnings.all(),
        'summons': student.summons.all(),
    })


@login_required
def student_discipline(request):
    if not has_perm(request.user, 'discipline', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    students = sort_students(Student.objects.all().select_related('student_class'))
    return render(request, 'school/student_discipline.html', {'students': students})


@login_required
def add_student_warning(request, student_id):
    if not has_perm(request.user, 'discipline', 'add'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    student = get_object_or_404(Student, id=student_id)
    if request.method == 'POST':
        incident_date = request.POST.get('incident_date', '').strip()
        incident_facts = request.POST.get('incident_facts', '').strip()
        delivery_method = request.POST.get('delivery_method', 'direct')
        if not incident_date:
            messages.error(request, 'يرجى إدخال تاريخ الحادثة')
        elif not incident_facts:
            messages.error(request, 'يرجى إدخال وقائع الحادثة')
        else:
            warning = StudentWarning.objects.create(
                student=student,
                incident_date=incident_date,
                incident_facts=incident_facts,
                delivery_method=delivery_method,
                created_by=request.user,
            )
            if student.user:
                Notification.objects.create(
                    user=student.user,
                    title='إنذار جديد',
                    message=f'تم توجيه إنذار لك بتاريخ {warning.incident_date}.',
                    link='/notifications/',
                )
            log_action(request.user, 'توجيه إنذار', f'{student.full_name} ({student.student_id})')
            messages.success(request, f'تم توجيه إنذار للطالب {student.full_name}')
            return redirect('print_student_warning', warning_id=warning.id)
    return render(request, 'school/add_student_warning.html', {'student': student})


@login_required
def add_guardian_summons(request, student_id):
    if not has_perm(request.user, 'discipline', 'add'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    student = get_object_or_404(Student, id=student_id)
    if request.method == 'POST':
        summons_date = request.POST.get('summons_date', '').strip()
        summons_text = request.POST.get('summons_text', '').strip()
        if not summons_date:
            messages.error(request, 'يرجى إدخال تاريخ الاستدعاء')
        elif not summons_text:
            messages.error(request, 'يرجى إدخال نص الاستدعاء')
        else:
            summons = GuardianSummons.objects.create(
                student=student,
                summons_date=summons_date,
                summons_text=summons_text,
                created_by=request.user,
            )
            if student.user:
                Notification.objects.create(
                    user=student.user,
                    title='استدعاء ولي أمر',
                    message=f'تم إصدار استدعاء لولي أمرك بتاريخ {summons.summons_date}.',
                    link='/notifications/',
                )
            log_action(request.user, 'استدعاء ولي أمر', f'{student.full_name} ({student.student_id})')
            messages.success(request, f'تم إصدار استدعاء ولي أمر للطالب {student.full_name}')
            return redirect('print_guardian_summons', summons_id=summons.id)
    return render(request, 'school/add_guardian_summons.html', {'student': student})


@login_required
def print_student_warning(request, warning_id):
    if not has_perm(request.user, 'discipline', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    warning = get_object_or_404(StudentWarning, id=warning_id)
    info = SchoolInfo.objects.first()
    return render(request, 'school/print_student_warning.html', {'warning': warning, 'info': info})


@login_required
def print_guardian_summons(request, summons_id):
    if not has_perm(request.user, 'discipline', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    summons = get_object_or_404(GuardianSummons, id=summons_id)
    info = SchoolInfo.objects.first()
    return render(request, 'school/print_guardian_summons.html', {'summons': summons, 'info': info})


@login_required
def print_all_warnings(request):
    if not has_perm(request.user, 'discipline', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    warnings = StudentWarning.objects.all().select_related('student__student_class', 'created_by').order_by('student__full_name', '-incident_date')
    info = SchoolInfo.objects.first()
    return render(request, 'school/print_all_warnings.html', {'warnings': warnings, 'info': info})


@login_required
def print_all_summons(request):
    if not has_perm(request.user, 'discipline', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    summons = GuardianSummons.objects.all().select_related('student__student_class', 'created_by').order_by('student__full_name', '-summons_date')
    info = SchoolInfo.objects.first()
    return render(request, 'school/print_all_summons.html', {'summons': summons, 'info': info})


@login_required
def reset_student_password(request, student_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    student = get_object_or_404(Student, id=student_id)
    if request.method == 'POST':
        new_password = request.POST.get('new_password', '').strip()
        if len(new_password) < 4:
            messages.error(request, 'كلمة المرور يجب أن تكون 4 أحرف على الأقل')
            return redirect('reset_student_password', student_id=student.id)
        student.user.set_password(new_password)
        student.user.save()
        student.plain_password = new_password
        student.save()
        messages.success(request, f'تم تغيير كلمة مرور الطالب {student.full_name} إلى: {new_password}')
        return redirect('student_list')
    return render(request, 'school/reset_password.html', {'student': student})


@login_required
def student_report(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    leaves = StudentLeave.objects.filter(student=student).order_by('-created_at')
    notes = Note.objects.filter(student=student).select_related('created_by').order_by('-created_at')
    warnings = student.warnings.all()
    summons = student.summons.all()
    days_names = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']
    absences = [{'date': a.absence_date, 'day': days_names[a.absence_date.weekday()]} for a in student.absences.all().order_by('-absence_date')]
    lateness = student.lateness.select_related('created_by').order_by('-date')
    principal_name = ''
    principal_phone = ''
    if request.user.profile.role == 'admin':
        principal_name = request.user.first_name or request.user.username
        principal_phone = request.user.profile.phone
    from .marks import shows_numbers, student_marks_tables
    return render(request, 'school/student_full_report.html', {
        'student': student,
        'marks_tables': student_marks_tables(student),
        'show_numbers': shows_numbers(student),
        'leaves': leaves,
        'notes': notes,
        'warnings': warnings,
        'summons': summons,
        'absences': absences,
        'lateness': lateness,
        'principal_name': principal_name,
        'principal_phone': principal_phone,
    })


# ─── Excel Import/Export ──────────────────────────────────────────────────────

_ARABIC_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
_STUDENT_ID_HEADERS = {
    'رقمالهوية',
    'رقمهويةالطالب',
    'هويةالطالب',
    'الهوية',
    'studentid',
    'id',
}


def _normalize_student_id(value):
    """Return a stable identifier for text or numeric Excel cells."""
    if value is None or isinstance(value, bool):
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip().translate(_ARABIC_DIGITS)
    text = text.replace('\u200e', '').replace('\u200f', '').replace('\ufeff', '')
    if re.fullmatch(r'\d+\.0+', text):
        text = text.split('.', 1)[0]
    return text


def _normalize_excel_header(value):
    text = str(value or '').strip().translate(_ARABIC_DIGITS).lower()
    return re.sub(r'[\s_\-:]+', '', text)


def _find_student_id_column(ws):
    """Locate the identity column in an ordinary or eSchool workbook."""
    max_scan_row = min(ws.max_row or 1, 15)
    max_scan_col = min(ws.max_column or 1, 40)
    for row_number in range(1, max_scan_row + 1):
        for column_number in range(1, max_scan_col + 1):
            header = _normalize_excel_header(ws.cell(row_number, column_number).value)
            if header in _STUDENT_ID_HEADERS or (
                'هوية' in header and ('طالب' in header or header == 'رقمالهوية')
            ):
                return row_number, column_number

    populated_columns = set()
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row or 1, 50), values_only=False):
        for cell in row:
            if cell.value not in (None, ''):
                populated_columns.add(cell.column)
    if len(populated_columns) == 1:
        return 0, populated_columns.pop()
    raise ValueError('لم يتم العثور على عمود رقم الهوية')


def _load_excel_worksheet(excel_file):
    if excel_file.size > 5 * 1024 * 1024:
        raise ValueError('حجم الملف كبير. الحد الأقصى 5 MB')
    if not excel_file.name.lower().endswith(('.xlsx', '.xlsm')):
        raise ValueError('الرجاء حفظ الملف بصيغة Excel XLSX')
    import openpyxl
    try:
        workbook = openpyxl.load_workbook(excel_file, read_only=True, data_only=True)
        return workbook, workbook.active
    except Exception as exc:
        raise ValueError('فشل في قراءة الملف. تأكد من أنه ملف Excel XLSX صالح') from exc


@login_required
def download_student_template(request):
    if not has_perm(request.user, 'teachers', 'import'):
        messages.error(request, 'ليس لديك صلاحية لاستيراد المعلمين')
        return redirect('dashboard')

    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'نموذج استيراد الطلاب'

    headers = ['الاسم الكامل', 'رقم الهوية', 'الصف', 'هاتف ولي الأمر', 'اسم ولي الأمر', 'العنوان', 'تاريخ الميلاد', 'كلمة المرور', 'اسم المستخدم']
    ws.append(headers)

    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col)
        cell.font = openpyxl.styles.Font(bold=True, color="FFFFFF")
        cell.fill = openpyxl.styles.PatternFill(start_color="2c3e50", end_color="2c3e50", fill_type="solid")
        cell.alignment = openpyxl.styles.Alignment(horizontal='center')

    ws.column_dimensions['A'].width = 30
    ws.column_dimensions['B'].width = 20
    ws.column_dimensions['C'].width = 20
    ws.column_dimensions['D'].width = 20
    ws.column_dimensions['E'].width = 20
    ws.column_dimensions['F'].width = 30
    ws.column_dimensions['G'].width = 15
    ws.column_dimensions['H'].width = 18
    ws.column_dimensions['I'].width = 18

    note_cell = ws.cell(row=2, column=10, value='كلمة المرور اختيارية - اذا تركت فارغة سيتم إنشاءها تلقائياً من آخر 6 أرقام من رقم الهوية، واسم المستخدم إذا تُرك فارغاً يصبح رقم الهوية')
    note_cell.font = openpyxl.styles.Font(size=9, color="e74c3c")

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename=نموذج_استيراد_الطلاب.xlsx'
    wb.save(response)
    return response


@login_required
def import_students(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    if request.method == 'POST' and request.FILES.get('excel_file'):
        try:
            wb, ws = _load_excel_worksheet(request.FILES['excel_file'])
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect('student_list')

        rows = list(ws.iter_rows(min_row=2, values_only=True))
        wb.close()
        if not rows:
            messages.warning(request, 'الملف فارغ، لا توجد بيانات للاستيراد')
            return redirect('student_list')

        imported = 0
        skipped_existing = 0
        errors = []
        known_student_ids = set(Student.objects.values_list('student_id', flat=True))
        for i, row in enumerate(rows, start=2):
            try:
                full_name = str(row[0]).strip() if row[0] else ''
                student_id = _normalize_student_id(row[1] if len(row) > 1 else None)
                class_name = str(row[2]).strip() if row[2] else ''
                parent_phone = str(row[3]).strip() if row[3] else ''
                parent_name = str(row[4]).strip() if row[4] else ''
                address = str(row[5]).strip() if row[5] else ''
                birth_date = row[6]
                password = str(row[7]).strip() if len(row) > 7 and row[7] else ''
                username = str(row[8]).strip() if len(row) > 8 and row[8] else ''

                if not full_name or not student_id:
                    errors.append(f'الصف {i}: الاسم ورقم الهوية مطلوبان')
                    continue

                # Excel row order is authoritative. For an existing student, update only
                # the display-order field: never overwrite identity, class, credentials,
                # notes, leave records, attendance, or any other related data.
                excel_order = i - 1
                if student_id in known_student_ids:
                    Student.objects.filter(student_id=student_id).update(display_order=excel_order)
                    skipped_existing += 1
                    continue

                if isinstance(birth_date, datetime):
                    bd = birth_date.date()
                elif isinstance(birth_date, date):
                    bd = birth_date
                else:
                    bd = None

                if not username:
                    username = student_id
                if not password:
                    password = student_id[-6:] if len(student_id) >= 6 else student_id

                with transaction.atomic():
                    class_obj = None
                    if class_name:
                        class_obj, _ = Class.objects.get_or_create(name=class_name)
                    user = User.objects.create_user(username=username, password=password)
                    Profile.objects.create(user=user, role='student')
                    Student.objects.create(
                        user=user,
                        student_id=student_id,
                        display_order=excel_order,
                        full_name=full_name,
                        student_class=class_obj,
                        parent_phone=parent_phone,
                        parent_name=parent_name,
                        address=address,
                        birth_date=bd,
                        plain_password=password,
                    )
                known_student_ids.add(student_id)
                imported += 1
            except Exception as e:
                errors.append(f'الصف {i}: خطأ - {str(e)}')

        if imported:
            msg = f'تمت إضافة {imported} طالب جديد بنجاح'
            log_action(
                request.user,
                'استيراد طلاب من Excel',
                f'{msg} - موجود مسبقاً: {skipped_existing} - أخطاء: {len(errors)}',
            )
            messages.success(request, msg)
        if skipped_existing:
            messages.info(request, f'تم تحديث ترتيب {skipped_existing} طالب موجود مسبقاً فقط، دون تعديل بياناتهم أو سجلاتهم المرتبطة')
        if errors:
            for err in errors[:10]:
                messages.warning(request, err)
            if len(errors) > 10:
                messages.warning(request, f'و {len(errors) - 10} خطأ آخر...')
        return redirect('student_list')

    return redirect('student_list')


@login_required
def reorder_students_from_excel(request):
    """Update only display_order for existing students matched by student ID."""
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية لترتيب الطلاب')
        return redirect('dashboard')
    if request.method != 'POST' or not request.FILES.get('excel_file'):
        messages.error(request, 'اختر ملف Excel لترتيب الطلاب أولاً')
        return redirect('student_list')

    wb = None
    try:
        wb, ws = _load_excel_worksheet(request.FILES['excel_file'])
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        if not rows:
            messages.warning(request, 'الملف لا يحتوي على طلاب لترتيبهم')
            return redirect('student_list')

        ordered_ids = []
        seen_ids = set()
        invalid_rows = []
        for row_number, row in enumerate(rows, start=2):
            student_id = _normalize_student_id(row[1] if len(row) > 1 else None)
            if not student_id:
                full_name = str(row[0]).strip() if row and row[0] else ''
                if full_name:
                    invalid_rows.append(row_number)
                continue
            if student_id in seen_ids:
                messages.error(request, f'رقم الهوية {student_id} مكرر في ملف Excel (الصف {row_number}). لم يتم تغيير أي ترتيب.')
                return redirect('student_list')
            seen_ids.add(student_id)
            ordered_ids.append((student_id, row_number - 1))

        if invalid_rows:
            messages.error(request, 'توجد أسماء بلا أرقام هوية في الصفوف: ' + ', '.join(map(str, invalid_rows[:10])) + '؛ لم يتم تغيير أي ترتيب.')
            return redirect('student_list')
        if not ordered_ids:
            messages.error(request, 'لم نعثر على أرقام هويات في العمود الثاني من الملف؛ لم يتم تغيير أي ترتيب.')
            return redirect('student_list')

        existing_ids = set(Student.objects.values_list('student_id', flat=True))
        updates = [(student_id, order) for student_id, order in ordered_ids if student_id in existing_ids]
        missing_count = len(ordered_ids) - len(updates)

        with transaction.atomic():
            for student_id, display_order in updates:
                Student.objects.filter(student_id=student_id).update(display_order=display_order)

        log_action(
            request.user,
            'ترتيب الطلاب من Excel',
            f'تم تحديث ترتيب {len(updates)} طالب موجود؛ هويات غير موجودة بالنظام: {missing_count}. لم تتم إضافة أو حذف أو تعديل بيانات الطلاب.',
        )
        messages.success(request, f'تم ترتيب {len(updates)} طالب موجود حسب ترتيب ملف Excel، دون تغيير بياناتهم أو سجلاتهم.')
        if missing_count:
            messages.info(request, f'تم تجاهل {missing_count} رقم هوية غير موجود في النظام؛ لم تتم إضافة أي طالب.')
    except ValueError as exc:
        messages.error(request, str(exc))
    except Exception:
        messages.error(request, 'تعذر ترتيب الطلاب من الملف. لم تتم إضافة أو حذف الطلاب؛ تحقق من صيغة الملف ثم حاول مجدداً.')
    finally:
        if wb is not None:
            wb.close()
    return redirect('student_list')


@login_required
def check_missing_student_ids(request):
    """Synchronize students from a complete Excel roster, then offer safe manual deletion."""
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method != 'POST' or not request.FILES.get('excel_file'):
        request.session.pop('student_compare_delete_ids', None)
        messages.error(request, 'اختر ملف Excel الكامل للطلاب أولاً')
        return redirect('student_list')

    request.session.pop('student_compare_delete_ids', None)
    wb = None
    file_name = request.FILES['excel_file'].name
    validation_errors = []
    duplicate_count = 0
    invalid_rows = []
    parsed_rows = []
    changed_classes = []
    added_students = []
    skipped_existing = 0

    def normalized_header(value):
        return re.sub(r'[\s_\-:/\\().]+', '', str(value or '').strip().translate(_ARABIC_DIGITS).lower())

    def header_kind(value):
        h = normalized_header(value)
        if h in _STUDENT_ID_HEADERS or ('هوية' in h and ('طالب' in h or h == 'رقمالهوية')) or h in ('nationalid', 'identitynumber', 'studentnumber'):
            return 'student_id'
        if h in ('الاسمالكامل', 'اسمالطالب', 'اسم الطالب', 'fullname', 'studentname', 'name'):
            return 'full_name'
        if h in ('الصف', 'الشعبة', 'الصفوالشعبة', 'الصفالدراسي', 'الصفالشعبة', 'class', 'classname', 'grade', 'section', 'classsection'):
            return 'class_name'
        if h in ('هاتفوليالامر', 'رقموليالامر', 'parentphone', 'guardianphone', 'phone'):
            return 'parent_phone'
        if h in ('اسموليالامر', 'اسمالولي', 'parentname', 'guardianname'):
            return 'parent_name'
        if h in ('العنوان', 'address'):
            return 'address'
        if h in ('تاريخالميلاد', 'الميلاد', 'birthdate', 'dateofbirth'):
            return 'birth_date'
        if h in ('كلمةالمرور', 'كلم ةالمرور', 'password'):
            return 'password'
        if h in ('اسمالمستخدم', 'username', 'login'):
            return 'username'
        return None

    try:
        wb, ws = _load_excel_worksheet(request.FILES['excel_file'])
        max_scan_row = min(ws.max_row or 1, 15)
        max_scan_col = min(ws.max_column or 1, 40)
        header_row = None
        columns = {}
        for rn in range(1, max_scan_row + 1):
            candidate = {}
            for cn in range(1, max_scan_col + 1):
                kind = header_kind(ws.cell(rn, cn).value)
                if kind and kind not in candidate:
                    candidate[kind] = cn
            if {'student_id', 'full_name', 'class_name'}.issubset(candidate):
                header_row, columns = rn, candidate
                break
        if header_row is None:
            raise ValueError('لم نعثر على عناوين الأعمدة الأساسية: الاسم الكامل، رقم الهوية، الصف/الشعبة. لا تستخدم ملف هويات فقط؛ نزّل نموذج الطلاب أو أضف هذه الأعمدة.')

        seen_ids = set()
        for row_number in range(header_row + 1, (ws.max_row or 0) + 1):
            raw_id = ws.cell(row_number, columns['student_id']).value
            raw_name = ws.cell(row_number, columns['full_name']).value
            raw_class = ws.cell(row_number, columns['class_name']).value
            if all(v in (None, '') for v in (raw_id, raw_name, raw_class)):
                continue
            student_id = _normalize_student_id(raw_id)
            full_name = str(raw_name or '').strip()
            class_name = str(raw_class or '').strip()
            if not re.fullmatch(r'\d{1,20}', student_id):
                invalid_rows.append({'row': row_number, 'value': student_id or str(raw_id or ''), 'reason': 'رقم الهوية فارغ أو غير رقمي'})
                continue
            if not full_name:
                validation_errors.append(f'الصف {row_number}: اسم الطالب فارغ (الهوية {student_id}).')
                continue
            if len(full_name) > 200:
                validation_errors.append(f'الصف {row_number}: اسم الطالب أطول من الحد المسموح (200 حرف).')
                continue
            if not class_name:
                validation_errors.append(f'الصف {row_number}: الصف/الشعبة فارغ (الهوية {student_id}).')
                continue
            if len(class_name) > 100:
                validation_errors.append(f'الصف {row_number}: اسم الصف/الشعبة أطول من الحد المسموح (100 حرف).')
                continue
            if student_id in seen_ids:
                duplicate_count += 1
                validation_errors.append(f'الصف {row_number}: رقم الهوية {student_id} مكرر في الملف.')
                continue
            seen_ids.add(student_id)
            row = {
                'row': row_number, 'student_id': student_id, 'full_name': full_name,
                'class_name': class_name,
                'parent_phone': str(ws.cell(row_number, columns['parent_phone']).value or '').strip() if 'parent_phone' in columns else '',
                'parent_name': str(ws.cell(row_number, columns['parent_name']).value or '').strip() if 'parent_name' in columns else '',
                'address': str(ws.cell(row_number, columns['address']).value or '').strip() if 'address' in columns else '',
                'birth_date': ws.cell(row_number, columns['birth_date']).value if 'birth_date' in columns else None,
                'password': str(ws.cell(row_number, columns['password']).value or '').strip() if 'password' in columns else '',
                'username': str(ws.cell(row_number, columns['username']).value or '').strip() if 'username' in columns else '',
            }
            parsed_rows.append(row)
    except ValueError as exc:
        validation_errors.append(str(exc))
    except Exception:
        validation_errors.append('تعذر قراءة الملف. تأكد أنه ملف Excel صالح ويحتوي على بيانات الطلاب.')
    finally:
        if wb:
            wb.close()

    if not parsed_rows:
        validation_errors.append('لم يتم العثور على أي سجل طالب صالح في الملف.')
    if invalid_rows:
        validation_errors.extend([f"الصف {item['row']}: رقم الهوية غير صالح ({item['value']})." for item in invalid_rows[:20]])

    # Validate every row and account name before making any database changes.
    existing_by_id = {}
    if parsed_rows and not validation_errors:
        file_ids = [row['student_id'] for row in parsed_rows]
        existing_by_id = {
            student.student_id: student
            for student in Student.objects.select_related('user', 'student_class').filter(student_id__in=file_ids)
        }
        reserved_usernames = {name.casefold() for name in User.objects.values_list('username', flat=True)}
        planned_usernames = set()
        for row in parsed_rows:
            if row['student_id'] in existing_by_id:
                continue
            username = row['username'].strip()
            # In the supplied eSchool template, every username cell is prefilled
            # with the student's ID. Treat that same-as-ID value as the default,
            # not as a manually chosen username that must fail on collision.
            use_generated_username = not username or username == row['student_id']
            if username and not use_generated_username:
                if len(username) > 150:
                    validation_errors.append(f"الصف {row['row']}: اسم المستخدم أطول من الحد المسموح (150 حرفًا).")
                elif username.casefold() in reserved_usernames or username.casefold() in planned_usernames:
                    validation_errors.append(f"الصف {row['row']}: اسم المستخدم «{username}» مستخدم مسبقًا؛ اختر اسمًا آخر.")
                planned_usernames.add(username.casefold())
            else:
                # If the ID is already used by another account, generate a unique login name
                # rather than accidentally attaching the new student to that account.
                base = row['student_id'][:140]
                username = base
                suffix = 2
                while username.casefold() in reserved_usernames or username.casefold() in planned_usernames:
                    tail = f'_{suffix}'
                    username = base[:150-len(tail)] + tail
                    suffix += 1
                row['_resolved_username'] = username
                planned_usernames.add(username.casefold())

    if validation_errors:
        request.session.pop('student_compare_delete_ids', None)
        return render(request, 'school/student_id_check_result.html', {
            'file_name': file_name, 'validation_failed': True, 'validation_errors': validation_errors,
            'invalid_rows': invalid_rows, 'invalid_count': len(invalid_rows), 'duplicate_count': duplicate_count,
            'deletion_allowed': False, 'deletion_candidates': [], 'deletion_candidate_count': 0,
            'added_students': [], 'changed_classes': [], 'added_count': 0, 'updated_class_count': 0,
            'existing_count': len(existing_by_id), 'skipped_existing': len(existing_by_id),
            'total_unique': len(parsed_rows), 'missing_ids': [], 'missing_count': 0,
        })

    try:
        with transaction.atomic():
            # Lock the existing records used for the comparison to reduce race-condition risk.
            # Lock only the Student rows. Do not join nullable relations (especially
            # student_class) in a SELECT FOR UPDATE query, because PostgreSQL rejects
            # locking the nullable side of an outer join.
            students_query = Student.objects.all()
            if connection.features.has_select_for_update:
                students_query = students_query.select_for_update()
            existing_by_id = {
                student.student_id: student
                for student in students_query.filter(
                    student_id__in=[row['student_id'] for row in parsed_rows]
                )
            }

            def normalized_class_name(value):
                value = re.sub(r'\s+', '', str(value or '').strip())
                return value[2:] if value.startswith('ال') else value

            existing_classes = list(Class.objects.all())
            for row in parsed_rows:
                student_id = row['student_id']
                class_name = row['class_name'].strip()
                class_key = normalized_class_name(class_name)
                # Match harmless spelling variants such as "التمهيدي" and "تمهيدي"
                # before creating a new Class record.
                class_obj = next(
                    (item for item in existing_classes
                     if normalized_class_name(item.name) == class_key),
                    None
                )
                if class_obj is None:
                    class_obj = Class.objects.create(name=class_name)
                    existing_classes.append(class_obj)
                if student_id in existing_by_id:
                    student = existing_by_id[student_id]
                    old_class = student.student_class.name if student.student_class else ''
                    same_class = student.student_class_id == class_obj.id
                    if not same_class:
                        student.student_class = class_obj
                        student.save(update_fields=['student_class'])
                        changed_classes.append({
                            'full_name': student.full_name, 'student_id': student.student_id,
                            'old_class': old_class or 'غير محدد', 'new_class': class_obj.name,
                        })
                    skipped_existing += 1
                    continue

                birth_date = row['birth_date']
                if isinstance(birth_date, datetime):
                    birth_date = birth_date.date()
                elif not isinstance(birth_date, date):
                    birth_date = None
                password = row['password'] or (student_id[-6:] if len(student_id) >= 6 else student_id)
                username = row.get('_resolved_username') or row['username'] or student_id
                user = User.objects.create_user(username=username, password=password)
                Profile.objects.create(user=user, role='student')
                student = Student.objects.create(
                    user=user, student_id=student_id, full_name=row['full_name'], student_class=class_obj,
                    parent_phone=row['parent_phone'], parent_name=row['parent_name'], address=row['address'],
                    birth_date=birth_date, plain_password=password,
                )
                added_students.append({'full_name': student.full_name, 'student_id': student.student_id, 'class_name': row['class_name']})
    except Exception as exc:
        logging.getLogger(__name__).exception(
            'Student Excel sync failed; file=%s; parsed_rows=%s; added_before_rollback=%s; class_updates_before_rollback=%s',
            file_name, len(parsed_rows), len(added_students), len(changed_classes),
        )
        request.session.pop('student_compare_delete_ids', None)
        return render(request, 'school/student_id_check_result.html', {
            'file_name': file_name, 'validation_failed': True,
            'validation_errors': [f'لم تكتمل المزامنة بسبب خطأ من نوع {type(exc).__name__}. أُلغيت العملية بالكامل ولم تُعتمد أي تغييرات. أرسل هذه الرسالة للدعم لتحديد السبب بدقة.'],
            'invalid_rows': [], 'invalid_count': 0, 'duplicate_count': duplicate_count,
            'deletion_allowed': False, 'deletion_candidates': [], 'deletion_candidate_count': 0,
            'added_students': [], 'changed_classes': [], 'added_count': 0, 'updated_class_count': 0,
            'existing_count': skipped_existing, 'skipped_existing': skipped_existing,
            'total_unique': len(parsed_rows), 'missing_ids': [], 'missing_count': 0,
        })

    file_ids = [row['student_id'] for row in parsed_rows]
    deletion_candidates = list(
        Student.objects.exclude(student_id__in=file_ids)
        .select_related('user', 'student_class').order_by('full_name', 'id')
    )
    request.session['student_compare_delete_ids'] = [student.id for student in deletion_candidates]
    log_action(
        request.user, 'مزامنة الطلاب من Excel',
        f"الملف: {file_name}؛ أضيف: {len(added_students)}؛ تحديث صفوف: {len(changed_classes)}؛ موجودون: {skipped_existing}؛ مرشحو الحذف: {len(deletion_candidates)}"
    )
    return render(request, 'school/student_id_check_result.html', {
        'file_name': file_name, 'validation_failed': False,
        'validation_errors': [], 'invalid_rows': [], 'invalid_count': 0, 'duplicate_count': duplicate_count,
        'total_unique': len(parsed_rows), 'existing_count': skipped_existing, 'skipped_existing': skipped_existing,
        'added_students': added_students, 'added_count': len(added_students),
        'changed_classes': changed_classes, 'updated_class_count': len(changed_classes),
        'missing_ids': [], 'missing_count': 0,
        'deletion_candidates': deletion_candidates, 'deletion_candidate_count': len(deletion_candidates),
        'deletion_allowed': True,
    })


@login_required
def delete_students_missing_from_excel(request):
    """Delete only admin-selected students from the most recent valid comparison."""
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية لحذف الطلاب')
        return redirect('dashboard')
    if request.method != 'POST':
        return redirect('student_list')

    allowed_ids = set(request.session.get('student_compare_delete_ids', []))
    selected_raw = request.POST.getlist('student_ids')
    selected_ids = set()
    for value in selected_raw:
        try:
            selected_ids.add(int(value))
        except (TypeError, ValueError):
            continue
    selected_ids &= allowed_ids

    if not selected_ids:
        messages.warning(request, 'لم يتم تحديد أي طالب صالح للحذف من نتيجة المقارنة الأخيرة')
        return redirect('student_list')

    deleted_count = 0
    deleted_names = []
    with transaction.atomic():
        students = list(Student.objects.select_related('user').filter(id__in=selected_ids))
        for student in students:
            deleted_names.append(f'{student.full_name} ({student.student_id})')
            user = student.user
            student.delete()
            user.delete()
            deleted_count += 1

    log_action(request.user, 'حذف طلاب غير موجودين في ملف Excel',
               f'عدد الطلاب المحذوفين: {deleted_count}؛ ' + '، '.join(deleted_names[:30]))
    request.session.pop('student_compare_delete_ids', None)
    messages.success(request, f'تم حذف {deleted_count} طالب/طلاب من النظام بناءً على اختيارك')
    return redirect('student_list')

@login_required
def export_students(request):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'الطلاب'

    headers = ['الاسم الكامل', 'رقم الهوية', 'الصف', 'هاتف ولي الأمر', 'اسم ولي الأمر', 'العنوان', 'تاريخ الميلاد']
    ws.append(headers)

    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col)
        cell.font = openpyxl.styles.Font(bold=True)

    students = sort_students_class_first(Student.objects.all().select_related('student_class'))
    for s in students:
        ws.append([
            s.full_name,
            s.student_id,
            s.student_class.name if s.student_class else '',
            s.parent_phone,
            s.parent_name,
            s.address,
            s.birth_date.strftime('%Y-%m-%d') if s.birth_date else '',
        ])

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename=قائمة_الطلاب.xlsx'
    wb.save(response)
    return response


# ─── Notes ────────────────────────────────────────────────────────────────────

@login_required
def add_note(request, student_id=None):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        form = NoteForm(request.POST)
        if form.is_valid():
            note = form.save(commit=False)
            note.created_by = request.user
            note.save()
            student = note.student
            if student.user:
                Notification.objects.create(
                    user=student.user,
                    title='ملاحظة جديدة',
                    message=f'تمت إضافة ملاحظة ({note.get_note_type_display()}) لك: {note.content[:120]}',
                    link='/notifications/',
                )
            if student.parent_phone:
                note_type = note.get_note_type_display()
                msg = f'السلام عليكم، طالبكم {student.full_name}\nنوع الملاحظة: {note_type}\nالتفاصيل: {note.content}'
                sent = send_whatsapp_message(student.parent_phone, msg)
                if sent:
                    messages.success(request, 'تم إضافة الملاحظة بنجاح وتم إرسال إشعار واتساب لولي الأمر')
                else:
                    messages.warning(request, 'تم إضافة الملاحظة ولكن تعذر إرسال رسالة واتساب')
            else:
                messages.success(request, 'تم إضافة الملاحظة بنجاح (لا يوجد رقم هاتف مسجل لولي الأمر)')
            # When the note was opened from a specific student on the students page,
            # return to the students list instead of the general notes page.
            if student_id:
                return redirect('student_list')
            return redirect('note_list')
    else:
        initial = {}
        if student_id:
            initial['student'] = get_object_or_404(Student, id=student_id)
        form = NoteForm(initial=initial)
        if request.user.profile.role == 'teacher':
            try:
                teacher = request.user.teacher_profile
                form.fields['student'].queryset = Student.objects.filter(student_class__in=teacher.classes.all())
            except Teacher.DoesNotExist:
                form.fields['student'].queryset = Student.objects.none()
    return render(request, 'school/add_note.html', {'form': form})


@login_required
def note_list(request):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.user.profile.role == 'admin':
        notes = Note.objects.all().select_related('student', 'created_by').order_by('-created_at')
    else:
        try:
            teacher = request.user.teacher_profile
            notes = Note.objects.filter(
                created_by=request.user
            ).select_related('student').order_by('-created_at')
        except Teacher.DoesNotExist:
            notes = Note.objects.none()
    return render(request, 'school/note_list.html', {'notes': notes})

@login_required
def print_notes_report(request, student_id=None, note_id=None):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية لطباعة الملاحظات')
        return redirect('dashboard')

    notes = Note.objects.select_related('student__student_class', 'created_by').order_by('-created_at')
    if request.user.profile.role != 'admin':
        notes = notes.filter(created_by=request.user)

    selected_student = None
    selected_note = None
    if note_id is not None:
        selected_note = get_object_or_404(notes, id=note_id)
        notes = notes.filter(id=selected_note.id)
        selected_student = selected_note.student
    elif student_id is not None:
        selected_student = get_object_or_404(Student.objects.select_related('student_class'), id=student_id)
        notes = notes.filter(student=selected_student)

    return render(request, 'school/notes_print_report.html', {
        'notes': notes,
        'school_info': SchoolInfo.objects.first(),
        'selected_student': selected_student,
        'selected_note': selected_note,
        'printed_at': timezone.localtime(),
    })




# ─── Teachers ─────────────────────────────────────────────────────────────────

@login_required
def add_teacher(request):
    if not has_perm(request.user, 'teachers', 'add'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    if request.method == 'POST':
        form = TeacherForm(request.POST)
        if form.is_valid():
            teacher = form.save()
            log_action(request.user, 'إضافة معلم', f'{teacher.full_name} ({teacher.id_number})')
            messages.success(request, 'تم إضافة المعلم بنجاح')
            return redirect('teacher_list')
    else:
        form = TeacherForm()
    return render(request, 'school/add_teacher.html', {'form': form})


@login_required
def teacher_list(request):
    if not has_perm(request.user, 'teachers', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    teachers = Teacher.objects.all().prefetch_related('classes', 'subjects').order_by('full_name')
    return render(request, 'school/teacher_list.html', {
        'teachers': teachers,
        'can_import_teachers': has_perm(request.user, 'teachers', 'import'),
    })


@login_required
def download_teacher_template(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'نموذج استيراد المعلمين'

    headers = ['الاسم الكامل', 'رقم الهوية', 'البريد الإلكتروني', 'رقم الهاتف', 'المؤهل العلمي', 'التخصص', 'تاريخ الميلاد', 'تاريخ التعيين', 'كلمة المرور', 'اسم المستخدم']
    ws.append(headers)

    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col)
        cell.font = openpyxl.styles.Font(bold=True, color="FFFFFF")
        cell.fill = openpyxl.styles.PatternFill(start_color="2c3e50", end_color="2c3e50", fill_type="solid")
        cell.alignment = openpyxl.styles.Alignment(horizontal='center')

    widths = [30, 20, 25, 20, 15, 20, 15, 15, 18, 18]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

    note_cell = ws.cell(row=2, column=12, value='رقم الهوية إلزامي - اسم المستخدم إذا تُرك فارغاً يصبح رقم الهوية، وكلمة المرور إذا تُركت فارغة تصبح آخر 6 أرقام من رقم الهوية. لا تُدرج الصفوف أو المواد هنا: تُضاف لاحقاً من صفحة تعديل المعلم داخل الموقع.')
    note_cell.font = openpyxl.styles.Font(size=9, color="e74c3c")

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename=نموذج_استيراد_المعلمين.xlsx'
    wb.save(response)
    return response


@login_required
def import_teachers(request):
    """Import/update teachers from Excel, matching existing records by national ID."""
    if not has_perm(request.user, 'teachers', 'import'):
        messages.error(request, 'ليس لديك صلاحية لاستيراد المعلمين')
        return redirect('teacher_list')
    if request.method != 'POST' or not request.FILES.get('excel_file'):
        return redirect('teacher_list')

    excel_file = request.FILES['excel_file']
    if not excel_file.name.lower().endswith(('.xlsx', '.xlsm')):
        messages.error(request, 'الرجاء رفع ملف Excel صالح (xlsx أو xlsm)')
        return redirect('teacher_list')

    import openpyxl
    try:
        wb = openpyxl.load_workbook(excel_file, data_only=True)
        ws = wb.active
    except Exception:
        messages.error(request, 'فشل في قراءة الملف. تأكد من أنه ملف Excel صالح.')
        return redirect('teacher_list')

    rows = list(ws.iter_rows(min_row=2, values_only=True))
    if not rows:
        messages.warning(request, 'الملف فارغ، لا توجد بيانات للتحديث أو الإضافة')
        return redirect('teacher_list')

    updated = added = unchanged = 0
    errors = []
    seen_ids = set()

    def cell_text(row, index):
        value = row[index] if len(row) > index else None
        return str(value).strip() if value is not None else ''

    def excel_date(value):
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str) and value.strip():
            for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
                try:
                    return datetime.strptime(value.strip(), fmt).date()
                except ValueError:
                    continue
            raise ValueError('صيغة التاريخ غير صحيحة؛ استخدم YYYY-MM-DD')
        return None

    for row_number, row in enumerate(rows, start=2):
        try:
            full_name = cell_text(row, 0)
            id_number = cell_text(row, 1)
            email = cell_text(row, 2)
            phone = cell_text(row, 3)
            qualification = cell_text(row, 4)
            specialization = cell_text(row, 5)
            birth_date = excel_date(row[6] if len(row) > 6 else None)
            hire_date = excel_date(row[7] if len(row) > 7 else None)
            password = cell_text(row, 8)
            username = cell_text(row, 9)

            if not id_number or not id_number.isdigit():
                errors.append(f'الصف {row_number}: رقم الهوية مفقود أو غير صالح')
                continue
            if not full_name:
                errors.append(f'الصف {row_number}: الاسم الكامل مطلوب')
                continue
            if id_number in seen_ids:
                errors.append(f'الصف {row_number}: رقم الهوية {id_number} مكرر داخل الملف')
                continue
            seen_ids.add(id_number)

            with transaction.atomic():
                teacher = Teacher.objects.select_for_update().filter(id_number=id_number).select_related('user').first()
                if teacher:
                    changes = {
                        'full_name': full_name,
                        'email': email,
                        'phone': phone,
                        'qualification': qualification,
                        'specialization': specialization,
                        'birth_date': birth_date,
                        'hire_date': hire_date,
                    }
                    changed_fields = []
                    for field, value in changes.items():
                        if getattr(teacher, field) != value:
                            setattr(teacher, field, value)
                            changed_fields.append(field)
                    if changed_fields:
                        teacher.save(update_fields=changed_fields)
                        updated += 1
                    else:
                        unchanged += 1
                else:
                    chosen_username = username or id_number
                    if User.objects.filter(username=chosen_username).exists():
                        errors.append(f'الصف {row_number}: اسم المستخدم {chosen_username} مستخدم مسبقاً ولا يمكن إنشاء الحساب')
                        continue
                    chosen_password = password or (id_number[-6:] if len(id_number) >= 6 else id_number)
                    user = User.objects.create_user(username=chosen_username, password=chosen_password)
                    Profile.objects.create(user=user, role='teacher')
                    Teacher.objects.create(
                        user=user,
                        full_name=full_name,
                        id_number=id_number,
                        email=email,
                        phone=phone,
                        qualification=qualification,
                        specialization=specialization,
                        birth_date=birth_date,
                        hire_date=hire_date,
                        plain_password=chosen_password,
                    )
                    added += 1
        except Exception as exc:
            errors.append(f'الصف {row_number}: تعذر معالجة السجل ({str(exc)})')

    summary = f'اكتملت العملية: تحديث {updated}، إضافة {added}، دون تغيير {unchanged}، وملاحظات {len(errors)}.'
    log_action(request.user, 'تحديث وإضافة المعلمين من Excel', summary)
    if updated or added or unchanged:
        messages.success(request, summary)
    for error in errors[:10]:
        messages.warning(request, error)
    if len(errors) > 10:
        messages.warning(request, f'يوجد {len(errors) - 10} ملاحظة أخرى. راجع الصفوف المشار إليها.')
    return redirect('teacher_list')

@login_required
def edit_teacher(request, teacher_id):
    if not has_perm(request.user, 'teachers', 'edit'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    teacher = get_object_or_404(Teacher, id=teacher_id)
    if request.method == 'POST':
        form = TeacherEditForm(request.POST, instance=teacher)
        if form.is_valid():
            teacher = form.save()
            password = form.cleaned_data.get('password')
            if password and teacher.user:
                teacher.user.set_password(password)
                teacher.user.save()
                teacher.plain_password = password
                teacher.save()
            log_action(request.user, 'تعديل معلم', f'{teacher.full_name} ({teacher.id_number})')
            messages.success(request, 'تم تحديث بيانات المعلم بنجاح')
            return redirect('teacher_list')
    else:
        form = TeacherEditForm(instance=teacher)
    return render(request, 'school/edit_teacher.html', {'form': form, 'teacher': teacher})


@login_required
def delete_teacher(request, teacher_id):
    if not has_perm(request.user, 'teachers', 'delete'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    teacher = get_object_or_404(Teacher, id=teacher_id)
    if request.method == 'POST':
        user = teacher.user
        log_action(request.user, 'حذف معلم', f'{teacher.full_name} ({teacher.id_number})')
        teacher.delete()
        user.delete()
        messages.success(request, 'تم حذف المعلم بنجاح')
        return redirect('teacher_list')
    return render(request, 'school/delete_teacher.html', {'teacher': teacher})


@login_required
def teacher_notes(request, teacher_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    teacher = get_object_or_404(Teacher, id=teacher_id)
    notes = TeacherNote.objects.filter(teacher=teacher).select_related('created_by').order_by('-created_at')
    return render(request, 'school/teacher_notes.html', {'teacher': teacher, 'notes': notes})


@login_required
def teacher_detail(request, teacher_id):
    if not has_perm(request.user, 'teachers', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    teacher = get_object_or_404(Teacher, id=teacher_id)
    notes = TeacherNote.objects.filter(teacher=teacher).select_related('created_by').order_by('-created_at')
    followups = TeacherFollowup.objects.filter(teacher=teacher).order_by('-follow_date')
    teacher_messages = Message.objects.filter(
        Q(sender=teacher.user) | Q(recipient=teacher.user)
    ).select_related('sender', 'recipient').order_by('-created_at')
    return render(request, 'school/teacher_detail.html', {
        'teacher': teacher,
        'notes': notes,
        'followups': followups,
        'teacher_messages': teacher_messages,
    })


@login_required
def reset_teacher_password(request, teacher_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    teacher = get_object_or_404(Teacher, id=teacher_id)
    if request.method == 'POST':
        new_password = request.POST.get('new_password', '').strip()
        if len(new_password) < 4:
            messages.error(request, 'كلمة المرور يجب أن تكون 4 أحرف على الأقل')
            return redirect('reset_teacher_password', teacher_id=teacher.id)
        teacher.user.set_password(new_password)
        teacher.user.save()
        teacher.plain_password = new_password
        teacher.save()
        log_action(request.user, 'تغيير كلمة مرور معلم', f'{teacher.full_name} ({teacher.id_number})')
        messages.success(request, f'تم تغيير كلمة مرور المعلم {teacher.full_name} إلى: {new_password}')
        return redirect('teacher_detail', teacher_id=teacher.id)
    return render(request, 'school/reset_teacher_password.html', {'teacher': teacher})


@login_required
def teachers_report(request):
    if not has_perm(request.user, 'teachers', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    teachers = Teacher.objects.all().prefetch_related('classes', 'subjects').order_by('full_name')
    return render(request, 'school/teachers_report.html', {'teachers': teachers})


@login_required
def teacher_cards_report(request):
    if not has_perm(request.user, 'teachers', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    all_teachers = Teacher.objects.all().order_by('full_name')
    teacher_id = request.GET.get('teacher_id', '')
    selected_teacher = None
    if teacher_id:
        selected_teacher = get_object_or_404(Teacher, id=teacher_id)
        teachers = Teacher.objects.filter(id=selected_teacher.id).prefetch_related('classes', 'subjects', 'inspection_visits', 'supervisor_visits')
    else:
        teachers = all_teachers.prefetch_related('classes', 'subjects', 'inspection_visits', 'supervisor_visits')
    info = SchoolInfo.objects.first()
    return render(request, 'school/teacher_cards_report.html', {
        'teachers': teachers,
        'all_teachers': all_teachers,
        'selected_teacher': selected_teacher,
        'info': info,
    })


@login_required
def notes_report(request):
    if not has_perm(request.user, 'notes', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')

    students = Student.objects.select_related('student_class').order_by('display_order', 'full_name', 'id')
    selected_student_id = request.GET.get('student', '').strip()
    selected_student = None
    if selected_student_id:
        if selected_student_id.isdigit():
            selected_student = Student.objects.filter(id=int(selected_student_id)).select_related('student_class').first()
        if not selected_student:
            selected_student_id = ''

    notes = Note.objects.select_related('student__student_class', 'created_by').order_by('-created_at')
    if selected_student:
        notes = notes.filter(student=selected_student)

    return render(request, 'school/notes_report.html', {
        'notes': notes,
        'students': students,
        'selected_student': selected_student,
        'selected_student_id': selected_student_id,
    })


@login_required
def school_info_view(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    info = SchoolInfo.objects.first()
    if request.method == 'POST':
        name_ar = request.POST.get('name_ar', '')
        name_en = request.POST.get('name_en', '')
        principal_name = request.POST.get('principal_name', '')
        national_number = request.POST.get('national_number', '')
        latitude = request.POST.get('latitude')
        longitude = request.POST.get('longitude')
        if latitude:
            latitude = latitude.replace(',', '.').replace('،', '.').strip()
        if longitude:
            longitude = longitude.replace(',', '.').replace('،', '.').strip()
        try:
            lat_val = float(latitude) if latitude else None
            lon_val = float(longitude) if longitude else None
        except ValueError:
            messages.error(request, 'خطأ في تنسيق الإحداثيات، استخدم النقطة (.) كفاصل عشري')
            return redirect('school_info')
        if info:
            info.name_ar = name_ar
            info.name_en = name_en
            info.principal_name = principal_name
            info.national_number = national_number
            info.latitude = lat_val
            info.longitude = lon_val
            info.school_logo = request.POST.get('school_logo', '')
            info.ministry_logo = request.POST.get('ministry_logo', '')
            info.save()
        else:
            info = SchoolInfo.objects.create(
                name_ar=name_ar, name_en=name_en,
                principal_name=principal_name, national_number=national_number,
                latitude=lat_val, longitude=lon_val,
                school_logo=request.POST.get('school_logo', ''),
                ministry_logo=request.POST.get('ministry_logo', ''),
            )
        messages.success(request, 'تم حفظ بيانات المدرسة')
        return redirect('school_info')
    return render(request, 'school/school_info.html', {'info': info})


@login_required
def add_meeting(request):
    if not has_perm(request.user, 'meetings', 'add'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    teachers = Teacher.objects.all().order_by('full_name')
    if request.method == 'POST':
        meeting_type = request.POST.get('meeting_type')
        date_val = request.POST.get('date')
        day = request.POST.get('day')
        time_val = request.POST.get('time')
        place = request.POST.get('place')
        goals = request.POST.get('goals', '')
        minutes = request.POST.get('minutes', '')
        meeting_number = request.POST.get('meeting_number')
        all_teachers = request.POST.get('all_teachers') == 'on'
        attendee_ids = request.POST.getlist('attendees')
        meeting = Meeting.objects.create(
            meeting_type=meeting_type, date=date_val, day=day, time=time_val,
            place=place, goals=goals, minutes=minutes,
            meeting_number=meeting_number, all_teachers=all_teachers,
            created_by=request.user
        )
        if all_teachers:
            meeting.attendees.set(Teacher.objects.all())
        elif attendee_ids:
            meeting.attendees.set(attendee_ids)
        messages.success(request, f'تم تسجيل الاجتماع رقم {meeting_number}')
        return redirect('meeting_list')
    return render(request, 'school/add_meeting.html', {'teachers': teachers})


@login_required
def meeting_list(request):
    if not has_perm(request.user, 'meetings', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    meetings = Meeting.objects.all().order_by('-date')
    return render(request, 'school/meeting_list.html', {'meetings': meetings})


@login_required
def meeting_report(request, meeting_id):
    if not has_perm(request.user, 'meetings', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    meeting = get_object_or_404(Meeting.objects.prefetch_related('attendees'), id=meeting_id)
    info = SchoolInfo.objects.first()
    return render(request, 'school/meeting_report.html', {'meeting': meeting, 'info': info})


@login_required
def add_teacher_note(request, teacher_id):
    if not has_perm(request.user, 'teachers', 'notes'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    teacher = get_object_or_404(Teacher, id=teacher_id)
    if request.method == 'POST':
        form = TeacherNoteForm(request.POST)
        if form.is_valid():
            note = form.save(commit=False)
            note.teacher = teacher
            note.created_by = request.user
            note.save()
            messages.success(request, 'تم إضافة الملاحظة بنجاح')
            return redirect('teacher_notes', teacher_id=teacher.id)
    else:
        form = TeacherNoteForm(initial={'teacher': teacher})
    return render(request, 'school/add_teacher_note.html', {'form': form, 'teacher': teacher})


# ─── Classes ──────────────────────────────────────────────────────────────────

@login_required
def add_class(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        form = ClassForm(request.POST)
        if form.is_valid():
            cls = form.save()
            log_action(request.user, 'إضافة صف', cls.name)
            messages.success(request, 'تم إضافة الصف بنجاح')
            return redirect('class_list')
    else:
        form = ClassForm()
    return render(request, 'school/add_class.html', {'form': form})


@login_required
def class_list(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    classes = Class.objects.all().order_by('name')
    return render(request, 'school/class_list.html', {'classes': classes})


@login_required
def delete_class(request, class_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    class_obj = get_object_or_404(Class, id=class_id)
    if request.method == 'POST':
        log_action(request.user, 'حذف صف', class_obj.name)
        class_obj.delete()
        messages.success(request, 'تم حذف الصف بنجاح')
        return redirect('class_list')
    return render(request, 'school/delete_class.html', {'class_obj': class_obj})


# ─── Subjects ─────────────────────────────────────────────────────────────────

@login_required
def add_subject(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        form = SubjectForm(request.POST)
        if form.is_valid():
            subj = form.save()
            log_action(request.user, 'إضافة مادة', subj.name)
            messages.success(request, 'تم إضافة المادة بنجاح')
            return redirect('subject_list')
    else:
        form = SubjectForm()
    return render(request, 'school/add_subject.html', {'form': form})


@login_required
def subject_list(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    subjects = Subject.objects.all().order_by('name')
    return render(request, 'school/subject_list.html', {'subjects': subjects})


@login_required
def delete_subject(request, subject_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    subject = get_object_or_404(Subject, id=subject_id)
    if request.method == 'POST':
        log_action(request.user, 'حذف مادة', subject.name)
        subject.delete()
        messages.success(request, 'تم حذف المادة بنجاح')
        return redirect('subject_list')
    return render(request, 'school/delete_subject.html', {'subject': subject})


# ─── Announcements ────────────────────────────────────────────────────────────

@login_required
def announcement_list(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    announcements = Announcement.objects.all().order_by('-created_at')
    return render(request, 'school/announcement_list.html', {'announcements': announcements})


@login_required
def add_announcement(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        form = AnnouncementForm(request.POST)
        if form.is_valid():
            announcement = form.save(commit=False)
            announcement.created_by = request.user
            announcement.save()
            log_action(request.user, 'إضافة إعلان', announcement.title)
            messages.success(request, 'تم إضافة الإعلان بنجاح')
            return redirect('announcement_list')
    else:
        form = AnnouncementForm()
    return render(request, 'school/add_announcement.html', {'form': form})


@login_required
def delete_announcement(request, announcement_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    announcement = get_object_or_404(Announcement, id=announcement_id)
    if request.method == 'POST':
        log_action(request.user, 'حذف إعلان', announcement.title)
        announcement.delete()
        messages.success(request, 'تم حذف الإعلان بنجاح')
        return redirect('announcement_list')
    return render(request, 'school/delete_announcement.html', {'announcement': announcement})


# ─── Agenda ───────────────────────────────────────────────────────────────────

@login_required
def agenda_list(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    today = date.today()
    pending_items = Agenda.objects.filter(is_completed=False).order_by('due_date')
    completed_items = Agenda.objects.filter(is_completed=True).order_by('-due_date')
    report_type = request.GET.get('print', '')
    if report_type not in ('pending', 'completed', 'all'):
        report_type = ''
    return render(request, 'school/agenda_list.html', {
        'report_type': report_type,
        'pending_items': pending_items,
        'completed_items': completed_items,
        'today': today,
        'overdue_count': pending_items.filter(due_date__lt=today).count(),
    })


@login_required
def add_agenda(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        form = AgendaForm(request.POST)
        if form.is_valid():
            agenda = form.save(commit=False)
            agenda.created_by = request.user
            agenda.save()
            messages.success(request, 'تم إضافة مهمة جديدة للأجندة')
            return redirect('agenda_list')
    else:
        form = AgendaForm()
    return render(request, 'school/add_agenda.html', {'form': form})


@login_required
def edit_agenda(request, agenda_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية لتعديل المهمة')
        return redirect('dashboard')
    agenda = get_object_or_404(Agenda, id=agenda_id)
    if request.method == 'POST':
        form = AgendaForm(request.POST, instance=agenda)
        if form.is_valid():
            form.save()
            messages.success(request, 'تم تحديث المهمة وآلية المتابعة بنجاح')
            return redirect('agenda_list')
    else:
        form = AgendaForm(instance=agenda)
    return render(request, 'school/add_agenda.html', {'form': form, 'agenda': agenda})


@login_required
def complete_agenda(request, agenda_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    agenda = get_object_or_404(Agenda, id=agenda_id)
    if request.method == 'POST':
        agenda.completion_note = request.POST.get('completion_note', '').strip()
        agenda.is_completed = True
        agenda.save(update_fields=['completion_note', 'is_completed'])
    messages.success(request, f'تم إكمال المهمة: {agenda.title}')
    return redirect('agenda_list')


@login_required
def uncomplete_agenda(request, agenda_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    agenda = get_object_or_404(Agenda, id=agenda_id)
    agenda.is_completed = False
    agenda.save()
    messages.success(request, f'تم إعادة فتح المهمة: {agenda.title}')
    return redirect('agenda_list')


@login_required
def delete_agenda(request, agenda_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    agenda = get_object_or_404(Agenda, id=agenda_id)
    if request.method == 'POST':
        agenda.delete()
        messages.success(request, 'تم حذف المهمة')
        return redirect('agenda_list')
    return render(request, 'school/delete_agenda.html', {'agenda': agenda})


# ─── Student Leave ────────────────────────────────────────────────────────────

@login_required
def leave_list(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    leaves = StudentLeave.objects.all().select_related('student__student_class').order_by('-created_at')
    student_id = request.GET.get('student_id', '')
    search_query = request.GET.get('q', '')
    period = request.GET.get('period', '')
    today = timezone.localdate()
    if student_id:
        leaves = leaves.filter(student_id=student_id)
    elif search_query:
        leaves = leaves.filter(student__full_name__icontains=search_query)
    if period == 'today':
        leaves = leaves.filter(leave_date=today)
    elif period == 'month':
        leaves = leaves.filter(leave_date__year=today.year, leave_date__month=today.month)
    elif period == 'pending':
        leaves = leaves.filter(status='pending')
    students = sort_students(Student.objects.all())
    return render(request, 'school/leave_list.html', {
        'leaves': leaves,
        'students': students,
        'selected_student': student_id,
        'search_query': search_query,
        'period': period,
    })


@login_required
def add_leave(request, student_id=None):
    if not has_perm(request.user, 'leaves', 'add'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    allowed_students = Student.objects.all()
    if request.user.profile.role == 'teacher':
        try:
            teacher = request.user.teacher_profile
            allowed_students = Student.objects.filter(
                student_class__in=teacher.classes.all()
            ).distinct()
        except Teacher.DoesNotExist:
            allowed_students = Student.objects.none()

    initial = {}
    if student_id:
        initial['student'] = get_object_or_404(allowed_students, id=student_id)

    if request.method == 'POST':
        form = StudentLeaveForm(request.POST)
        form.fields['student'].queryset = allowed_students
        if form.is_valid():
            leave = form.save(commit=False)
            leave.approved_by = request.user
            leave.save()
            if leave.student.user:
                Notification.objects.create(
                    user=leave.student.user,
                    title='إذن مغادرة جديد',
                    message=f'تم تسجيل إذن مغادرة لك بتاريخ {leave.leave_date} من الساعة {leave.leave_time}.',
                    link='/notifications/',
                )
            log_action(request.user, 'تسجيل إذن مغادرة', f'{leave.student.full_name} - {leave.leave_date}')
            messages.success(request, 'تم تسجيل إذن المغادرة بنجاح')
            # If the leave was started from a student's row, return to all students.
            if student_id:
                return redirect('student_list')
            if request.user.profile.role == 'admin':
                return redirect('leave_list')
            return redirect('student_list')
    else:
        form = StudentLeaveForm(initial=initial)
        form.fields['student'].queryset = allowed_students
    today = timezone.localdate()
    all_leaves = StudentLeave.objects.filter(student__in=allowed_students)
    leave_stats = {
        'today': all_leaves.filter(leave_date=today).count(),
        'month': all_leaves.filter(leave_date__year=today.year, leave_date__month=today.month).count(),
        'pending': all_leaves.filter(status='pending').count(),
        'total': all_leaves.count(),
    }
    return render(request, 'school/add_leave.html', {
        'form': form,
        'leave_stats': leave_stats,
    })


@login_required
def delete_leave(request, leave_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    leave = get_object_or_404(StudentLeave, id=leave_id)
    if request.method == 'POST':
        log_action(request.user, 'حذف إذن مغادرة', f'{leave.student.full_name} - {leave.leave_date}')
        leave.delete()
        messages.success(request, 'تم حذف إذن المغادرة')
        return redirect('leave_list')
    return render(request, 'school/delete_leave.html', {'leave': leave})


# ─── Student Levels ───────────────────────────────────────────────────────────

def _parse_assessment_month(value):
    """Return the first day of a YYYY-MM value, or None when it is invalid."""
    try:
        return datetime.strptime(str(value or ''), '%Y-%m').date().replace(day=1)
    except (TypeError, ValueError):
        return None


def _current_assessment_month():
    return timezone.localdate().replace(day=1)


def _save_monthly_student_levels(request, selected_class, subject, assessment_month):
    """Save one effective level per student, subject and assessment month.

    Old duplicate rows are preserved for audit safety. When such rows already
    exist, the newest row for that month is updated and no new duplicate is
    created.
    """
    student_ids = request.POST.getlist('student_id')
    levels = request.POST.getlist('level')
    notes_list = request.POST.getlist('notes')
    allowed_students = {
        str(student.id): student
        for student in Student.objects.filter(
            student_class=selected_class,
            id__in=student_ids,
        )
    }
    saved_count = 0
    created_count = 0
    for index, student_id in enumerate(student_ids):
        level = levels[index] if index < len(levels) else ''
        if not level or student_id not in allowed_students:
            continue
        notes = notes_list[index] if index < len(notes_list) else ''
        existing = StudentLevel.objects.filter(
            student=allowed_students[student_id],
            subject=subject,
            assessment_month=assessment_month,
        ).order_by('-created_at').first()
        if existing:
            existing.level = level
            existing.notes = notes
            existing.created_by = request.user
            existing.save(update_fields=['level', 'notes', 'created_by'])
        else:
            StudentLevel.objects.create(
                student=allowed_students[student_id],
                subject=subject,
                assessment_month=assessment_month,
                level=level,
                notes=notes,
                created_by=request.user,
            )
            created_count += 1
        saved_count += 1
    return saved_count, created_count

@login_required
def bulk_add_student_level(request):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    try:
        teacher = request.user.teacher_profile
    except Teacher.DoesNotExist:
        if request.user.profile.role != 'admin':
            messages.error(request, 'يجب أن تكون معلماً لتسجيل المستويات')
            return redirect('dashboard')
        teacher = None
    if teacher:
        classes = teacher.classes.all().order_by('name')
        subjects_qs = teacher.subjects.all()
    else:
        classes = Class.objects.all().order_by('name')
        subjects_qs = Subject.objects.all()
    if request.method == 'POST':
        subject_id = request.POST.get('subject')
        class_id = request.POST.get('class_id')
        month_value = request.POST.get('assessment_month', '')
        assessment_month = _parse_assessment_month(month_value)
        selected_class = get_object_or_404(classes, id=class_id) if class_id else None
        subject = get_object_or_404(subjects_qs, id=subject_id) if subject_id else None
        if not selected_class or not subject or not assessment_month:
            messages.error(request, 'اختر الصف والمادة وشهر التقييم بصورة صحيحة')
            target = reverse('bulk_add_student_level')
            return redirect(f'{target}?class_id={class_id}' if class_id else target)
        count, created = _save_monthly_student_levels(
            request, selected_class, subject, assessment_month,
        )
        updated = count - created
        messages.success(
            request,
            f'تم حفظ {count} مستوى لشهر {assessment_month:%Y/%m} '
            f'({created} جديد، {updated} محدّث)',
        )
        target = reverse('student_level_list')
        return redirect(
            f'{target}?class_id={selected_class.id}&subject_id={subject.id}&month={assessment_month:%Y-%m}'
        )
    class_id = request.GET.get('class_id')
    selected_class = None
    students = []
    if class_id:
        selected_class = get_object_or_404(Class, id=class_id)
        if teacher and selected_class not in teacher.classes.all():
            messages.error(request, 'ليس لديك صلاحية للوصول إلى هذا الصف')
            return redirect('bulk_add_student_level')
        students = sort_students(Student.objects.filter(student_class=selected_class))
    return render(request, 'school/bulk_add_student_level.html', {
        'students': students,
        'subjects': subjects_qs,
        'classes': classes,
        'selected_class': selected_class,
        'assessment_month': _current_assessment_month().strftime('%Y-%m'),
    })


@login_required
def add_student_level(request):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    try:
        teacher = request.user.teacher_profile
    except Teacher.DoesNotExist:
        if request.user.profile.role != 'admin':
            messages.error(request, 'يجب أن تكون معلماً لتسجيل المستويات')
            return redirect('dashboard')
        teacher = None
    if teacher:
        classes = teacher.classes.all().order_by('name')
        subjects_qs = teacher.subjects.all()
    else:
        classes = Class.objects.all().order_by('name')
        subjects_qs = Subject.objects.all()
    if request.method == 'POST':
        subject_id = request.POST.get('subject')
        class_id = request.POST.get('class_id')
        month_value = request.POST.get('assessment_month', '')
        assessment_month = _parse_assessment_month(month_value)
        selected_class = get_object_or_404(classes, id=class_id) if class_id else None
        subject = get_object_or_404(subjects_qs, id=subject_id) if subject_id else None
        if not selected_class or not subject or not assessment_month:
            messages.error(request, 'اختر الصف والمادة وشهر التقييم بصورة صحيحة')
            target = reverse('add_student_level')
            return redirect(f'{target}?class_id={class_id}' if class_id else target)
        count, created = _save_monthly_student_levels(
            request, selected_class, subject, assessment_month,
        )
        updated = count - created
        messages.success(
            request,
            f'تم حفظ {count} مستوى لشهر {assessment_month:%Y/%m} '
            f'({created} جديد، {updated} محدّث)',
        )
        target = reverse('student_level_list')
        return redirect(
            f'{target}?class_id={selected_class.id}&subject_id={subject.id}&month={assessment_month:%Y-%m}'
        )
    class_id = request.GET.get('class_id')
    selected_class = None
    students = []
    if class_id:
        selected_class = get_object_or_404(Class, id=class_id)
        if teacher and selected_class not in teacher.classes.all():
            messages.error(request, 'ليس لديك صلاحية للوصول إلى هذا الصف')
            return redirect('add_student_level')
        students = sort_students(Student.objects.filter(student_class=selected_class))
    return render(request, 'school/add_student_level.html', {
        'students': students,
        'subjects': subjects_qs,
        'classes': classes,
        'selected_class': selected_class,
        'assessment_month': _current_assessment_month().strftime('%Y-%m'),
    })


@login_required
def student_level_list(request):
    user = request.user
    is_teacher = user.profile.role == 'teacher'
    if user.profile.role == 'admin':
        levels_qs = StudentLevel.objects.all().select_related('student', 'subject', 'created_by').order_by('-created_at')
    elif is_teacher:
        try:
            teacher = user.teacher_profile
        except Teacher.DoesNotExist:
            messages.error(request, 'لا يوجد حساب معلم مرتبط بحسابك')
            return redirect('dashboard')
        levels_qs = StudentLevel.objects.none()
    else:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    classes = Class.objects.all().order_by('name')
    subjects = Subject.objects.all().order_by('name')
    students = []
    selected_class = None
    selected_subject = None
    class_id = request.GET.get('class_id')
    subject_id = request.GET.get('subject_id')
    level_filter = request.GET.get('level')
    month_value = request.GET.get('month', '').strip()
    selected_month = _parse_assessment_month(month_value)

    if is_teacher:
        classes = teacher.classes.all().order_by('name')
        subjects = teacher.subjects.all().order_by('name')
        if not selected_month:
            selected_month = _current_assessment_month()
            month_value = selected_month.strftime('%Y-%m')

    if class_id and subject_id:
        selected_class = get_object_or_404(Class, id=class_id)
        selected_subject = get_object_or_404(Subject, id=subject_id)
        if is_teacher:
            if not teacher.classes.filter(id=selected_class.id).exists() or not teacher.subjects.filter(id=selected_subject.id).exists():
                messages.error(request, 'ليس لديك صلاحية للوصول إلى هذا الصف أو المادة')
                return redirect('student_level_list')
            students = sort_students(Student.objects.filter(student_class=selected_class))
            for s in students:
                s.current_level = StudentLevel.objects.filter(
                    student=s,
                    subject=selected_subject,
                    assessment_month=selected_month,
                ).order_by('-created_at').first()
            if request.method == 'POST':
                post_month_value = request.POST.get('assessment_month', month_value)
                post_month = _parse_assessment_month(post_month_value)
                if not post_month:
                    messages.error(request, 'اختر شهر التقييم بصورة صحيحة')
                    return redirect('student_level_list')
                saved_count = 0
                for s in students:
                    lvl = request.POST.get(f'level_{s.id}')
                    notes = request.POST.get(f'notes_{s.id}', '') or ''
                    if lvl:
                        existing = StudentLevel.objects.filter(
                            student=s,
                            subject=selected_subject,
                            assessment_month=post_month,
                        ).order_by('-created_at').first()
                        if existing:
                            existing.level = lvl
                            existing.notes = notes
                            existing.created_by = request.user
                            existing.save(update_fields=['level', 'notes', 'created_by'])
                        else:
                            StudentLevel.objects.create(
                                student=s,
                                subject=selected_subject,
                                assessment_month=post_month,
                                level=lvl,
                                notes=notes,
                                created_by=request.user,
                            )
                        saved_count += 1
                messages.success(
                    request,
                    f'تم حفظ مستويات {saved_count} طالب لشهر {post_month:%Y/%m}',
                )
                return redirect(
                    f"{request.path}?class_id={selected_class.id}"
                    f"&subject_id={selected_subject.id}&month={post_month:%Y-%m}"
                )
        else:
            levels_qs = levels_qs.filter(student__student_class=selected_class, subject=selected_subject)
    elif class_id:
        selected_class = get_object_or_404(Class, id=class_id)
        if is_teacher:
            if not teacher.classes.filter(id=selected_class.id).exists():
                messages.error(request, 'ليس لديك صلاحية للوصول إلى هذا الصف')
                return redirect('student_level_list')
        else:
            levels_qs = levels_qs.filter(student__student_class=selected_class)

    if selected_month and not is_teacher:
        levels_qs = levels_qs.filter(assessment_month=selected_month)

    selected_level = None
    selected_level_label = None
    if level_filter and not is_teacher:
        selected_level = level_filter
        levels_qs = levels_qs.filter(level=level_filter)
        selected_level_label = dict(StudentLevel.LEVEL_CHOICES).get(level_filter)

    return render(request, 'school/student_level_list.html', {
        'is_teacher': is_teacher,
        'levels': levels_qs,
        'students': students,
        'classes': classes,
        'subjects': subjects,
        'selected_class': selected_class,
        'selected_subject': selected_subject,
        'selected_level': selected_level,
        'selected_level_label': selected_level_label,
        'level_choices': StudentLevel.LEVEL_CHOICES,
        'selected_month': selected_month,
        'month_value': month_value,
    })


# ─── Exam Analysis ────────────────────────────────────────────────────────────

@login_required
def add_exam_analysis(request):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        form = ExamAnalysisForm(request.POST)
        if form.is_valid():
            analysis = form.save(commit=False)
            analysis.created_by = request.user
            if analysis.total_students > 0:
                analysis.pass_percentage = round((analysis.passed_count / analysis.total_students) * 100, 2)
                analysis.fail_percentage = round((analysis.failed_count / analysis.total_students) * 100, 2)
            analysis.save()
            messages.success(request, 'تم إضافة تحليل الامتحان بنجاح')
            return redirect('exam_analysis_list')
    else:
        form = ExamAnalysisForm()
        if request.user.profile.role == 'teacher':
            try:
                teacher = request.user.teacher_profile
                form.fields['subject'].queryset = teacher.subjects.all()
                form.fields['student_class'].queryset = teacher.classes.all()
            except Teacher.DoesNotExist:
                form.fields['subject'].queryset = Subject.objects.none()
                form.fields['student_class'].queryset = Class.objects.none()
    return render(request, 'school/add_exam_analysis.html', {'form': form})


@login_required
def exam_analysis_list(request):
    # Admins see all teachers' analyses; teachers see only their own records.
    if request.user.profile.role == 'admin':
        base_analyses = ExamAnalysis.objects.all()
    elif request.user.profile.role == 'teacher':
        try:
            request.user.teacher_profile
            base_analyses = ExamAnalysis.objects.filter(created_by=request.user)
        except Teacher.DoesNotExist:
            base_analyses = ExamAnalysis.objects.none()
    else:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    base_analyses = base_analyses.select_related(
        'subject', 'student_class', 'created_by', 'created_by__teacher_profile'
    )
    selected_class_id = request.GET.get('student_class', '').strip()
    selected_subject_id = request.GET.get('subject', '').strip()
    selected_teacher_id = request.GET.get('teacher', '').strip()
    analyses = base_analyses

    if selected_class_id:
        try:
            analyses = analyses.filter(student_class_id=int(selected_class_id))
        except (TypeError, ValueError):
            selected_class_id = ''
    if selected_subject_id:
        try:
            analyses = analyses.filter(subject_id=int(selected_subject_id))
        except (TypeError, ValueError):
            selected_subject_id = ''

    if selected_teacher_id:
        try:
            analyses = analyses.filter(created_by_id=int(selected_teacher_id))
        except (TypeError, ValueError):
            selected_teacher_id = ''

    analyses = analyses.order_by('-created_at')
    totals = analyses.aggregate(
        records=Count('id'),
        students=Sum('total_students'),
        passed=Sum('passed_count'),
        failed=Sum('failed_count'),
        teachers=Count('created_by', distinct=True),
    )
    students_count = totals['students'] or 0
    passed_count = totals['passed'] or 0
    failed_count = totals['failed'] or 0
    pass_rate = round((passed_count / students_count) * 100, 1) if students_count else 0
    fail_rate = round((failed_count / students_count) * 100, 1) if students_count else 0

    def grouped_summary(field, name_field):
        rows = analyses.values(field, name_field).annotate(
            records=Count('id'),
            students=Sum('total_students'),
            passed=Sum('passed_count'),
            failed=Sum('failed_count'),
        ).order_by(name_field)
        result = []
        for row in rows:
            count = row['students'] or 0
            result.append({
                'name': row[name_field] or 'غير محدد',
                'records': row['records'],
                'students': count,
                'passed': row['passed'] or 0,
                'failed': row['failed'] or 0,
                'pass_rate': round(((row['passed'] or 0) / count) * 100, 1) if count else 0,
            })
        return result

    teacher_rows = analyses.values('created_by_id').annotate(
        records=Count('id'),
        students=Sum('total_students'),
        passed=Sum('passed_count'),
    ).order_by('-records')
    teacher_names = {
        teacher.user_id: teacher.full_name
        for teacher in Teacher.objects.filter(
            user_id__in=[row['created_by_id'] for row in teacher_rows if row['created_by_id']]
        ).only('user_id', 'full_name')
    }
    teacher_summary = []
    for row in teacher_rows:
        count = row['students'] or 0
        teacher_summary.append({
            'name': teacher_names.get(row['created_by_id'], 'اسم المعلم غير مسجل في ملف المعلمين'),
            'records': row['records'],
            'students': count,
            'pass_rate': round(((row['passed'] or 0) / count) * 100, 1) if count else 0,
        })

    monthly_rows = analyses.annotate(month=TruncMonth('created_at')).values('month').annotate(
        records=Count('id'),
        students=Sum('total_students'),
        passed=Sum('passed_count'),
    ).order_by('month')
    monthly_summary = []
    for row in monthly_rows:
        count = row['students'] or 0
        monthly_summary.append({
            'label': row['month'].strftime('%Y-%m') if row['month'] else '',
            'records': row['records'],
            'pass_rate': round(((row['passed'] or 0) / count) * 100, 1) if count else 0,
        })

    return render(request, 'school/exam_analysis_list.html', {
        'analyses': analyses,
        'classes': Class.objects.all().order_by('name'),
        'subjects': Subject.objects.all().order_by('name'),
        'analysis_teachers': Teacher.objects.select_related('user').filter(
            user_id__in=base_analyses.exclude(created_by__isnull=True).values_list('created_by_id', flat=True).distinct()
        ).order_by('full_name'),
        'selected_teacher_id': int(selected_teacher_id) if selected_teacher_id else None,
        'selected_class_id': int(selected_class_id) if selected_class_id else None,
        'selected_subject_id': int(selected_subject_id) if selected_subject_id else None,
        'dashboard': {
            'records': totals['records'] or 0,
            'students': students_count,
            'passed': passed_count,
            'failed': failed_count,
            'teachers': totals['teachers'] or 0,
            'pass_rate': pass_rate,
            'fail_rate': fail_rate,
        },
        'class_summary': grouped_summary('student_class_id', 'student_class__name'),
        'subject_summary': grouped_summary('subject_id', 'subject__name'),
        'teacher_summary': teacher_summary,
        'monthly_summary': monthly_summary,
    })


@login_required
def exam_analysis_teacher_batch_report(request):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    teacher_id = request.GET.get('teacher', '').strip()
    if request.user.profile.role == 'teacher':
        teacher_id = str(request.user.id)
    if not teacher_id.isdigit():
        messages.error(request, 'يرجى اختيار معلم لطباعة تقاريره')
        return redirect('exam_analysis_list')

    teacher = get_object_or_404(Teacher.objects.select_related('user'), user_id=int(teacher_id))
    if request.user.profile.role == 'teacher' and teacher.user_id != request.user.id:
        messages.error(request, 'ليس لديك صلاحية لطباعة تقارير معلم آخر')
        return redirect('exam_analysis_list')

    analyses = ExamAnalysis.objects.filter(created_by_id=teacher.user_id).select_related(
        'subject', 'student_class', 'created_by'
    ).order_by('student_class__name', 'subject__name', '-created_at')
    if not analyses.exists():
        messages.warning(request, 'لا توجد تقارير مسجلة لهذا المعلم')
        return redirect('exam_analysis_list')

    return render(request, 'school/exam_analysis_teacher_batch_report.html', {
        'analyses': analyses,
        'teacher': teacher,
        'info': SchoolInfo.objects.first(),
        'today': date.today(),
        'report_count': analyses.count(),
    })


@login_required
def delete_exam_analysis(request, analysis_id):
    """Delete one exam analysis. Admins may delete any record; teachers only their own."""
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method != 'POST':
        return redirect('exam_analysis_list')
    analysis = get_object_or_404(
        ExamAnalysis.objects.select_related('subject', 'student_class'), id=analysis_id
    )
    if request.user.profile.role == 'teacher' and analysis.created_by_id != request.user.id:
        messages.error(request, 'ليس لديك صلاحية حذف تحليل معلم آخر')
        return redirect('exam_analysis_list')
    details = (
        f'{analysis.exam_name} - المادة: {analysis.subject.name if analysis.subject else "-"}'
        f' - الصف: {analysis.student_class.name if analysis.student_class else "-"}'
    )
    exam_name = analysis.exam_name
    analysis.delete()
    log_action(request.user, 'حذف تحليل امتحان', details)
    messages.success(request, f'تم حذف تحليل «{exam_name}» بنجاح')
    next_url = request.POST.get('next', '')
    if next_url.startswith('/exam-analysis/') and '//' not in next_url:
        return redirect(next_url)
    return redirect('exam_analysis_list')


@login_required
def exam_analysis_report(request, analysis_id):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    analysis = get_object_or_404(
        ExamAnalysis.objects.select_related('created_by__teacher_profile'), id=analysis_id
    )
    if request.user.profile.role == 'teacher' and analysis.created_by != request.user:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('exam_analysis_list')
    info = SchoolInfo.objects.first()
    return render(request, 'school/exam_analysis_report.html', {
        'analysis': analysis,
        'info': info,
        'today': date.today(),
    })


# ─── Messages ─────────────────────────────────────────────────────────────────

@login_required
def message_list(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    messages_qs = Message.objects.filter(
        Q(recipient=request.user) | Q(recipient__isnull=True)
    ).select_related('sender', 'recipient').order_by('-created_at')
    return render(request, 'school/message_list.html', {'messages_qs': messages_qs})


@login_required
def send_message(request, user_id=None):
    if not has_perm(request.user, 'messages', 'send'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    is_student = request.user.profile.role == 'student'
    if is_student:
        allowed_recipients = User.objects.filter(
            is_active=True,
            profile__role='admin',
        ).exclude(id=request.user.id)
    else:
        allowed_recipients = User.objects.filter(is_active=True).exclude(id=request.user.id)

    if request.method == 'POST':
        recipient_id = request.POST.get('recipient_id')
        subject = request.POST.get('subject', '').strip()
        content = request.POST.get('content', '').strip()
        if not recipient_id or not subject or not content:
            messages.error(request, 'الموضوع والرسالة مطلوبان')
            return redirect('send_message_to', user_id=recipient_id or 0)
        recipient = get_object_or_404(allowed_recipients, id=recipient_id)
        Message.objects.create(sender=request.user, recipient=recipient, subject=subject, content=content)
        notification_link = '/wardens/messages/' if recipient.profile.role == 'warden' else '/messages/'
        messages.success(request, f'تم إرسال الرسالة إلى {recipient.first_name or recipient.username}')
        return redirect('send_message')
    students = [] if is_student else sort_students(Student.objects.all().select_related('student_class'))
    teachers = Teacher.objects.none() if is_student else Teacher.objects.all().order_by('full_name')
    wardens = Warden.objects.none() if is_student else Warden.objects.all().order_by('full_name')
    admin_roles = ['admin'] if is_student else ['admin', 'vice_principal', 'secretary']
    admins = allowed_recipients.filter(profile__role__in=admin_roles).select_related('profile').order_by('first_name')
    if user_id:
        recipient = get_object_or_404(allowed_recipients, id=user_id)
        return render(request, 'school/send_message_form.html', {'recipient': recipient})
    return render(request, 'school/send_message.html', {
        'students': students,
        'teachers': teachers,
        'wardens': wardens,
        'admins': admins,
        'student_admin_only': is_student,
    })


@login_required
def messages_report(request):
    if not has_perm(request.user, 'messages', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    msgs = Message.objects.filter(recipient__profile__role='student').select_related('sender', 'recipient').order_by('-created_at')
    info = SchoolInfo.objects.first()
    return render(request, 'school/messages_report.html', {
        'messages_qs': msgs,
        'info': info,
    })


@login_required
def sent_messages(request):
    if request.user.profile.role not in ['admin', 'teacher']:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    msg_list = Message.objects.filter(sender=request.user).order_by('-created_at')
    return render(request, 'school/sent_messages.html', {'messages_qs': msg_list})


@login_required
def read_message(request, message_id):
    msg = get_object_or_404(Message, id=message_id)
    if msg.recipient is None and msg.sender is None:
        if request.user.profile.role != 'admin':
            messages.error(request, 'لا يمكنك قراءة هذه الرسالة')
            return redirect('dashboard')
    elif msg.sender != request.user and msg.recipient != request.user:
        messages.error(request, 'لا يمكنك قراءة هذه الرسالة')
        return redirect('dashboard')
    msg.is_read = True
    msg.save()
    return render(request, 'school/read_message.html', {'msg': msg})


@login_required
def student_messages(request):
    if request.user.profile.role != 'student':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    msgs = Message.objects.filter(recipient=request.user).order_by('-created_at')
    return render(request, 'school/student_messages.html', {'messages_qs': msgs})


# ─── Message Deletion ──────────────────────────────────────────────────────────

@login_required
def delete_message(request, message_id):
    msg = get_object_or_404(Message, id=message_id)
    if msg.sender != request.user and msg.recipient != request.user:
        messages.error(request, 'لا يمكنك حذف هذه الرسالة')
        return redirect('sent_messages')
    link = f'/messages/{msg.id}/read/'
    Notification.objects.filter(link=link).delete()
    msg.delete()
    messages.success(request, 'تم حذف الرسالة بنجاح')
    if request.user.profile.role == 'student':
        return redirect('student_messages')
    return redirect('sent_messages')


@login_required
def delete_all_sent_messages(request):
    count = Message.objects.filter(sender=request.user).count()
    Message.objects.filter(sender=request.user).delete()
    Notification.objects.filter(user=request.user, link__startswith='/messages/').delete()
    messages.success(request, f'تم حذف {count} رسالة مرسلة')
    return redirect('sent_messages')


@login_required
def delete_all_received_messages(request):
    count = Message.objects.filter(recipient=request.user).count()
    Message.objects.filter(recipient=request.user).delete()
    Notification.objects.filter(user=request.user, link__startswith='/messages/').delete()
    messages.success(request, f'تم حذف {count} رسالة مستلمة')
    if request.user.profile.role == 'student':
        return redirect('student_messages')
    return redirect('sent_messages')


@login_required
def delete_all_messages(request):
    sent = Message.objects.filter(sender=request.user).count()
    received = Message.objects.filter(recipient=request.user).count()
    Message.objects.filter(sender=request.user).delete()
    Message.objects.filter(recipient=request.user).delete()
    Notification.objects.filter(user=request.user, link__startswith='/messages/').delete()
    messages.success(request, f'تم مسح جميع الرسائل: {sent} مرسلة و {received} مستلمة')
    if request.user.profile.role == 'student':
        return redirect('student_messages')
    return redirect('sent_messages')


# ─── Reports ──────────────────────────────────────────────────────────────────

@login_required
def reports(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    classes = _classes_in_grade_order()
    if request.method == 'POST' and request.POST.get('action') == 'reset_login_counter':
        LoginCounter.reset()
        messages.success(request, 'تم تصفير عداد الدخول')
        return redirect('reports')
    login_counter = LoginCounter.get()
    return render(request, 'school/reports.html', {
        'classes': classes,
        'login_counter': login_counter,
        'total_students': Student.objects.count(),
        'total_teachers': Teacher.objects.count(),
        'total_classes': len(classes),
        'total_notes': Note.objects.count(),
    })


def _classes_in_grade_order():
    """الصفوف مرتبة حسب المستوى ثم الاسم، مع عدد طلاب كل صف."""
    return sorted(
        Class.objects.annotate(student_total=Count('students')),
        key=lambda c: (c.effective_grade_level or 99, arabic_sort_key(c.name)),
    )


@login_required
def class_report(request, class_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    class_obj = get_object_or_404(Class, id=class_id)
    students = sort_students(Student.objects.filter(student_class=class_obj))
    notes = Note.objects.filter(student__student_class=class_obj).order_by('-created_at')
    today = date.today()
    absent_today_ids = list(StudentAbsence.objects.filter(
        absence_date=today, student__student_class=class_obj
    ).values_list('student_id', flat=True))

    context = {
        'class_obj': class_obj,
        'students': students,
        'notes_count': notes.count(),
        'today': today,
        'absent_today_ids': absent_today_ids,
        'classes': _classes_in_grade_order(),
        'names_only': request.GET.get('view') == 'names',
    }
    return render(request, 'school/class_report.html', context)


@login_required
def teacher_levels_report(request):
    """Admin report showing which teachers entered student levels for a month."""
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذا التقرير')
        return redirect('dashboard')

    month_value = request.GET.get(
        'month', _current_assessment_month().strftime('%Y-%m'),
    ).strip()
    selected_month = _parse_assessment_month(month_value)
    if not selected_month:
        selected_month = _current_assessment_month()
        month_value = selected_month.strftime('%Y-%m')

    teachers = list(
        Teacher.objects.all().order_by('full_name')
    )

    levels = StudentLevel.objects.filter(
        assessment_month=selected_month,
        created_by__teacher_profile__isnull=False,
    ).select_related(
        'created_by__teacher_profile',
        'student__student_class',
        'subject',
    )

    # A teacher is considered "entered" when they saved at least one
    # student level during the selected month. Group by teacher/class/subject
    # so the report remains simple even when many students were entered.
    entered_map = {}
    for level in levels:
        teacher = getattr(level.created_by, 'teacher_profile', None)
        if not teacher:
            continue
        class_obj = level.student.student_class
        subject_obj = level.subject
        key = (
            teacher.id,
            class_obj.id if class_obj else None,
            subject_obj.id if subject_obj else None,
        )
        entered_map[key] = {
            'teacher': teacher,
            'class': class_obj,
            'subject': subject_obj,
        }

    entered_rows = sorted(
        entered_map.values(),
        key=lambda row: (
            arabic_sort_key(row['teacher'].full_name),
            arabic_sort_key(row['class'].name) if row['class'] else (0,),
            arabic_sort_key(row['subject'].name) if row['subject'] else (0,),
        ),
    )
    entered_teacher_ids = {row['teacher'].id for row in entered_rows}
    missing_teachers = [
        teacher for teacher in teachers
        if teacher.id not in entered_teacher_ids
    ]

    return render(request, 'school/teacher_levels_report.html', {
        'selected_month': selected_month,
        'month_value': month_value,
        'entered_rows': entered_rows,
        'missing_teachers': missing_teachers,
        'entered_teacher_count': len(entered_teacher_ids),
        'missing_teacher_count': len(missing_teachers),
        'teacher_count': len(teachers),
    })

@login_required
def student_levels_report(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    classes = Class.objects.all().order_by('name')
    subjects = Subject.objects.all().order_by('name')
    selected_class = None
    selected_subject = None
    levels = []
    class_id = request.GET.get('class_id')
    subject_id = request.GET.get('subject_id')
    month_value = request.GET.get(
        'month', _current_assessment_month().strftime('%Y-%m'),
    ).strip()
    selected_month = _parse_assessment_month(month_value)
    if not selected_month:
        selected_month = _current_assessment_month()
        month_value = selected_month.strftime('%Y-%m')
    if class_id and subject_id and selected_month:
        selected_class = get_object_or_404(Class, id=class_id)
        selected_subject = get_object_or_404(Subject, id=subject_id)
        levels = StudentLevel.objects.filter(
            student__student_class=selected_class,
            subject=selected_subject,
            assessment_month=selected_month,
        ).select_related('student', 'created_by')
        levels = sort_by_student_name(levels)
    return render(request, 'school/student_levels_report.html', {
        'classes': classes,
        'subjects': subjects,
        'selected_class': selected_class,
        'selected_subject': selected_subject,
        'selected_month': selected_month,
        'month_value': month_value,
        'levels': levels,
    })


@login_required
def reports_overview(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    total_students = Student.objects.count()
    total_teachers = Teacher.objects.count()
    total_classes = Class.objects.count()
    total_notes = Note.objects.count()
    total_leaves = StudentLeave.objects.count()
    total_exams = ExamAnalysis.objects.count()

    class_stats = []
    for cls in Class.objects.all().order_by('name'):
        student_count = Student.objects.filter(student_class=cls).count()
        notes_count = Note.objects.filter(student__student_class=cls).count()
        class_stats.append({
            'id': cls.id,
            'name': cls.name,
            'students': student_count,
            'notes': notes_count,
        })

    context = {
        'total_students': total_students,
        'total_teachers': total_teachers,
        'total_classes': total_classes,
        'total_notes': total_notes,
        'total_leaves': total_leaves,
        'total_exams': total_exams,
        'class_stats': class_stats,
    }
    return render(request, 'school/reports_overview.html', context)


# ─── Account Management ───────────────────────────────────────────────────────

@login_required
def account_list(request):
    if not has_perm(request.user, 'settings', 'accounts'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    admins = User.objects.filter(is_superuser=False, profile__role='admin').select_related('profile').prefetch_related('teacher_profile', 'student_profile')
    vice_principals = User.objects.filter(is_superuser=False, profile__role='vice_principal').select_related('profile').prefetch_related('teacher_profile', 'student_profile')
    secretaries = User.objects.filter(is_superuser=False, profile__role='secretary').select_related('profile').prefetch_related('teacher_profile', 'student_profile')
    teachers = User.objects.filter(is_superuser=False, profile__role='teacher').select_related('profile').prefetch_related('teacher_profile', 'student_profile')
    students = User.objects.filter(is_superuser=False, profile__role='student').select_related('profile').prefetch_related('teacher_profile', 'student_profile')
    return render(request, 'school/account_list.html', {
        'admins': admins,
        'vice_principals': vice_principals,
        'secretaries': secretaries,
        'teachers': teachers,
        'students': students,
    })


@login_required
def add_account(request):
    if not has_perm(request.user, 'settings', 'accounts'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()
        full_name = request.POST.get('full_name', '').strip()
        role = request.POST.get('role', '')
        phone = request.POST.get('phone', '').strip()

        if not username or not password:
            messages.error(request, 'اسم المستخدم وكلمة المرور مطلوبان')
            return redirect('add_account')
        if User.objects.filter(username=username).exists():
            messages.error(request, 'اسم المستخدم موجود مسبقاً')
            return redirect('add_account')

        user = User.objects.create_user(username=username, password=password, first_name=full_name)
        Profile.objects.create(user=user, role=role, phone=phone)
        if role == 'teacher':
            Teacher.objects.create(user=user, full_name=full_name, phone=phone)

        new_perms = permissions_from_post(request.POST)
        UserPermission.objects.create(user=user, permissions=new_perms)

        log_action(request.user, 'إضافة حساب', f'{username} - {dict(Profile.ROLE_CHOICES).get(role, "")}')
        messages.success(request, f'تم إضافة الحساب: {username} - {dict(Profile.ROLE_CHOICES).get(role, "")}')
        return redirect('account_list')

    return render(request, 'school/add_account.html', {
        'roles': Profile.ROLE_CHOICES,
        'permission_sections': permission_sections(),
        'default_perms': DEFAULT_PERMISSIONS,
    })


@login_required
def edit_account(request, user_id):
    if not has_perm(request.user, 'settings', 'accounts'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    user = get_object_or_404(User, id=user_id)
    profile = user.profile
    perms, _ = UserPermission.objects.get_or_create(user=user, defaults={'permissions': UserPermission.get_defaults(profile.role)})

    if request.method == 'POST':
        profile.role = request.POST.get('role', profile.role)
        profile.phone = request.POST.get('phone', '')
        user.first_name = request.POST.get('full_name', '')
        profile.save()
        user.save()
        if profile.role == 'teacher':
            try:
                user.teacher_profile
            except Teacher.DoesNotExist:
                Teacher.objects.create(user=user, full_name=user.first_name or user.username, phone=profile.phone)

        new_password = request.POST.get('new_password', '').strip()
        if new_password:
            user.set_password(new_password)
            user.save()

        new_perms = permissions_from_post(request.POST)
        perms.permissions = new_perms
        perms.save()

        log_action(request.user, 'تعديل حساب', user.username)
        messages.success(request, f'تم تحديث الحساب: {user.username}')
        return redirect('account_list')

    allowed_set = set()
    effective_permissions = complete_permissions(profile.role, perms.permissions)
    for module, actions_list in effective_permissions.items():
        for action in actions_list:
            allowed_set.add(f'{module}_{action}')

    return render(request, 'school/edit_account.html', {
        'edit_user': user,
        'profile': profile,
        'allowed_set': allowed_set,
        'roles': Profile.ROLE_CHOICES,
        'permission_sections': permission_sections(allowed_set),
        'default_perms': DEFAULT_PERMISSIONS,
    })


@login_required
def delete_account(request, user_id):
    if not has_perm(request.user, 'settings', 'accounts'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    user = get_object_or_404(User, id=user_id)
    if user == request.user:
        messages.error(request, 'لا يمكنك حذف حسابك الخاص')
        return redirect('account_list')
    if request.method == 'POST':
        username = user.username
        log_action(request.user, 'حذف حساب', username)
        user.delete()
        messages.success(request, f'تم حذف الحساب: {username}')
        return redirect('account_list')
    return render(request, 'school/delete_account.html', {'del_user': user})


@login_required
def role_permissions(request):
    if not has_perm(request.user, 'settings', 'accounts'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    role = request.GET.get('role', 'student')
    if role not in dict(Profile.ROLE_CHOICES):
        role = 'student'

    if request.method == 'POST':
        role = request.POST.get('role', role)
        if role not in dict(Profile.ROLE_CHOICES):
            role = 'student'
        action_kind = request.POST.get('action_kind', 'default')  # 'default' | 'custom'
        if action_kind == 'custom':
            new_perms = permissions_from_post(request.POST)
            preserved_permissions = {
                (module, action)
                for module, actions_list in permission_schema().items()
                for action in actions_list
                if f'preserve_perm_{module}_{action}' in request.POST
            }
        else:
            new_perms = complete_permissions(role)
            preserved_permissions = set()

        # ensure every user of that role has a UserPermission row
        users = User.objects.filter(profile__role=role)
        updated = 0
        for u in users:
            try:
                current_stored = u.custom_permissions.permissions
            except User.custom_permissions.RelatedObjectDoesNotExist:
                current_stored = None
            current_effective = complete_permissions(role, current_stored)
            user_perms = {module: list(actions) for module, actions in new_perms.items()}
            for module, action in preserved_permissions:
                if action in current_effective.get(module, []):
                    if action not in user_perms[module]:
                        user_perms[module].append(action)
                elif action in user_perms[module]:
                    user_perms[module].remove(action)
            up, _ = UserPermission.objects.get_or_create(user=u, defaults={'permissions': user_perms})
            up.permissions = user_perms
            up.save()
            updated += 1
        role_label = dict(Profile.ROLE_CHOICES).get(role, role)
        log_action(request.user, 'تعديل صلاحيات دور', f'{role_label} ({action_kind}) - {updated} حساب')
        messages.success(request, f'تم منح الصلاحيات ({action_kind}) لـ {updated} من حسابات دور {role_label}')
        return redirect(f"{reverse('role_permissions')}?role={role}")

    counts = User.objects.filter(profile__role__in=[r for r, _ in Profile.ROLE_CHOICES]).values('profile__role').annotate(n=Count('id'))
    count_map = {c['profile__role']: c['n'] for c in counts}
    role_counts = [(r, label, count_map.get(r, 0)) for r, label in Profile.ROLE_CHOICES]
    role_users = list(User.objects.filter(profile__role=role).select_related(
        'custom_permissions', 'teacher_profile', 'student_profile', 'profile'
    ).order_by('username'))
    permission_counts = defaultdict(int)
    permission_users = defaultdict(list)
    if role_users:
        for role_user in role_users:
            try:
                stored_permissions = role_user.custom_permissions.permissions
            except User.custom_permissions.RelatedObjectDoesNotExist:
                stored_permissions = None
            effective = complete_permissions(role, stored_permissions)
            for module, actions_list in effective.items():
                for action in actions_list:
                    token = f'{module}_{action}'
                    permission_counts[token] += 1
                    if role == 'teacher' and hasattr(role_user, 'teacher_profile'):
                        display_name = role_user.teacher_profile.full_name
                    elif role == 'student' and hasattr(role_user, 'student_profile'):
                        display_name = role_user.student_profile.full_name
                    else:
                        display_name = role_user.first_name or role_user.username
                    permission_users[token].append({
                        'name': display_name,
                        'username': role_user.username,
                    })
        role_allowed_set = {
            token for token, count in permission_counts.items()
            if count == len(role_users)
        }
        role_mixed_set = {
            token for token, count in permission_counts.items()
            if 0 < count < len(role_users)
        }
    else:
        role_defaults = complete_permissions(role)
        role_allowed_set = {
            f'{module}_{action}'
            for module, actions_list in role_defaults.items()
            for action in actions_list
        }
        role_mixed_set = set()
    assignment_details = {
        f'{module}_{action}': {
            'count': permission_counts.get(f'{module}_{action}', 0),
            'total': len(role_users),
            'users': permission_users.get(f'{module}_{action}', []),
        }
        for module, actions_list in permission_schema().items()
        for action in actions_list
    }
    return render(request, 'school/role_permissions.html', {
        'roles': Profile.ROLE_CHOICES,
        'permission_sections': permission_sections(role_allowed_set, role_mixed_set, assignment_details),
        'default_perms': DEFAULT_PERMISSIONS,
        'selected_role': role,
        'role_counts': role_counts,
        'role_user_count': len(role_users),
        'mixed_permissions': bool(role_mixed_set),
    })


@login_required
def my_account(request):
    user = request.user
    profile = user.profile
    if request.method == 'POST':
        full_name = request.POST.get('full_name', '').strip()
        phone = request.POST.get('phone', '').strip()
        new_password = request.POST.get('new_password', '').strip()
        if full_name:
            user.first_name = full_name
            try:
                if hasattr(user, 'teacher_profile'):
                    t = user.teacher_profile
                    t.full_name = full_name
                    t.save()
            except Exception:
                pass
            try:
                if hasattr(user, 'student_profile'):
                    s = user.student_profile
                    s.full_name = full_name
                    s.save()
            except Exception:
                pass
            try:
                if hasattr(user, 'warden_profile'):
                    w = user.warden_profile
                    w.full_name = full_name
                    w.save(update_fields=['full_name'])
            except Exception:
                pass
        if phone:
            profile.phone = phone
        if new_password:
            user.set_password(new_password)
        profile.save()
        user.save()
        if new_password:
            messages.success(request, 'تم تغيير كلمة المرور. سجل دخول مرة أخرى')
            return redirect('login')
        messages.success(request, 'تم تحديث البيانات')
        return redirect('my_account')
    return render(request, 'school/my_account.html', {'profile': profile})


# ─── Lesson Links (Online Classes) ──────────────────────────────────────────

@login_required
def lesson_link_list(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    links = LessonLink.objects.all().order_by('-lesson_datetime', '-created_at')
    return render(request, 'school/lesson_link_list.html', {'links': links})


@login_required
def add_lesson_link(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        url = request.POST.get('url', '').strip()
        lesson_date = request.POST.get('lesson_date', '').strip()
        lesson_time = request.POST.get('lesson_time', '').strip()
        if not title or not url:
            messages.error(request, 'العنوان والرابط مطلوبان')
            return redirect('add_lesson_link')
        dt = None
        if lesson_date and lesson_time:
            from datetime import datetime as dt_mod
            try:
                dt = dt_mod.strptime(f'{lesson_date} {lesson_time}', '%Y-%m-%d %H:%M')
            except ValueError:
                pass
        LessonLink.objects.create(title=title, url=url, lesson_datetime=dt)
        messages.success(request, f'تم إضافة الرابط: {title}')
        return redirect('lesson_link_list')
    return render(request, 'school/add_lesson_link.html')


@login_required
def delete_lesson_link(request, link_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    link = get_object_or_404(LessonLink, id=link_id)
    if request.method == 'POST':
        title = link.title
        link.delete()
        messages.success(request, f'تم حذف الرابط: {title}')
        return redirect('lesson_link_list')
    return render(request, 'school/delete_lesson_link.html', {'link': link})


# ─── WhatsApp ─────────────────────────────────────────────────────────────────

@login_required
def whatsapp_settings(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    env_path = settings.BASE_DIR / '.env'
    if request.method == 'POST':
        provider = request.POST.get('provider', 'log')
        token = request.POST.get('ultramsg_token', '')
        instance_id = request.POST.get('ultramsg_instance_id', '')
        set_key(str(env_path), 'WHATSAPP_PROVIDER', provider)
        set_key(str(env_path), 'ULTRAMSG_TOKEN', token)
        set_key(str(env_path), 'ULTRAMSG_INSTANCE_ID', instance_id)
        os.environ['WHATSAPP_PROVIDER'] = provider
        os.environ['ULTRAMSG_TOKEN'] = token
        os.environ['ULTRAMSG_INSTANCE_ID'] = instance_id
        messages.success(request, 'تم حفظ إعدادات واتساب بنجاح')
        return redirect('dashboard')
    context = {
        'current_provider': os.getenv('WHATSAPP_PROVIDER', 'log'),
        'ultramsg_token': os.getenv('ULTRAMSG_TOKEN', ''),
        'ultramsg_instance_id': os.getenv('ULTRAMSG_INSTANCE_ID', ''),
    }
    return render(request, 'school/whatsapp_settings.html', context)


# ─── Student Lateness ─────────────────────────────────────────────────────────

@login_required
def lateness_list(request):
    if not has_perm(request.user, 'lateness', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    classes = Class.objects.all().order_by('name')
    students = Student.objects.all().select_related('student_class')
    search_query = request.GET.get('q', '')
    if search_query:
        students = students.filter(full_name__icontains=search_query)
    students = students.annotate(lateness_count=Count('lateness'))
    students = sort_students_class_first(students)
    today_lateness = list(StudentLateness.objects.filter(date=date.today()).values_list('student_id', flat=True))
    today_notes = {
        l.student_id: l.notes
        for l in StudentLateness.objects.filter(date=date.today())
    }
    for s in students:
        s.lateness_notes = today_notes.get(s.id, '')
    if request.method == 'POST':
        if not has_perm(request.user, 'lateness', 'add'):
            messages.error(request, 'ليس لديك صلاحية للإضافة')
            return redirect('lateness_list')
        student_ids = request.POST.getlist('student_id')
        lateness_date = request.POST.get('lateness_date', str(date.today()))
        count = 0
        for sid in student_ids:
            note = request.POST.get(f'notes_{sid}', '')
            StudentLateness.objects.update_or_create(
                student_id=sid,
                date=lateness_date,
                defaults={'notes': note, 'created_by': request.user}
            )
            count += 1
        messages.success(request, f'تم تسجيل تأخير {count} طالب/طلاب')
        return redirect('lateness_list')
    return render(request, 'school/lateness_list.html', {
        'students': students,
        'classes': classes,
        'search_query': search_query,
        'today_lateness': today_lateness,
        'today': date.today(),
    })


@login_required
def lateness_report(request):
    if not has_perm(request.user, 'lateness', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    current_year = date.today().year
    month = request.GET.get('month', str(date.today().month))
    lateness_qs = StudentLateness.objects.filter(date__year=current_year).select_related('student', 'created_by')
    if month:
        lateness_qs = lateness_qs.filter(date__month=month)
    lateness_qs = lateness_qs.order_by('-date', 'student__full_name')
    months = [
        ('1', 'يناير'), ('2', 'فبراير'), ('3', 'مارس'), ('4', 'إبريل'),
        ('5', 'مايو'), ('6', 'يونيو'), ('7', 'يوليو'), ('8', 'أغسطس'),
        ('9', 'سبتمبر'), ('10', 'أكتوبر'), ('11', 'نوفمبر'), ('12', 'ديسمبر'),
    ]
    return render(request, 'school/lateness_report.html', {
        'lateness_list': lateness_qs,
        'months': months,
        'selected_month': month,
        'current_year': current_year,
    })


@login_required
def student_lateness_detail(request, student_id):
    if not has_perm(request.user, 'lateness', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    student = get_object_or_404(Student, id=student_id)
    lateness_records = StudentLateness.objects.filter(student=student).select_related('created_by').order_by('-date')
    return render(request, 'school/student_lateness_detail.html', {
        'student': student,
        'lateness_records': lateness_records,
    })


# ─── Supervisor Visits ─────────────────────────────────────────────────────────

@login_required
def supervisor_visit_list(request):
    if not has_perm(request.user, 'supervisor_visits', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    teachers = Teacher.objects.all().order_by('full_name')
    selected_teacher = None
    visits = SupervisorVisit.objects.none()
    teacher_id = request.GET.get('teacher_id', '')
    if teacher_id:
        selected_teacher = get_object_or_404(Teacher, id=teacher_id)
        visits = SupervisorVisit.objects.filter(teacher=selected_teacher).order_by('-visit_date')
    if request.method == 'POST' and has_perm(request.user, 'supervisor_visits', 'add'):
        teacher_id = request.POST.get('teacher_id')
        selected_teacher = get_object_or_404(Teacher, id=teacher_id) if teacher_id else None
        if selected_teacher:
            visit = SupervisorVisit.objects.create(
                teacher=selected_teacher,
                visit_number=request.POST.get('visit_number', ''),
                visit_date=request.POST.get('visit_date', ''),
                subject_area=request.POST.get('subject_area', ''),
                lesson_topic=request.POST.get('lesson_topic', ''),
                class_name=request.POST.get('class_name', ''),
                section=request.POST.get('section', ''),
                supervisor_name=request.POST.get('supervisor_name', ''),
                recommendations=request.POST.get('recommendations', ''),
                admin_followup=request.POST.get('admin_followup', ''),
                created_by=request.user,
            )
            # Send notification to the teacher
            if selected_teacher.user:
                recs = request.POST.get('recommendations', '').strip()
                msg = f'تم تسجيل زيارة مشرف بتاريخ {visit.visit_date}'
                if recs:
                    msg += f'\nتوصيات المشرف: {recs[:500]}'
                Notification.objects.create(
                    user=selected_teacher.user,
                    title='زيارة مشرف جديدة',
                    message=msg,
                    link=f'/supervisor-visits/{visit.id}/report/',
                )
            messages.success(request, 'تم إضافة الزيارة بنجاح')
            return redirect(f'{request.path}?teacher_id={teacher_id}')
        messages.error(request, 'الرجاء اختيار معلم')
    return render(request, 'school/supervisor_visit_list.html', {
        'teachers': teachers,
        'selected_teacher': selected_teacher,
        'visits': visits,
    })


@login_required
def supervisor_visit_report(request, visit_id):
    if not has_perm(request.user, 'supervisor_visits', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    visit = get_object_or_404(SupervisorVisit, id=visit_id)
    info = SchoolInfo.objects.first()
    return render(request, 'school/supervisor_visit_report.html', {
        'visit': visit,
        'info': info,
    })


@login_required
def supervisor_visits_report(request):
    if not has_perm(request.user, 'supervisor_visits', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    visits = SupervisorVisit.objects.all().select_related('teacher').order_by('-visit_date')
    teachers = Teacher.objects.all().order_by('full_name')
    selected_teacher_id = request.GET.get('teacher_id', '')
    if selected_teacher_id:
        visits = visits.filter(teacher_id=selected_teacher_id)
    info = SchoolInfo.objects.first()
    return render(request, 'school/supervisor_visits_report.html', {
        'visits': visits,
        'info': info,
        'teachers': teachers,
        'selected_teacher_id': selected_teacher_id,
    })


# ─── Visit Program ─────────────────────────────────────────────────────────────

@login_required
def visit_program_entry(request, entry_id):
    entry = get_object_or_404(VisitProgram, id=entry_id)
    if request.user.profile.role == 'teacher' and entry.teacher and entry.teacher.user == request.user:
        return redirect('teacher_visits')
    return redirect('visit_program_list')


@login_required
def visit_program_list(request):
    if not has_perm(request.user, 'visit_program', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    if request.method == 'POST' and not has_perm(request.user, 'visit_program', 'add'):
        messages.error(request, 'ليس لديك صلاحية لإضافة موعد زيارة')
        return redirect('visit_program_list')
    scoped_teacher = current_teacher_scope(request.user)
    teachers = Teacher.objects.all().order_by('full_name')
    entries = VisitProgram.objects.select_related('teacher').order_by('visit_date', 'teacher__full_name')
    if scoped_teacher:
        teachers = teachers.filter(id=scoped_teacher.id)
        entries = entries.filter(teacher=scoped_teacher)
    for visit_entry in entries:
        visit_entry.is_kindergarten_teacher = visit_entry.teacher.classes.filter(name__iexact='تمهيدي').exists()

    # Show each teacher's scheduled visit date(s) beside their name in the selector.
    visit_dates_by_teacher = defaultdict(list)
    scheduled_dates = VisitProgram.objects.filter(
        teacher_id__in=teachers.values_list('id', flat=True)
    ).order_by('visit_date').values_list('teacher_id', 'visit_date')
    for scheduled_teacher_id, scheduled_date in scheduled_dates:
        visit_dates_by_teacher[scheduled_teacher_id].append(scheduled_date.strftime('%Y-%m-%d'))
    for teacher_option in teachers:
        teacher_option.visit_dates_display = '، '.join(
            visit_dates_by_teacher.get(teacher_option.id, [])
        )
    if request.method == 'POST':
        teacher_id = str(scoped_teacher.id) if scoped_teacher else request.POST.get('teacher_id')
        teacher = get_object_or_404(Teacher, id=teacher_id) if teacher_id else None
        if teacher:
            VisitProgram.objects.create(
                teacher=teacher,
                visit_date=request.POST.get('visit_date') or date.today(),
                lesson=request.POST.get('lesson', ''),
                notes=request.POST.get('notes', ''),
                created_by=request.user,
            )
            messages.success(request, 'تم إضافة السجل بنجاح')
            return redirect('visit_program_list')
        messages.error(request, 'الرجاء اختيار معلم')
    return render(request, 'school/visit_program_list.html', {
        'teachers': teachers,
        'entries': entries,
        'today': date.today(),
    })


@login_required
def visit_program_delete(request, entry_id):
    if not has_perm(request.user, 'visit_program', 'delete'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    entries = VisitProgram.objects.all()
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher:
        entries = entries.filter(teacher=scoped_teacher)
    entry = get_object_or_404(entries, id=entry_id)
    entry.delete()
    messages.success(request, 'تم حذف السجل بنجاح')
    return redirect('visit_program_list')


@login_required
def visit_program_update(request, entry_id):
    if not has_perm(request.user, 'visit_program', 'add'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    entries = VisitProgram.objects.all()
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher:
        entries = entries.filter(teacher=scoped_teacher)
    entry = get_object_or_404(entries, id=entry_id)
    if request.method == 'POST':
        entry.notes = request.POST.get('notes', '')
        visit_date = request.POST.get('visit_date', '')
        lesson = request.POST.get('lesson', '')
        if visit_date:
            entry.visit_date = visit_date
        entry.lesson = lesson
        entry.save()
        messages.success(request, 'تم حفظ التعديل بنجاح')
    return redirect('visit_program_list')


@login_required
def visit_program_report(request):
    """Print the complete visit-program schedule, including entries without notes."""
    if not has_perm(request.user, 'visit_program', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    entries = VisitProgram.objects.select_related('teacher').order_by('-visit_date', 'teacher__full_name')
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher:
        entries = entries.filter(teacher=scoped_teacher)
    return render(request, 'school/visit_program_report.html', {
        'entries': entries,
        'info': SchoolInfo.objects.first(),
        'all_program': True,
    })


@login_required
def visit_program_visited_report(request):
    """Report teachers as visited only when a non-empty note exists in VisitProgram."""
    if not has_perm(request.user, 'visit_program', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')

    scoped_teacher = current_teacher_scope(request.user)
    source_entries = VisitProgram.objects.select_related('teacher').order_by(
        '-visit_date', '-created_at', 'teacher__full_name'
    )
    if scoped_teacher:
        source_entries = source_entries.filter(teacher=scoped_teacher)

    rows = []
    seen_teacher_ids = set()
    for entry in source_entries:
        if not (entry.notes or '').strip() or entry.teacher_id in seen_teacher_ids:
            continue
        seen_teacher_ids.add(entry.teacher_id)
        files = list(VisitProgramDriveFile.objects.filter(
            teacher_id=entry.teacher_id
        ).order_by('-created_at'))
        rows.append({
            'teacher': entry.teacher,
            'visit_date': entry.visit_date,
            'lesson': entry.lesson,
            'notes': entry.notes.strip(),
            'files': files,
        })

    return render(request, 'school/visit_program_report.html', {
        'entries': rows,
        'info': SchoolInfo.objects.first(),
        'missing_only': False,
    })


@login_required
def visit_program_missing_notes_report(request):
    """List teachers with no non-empty note in any visit-program entry."""
    if not has_perm(request.user, 'visit_program', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')

    scoped_teacher = current_teacher_scope(request.user)
    teachers = Teacher.objects.all().order_by('full_name')
    if scoped_teacher:
        teachers = teachers.filter(pk=scoped_teacher.pk)

    noted_teacher_ids = set()
    for entry in VisitProgram.objects.only('teacher_id', 'notes'):
        if (entry.notes or '').strip():
            noted_teacher_ids.add(entry.teacher_id)

    rows = [{'teacher': teacher} for teacher in teachers if teacher.pk not in noted_teacher_ids]
    return render(request, 'school/visit_program_report.html', {
        'entries': rows,
        'info': SchoolInfo.objects.first(),
        'missing_only': True,
    })


# ─── Absence (غياب الطلاب) ─────────────────────────────────────────────────────

@login_required
def absence_list(request):
    if not has_perm(request.user, 'absence', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    classes = Class.objects.all().order_by('name')
    absence_date = request.GET.get('date') or date.today().isoformat()
    class_id = request.GET.get('class_id', '')
    selected_class = Class.objects.filter(id=class_id).first() if class_id else None
    if request.method == 'POST' and has_perm(request.user, 'absence', 'add'):
        absence_date = request.POST.get('absence_date') or date.today().isoformat()
        selected_class = Class.objects.filter(id=request.POST.get('class_id', '')).first()
        if selected_class:
            selected_ids = set()
            for sid in request.POST.getlist('student_id'):
                try:
                    selected_ids.add(int(sid))
                except ValueError:
                    continue
            StudentAbsence.objects.filter(
                student__student_class=selected_class, absence_date=absence_date,
            ).delete()
            students = Student.objects.filter(student_class=selected_class)
            to_create = [StudentAbsence(student=s, absence_date=absence_date, created_by=request.user)
                         for s in students if s.id in selected_ids]
            StudentAbsence.objects.bulk_create(to_create)
            for s in students:
                if s.id in selected_ids and s.user:
                    try:
                        Notification.objects.create(
                            user=s.user,
                            title='تنبيه بغياب الطالب',
                            message=f'الطالب {s.full_name} مسجَّل غائب بتاريخ {absence_date}. يرجى مراجعة المدرسة أو التواصل مع الإدارة.',
                            link='/leaves/',
                        )
                    except Exception:
                        pass
            log_action(request.user, 'تسجيل غياب طلاب', f'{len(to_create)} طالب - {absence_date} - الصف: {selected_class.name}')
            messages.success(request, f'تم حفظ غياب {len(to_create)} طالب بتاريخ {absence_date}')
        else:
            messages.error(request, 'الرجاء اختيار صف')
        return redirect(f'{request.path}?class_id={selected_class.id if selected_class else ""}&date={absence_date}')
    absent_ids = set()
    if selected_class:
        absent_ids = set(StudentAbsence.objects.filter(
            absence_date=absence_date, student__student_class=selected_class,
        ).values_list('student_id', flat=True))
    students = sort_students(Student.objects.filter(student_class=selected_class)) if selected_class else Student.objects.none()
    today = date.today()
    return render(request, 'school/absence_list.html', {
        'classes': classes,
        'selected_class': selected_class,
        'absence_date': absence_date,
        'absent_ids': absent_ids,
        'students': students,
        'today': today,
    })


@login_required
def absence_report(request):
    if not has_perm(request.user, 'absence', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    try:
        report_date = date.fromisoformat(request.GET.get('date', ''))
    except ValueError:
        report_date = timezone.localdate()
    absence_date = report_date.isoformat()
    day_name = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد'][report_date.weekday()]
    classes = Class.objects.all().order_by('name')
    rows = []
    for i, cls in enumerate(classes, start=1):
        absent = list(StudentAbsence.objects.filter(
            absence_date=absence_date, student__student_class=cls,
        ).select_related('student'))
        absent = sort_by_student_name(absent)
        class_students = Student.objects.filter(student_class=cls).count()
        rows.append({
            'num': i,
            'class_name': cls.name,
            'students_count': class_students,
            'present': class_students - len(absent),
            'count': len(absent),
            'absence_pct': round((len(absent) / class_students) * 100, 1) if class_students else 0,
            'names': [' '.join(a.student.full_name.split()[:3]) for a in absent],
        })
    total_students = Student.objects.count()
    total_absent = sum(r['count'] for r in rows)
    total_present = total_students - total_absent
    attendance_pct = round((total_present / total_students) * 100, 1) if total_students else 0
    absence_pct = round((total_absent / total_students) * 100, 1) if total_students else 0
    info = SchoolInfo.objects.first()
    return render(request, 'school/absence_report.html', {
        'rows': rows,
        'total_students': total_students,
        'total_absent': total_absent,
        'total_present': total_present,
        'attendance_pct': attendance_pct,
        'absence_pct': absence_pct,
        'absence_date': absence_date,
        'day_name': day_name,
        'info': info,
        'today': date.today(),
    })


# ─── Teacher Daily Schedule (الجدول اليومي للمعلمين) ──────────────────────────

SCHEDULE_DAYS = ['الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس']
SCHEDULE_PERIODS = 7


@login_required
def schedule_edit(request):
    if not has_perm(request.user, 'schedule', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    is_teacher = request.user.profile.role == 'teacher'
    own_teacher = getattr(request.user, 'teacher_profile', None) if is_teacher else None
    if is_teacher:
        teacher = own_teacher
    else:
        teacher_id = request.GET.get('teacher_id', '') or request.POST.get('teacher_id', '')
        teacher = Teacher.objects.filter(id=teacher_id).first() if teacher_id and teacher_id.isdigit() else None
        teacher = teacher or Teacher.objects.first()
    if request.method == 'POST':
        action = request.POST.get('action', '')
        if action == 'save' and has_perm(request.user, 'schedule', 'add'):
            if is_teacher:
                teacher = own_teacher
                if not teacher:
                    messages.error(request, 'لا يوجد حساب معلم مرتبط بحسابك')
                    return redirect('schedule_edit')
            if teacher:
                for day in SCHEDULE_DAYS:
                    for period in range(1, SCHEDULE_PERIODS + 1):
                        subject_id = request.POST.get(f'cell_{day}_{period}_subject', '')
                        class_id = request.POST.get(f'cell_{day}_{period}_class', '')
                        entry = TeacherScheduleEntry.objects.filter(teacher=teacher, day=day, period=period).first()
                        if subject_id or class_id:
                            TeacherScheduleEntry.objects.update_or_create(
                                teacher=teacher, day=day, period=period,
                                defaults={
                                    'subject_id': subject_id or None,
                                    'student_class_id': class_id or None,
                                    'updated_by': request.user,
                                },
                            )
                        elif entry:
                            entry.delete()
                messages.success(request, f'تم حفظ جدول {teacher.full_name}')
        if is_teacher:
            return redirect('schedule_edit')
        return redirect(f'{request.path}?teacher_id={teacher.id}')
    classes = Class.objects.all().order_by('name')
    subjects = Subject.objects.all().order_by('name')
    teachers = [] if is_teacher else Teacher.objects.all().order_by('full_name')
    entries = list(TeacherScheduleEntry.objects.filter(teacher=teacher).select_related('subject', 'student_class')) if teacher else []
    return render(request, 'school/schedule_edit.html', {
        'teachers': teachers,
        'teacher': teacher,
        'is_teacher': is_teacher,
        'days': SCHEDULE_DAYS,
        'period_range': range(1, SCHEDULE_PERIODS + 1),
        'subjects': subjects,
        'classes': classes,
        'entries': entries,
    })


def _schedule_info():
    return SchoolInfo.objects.first()


@login_required
def schedule_print_cards(request):
    if not has_perm(request.user, 'schedule', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    is_teacher = request.user.profile.role == 'teacher'
    own_teacher = getattr(request.user, 'teacher_profile', None) if is_teacher else None
    teachers = Teacher.objects.all().order_by('full_name')
    entries = list(TeacherScheduleEntry.objects.all().select_related('teacher', 'subject', 'student_class'))
    if is_teacher and own_teacher:
        teachers = [own_teacher]
        entries = [e for e in entries if e.teacher_id == own_teacher.id]
    return render(request, 'school/schedule_print_cards.html', {
        'teachers': teachers,
        'entries': entries,
        'days': SCHEDULE_DAYS,
        'period_range': range(1, SCHEDULE_PERIODS + 1),
        'info': _schedule_info(),
        'today': date.today(),
    })


@login_required
def schedule_print_all(request):
    if not has_perm(request.user, 'schedule', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    is_teacher = request.user.profile.role == 'teacher'
    own_teacher = getattr(request.user, 'teacher_profile', None) if is_teacher else None
    teachers = Teacher.objects.all().order_by('full_name')
    entries = list(TeacherScheduleEntry.objects.all().select_related('teacher', 'subject', 'student_class'))
    if is_teacher and own_teacher:
        teachers = [own_teacher]
        entries = [e for e in entries if e.teacher_id == own_teacher.id]
    return render(request, 'school/schedule_print_all.html', {
        'teachers': teachers,
        'entries': entries,
        'days': SCHEDULE_DAYS,
        'period_range': range(1, SCHEDULE_PERIODS + 1),
        'info': _schedule_info(),
        'today': date.today(),
    })


@login_required
def schedule_print_classes(request):
    if not has_perm(request.user, 'schedule', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    is_teacher = request.user.profile.role == 'teacher'
    own_teacher = getattr(request.user, 'teacher_profile', None) if is_teacher else None
    classes = Class.objects.all().order_by('name')
    entries = list(TeacherScheduleEntry.objects.filter(student_class__isnull=False).select_related('teacher', 'subject', 'student_class'))
    if is_teacher and own_teacher:
        entries = [e for e in entries if e.teacher_id == own_teacher.id]
    return render(request, 'school/schedule_print_classes.html', {
        'classes': classes,
        'entries': entries,
        'days': SCHEDULE_DAYS,
        'period_range': range(1, SCHEDULE_PERIODS + 1),
        'info': _schedule_info(),
        'today': date.today(),
    })


@login_required
def schedule_print_admin(request):
    if not has_perm(request.user, 'schedule', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    is_teacher = request.user.profile.role == 'teacher'
    own_teacher = getattr(request.user, 'teacher_profile', None) if is_teacher else None
    classes = list(Class.objects.all().order_by('name'))
    entries = list(TeacherScheduleEntry.objects.filter(student_class__isnull=False).select_related('teacher', 'subject', 'student_class'))
    if is_teacher and own_teacher:
        entries = [e for e in entries if e.teacher_id == own_teacher.id]
    return render(request, 'school/schedule_print_admin.html', {
        'classes': classes,
        'entries': entries,
        'days': SCHEDULE_DAYS,
        'period_range': range(1, SCHEDULE_PERIODS + 1),
        'info': _schedule_info(),
        'today': date.today(),
    })


# ─── Health & Social Survey (المسح الصحي والاجتماعي) ─────────────────────────

@login_required
def survey_form(request):
    student = getattr(request.user, 'student_profile', None)
    if not student:
        messages.error(request, 'هذه الصفحة خاصة بحسابات الطلاب')
        return redirect('dashboard')
    if not has_perm(request.user, 'survey', 'add'):
        messages.error(request, 'المسح مغلق حالياً')
        return redirect('dashboard')
    survey = StudentSurvey.objects.filter(student=student).first()
    if request.method == 'POST':
        if not survey:
            survey = StudentSurvey(student=student)
        form = StudentSurveyForm(request.POST, instance=survey)
        if form.is_valid():
            form.save()
            messages.success(request, 'تم حفظ بيانات المسح بنجاح')
            return redirect('survey_form')
    else:
        form = StudentSurveyForm(instance=survey)
    return render(request, 'school/survey_form.html', {
        'student': student,
        'form': form,
        'has_survey': bool(survey),
        'submitted_at': survey.submitted_at if survey else None,
    })


@login_required
def survey_report(request):
    if not has_perm(request.user, 'survey', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    surveys = StudentSurvey.objects.select_related('student__student_class')
    total_students = Student.objects.count()
    submitted_ids = set(surveys.values_list('student_id', flat=True))
    not_submitted = sort_students_class_first(Student.objects.exclude(id__in=submitted_ids).select_related('student_class'))
    classes = Class.objects.all().order_by('name')
    stats = []
    for cls in classes:
        total = Student.objects.filter(student_class=cls).count()
        done = surveys.filter(student__student_class=cls).count()
        stats.append({'class': cls, 'total': total, 'done': done, 'missing': total - done})
    surveys_sorted = sorted(list(surveys), key=lambda s: (
        arabic_sort_key(s.student.student_class.name) if s.student.student_class else (0,),
        arabic_sort_key(s.student.full_name),
    ))
    return render(request, 'school/survey_report.html', {
        'surveys': surveys_sorted,
        'total_students': total_students,
        'submitted_count': len(submitted_ids),
        'not_submitted_count': len(not_submitted),
        'not_submitted': not_submitted,
        'stats': stats,
        'today': date.today(),
    })


def survey_condition_labels(s):
    out = []
    if s.chronic_disease:
        out.append('مرض مزمن' + (f' ({s.chronic_disease_details})' if s.chronic_disease_details else ''))
    if s.condition_asthma:
        out.append('الربو')
    if s.condition_diabetes:
        out.append('السكري')
    if s.condition_epilepsy:
        out.append('الصرع')
    if s.condition_heart:
        out.append('مشاكل قلب')
    if s.condition_hearing:
        out.append('ضعف سمع')
    if s.condition_vision:
        out.append('ضعف بصر')
    if s.allergy_drugs:
        out.append('حساسية أدوية')
    if s.allergy_food:
        out.append('حساسية أطعمة')
    if s.allergy_dust:
        out.append('حساسية غبار')
    if s.regular_medication:
        out.append('أدوية منتظمة')
    if s.special_care:
        out.append('رعاية خاصة')
    if s.family_special_conditions:
        out.append('ظروف أسرية')
    return '، '.join(out) or '-'


def build_survey_stats_data():
    """يحسب كل إحصاءات المسح ويُرجع قاموساً لاستخدامه في الصفحة أو تقارير الطباعة."""
    surveys = StudentSurvey.objects.select_related('student__student_class')
    submitted = list(surveys)
    submitted.sort(key=lambda s: (
        arabic_sort_key(s.student.student_class.name) if s.student.student_class else (0,),
        arabic_sort_key(s.student.full_name),
    ))
    submitted_count = len(submitted)
    n = max(submitted_count, 1)

    def cnt(pred):
        return len([s for s in submitted if pred(s)])

    def pct(c):
        return round(c * 100.0 / n, 1)

    # ── مؤشرات صحية ──
    health_rows = []
    indicators = [
        ('مرض مزمن (أي نوع)', lambda s: s.chronic_disease, 'danger'),
        ('أدوية منتظمة', lambda s: s.regular_medication, 'warning'),
        ('حساسية (أي نوع)', lambda s: s.has_allergy, 'warning'),
        ('الربو', lambda s: s.condition_asthma, 'danger'),
        ('السكري', lambda s: s.condition_diabetes, 'danger'),
        ('الصرع', lambda s: s.condition_epilepsy, 'danger'),
        ('مشاكل في القلب', lambda s: s.condition_heart, 'danger'),
        ('ضعف في السمع', lambda s: s.condition_hearing, 'secondary'),
        ('ضعف في البصر', lambda s: s.condition_vision, 'secondary'),
        ('يحتاج نظارات طبية', lambda s: s.needs_glasses, 'info'),
        ('يحتاج رعاية صحية خاصة أثناء الدوام', lambda s: s.special_care, 'danger'),
        ('لديه تعليمات طارئة مسجلة', lambda s: bool((s.emergency_instructions or '').strip()), 'info'),
    ]
    for label, fn, color in indicators:
        c = cnt(fn)
        health_rows.append({'label': label, 'count': c, 'pct': pct(c), 'color': color, 'students': [s for s in submitted if fn(s)]})

    # ── مؤشرات اجتماعية ──
    social_rows = [
        {'label': 'صعوبات تؤثر على الدراسة', 'count': 0, 'pct': 0, 'color': 'warning', 'students': []},
    ]
    social_rows[0]['count'] = cnt(lambda s: s.study_difficulties)
    social_rows[0]['pct'] = pct(social_rows[0]['count'])
    social_rows[0]['students'] = [s for s in submitted if s.study_difficulties]

    supports = []
    for label, fn in [
        ('يحتاج دعم أكاديمي', lambda s: s.support_academic),
        ('يحتاج دعم نفسي', lambda s: s.support_psychological),
        ('يحتاج دعم اجتماعي', lambda s: s.support_social),
        ('لا يحتاج دعم', lambda s: s.support_none),
    ]:
        c = cnt(fn)
        supports.append({'label': label, 'count': c, 'pct': pct(c), 'students': [s for s in submitted if fn(s)]})

    device_rows = []
    for label, fn in [
        ('هاتف ذكي', lambda s: s.has_smartphone),
        ('جهاز حاسوب', lambda s: s.has_computer),
        ('اتصال بالإنترنت', lambda s: s.has_internet),
        ('لا يتوفر أي من الأجهزة', lambda s: s.has_no_device),
    ]:
        c = cnt(fn)
        device_rows.append({'label': label, 'count': c, 'pct': pct(c)})

    # ── مؤشرات الصحة الرقمية ──
    # Each percentage uses only surveys that answered the newly-added question,
    # keeping historical surveys out of the denominator until they are updated.
    digital_rows = []
    for label, field, expected, color in [
        ('يمتلك جوالاً خاصاً به', 'owns_personal_phone', True, 'primary'),
        ('لا يراقب ولي الأمر ما يشاهده باستمرار', 'parent_monitors_content', False, 'warning'),
        ('توجد صعوبة في حرمانه من الجوال', 'phone_deprivation_difficulty', True, 'danger'),
        ('تظهر تصرفات غريبة عند حرمانه من الجوال', 'unusual_behavior_when_phone_removed', True, 'danger'),
    ]:
        answered_surveys = [s for s in submitted if getattr(s, field) is not None]
        matching = [s for s in answered_surveys if getattr(s, field) is expected]
        answered = len(answered_surveys)
        digital_rows.append({
            'label': label,
            'count': len(matching),
            'answered': answered,
            'pct': round(len(matching) * 100.0 / answered, 1) if answered else 0,
            'color': color,
            'students': matching,
        })

    living_rows = []
    for val, label in [('parents', 'الأب والأم'), ('father', 'الأب فقط'), ('mother', 'الأم فقط'), ('relative', 'أحد الأقارب'), ('other', 'أخرى')]:
        c = len([s for s in submitted if s.lives_with == val])
        living_rows.append({'value': val, 'label': label, 'count': c, 'pct': pct(c)})

    # ── طلاب بحالة تستدعي العناية ──
    def is_critical(s):
        return (s.chronic_disease or s.condition_asthma or s.condition_diabetes or s.condition_epilepsy
                or s.condition_heart or s.condition_hearing or s.condition_vision
                or s.has_allergy or s.regular_medication or s.special_care or s.family_special_conditions)

    critical = [{'survey': s, 'labels': survey_condition_labels(s)} for s in submitted if is_critical(s)]
    critical.sort(key=lambda d: (d['survey'].student.student_class.name if d['survey'].student.student_class else ''))

    # ── ملخص حسب الصف ──
    class_stats = []
    for cls in Class.objects.all().order_by('name'):
        cs = [s for s in submitted if s.student.student_class_id == cls.id]
        class_stats.append({
            'class': cls,
            'done': len(cs),
            'chronic': len([s for s in cs if s.chronic_disease]),
            'meds': len([s for s in cs if s.regular_medication]),
            'allergy': len([s for s in cs if s.has_allergy]),
            'conditions': len([s for s in cs if is_critical(s)]),
            'study_diff': len([s for s in cs if s.study_difficulties]),
        })

    return {
        'submitted_count': submitted_count,
        'health_rows': health_rows,
        'social_rows': social_rows,
        'supports': supports,
        'device_rows': device_rows,
        'digital_rows': digital_rows,
        'living_rows': living_rows,
        'critical': critical,
        'class_stats': class_stats,
        'submitted': submitted,
        'today': date.today(),
    }



# Health report classification
OFFICIAL_HEALTH_DISEASES = [
    ('السكري', ('السكري', 'سكري', 'diabetes'), 'condition_diabetes'),
    ('السرطان', ('السرطان', 'سرطان', 'cancer'), None),
    ('الصرع', ('الصرع', 'صرع', 'epilepsy'), 'condition_epilepsy'),
    ('الربو', ('الربو', 'ربو', 'asthma'), 'condition_asthma'),
    ('التلاسيميا', ('التلاسيميا', 'ثلاسيميا', 'thalassemia'), None),
    ('الهيموفيليا', ('الهيموفيليا', 'هيموفيليا', 'hemophilia'), None),
    ('الكلى', ('الكلى', 'كلوي', 'kidney', 'renal'), None),
    ('الجلدية(نوعها)', ('جلدي', 'جلدية', 'اكزيما', 'أكزيما', 'صدفية'), None),
    ('التهاب الكبد B', ('التهاب الكبد b', 'التهاب الكبد بي', 'hepatitis b'), None),
    ('إعاقة طرفية', ('إعاقة طرفية', 'اعاقة طرفية', 'بتر طرف'), None),
    ('إعاقة سمعية ونطق', ('إعاقة سمعية', 'اعاقة سمعية', 'صعوبة النطق', 'إعاقة نطق', 'اعاقة نطق'), None),
    ('إعاقة بصرية', ('إعاقة بصرية', 'اعاقة بصرية', 'كفيف'), None),
    ('إعاقة عقلية', ('إعاقة عقلية', 'اعاقة عقلية', 'إعاقة ذهنية', 'اعاقة ذهنية'), None),
    ('حمى البحر الأبيض المتوسط', ('حمى البحر الأبيض المتوسط', 'حمى البحر الابيض المتوسط', 'حمى البحر المتوسط'), None),
    ('تشوه العمود الفقري', ('تشوه العمود الفقري', 'اعوجاج العمود الفقري', 'الجنف'), None),
    ('تشوه خلقي في الرئتين', ('تشوه خلقي في الرئتين', 'تشوه خلقي بالرئتين'), None),
    ('شفة أرنبية', ('شفة أرنبية', 'شفة ارنبية', 'شق الشفة'), None),
    ('حروق بحاجة إلى عمليات', ('حروق بحاجة إلى عمليات', 'حروق تحتاج إلى عمليات'), None),
    ('أورام', ('أورام', 'اورام', 'ورم', 'tumor', 'tumour'), None),
    ('مشاكل في الغدد اللمفاوية', ('مشاكل في الغدد اللمفاوية', 'الغدد اللمفاوية', 'الغدد الليمفاوية'), None),
    ('تشوهات خلقية أخرى', ('تشوهات خلقية أخرى', 'تشوه خلقي آخر', 'تشوه خلقي'), None),
    ('أمراض أخرى', (), None),
]

SURVEY_EXTRA_HEALTH_CATEGORIES = [
    ('مشاكل في القلب', 'condition_heart'),
    ('ضعف السمع', 'condition_hearing'),
    ('ضعف البصر', 'condition_vision'),
    ('حساسية أدوية', 'allergy_drugs'),
    ('حساسية أطعمة', 'allergy_food'),
    ('حساسية غبار', 'allergy_dust'),
    ('أدوية منتظمة', 'regular_medication'),
    ('رعاية صحية خاصة', 'special_care'),
]

def _health_text(s):
    # Only the explicit chronic-disease field is used for diagnosis classification.
    # Care notes and emergency instructions are shown in reports but never treated as diagnoses.
    return (s.chronic_disease_details or '').strip().casefold()

def official_diseases_for_survey(s):
    text = _health_text(s)
    found = []
    for label, keywords, field in OFFICIAL_HEALTH_DISEASES:
        if label == 'أمراض أخرى':
            continue
        flagged = bool(getattr(s, field, False)) if field else False
        if flagged or any(word.casefold() in text for word in keywords):
            found.append(label)
    if s.condition_heart:
        found.append('أمراض أخرى')
    chronic_text = (s.chronic_disease_details or '').strip().casefold()
    chronic_text_is_classified = any(word.casefold() in chronic_text for label, keywords, field in OFFICIAL_HEALTH_DISEASES if label != 'أمراض أخرى' for word in keywords)
    if s.chronic_disease and ((chronic_text and not chronic_text_is_classified) or (not chronic_text and not found)):
        found.append('أمراض أخرى')
    return list(dict.fromkeys(found))

def survey_parent_notes(s):
    notes = []
    for label, value in [
        ('تفاصيل المرض', s.chronic_disease_details),
        ('الرعاية الخاصة', s.special_care_details),
        ('تعليمات طارئة', s.emergency_instructions),
        ('حساسية أخرى', s.allergy_other),
        ('الدواء', s.medication_name),
    ]:
        if value:
            notes.append(label + ': ' + value)
    for label, enabled in [
        ('حساسية أدوية', s.allergy_drugs),
        ('حساسية أطعمة', s.allergy_food),
        ('حساسية غبار', s.allergy_dust),
        ('أدوية منتظمة', s.regular_medication),
        ('رعاية صحية خاصة', s.special_care),
        ('نظارات طبية', s.needs_glasses),
    ]:
        if enabled:
            notes.append(label)
    return ' — '.join(notes) or '-'


@login_required
def survey_stats(request):
    if not has_perm(request.user, 'survey', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    data = build_survey_stats_data()
    return render(request, 'school/survey_stats.html', data)


@login_required
def survey_stats_print(request, mode):
    """Render printable survey, chronic-condition, official and comprehensive health reports."""
    if not has_perm(request.user, 'survey', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    data = build_survey_stats_data()
    info = SchoolInfo.objects.first()
    surveys = data['submitted']

    if mode == 'students':
        rows = [{'survey': s, 'name': s.student.full_name,
                 'cls': s.student.student_class.name if s.student.student_class else '-',
                 'labels': survey_condition_labels(s)} for s in surveys]
        return render(request, 'school/survey_stats_print.html', {'mode': mode, 'rows': rows, 'info': info, 'submitted_count': data['submitted_count'], 'today': data['today']})

    if mode == 'groups':
        source_rows = [r for r in survey_followup_group_rows(data) if r['students']]
        followups = load_survey_field_followups()
        groups = []
        for r in source_rows:
            students = []
            for s in r['students']:
                fu = followups.get((s.student_id, r['label']))
                students.append({
                    'pk': s.student_id,
                    'name': s.student.full_name,
                    'cls': s.student.student_class.name if s.student.student_class else '-',
                    'phone': s.student.parent_phone or '-',
                    'followup': fu.note if fu else '',
                    'followup_by': (fu.updated_by.get_full_name() or fu.updated_by.username) if fu and fu.updated_by else '',
                    'followup_at': fu.updated_at if fu else None,
                })
            groups.append({'title': r['label'], 'students': students})
        return render(request, 'school/survey_stats_print.html', {
            'mode': mode, 'groups': groups, 'info': info,
            'submitted_count': data['submitted_count'], 'today': data['today'],
            'can_edit_followup': has_perm(request.user, 'survey', 'view'),
        })

    if mode == 'chronic':
        rows = []
        for s in surveys:
            if s.chronic_disease:
                rows.append({'name': s.student.full_name, 'cls': s.student.student_class.name if s.student.student_class else '-', 'student_id': s.student.student_id, 'phone': s.student.parent_phone or '-', 'disease': s.chronic_disease_details or 'مرض مزمن (التفاصيل غير محددة)', 'notes': survey_parent_notes(s)})
        return render(request, 'school/survey_stats_print.html', {'mode': mode, 'rows': rows, 'info': info, 'submitted_count': data['submitted_count'], 'today': data['today']})

    if mode in ('official', 'disease', 'comprehensive'):
        chosen_disease = request.GET.get('disease', '').strip()
        allowed = [item[0] for item in OFFICIAL_HEALTH_DISEASES] + [item[0] for item in SURVEY_EXTRA_HEALTH_CATEGORIES]
        if mode == 'disease' and chosen_disease not in allowed:
            messages.error(request, 'يرجى اختيار مرض من القائمة المعتمدة')
            return redirect('survey_stats')

        def student_row(s, disease_label):
            return {
                'name': s.student.full_name,
                'cls': s.student.student_class.name if s.student.student_class else '-',
                'student_id': s.student.student_id or '-',
                'phone': s.student.parent_phone or '-',
                'disease': disease_label,
                'notes': survey_parent_notes(s),
            }

        groups = []
        if mode in ('official', 'disease'):
            catalog = OFFICIAL_HEALTH_DISEASES if mode == 'official' else [item for item in OFFICIAL_HEALTH_DISEASES if item[0] == chosen_disease]
            if mode == 'disease' and chosen_disease in [item[0] for item in SURVEY_EXTRA_HEALTH_CATEGORIES]:
                catalog = [(chosen_disease, (), dict(SURVEY_EXTRA_HEALTH_CATEGORIES)[chosen_disease])]
            for label, keywords, field in catalog:
                members = []
                for s in surveys:
                    if mode == 'official':
                        matches = label in official_diseases_for_survey(s)
                    elif label in dict(SURVEY_EXTRA_HEALTH_CATEGORIES):
                        matches = bool(getattr(s, field, False))
                    else:
                        matches = label in official_diseases_for_survey(s)
                    if matches:
                        members.append(student_row(s, label))
                groups.append({'title': label, 'students': members, 'count': len(members)})
        else:
            grouped = {}
            extra_fields = dict(SURVEY_EXTRA_HEALTH_CATEGORIES)
            for s in surveys:
                labels = [label for label in official_diseases_for_survey(s) if label != 'أمراض أخرى']
                details = (s.chronic_disease_details or '').strip()
                details_folded = details.casefold()
                details_classified = any(word.casefold() in details_folded for label, words, field in OFFICIAL_HEALTH_DISEASES if label != 'أمراض أخرى' for word in words)
                if s.chronic_disease and not details_classified:
                    labels.append(details if details else 'مرض مزمن غير محدد')
                for label, field in extra_fields.items():
                    if getattr(s, field, False):
                        labels.append(label)
                if s.medication_name and 'أدوية منتظمة' not in labels:
                    labels.append('أدوية منتظمة')
                if s.special_care_details and 'رعاية صحية خاصة' not in labels:
                    labels.append('رعاية صحية خاصة')
                if s.allergy_other:
                    labels.append('حساسية أخرى: ' + s.allergy_other.strip())
                if s.needs_glasses:
                    labels.append('نظارات طبية')
                for label in dict.fromkeys(labels):
                    grouped.setdefault(label, {})
                    grouped[label][s.student_id] = student_row(s, label)
            groups = [
                {'title': label, 'students': list(members.values()), 'count': len(members)}
                for label, members in sorted(grouped.items(), key=lambda item: arabic_sort_key(item[0]))
                if members
            ]
        case_student_ids = {row['student_id'] for group in groups for row in group['students']}
        return render(request, 'school/survey_stats_print.html', {
            'mode': mode, 'groups': groups, 'chosen_disease': chosen_disease,
            'disease_catalog': allowed, 'info': info, 'submitted_count': data['submitted_count'],
            'today': data['today'], 'health_group_count': len(groups),
            'health_case_student_count': len(case_student_ids),
        })

    messages.error(request, 'نوع التقرير غير معروف')
    return redirect('survey_stats')


def survey_followup_group_rows(data):
    """الفئات المعروضة في تقرير «تقسيم الطلاب حسب الحالة»."""
    return data['health_rows'] + data['digital_rows'] + data['social_rows'] + data['supports']


def load_survey_field_followups():
    """يعيد ملاحظات متابعة الميداني مفهرسة بـ (رقم الطالب، الفئة).

    إذا لم تُطبَّق الترحيلة بعد على قاعدة البيانات تبقى الصفحة تعمل بدون ملاحظات.
    """
    from django.db import DatabaseError
    try:
        return {
            (fu.student_id, fu.category): fu
            for fu in SurveyFieldFollowUp.objects.select_related('updated_by')
        }
    except DatabaseError:
        return {}


@login_required
def survey_followup_save(request):
    """حفظ ملاحظة «متابعة الميداني» لطالب ضمن فئة (طلب AJAX محمي بـ CSRF)."""
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'طريقة غير مسموحة'}, status=405)
    if not has_perm(request.user, 'survey', 'view'):
        return JsonResponse({'ok': False, 'error': 'ليس لديك صلاحية'}, status=403)
    try:
        student_pk = int(request.POST.get('student', ''))
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'error': 'طالب غير صالح'}, status=400)
    category = (request.POST.get('category') or '').strip()
    note = (request.POST.get('note') or '').strip()
    if len(note) > 2000:
        return JsonResponse({'ok': False, 'error': 'الملاحظة طويلة جداً (الحد 2000 حرف)'}, status=400)
    valid_labels = {r['label'] for r in survey_followup_group_rows(build_survey_stats_data())}
    if category not in valid_labels:
        return JsonResponse({'ok': False, 'error': 'فئة غير معروفة'}, status=400)
    student = get_object_or_404(Student, pk=student_pk)
    if not StudentSurvey.objects.filter(student=student).exists():
        return JsonResponse({'ok': False, 'error': 'لا يوجد مسح لهذا الطالب'}, status=400)
    from django.db import DatabaseError
    try:
        fu, _ = SurveyFieldFollowUp.objects.update_or_create(
            student=student, category=category,
            defaults={'note': note, 'updated_by': request.user},
        )
    except DatabaseError:
        logging.getLogger(__name__).exception('survey follow-up save failed')
        return JsonResponse({'ok': False, 'error': 'تعذر الحفظ في قاعدة البيانات (قد تحتاج الترحيلة 0087)'}, status=500)
    return JsonResponse({
        'ok': True,
        'by': request.user.get_full_name() or request.user.username,
        'at': timezone.localtime(fu.updated_at).strftime('%Y/%m/%d %H:%M'),
    })


@login_required
def survey_detail(request, student_id):
    if not has_perm(request.user, 'survey', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    student = get_object_or_404(Student, id=student_id)
    survey = StudentSurvey.objects.filter(student=student).first()
    return render(request, 'school/survey_detail.html', {
        'student': student,
        'survey': survey,
        'today': date.today(),
    })


def current_teaching_year():
    today = date.today()
    y = today.year
    return f'{y}/{y + 1}' if today.month >= 9 else f'{y - 1}/{y}'


@login_required
def guardians_report(request):
    if not has_perm(request.user, 'guardians', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    info = SchoolInfo.objects.first()
    class_rows = []
    for i, cls in enumerate(Class.objects.all().order_by('name'), start=1):
        class_rows.append({
            'num': i,
            'name': cls.name,
            'students_count': Student.objects.filter(student_class=cls).count(),
            'guardian': cls.guardian,
        })
    unassigned = Teacher.objects.filter(guardian_class=None).order_by('full_name')
    return render(request, 'school/guardians_report.html', {
        'class_rows': class_rows,
        'unassigned': unassigned,
        'info': info,
        'today': date.today(),
    })


@login_required
def guardian_assign(request):
    if not has_perm(request.user, 'guardians', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    teachers = Teacher.objects.all().select_related('guardian_class').order_by('full_name')
    classes = Class.objects.all().order_by('name')
    if request.method == 'POST' and has_perm(request.user, 'guardians', 'add'):
        for t in teachers:
            cid = request.POST.get(f'guardian_{t.id}', '')
            current = Class.objects.filter(guardian=t).first()
            if cid:
                cls = get_object_or_404(Class, id=cid)
                if current and current.id != cls.id:
                    current.guardian = None
                    current.save()
                cls.guardian = t
                cls.save()
            elif current:
                current.guardian = None
                current.save()
        messages.success(request, 'تم حفظ مربي الصفوف بنجاح')
        return redirect('guardian_assign')
    return render(request, 'school/guardian_assign.html', {
        'teachers': teachers,
        'classes': classes,
    })


def _attendance_register_selection(request):
    """Resolve a guardian teacher without allowing cross-class teacher access."""
    role = request.user.profile.role
    if role == 'admin':
        teachers = Teacher.objects.select_related('guardian_class').filter(
            guardian_class__isnull=False,
        ).order_by('full_name')
        teacher_id = request.GET.get('teacher', '').strip()
        selected_teacher = (
            teachers.filter(pk=int(teacher_id)).first()
            if teacher_id.isdigit() else
            (teachers.first() if not teacher_id else None)
        )
        return teachers, selected_teacher
    if role == 'teacher':
        teacher = getattr(request.user, 'teacher_profile', None)
        guardian_class = getattr(teacher, 'guardian_class', None) if teacher else None
        return (), teacher if guardian_class else None
    return (), None


def _attendance_register_context(request):
    teachers, selected_teacher = _attendance_register_selection(request)
    if not selected_teacher:
        return {
            'teachers': teachers,
            'selected_teacher': None,
            'guardian_class': None,
        }
    guardian_class = selected_teacher.guardian_class
    students = sort_students(Student.objects.filter(student_class=guardian_class))
    start_year = normalize_start_year(request.GET.get('year'))
    row_count = normalize_row_count(request.GET.get('rows'))
    shade_august_raw = request.GET.get('shade_august')
    shade_august_fully = None
    if shade_august_raw in ('0', 'false', 'off'):
        shade_august_fully = False
    elif shade_august_raw in ('1', 'true', 'on'):
        shade_august_fully = True
    months = build_school_year_months(start_year, shade_august_fully=shade_august_fully)
    return {
        'teachers': teachers,
        'selected_teacher': selected_teacher,
        'guardian_class': guardian_class,
        'student_rows': build_student_rows(students[:row_count], row_count),
        'student_count': len(students),
        'students_omitted': max(0, len(students) - row_count),
        'row_count': row_count,
        'row_options': range(MIN_REGISTER_STUDENTS, MAX_REGISTER_STUDENTS + 1),
        # Keep a decimal point in inline CSS even when Django's Arabic locale
        # formats ordinary numbers with a comma.
        'status_row_height': f'{255 / row_count:.3f}',
        # Reserve the monthly footer plus a safe printable bottom margin. Some
        # browser/printer combinations clip the last footer row at the edge.
        'attendance_row_height': f'{228 / row_count:.3f}',
        'annual_row_height': f'{240 / row_count:.3f}',
        'start_year': start_year,
        'academic_year': f'{start_year}/{start_year + 1}',
        'months': months,
        'shade_august': months[0]['shade_all'],
        'first_semester_months': [month for month in months if month['semester'] == 'الأول'],
        'second_semester_months': [month for month in months if month['number'] == 1 or month['semester'] == 'الثاني'],
        'info': SchoolInfo.objects.first(),
    }


@login_required
def attendance_register(request):
    role = request.user.profile.role
    if role not in ('admin', 'teacher'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى دفتر الحضور والغياب')
        return redirect('dashboard')
    context = _attendance_register_context(request)
    if role == 'teacher' and not context['selected_teacher']:
        messages.error(request, 'لا يظهر دفتر الحضور والغياب إلا لمربي الصف')
        return redirect('dashboard')
    return render(request, 'school/attendance_register.html', context)


@login_required
def attendance_register_cover(request):
    role = request.user.profile.role
    if role not in ('admin', 'teacher'):
        messages.error(request, 'ليس لديك صلاحية لطباعة هذا الغلاف')
        return redirect('dashboard')
    context = _attendance_register_context(request)
    if not context['selected_teacher']:
        messages.error(request, 'اختر معلماً مرتبطاً بصف بصفته مربيًا للصف')
        return redirect('attendance_register')
    return render(request, 'school/attendance_register_cover.html', context)


@login_required
def attendance_register_print(request):
    role = request.user.profile.role
    if role not in ('admin', 'teacher'):
        messages.error(request, 'ليس لديك صلاحية لطباعة هذا الدفتر')
        return redirect('dashboard')
    context = _attendance_register_context(request)
    if not context['selected_teacher']:
        messages.error(request, 'اختر معلماً مرتبطاً بصف بصفته مربيًا للصف')
        return redirect('attendance_register')
    return render(request, 'school/attendance_register_print.html', context)


def _grade_register_selection(request):
    """Resolve an administrator-selected teacher or the signed-in teacher."""
    role = request.user.profile.role
    if role == 'admin':
        teachers = Teacher.objects.all().order_by('full_name')
        teacher_id = request.GET.get('teacher', '').strip()
        selected_teacher = (
            teachers.filter(pk=int(teacher_id)).first()
            if teacher_id.isdigit() else
            (teachers.first() if not teacher_id else None)
        )
        return teachers, selected_teacher
    if role == 'teacher':
        return (), getattr(request.user, 'teacher_profile', None)
    return (), None


def _grade_register_context(request):
    teachers, selected_teacher = _grade_register_selection(request)
    if not selected_teacher:
        return {
            'teachers': teachers,
            'selected_teacher': None,
            'assignments': [],
        }

    schedule_assignments = list(
        TeacherScheduleEntry.objects.filter(
            teacher=selected_teacher,
            subject__isnull=False,
            student_class__isnull=False,
        )
        # Clear the model's day/period ordering before DISTINCT. Otherwise
        # SQLite/PostgreSQL may include those ordering columns in the query and
        # repeat the same class-subject pair for every weekly lesson.
        .order_by()
        .values(
            'student_class_id',
            'student_class__name',
            'subject_id',
            'subject__name',
        )
        .distinct()
    )
    prepared = []
    unknown_assignments = []
    for item in schedule_assignments:
        grade = class_grade(item['student_class__name'])
        book_type = grade_book_type(grade)
        assignment = {
            'class_id': item['student_class_id'],
            'class_name': item['student_class__name'],
            'subject_id': item['subject_id'],
            'subject_name': item['subject__name'],
            'grade': grade,
            'book_type': book_type,
        }
        if book_type:
            assignment['grade_label'] = grade_label(grade, assignment['class_name'])
            prepared.append(assignment)
        else:
            unknown_assignments.append(assignment)

    prepared.sort(key=lambda item: (
        item['grade'],
        arabic_sort_key(item['class_name']),
        arabic_sort_key(item['subject_name']),
    ))
    available_types = {item['book_type'] for item in prepared}
    selected_type = normalize_book_type(request.GET.get('book_type'), available_types)
    row_count = normalize_grade_row_count(request.GET.get('rows'))
    class_ids = {item['class_id'] for item in prepared}
    students_by_class = {
        class_id: sort_students(Student.objects.filter(student_class_id=class_id))
        for class_id in class_ids
    }
    assignments = []
    for item in prepared:
        if item['book_type'] != selected_type:
            continue
        students = students_by_class[item['class_id']]
        assignments.append({
            **item,
            'student_count': len(students),
            'students_omitted': max(0, len(students) - row_count),
            'student_rows': build_grade_student_rows(students[:row_count], row_count),
        })

    classes_taught = []
    seen_class_ids = set()
    for item in prepared:
        if item['class_id'] not in seen_class_ids:
            seen_class_ids.add(item['class_id'])
            classes_taught.append(item['class_name'])

    start_year = normalize_start_year(request.GET.get('year'))
    row_heights = grade_register_row_heights(row_count)
    return {
        'teachers': teachers,
        'selected_teacher': selected_teacher,
        'assignments': assignments,
        'all_assignments': prepared,
        'unknown_assignments': unknown_assignments,
        'available_types': available_types,
        'book_type': selected_type,
        'book_type_label': BOOK_TYPE_LABELS[selected_type],
        'book_type_options': BOOK_TYPE_LABELS.items(),
        'classes_taught': classes_taught,
        'row_count': row_count,
        'row_options': range(MIN_GRADE_REGISTER_ROWS, MAX_GRADE_REGISTER_ROWS + 1),
        'page_count': len(assignments) * 2,
        'start_year': start_year,
        'academic_year': f'{start_year}/{start_year + 1}',
        # A slightly smaller body is reserved for the wider upper-basic header.
        'stage_row_height': f"{row_heights['stage']:.3f}",
        'upper_row_height': f"{row_heights['upper']:.3f}",
        'info': SchoolInfo.objects.first(),
    }


def _grade_register_role_allowed(request):
    return request.user.profile.role in ('admin', 'teacher')


@login_required
def grade_register(request):
    if not _grade_register_role_allowed(request):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى دفتر العلامات')
        return redirect('dashboard')
    context = _grade_register_context(request)
    if request.user.profile.role == 'teacher' and not context['selected_teacher']:
        messages.error(request, 'لا يوجد حساب معلم مرتبط بحسابك')
        return redirect('dashboard')
    return render(request, 'school/grade_register.html', context)


@login_required
def grade_register_cover(request):
    if not _grade_register_role_allowed(request):
        messages.error(request, 'ليس لديك صلاحية لطباعة غلاف دفتر العلامات')
        return redirect('dashboard')
    context = _grade_register_context(request)
    if not context['selected_teacher'] or not context['classes_taught']:
        messages.error(request, 'لا توجد صفوف مرتبطة بهذا المعلم في الجدول اليومي')
        return redirect('grade_register')
    return render(request, 'school/grade_register_cover.html', context)


@login_required
def grade_register_print(request):
    if not _grade_register_role_allowed(request):
        messages.error(request, 'ليس لديك صلاحية لطباعة دفتر العلامات')
        return redirect('dashboard')
    context = _grade_register_context(request)
    if not context['selected_teacher'] or not context['assignments']:
        messages.error(request, 'لا توجد صفوف ومباحث من النوع المحدد في الجدول اليومي لهذا المعلم')
        return redirect('grade_register')
    return render(request, 'school/grade_register_print.html', context)


@login_required
def grade_register_detailed_print(request):
    if not _grade_register_role_allowed(request):
        messages.error(request, 'ليس لديك صلاحية لطباعة دفتر العلامات')
        return redirect('dashboard')
    context = _grade_register_context(request)
    if context.get('book_type') != 'upper' or not context.get('assignments'):
        messages.error(request, 'هذا التصميم متاح لصفوف المرحلة الأساسية العليا فقط')
        return redirect('grade_register')
    context['semesters'] = ((1, 'الأول'), (2, 'الثاني'))
    return render(request, 'school/grade_register_detailed_print.html', context)


def manifest_view(request):
    info = SchoolInfo.objects.first()
    return JsonResponse({
        'name': info.name_ar if info else 'النظام المدرسي',
        'short_name': 'النظام المدرسي',
        'id': '/dashboard/',
        'start_url': '/dashboard/',
        'scope': '/',
        'display': 'standalone',
        'dir': 'rtl',
        'lang': 'ar',
        'background_color': '#0A4733',
        'theme_color': '#0A4733',
        'icons': [
            {'src': '/static/pwa/icon-192.png', 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any maskable'},
            {'src': '/static/pwa/icon-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any maskable'},
        ],
    })


# ─── Notifications ─────────────────────────────────────────────────────────────

@login_required
def notification_list(request):
    notifications = Notification.objects.filter(user=request.user).exclude(link__startswith='/messages/')
    show_all = request.GET.get('show') == 'all'
    if not show_all:
        notifications = notifications.filter(is_read=False)
    return render(request, 'school/notification_list.html', {
        'notifications': notifications[:200],
        'show_all': show_all,
    })


@login_required
def notification_read(request, notification_id):
    notification = get_object_or_404(Notification, id=notification_id, user=request.user)
    notification.is_read = True
    notification.save()
    if notification.link:
        link = notification.link
        if link.startswith('/messages/'):
            match = re.match(r'^/messages/(\d+)/', link)
            if not match or not Message.objects.filter(id=int(match.group(1))).exists():
                notification.delete()
                messages.error(request, 'هذه الرسالة لم تعد موجودة')
                return redirect('notification_list')
        if link.startswith('/notifications/?b='):
            return redirect(reverse('notification_list') + '?show=all')
        return redirect(link)
    return redirect('notification_list')


@login_required
def login_report(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')

    q = request.GET.get('q', '').strip()
    student_accounts = Student.objects.select_related('user', 'student_class').annotate(
        login_count=Count('user__login_events'),
        last_recorded_login=Max('user__login_events__logged_at'),
    )
    teacher_accounts = Teacher.objects.select_related('user').annotate(
        login_count=Count('user__login_events'),
        last_recorded_login=Max('user__login_events__logged_at'),
    )

    top_student = student_accounts.filter(login_count__gt=0).order_by('-login_count', 'full_name').first()
    top_teacher = teacher_accounts.filter(login_count__gt=0).order_by('-login_count', 'full_name').first()

    if q:
        student_accounts = student_accounts.filter(
            Q(full_name__icontains=q) | Q(student_id__icontains=q) | Q(user__username__icontains=q)
        )
        teacher_accounts = teacher_accounts.filter(
            Q(full_name__icontains=q) | Q(id_number__icontains=q) | Q(user__username__icontains=q)
        )

    student_accounts = student_accounts.order_by('-login_count', 'full_name')
    teacher_accounts = teacher_accounts.order_by('-login_count', 'full_name')
    today = timezone.localdate()

    return render(request, 'school/login_report.html', {
        'q': q,
        'students': student_accounts,
        'teachers': teacher_accounts,
        'student_result_count': student_accounts.count(),
        'teacher_result_count': teacher_accounts.count(),
        'total_students': Student.objects.count(),
        'total_teachers': Teacher.objects.count(),
        'total_logins': LoginEvent.objects.count(),
        'today_logins': LoginEvent.objects.filter(logged_at__date=today).count(),
        'active_students': LoginEvent.objects.filter(role='student').values('user_id').distinct().count(),
        'active_teachers': LoginEvent.objects.filter(role='teacher').values('user_id').distinct().count(),
        'top_student': top_student,
        'top_teacher': top_teacher,
    })


@login_required
def login_report_detail(request, user_id):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')

    account = get_object_or_404(User, id=user_id)
    student = Student.objects.filter(user=account).select_related('student_class').first()
    teacher = Teacher.objects.filter(user=account).first()
    if not student and not teacher:
        messages.error(request, 'هذا الحساب لا يعود إلى طالب أو معلم')
        return redirect('login_report')

    events = LoginEvent.objects.filter(user=account)
    paginator = Paginator(events, 50)
    page_obj = paginator.get_page(request.GET.get('page'))
    person = student or teacher
    identity = student.student_id if student else teacher.id_number

    return render(request, 'school/login_report_detail.html', {
        'account': account,
        'person': person,
        'identity': identity,
        'account_type': 'طالب' if student else 'معلم',
        'student': student,
        'teacher': teacher,
        'page_obj': page_obj,
        'login_count': events.count(),
        'first_login': events.order_by('logged_at').first(),
        'last_login_event': events.first(),
        'today_count': events.filter(logged_at__date=timezone.localdate()).count(),
    })


# ─── Inspection Visits (Principal) ─────────────────────────────────────────────

@login_required
def inspection_visit_list(request):
    if not has_perm(request.user, 'inspection_visits', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    if request.method == 'POST' and not has_perm(request.user, 'inspection_visits', 'add'):
        messages.error(request, 'ليس لديك صلاحية لإضافة زيارة إشرافية')
        return redirect('inspection_visit_list')
    scoped_teacher = current_teacher_scope(request.user)
    teachers = Teacher.objects.all().order_by('full_name')
    if scoped_teacher:
        teachers = teachers.filter(id=scoped_teacher.id)
    selected_teacher = None
    scheduled_visit = None
    visits = InspectionVisit.objects.none()
    teacher_id = str(scoped_teacher.id) if scoped_teacher else request.GET.get('teacher_id', '')
    if teacher_id:
        selected_teacher = get_object_or_404(Teacher, id=teacher_id)
        visits = InspectionVisit.objects.filter(teacher=selected_teacher).order_by('-visit_date')
        program_id = request.GET.get('program_id', '')
        if program_id:
            scheduled_visit = VisitProgram.objects.filter(
                id=program_id,
                teacher=selected_teacher,
            ).first()
    if request.method == 'POST':
        teacher_id = str(scoped_teacher.id) if scoped_teacher else request.POST.get('teacher_id')
        selected_teacher = get_object_or_404(Teacher, id=teacher_id) if teacher_id else None
        if selected_teacher:
            visit = InspectionVisit.objects.create(
                teacher=selected_teacher,
                visit_date=request.POST.get('visit_date') or date.today(),
                visit_number=request.POST.get('visit_number', ''),
                subject_area=request.POST.get('subject_area', ''),
                lesson_topic=request.POST.get('lesson_topic', ''),
                class_name=request.POST.get('class_name', ''),
                section=request.POST.get('section', ''),
                content_teaching=request.POST.get('content_teaching', ''),
                teaching_strategies=request.POST.get('teaching_strategies', ''),
                evaluation_strategies=request.POST.get('evaluation_strategies', ''),
                other_matters=request.POST.get('other_matters', ''),
                plans_followup=request.POST.get('plans_followup', ''),
                attendance_followup=request.POST.get('attendance_followup', ''),
                committees_followup=request.POST.get('committees_followup', ''),
                violence_policy=request.POST.get('violence_policy', ''),
                recommendations=request.POST.get('recommendations', ''),
                principal_sign_date=request.POST.get('principal_sign_date') or date.today(),
                teacher_receipt_date=request.POST.get('teacher_receipt_date') or date.today(),
                created_by=request.user,
            )
            if selected_teacher.user:
                Notification.objects.create(
                    user=selected_teacher.user,
                    title='زيارة إشرافية جديدة',
                    message=f'تم تسجيل زيارة إشرافية بتاريخ {visit.visit_date}',
                    link=f'/inspection-visits/{visit.id}/report/',
                )
            messages.success(request, 'تم إضافة الزيارة الإشرافية بنجاح')
            return redirect(f'{request.path}?teacher_id={teacher_id}')
        messages.error(request, 'الرجاء اختيار معلم')
    return render(request, 'school/inspection_visit_list.html', {
        'teachers': teachers,
        'selected_teacher': selected_teacher,
        'scheduled_visit': scheduled_visit,
        'visits': visits,
        'today': date.today(),
    })


@login_required
def inspection_visit_report(request, visit_id):
    visit = get_object_or_404(InspectionVisit.objects.select_related('teacher__user'), id=visit_id)
    teacher = current_teacher_scope(request.user)
    if teacher and visit.teacher_id != teacher.id:
        messages.error(request, 'هذا التقرير لا يخص حسابك')
        return redirect('dashboard')
    can_view_own_report = teacher is not None and visit.teacher_id == teacher.id
    if not has_perm(request.user, 'inspection_visits', 'view') and not can_view_own_report:
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    info = SchoolInfo.objects.first()
    return render(request, 'school/inspection_visit_report.html', {
        'visit': visit,
        'info': info,
    })


@login_required
def inspection_visits_all_report(request):
    if not has_perm(request.user, 'inspection_visits', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    visits = InspectionVisit.objects.all().select_related('teacher').order_by('-visit_date')
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher:
        visits = visits.filter(teacher=scoped_teacher)
    info = SchoolInfo.objects.first()
    return render(request, 'school/inspection_visits_all_report.html', {
        'visits': visits,
        'info': info,
    })


# ─── Backup / Restore ─────────────────────────────────────────────────────────

@login_required
def backup_data(request):
    """نسخ احتياطي لكل البيانات (JSON) أو استعادتها — للمدير فقط."""
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    import tempfile
    from django.core.management import call_command

    EXCLUDED = ['contenttypes', 'sessions', 'admin']

    if request.method == 'POST':
        restore_file = request.FILES.get('backup_file')
        if not restore_file or not restore_file.name.endswith('.json'):
            messages.error(request, 'يرجى اختيار ملف JSON صالح')
            return redirect('backup_data')
        tmp = tempfile.NamedTemporaryFile(suffix='.json', delete=False, dir='/tmp' if os.getenv('VERCEL') else None)
        try:
            tmp.write(restore_file.read())
            tmp.close()
            call_command('loaddata', tmp.name, verbosity=0)
            messages.success(request, 'تمت استعادة النسخة الاحتياطية بنجاح')
        except Exception as e:
            messages.error(request, f'فشلت الاستعادة: {e}')
        finally:
            if os.path.exists(tmp.name):
                os.remove(tmp.name)
        return redirect('backup_data')

    if request.GET.get('download') != '1':
        return render(request, 'school/backup_data.html')

    out = io.StringIO()
    call_command('dumpdata', 'school', 'auth', exclude=EXCLUDED, stdout=out, verbosity=0)
    filename = f'backup_{date.today().strftime("%Y%m%d")}.json'
    response = HttpResponse(out.getvalue(), content_type='application/json')
    response['Content-Disposition'] = f'attachment; filename={filename}'
    return response


# ─── Reset / Flush Data ───────────────────────────────────────────────────────

CLEARABLE_TABLES = [
    ('leaves', 'أذونات المغادرة', StudentLeave, ['student']),
    ('notes', 'ملاحظات الطلاب', Note, ['student']),
    ('lateness', 'تأخيرات الطلاب', StudentLateness, ['student']),
    ('absence', 'غياب الطلاب', StudentAbsence, ['student']),
    ('levels', 'مستويات الطلاب', StudentLevel, ['student']),
    ('survey', 'المسوح الصحية والاجتماعية', StudentSurvey, ['student']),
    ('visits', 'زيارات المشرفين', SupervisorVisit, ['teacher']),
    ('inspection_visits', 'الزيارات الإشرافية', InspectionVisit, ['teacher']),
    ('visit_program', 'برنامج الزيارات', VisitProgram, ['teacher']),
    ('meetings', 'اجتماعات المعلمين', Meeting, ['teacher']),
    ('exams', 'تحليل الامتحانات', ExamAnalysis, []),
    ('messages', 'الرسائل', Message, []),
    ('announcements', 'الإعلانات', Announcement, []),
    ('agenda', 'الأجندة', Agenda, []),
    ('schedule', 'الجدول اليومي للمعلمين', TeacherScheduleEntry, []),
    ('notifications', 'الإشعارات', Notification, []),
    ('certificates', 'شهادات التقدير', Certificate, []),
    ('nominations', 'ترشيحات المتفوقين', Nomination, []),
    ('teacher_notes', 'ملاحظات المعلمين', TeacherNote, []),
    ('social_committee', 'اللجنة الاجتماعية (المدفوعات والمشتريات)', SocialCommitteePayment, []),
    ('lesson_links', 'روابط الدروس', LessonLink, []),
    ('whatsapp_groups', 'روابط واتساب الصفوف', WhatsAppGroup, []),
    ('incoming', 'سجل الوارد', IncomingLetter, ['created_by']),
    ('outgoing', 'سجل الصادر', OutgoingLetter, ['created_by']),
    ('teacher_followups', 'متابعة المعلمين', TeacherFollowup, ['teacher']),
    ('reciprocal_visits', 'الزيارات التبادلية', ReciprocalVisit, ['teacher']),
    ('external_school_visits', 'الزيارات إلى مدارس أخرى', ExternalSchoolVisit, ['teacher']),
    ('no_objections', 'لا مانع', NoObjection, ['created_by']),
    ('warnings', 'إنذارات الطلاب', StudentWarning, ['student']),
    ('summons', 'استدعاءات أولياء الأمور', GuardianSummons, ['student']),
    ('student_assistant_logs', 'سجل محادثات مساعد الطلاب', StudentAssistantLog, ['student']),
    ('curriculum_conversations', 'محادثات مساعد المنهاج', CurriculumConversation, ['student']),
]


def get_clearable_tables():
    """Central registry for every feature that offers independent year-start clearing.

    Project rule: every new feature that stores operational records must be
    registered here and covered by a reset-safety test before release.
    """
    from open_learning.models import SchoolRadioEntry
    return [
        *CLEARABLE_TABLES,
        ('school_radio', 'ملف الإذاعة المدرسية وصورها', SchoolRadioEntry, []),
        ('exam_writer', 'الاختبارات المكتوبة والأسئلة المحفوظة', ExamPaper, []),
    ]

DEPENDENT_MODELS = {
    'students': [Note, StudentLeave, StudentLateness, StudentAbsence, StudentLevel, StudentSurvey, LoginCounter, StudentWarning, GuardianSummons, StudentAssistantLog, CurriculumConversation],
    'teachers': [TeacherNote, Meeting, SupervisorVisit, InspectionVisit, VisitProgram, TeacherScheduleEntry, TeacherFollowup, ReciprocalVisit, ExternalSchoolVisit],
    'classes': [Student, TeacherScheduleEntry, WhatsAppGroup],
    'subjects': [TeacherScheduleEntry],
}


@login_required
def reset_data(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        clearable_tables = get_clearable_tables()
        action = request.POST.get('action', '')
        confirm = request.POST.get('confirm', '')
        if confirm != 'YES':
            messages.error(request, 'يرجى كتابة YES للتأكيد')
            return redirect('reset_data')
        if action == 'flush_one':
            key = request.POST.get('key', '')
            for k, label, model, deps in clearable_tables:
                if k == key:
                    if key == 'social_committee':
                        with transaction.atomic():
                            payment_count = SocialCommitteePayment.objects.count()
                            expense_count = SocialCommitteeExpense.objects.count()
                            SocialCommitteePayment.objects.all().delete()
                            SocialCommitteeExpense.objects.all().delete()
                            log_action(request.user, 'تفريغ بيانات', f'اللجنة الاجتماعية: {payment_count} مدفوعات، {expense_count} مشتريات')
                        messages.success(request, 'تم تفريغ مدفوعات ومشتريات اللجنة الاجتماعية')
                        return redirect('reset_data')
                    if key == 'exam_writer':
                        with transaction.atomic():
                            paper_count = ExamPaper.objects.count()
                            ExamPaper.objects.all().delete()
                            log_action(request.user, 'حذف عام للاختبارات المكتوبة', f'حذف {paper_count} اختبارًا محفوظًا')
                        messages.success(request, f'تم حذف جميع الاختبارات المكتوبة ({paper_count} اختبار).')
                        return redirect('reset_data')
                    if key == 'school_radio':
                        from open_learning.radio_maintenance import (
                            SchoolRadioMaintenanceError,
                            clear_school_radio_records,
                        )
                        try:
                            result = clear_school_radio_records()
                        except SchoolRadioMaintenanceError as exc:
                            messages.error(request, str(exc))
                            return redirect('reset_data')
                        details = (
                            f"{label}: {result['entry_count']} إذاعة، "
                            f"{result['file_count']} ملف"
                        )
                        log_action(request.user, 'تفريغ بيانات', details)
                        messages.success(
                            request,
                            f"تم تفريغ ملف الإذاعة المدرسية: {result['entry_count']} إذاعة "
                            f"و{result['file_count']} ملف.",
                        )
                        return redirect('reset_data')
                    log_action(request.user, 'تفريغ بيانات', label)
                    model.objects.all().delete()
                    messages.success(request, f'تم تفريغ: {label}')
                    return redirect('reset_data')
            messages.error(request, 'قسم غير معروف')
            return redirect('reset_data')
        if action == 'flush_related':
            key = request.POST.get('key', '')
            if key == 'students':
                log_action(request.user, 'تفريغ الطلاب', 'حذف جميع الطلاب وجميع بياناتهم المرتبطة')
                for m in DEPENDENT_MODELS['students']:
                    m.objects.all().delete()
                Student.objects.all().delete()
                User.objects.filter(profile__role='student').delete()
                messages.success(request, 'تم تفريغ الطلاب وجميع بياناتهم المرتبطة')
            elif key == 'teachers':
                log_action(request.user, 'تفريغ المعلمين', 'حذف جميع المعلمين وجميع بياناتهم المرتبطة')
                for m in DEPENDENT_MODELS['teachers']:
                    m.objects.all().delete()
                Teacher.objects.all().delete()
                User.objects.filter(profile__role='teacher').delete()
                messages.success(request, 'تم تفريغ المعلمين وجميع بياناتهم المرتبطة')
            elif key == 'classes':
                log_action(request.user, 'تفريغ الصفوف', 'حذف جميع الصفوف وجميع بياناتهم المرتبطة')
                for m in DEPENDENT_MODELS['classes']:
                    m.objects.all().delete()
                Class.objects.all().delete()
                messages.success(request, 'تم تفريغ الصفوف وجميع بياناتهم المرتبطة')
            elif key == 'subjects':
                log_action(request.user, 'تفريغ المواد', 'حذف جميع المواد وجميع بياناتهم المرتبطة')
                for m in DEPENDENT_MODELS['subjects']:
                    m.objects.all().delete()
                Subject.objects.all().delete()
                messages.success(request, 'تم تفريغ المواد وجميع بياناتهم المرتبطة')
            return redirect('reset_data')
    counts = [
        {'key': k, 'label': label, 'count': model.objects.count()}
        for k, label, model, deps in get_clearable_tables()
    ]
    from open_learning.models import SchoolRadioFile
    for item in counts:
        if item['key'] == 'school_radio':
            item['detail'] = f"{SchoolRadioFile.objects.count()} صورة/ملف محفوظ في Google Drive"
            break
    for item in counts:
        if item['key'] == 'social_committee':
            expense_count = SocialCommitteeExpense.objects.count()
            item['count'] += expense_count
            item['detail'] = f"{SocialCommitteePayment.objects.count()} مدفوعات، {expense_count} مشتريات"
            break
    return render(request, 'school/reset_data.html', {
        'counts': counts,
        'full_groups': [('students', 'الطلاب'), ('teachers', 'المعلمون'), ('classes', 'الصفوف'), ('subjects', 'المواد')],
    })


# ─── WhatsApp Group Links (روابط واتساب الصفوف) ──────────────────────────────

@login_required
def whatsapp_groups(request):
    if not has_perm(request.user, 'settings', 'whatsapp'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        class_id = request.POST.get('class_id', '')
        link = request.POST.get('link', '').strip()
        if not class_id or not link:
            messages.error(request, 'اختر الصف وأدخل رابط واتساب')
        else:
            cls = get_object_or_404(Class, id=class_id)
            WhatsAppGroup.objects.create(student_class=cls, link=link)
            messages.success(request, 'تم إضافة رابط واتساب بنجاح')
        return redirect('whatsapp_groups')
    groups = WhatsAppGroup.objects.select_related('student_class').all()
    classes = Class.objects.all().order_by('name')
    return render(request, 'school/whatsapp_groups.html', {
        'groups': groups,
        'classes': classes,
    })


@login_required
def whatsapp_group_delete(request, group_id):
    if not has_perm(request.user, 'settings', 'whatsapp'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    group = get_object_or_404(WhatsAppGroup, id=group_id)
    group.delete()
    messages.success(request, 'تم حذف رابط واتساب')
    return redirect('whatsapp_groups')


# ─── Secretary: Incoming (سجل الوارد) ────────────────────────────────────────

def current_academic_year():
    today = date.today()
    if today.month >= 8:
        return f'{today.year}/{today.year + 1}'
    return f'{today.year - 1}/{today.year}'


@login_required
def incoming_list(request):
    if not has_perm(request.user, 'incoming', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    year = request.GET.get('year', '').strip()
    if not year:
        year = current_academic_year()
    if request.method == 'POST' and has_perm(request.user, 'incoming', 'add'):
        number = request.POST.get('number', '').strip()
        if not number:
            messages.error(request, 'رقم الوارد مطلوب')
        else:
            IncomingLetter.objects.create(
                academic_year=request.POST.get('academic_year', '').strip() or year,
                number=number,
                date=request.POST.get('date', '') or date.today(),
                letter_type=request.POST.get('letter_type', '').strip(),
                source_entity=request.POST.get('source_entity', '').strip(),
                attachments=request.POST.get('attachments', '').strip(),
                subject=request.POST.get('subject', '').strip(),
                file_number=request.POST.get('file_number', '').strip(),
                created_by=request.user,
            )
            messages.success(request, 'تم إضافة الوارد بنجاح')
        return redirect(f'{reverse("incoming_list")}?year={year}')
    letters = IncomingLetter.objects.filter(academic_year=year).order_by('date', 'number')
    years = list(IncomingLetter.objects.values_list('academic_year', flat=True).distinct())
    if year not in years:
        years.append(year)
    years.sort(reverse=True)
    return render(request, 'school/incoming_list.html', {
        'letters': letters,
        'year': year,
        'years': years,
        'today': date.today(),
    })


@login_required
def incoming_delete(request, letter_id):
    if not has_perm(request.user, 'incoming', 'delete'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    letter = get_object_or_404(IncomingLetter, id=letter_id)
    year = letter.academic_year
    letter.delete()
    messages.success(request, 'تم حذف الوارد')
    return redirect(f'{reverse("incoming_list")}?year={year}')


# ─── Secretary: Outgoing (سجل الصادر) ────────────────────────────────────────

@login_required
def outgoing_list(request):
    if not has_perm(request.user, 'outgoing', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    if request.method == 'POST' and has_perm(request.user, 'outgoing', 'add'):
        book_number = request.POST.get('book_number', '').strip()
        if not book_number:
            messages.error(request, 'رقم الكتاب مطلوب')
        else:
            OutgoingLetter.objects.create(
                book_number=book_number,
                book_date=request.POST.get('book_date', '') or date.today(),
                department=request.POST.get('department', '').strip(),
                subject=request.POST.get('subject', '').strip(),
                issuing_entity=request.POST.get('issuing_entity', '').strip(),
                created_by=request.user,
            )
            messages.success(request, 'تم إضافة الصادر بنجاح')
        return redirect('outgoing_list')
    letters = OutgoingLetter.objects.all().order_by('book_date', 'book_number')
    return render(request, 'school/outgoing_list.html', {
        'letters': letters,
        'today': date.today(),
    })


@login_required
def outgoing_delete(request, letter_id):
    if not has_perm(request.user, 'outgoing', 'delete'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    letter = get_object_or_404(OutgoingLetter, id=letter_id)
    letter.delete()
    messages.success(request, 'تم حذف الصادر')
    return redirect('outgoing_list')


# ─── Teacher Monthly Follow-up (متابعة المعلمين) ─────────────────────────────

MONTHS_AR = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']


def parse_month(value):
    """يقبل 'YYYY-MM' ويرجع (year, month) أو الشهر الحالي إذا لم يكن صالحاً."""
    try:
        if value and '-' in value:
            y, m = value.split('-')
            y, m = int(y), int(m)
            if 1 <= m <= 12:
                return y, m
    except (ValueError, TypeError):
        pass
    today = date.today()
    return today.year, today.month


def month_label(year, month):
    return f'{MONTHS_AR[month - 1]} {year}'


@login_required
def teacher_followups(request):
    if not has_perm(request.user, 'teacher_followup', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    if request.method == 'POST' and not has_perm(request.user, 'teacher_followup', 'add'):
        messages.error(request, 'ليس لديك صلاحية لإضافة متابعة')
        return redirect('teacher_followups')
    scoped_teacher = current_teacher_scope(request.user)
    if request.method == 'POST':
        teacher_id = str(scoped_teacher.id) if scoped_teacher else request.POST.get('teacher_id', '')
        teacher = get_object_or_404(Teacher, id=teacher_id) if teacher_id else None
        if not teacher:
            messages.error(request, 'اختر معلماً')
        else:
            TeacherFollowup.objects.create(
                teacher=teacher,
                follow_date=request.POST.get('follow_date', '') or date.today(),
                prep_done='prep_done' in request.POST,
                prep_notes=request.POST.get('prep_notes', '').strip(),
                marks_done='marks_done' in request.POST,
                marks_notes=request.POST.get('marks_notes', '').strip(),
                follow_done='follow_done' in request.POST,
                follow_notes=request.POST.get('follow_notes', '').strip(),
                plans_done='plans_done' in request.POST,
                plans_notes=request.POST.get('plans_notes', '').strip(),
                absence_done='absence_done' in request.POST,
                absence_notes=request.POST.get('absence_notes', '').strip(),
                general_notes=request.POST.get('general_notes', '').strip(),
                created_by=request.user,
            )
            messages.success(request, 'تم تسجيل متابعة المعلم بنجاح')
        return redirect('teacher_followups')
    month = request.GET.get('month', '')
    is_all = month == 'all'
    if is_all:
        followups = TeacherFollowup.objects.select_related('teacher', 'created_by').order_by('teacher__full_name', '-follow_date')
        year, mon, month_value, month_label_text = None, None, 'all', 'جميع الشهور'
    else:
        year, mon = parse_month(month)
        followups = TeacherFollowup.objects.filter(follow_date__year=year, follow_date__month=mon).select_related('teacher', 'created_by').order_by('teacher__full_name', '-follow_date')
        month_value, month_label_text = f'{year}-{mon:02d}', month_label(year, mon)
    teachers = Teacher.objects.all().order_by('full_name')
    if scoped_teacher:
        followups = followups.filter(teacher=scoped_teacher)
        teachers = teachers.filter(id=scoped_teacher.id)
    return render(request, 'school/teacher_followups.html', {
        'followups': followups,
        'teachers': teachers,
        'today': date.today(),
        'year': year,
        'mon': mon,
        'month_value': month_value,
        'month_label': month_label_text,
        'is_all': is_all,
        'months_ar': MONTHS_AR,
    })


@login_required
def teacher_followup_delete(request, followup_id):
    if not has_perm(request.user, 'teacher_followup', 'delete'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    followups = TeacherFollowup.objects.all()
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher:
        followups = followups.filter(teacher=scoped_teacher)
    f = get_object_or_404(followups, id=followup_id)
    f.delete()
    messages.success(request, 'تم حذف متابعة المعلم')
    return redirect('teacher_followups')


@login_required
def teacher_followup_report(request):
    if not has_perm(request.user, 'teacher_followup', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    month = request.GET.get('month', '')
    is_all = month == 'all'
    if is_all:
        followups = TeacherFollowup.objects.select_related('teacher').order_by('teacher__full_name', '-follow_date')
        year, mon, month_value, month_label_text = None, None, 'all', 'جميع الشهور'
    else:
        year, mon = parse_month(month)
        followups = TeacherFollowup.objects.filter(follow_date__year=year, follow_date__month=mon).select_related('teacher').order_by('teacher__full_name', '-follow_date')
        month_value, month_label_text = f'{year}-{mon:02d}', month_label(year, mon)
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher:
        followups = followups.filter(teacher=scoped_teacher)
    info = SchoolInfo.objects.first()
    return render(request, 'school/teacher_followup_report.html', {
        'followups': followups,
        'year': year,
        'mon': mon,
        'month_value': month_value,
        'month_label': month_label_text,
        'is_all': is_all,
        'info': info,
    })


@login_required
def teacher_followup_missing(request):
    if not has_perm(request.user, 'teacher_followup', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    month = request.GET.get('month', '')
    is_all = month == 'all'
    if is_all:
        followed_ids = TeacherFollowup.objects.values_list('teacher_id', flat=True)
        year, mon, month_value, month_label_text = None, None, 'all', 'جميع الشهور'
    else:
        year, mon = parse_month(month)
        followed_ids = TeacherFollowup.objects.filter(follow_date__year=year, follow_date__month=mon).values_list('teacher_id', flat=True)
        month_value, month_label_text = f'{year}-{mon:02d}', month_label(year, mon)
    missing = Teacher.objects.exclude(id__in=followed_ids).order_by('full_name')
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher:
        missing = missing.filter(id=scoped_teacher.id)
    info = SchoolInfo.objects.first()
    return render(request, 'school/teacher_followup_missing.html', {
        'missing': missing,
        'year': year,
        'mon': mon,
        'month_value': month_value,
        'month_label': month_label_text,
        'is_all': is_all,
        'total_teachers': 1 if scoped_teacher else Teacher.objects.count(),
        'info': info,
    })


@login_required
def reciprocal_visit_list(request):
    if not has_perm(request.user, 'reciprocal_visits', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    if request.method == 'POST' and not has_perm(request.user, 'reciprocal_visits', 'add'):
        messages.error(request, 'ليس لديك صلاحية لإضافة زيارة تبادلية')
        return redirect('reciprocal_visit_list')
    scoped_teacher = current_teacher_scope(request.user)
    if request.method == 'POST':
        visitor_id = str(scoped_teacher.id) if scoped_teacher else request.POST.get('visitor_id', '')
        host_id = request.POST.get('host_id', '')
        visitor = get_object_or_404(Teacher, id=visitor_id) if visitor_id else None
        host = get_object_or_404(Teacher, id=host_id) if host_id else None
        if not visitor or not host:
            messages.error(request, 'اختر المعلم الزائر والمعلم المزار')
        elif visitor == host:
            messages.error(request, 'يجب أن يختلف الزائر عن المزار')
        else:
            period = int(request.POST.get('period', 1) or 1)
            class_id = request.POST.get('class_id', '')
            student_class = get_object_or_404(Class, id=class_id) if class_id else None
            ReciprocalVisit.objects.create(
                visitor=visitor,
                host=host,
                visit_date=request.POST.get('visit_date', '') or date.today(),
                student_class=student_class,
                period=period,
                created_by=request.user,
            )
            messages.success(request, 'تم تسجيل الزيارة التبادلية بنجاح')
        return redirect('reciprocal_visit_list')
    visits = ReciprocalVisit.objects.select_related('visitor', 'host', 'student_class').order_by('-visit_date', '-created_at')
    teachers = Teacher.objects.all().order_by('full_name')
    if scoped_teacher:
        visits = visits.filter(Q(visitor=scoped_teacher) | Q(host=scoped_teacher))
    classes = Class.objects.all().order_by('name')
    info = SchoolInfo.objects.first()
    external_visits = ExternalSchoolVisit.objects.select_related('visitor').order_by('-visit_date', '-created_at')
    if scoped_teacher:
        external_visits = external_visits.filter(visitor=scoped_teacher)
    return render(request, 'school/reciprocal_visits.html', {
        'visits': visits,
        'external_visits': external_visits,
        'can_add_external': _can_manage_external_visit(request.user),
        'teachers': teachers,
        'classes': classes,
        'today': date.today(),
        'periods': range(1, 8),
        'info': info,
        'can_add': has_perm(request.user, 'reciprocal_visits', 'add'),
        'can_delete': has_perm(request.user, 'reciprocal_visits', 'delete'),
    })


@login_required
def reciprocal_visit_print(request, visit_id):
    if not has_perm(request.user, 'reciprocal_visits', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    visit = get_object_or_404(ReciprocalVisit.objects.select_related('visitor', 'host', 'student_class'), id=visit_id)
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher and scoped_teacher not in (visit.visitor, visit.host):
        messages.error(request, 'هذه الزيارة لا تخص حسابك')
        return redirect('dashboard')
    info = SchoolInfo.objects.first()
    return render(request, 'school/reciprocal_visit_print.html', {
        'visit': visit,
        'info': info,
        'today': date.today(),
    })


@login_required
def reciprocal_visit_report(request, visit_id):
    if not has_perm(request.user, 'reciprocal_visits', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    visit = get_object_or_404(ReciprocalVisit.objects.select_related('visitor', 'host', 'student_class', 'filled_by'), id=visit_id)
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher and scoped_teacher not in (visit.visitor, visit.host):
        messages.error(request, 'هذه الزيارة لا تخص حسابك')
        return redirect('dashboard')
    info = SchoolInfo.objects.first()
    return render(request, 'school/reciprocal_visit_report.html', {
        'visit': visit,
        'info': info,
        'today': date.today(),
    })


@login_required
def reciprocal_visits_room_report(request):
    if not has_perm(request.user, 'reciprocal_visits', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    pending = ReciprocalVisit.objects.filter(completed=False).select_related('visitor', 'host', 'student_class').order_by('visit_date', '-created_at')
    done = ReciprocalVisit.objects.filter(completed=True).select_related('visitor', 'host', 'student_class').order_by('-visit_date', '-created_at')
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher:
        teacher_filter = Q(visitor=scoped_teacher) | Q(host=scoped_teacher)
        pending = pending.filter(teacher_filter)
        done = done.filter(teacher_filter)
    info = SchoolInfo.objects.first()
    return render(request, 'school/reciprocal_visits_room_report.html', {
        'pending': pending,
        'done': done,
        'info': info,
        'today': date.today(),
    })


@login_required
def reciprocal_visit_feedback(request, visit_id):
    from django.utils.dateparse import parse_date

    if not has_perm(request.user, 'reciprocal_visits', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    visit = get_object_or_404(ReciprocalVisit.objects.select_related('visitor', 'host', 'student_class'), id=visit_id)
    teacher = getattr(request.user, 'teacher_profile', None)
    is_manager = has_perm(request.user, 'reciprocal_visits', 'add')
    if teacher and teacher != visit.visitor:
        messages.error(request, 'هذه الزيارة ليست من زياراتك')
        return redirect('teacher_visits')

    classes = Class.objects.order_by('name')
    if request.method == 'POST' and (teacher == visit.visitor or is_manager):
        visit_date = parse_date(request.POST.get('visit_date', '').strip())
        class_id = request.POST.get('student_class', '').strip()
        subject_topic = request.POST.get('subject_topic', '').strip()
        period_value = request.POST.get('period', '').strip()
        try:
            period = int(period_value)
        except (TypeError, ValueError):
            period = 0

        selected_class = Class.objects.filter(pk=class_id).first() if class_id.isdigit() else None
        if not visit_date:
            messages.error(request, 'يرجى إدخال تاريخ حضور صحيح.')
        elif not selected_class:
            messages.error(request, 'يرجى اختيار الصف من القائمة.')
        elif not subject_topic:
            messages.error(request, 'يرجى إدخال المادة أو موضوع الحصة.')
        elif period < 1:
            messages.error(request, 'رقم الحصة يجب أن يكون 1 أو أكثر.')
        else:
            visit.visit_date = visit_date
            visit.student_class = selected_class
            visit.subject_topic = subject_topic
            visit.period = period
            positive = request.POST.get('positive_points', '').strip()
            development = request.POST.get('development_points', '').strip()
            agreement = request.POST.get('agreement', '').strip()
            visit.positive_points = positive
            visit.development_points = development
            visit.agreement = agreement
            visit.completed = bool(positive or development or agreement)
            visit.filled_by = teacher or visit.filled_by
            visit.save()
            messages.success(request, 'تم حفظ بيانات الحصة وملاحظات الزيارة التبادلية.')
            if teacher:
                return redirect('teacher_visits')
            return redirect('reciprocal_visit_list')
    return render(request, 'school/reciprocal_visit_feedback.html', {
        'visit': visit,
        'classes': classes,
        'is_manager': is_manager,
    })

@login_required
def reciprocal_visit_delete(request, visit_id):
    if not has_perm(request.user, 'reciprocal_visits', 'delete'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    visit = get_object_or_404(ReciprocalVisit, id=visit_id)
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher and scoped_teacher not in (visit.visitor, visit.host):
        messages.error(request, 'هذه الزيارة لا تخص حسابك')
        return redirect('dashboard')
    visit.delete()
    messages.success(request, 'تم حذف الزيارة التبادلية')
    return redirect('reciprocal_visit_list')


def _can_use_external_visits(user):
    """يسمح بالوصول للزيارات الخارجية لمن يملك صلاحية العرض، ولكل معلم حتى لو كانت صلاحياته المخزنة مخصصة."""
    if has_perm(user, 'reciprocal_visits', 'view'):
        return True
    role = getattr(getattr(user, 'profile', None), 'role', None)
    return role == 'teacher' and getattr(user, 'teacher_profile', None) is not None


def _can_manage_external_visit(user, visit=None):
    """المدير/صاحب صلاحية الإضافة يدير الكل، والمعلم يدير زياراته الخارجية فقط."""
    if has_perm(user, 'reciprocal_visits', 'add'):
        return True
    scoped_teacher = current_teacher_scope(user)
    if not scoped_teacher or not _can_use_external_visits(user):
        return False
    return visit is None or visit.visitor_id == scoped_teacher.id


@login_required
def external_visit_form(request, visit_id=None):
    """تسجيل أو تعديل زيارة معلم لمدرسة أخرى."""
    from django.utils.dateparse import parse_date

    if not _can_use_external_visits(request.user):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    visit = get_object_or_404(ExternalSchoolVisit.objects.select_related('visitor'), id=visit_id) if visit_id else None
    if not _can_manage_external_visit(request.user, visit):
        messages.error(request, 'ليس لديك صلاحية لتسجيل أو تعديل هذه الزيارة')
        return redirect('reciprocal_visit_list')
    scoped_teacher = current_teacher_scope(request.user)
    teachers = Teacher.objects.all().order_by('full_name')
    back_url = 'teacher_visits' if scoped_teacher else 'reciprocal_visit_list'
    form = {
        'visitor_id': str(visit.visitor_id) if visit else (str(scoped_teacher.id) if scoped_teacher else ''),
        'school_name': visit.school_name if visit else '',
        'host_teacher_name': visit.host_teacher_name if visit else '',
        'visit_date': visit.visit_date.strftime('%Y-%m-%d') if visit else date.today().strftime('%Y-%m-%d'),
        'periods': [str(x) for x in visit.periods_list] if visit else ['1'],
        'subject_topic': visit.subject_topic if visit else '',
        'positive_points': visit.positive_points if visit else '',
        'development_points': visit.development_points if visit else '',
        'agreement': visit.agreement if visit else '',
    }
    if request.method == 'POST':
        for key in form:
            if key not in ('visitor_id', 'periods'):
                form[key] = request.POST.get(key, '').strip()
        form['periods'] = [x for x in request.POST.getlist('periods') if x.isdigit() and 1 <= int(x) <= 9]
        if scoped_teacher:
            visitor = scoped_teacher
        elif visit and not has_perm(request.user, 'reciprocal_visits', 'add'):
            visitor = visit.visitor
        else:
            form['visitor_id'] = request.POST.get('visitor_id', '').strip()
            visitor = Teacher.objects.filter(pk=form['visitor_id']).first() if form['visitor_id'].isdigit() else None
        visit_date = parse_date(form['visit_date'])
        period = ExternalSchoolVisit.encode_periods(form['periods'])
        error = None
        if not visitor:
            error = 'اختر المعلم الزائر'
        elif not form['school_name']:
            error = 'يرجى إدخال اسم المدرسة المزارة'
        elif not form['host_teacher_name']:
            error = 'يرجى إدخال اسم المعلم المزار'
        elif not visit_date:
            error = 'يرجى إدخال تاريخ زيارة صحيح'
        elif period < 1:
            error = 'اختر حصة واحدة على الأقل'
        if error:
            messages.error(request, error)
        else:
            values = dict(
                visitor=visitor,
                school_name=form['school_name'][:200],
                host_teacher_name=form['host_teacher_name'][:200],
                visit_date=visit_date,
                period=period,
                subject_topic=form['subject_topic'][:200],
                positive_points=form['positive_points'],
                development_points=form['development_points'],
                agreement=form['agreement'],
            )
            if visit:
                for field, value in values.items():
                    setattr(visit, field, value)
                visit.save()
                messages.success(request, 'تم تحديث بيانات الزيارة إلى المدرسة الأخرى')
            else:
                visit = ExternalSchoolVisit.objects.create(created_by=request.user, **values)
                messages.success(request, 'تم تسجيل الزيارة إلى المدرسة الأخرى بنجاح')
            if request.POST.get('after') == 'report':
                return redirect('reciprocal_visit_external_report', visit_id=visit.id)
            return redirect(back_url)
    return render(request, 'school/external_visit_form.html', {
        'visit': visit,
        'form': form,
        'teachers': teachers,
        'scoped_teacher': scoped_teacher,
        'periods': range(1, 9),
        'back_url': back_url,
    })


@login_required
def external_visit_report(request, visit_id):
    if not _can_use_external_visits(request.user):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    visit = get_object_or_404(ExternalSchoolVisit.objects.select_related('visitor'), id=visit_id)
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher and scoped_teacher != visit.visitor:
        messages.error(request, 'هذه الزيارة لا تخص حسابك')
        return redirect('dashboard')
    return render(request, 'school/external_visit_report.html', {
        'visit': visit,
        'info': SchoolInfo.objects.first(),
        'today': date.today(),
        'can_edit': _can_manage_external_visit(request.user, visit),
        'back_url': 'teacher_visits' if scoped_teacher else 'reciprocal_visit_list',
    })


@login_required
def external_visit_delete(request, visit_id):
    if not has_perm(request.user, 'reciprocal_visits', 'delete'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    visit = get_object_or_404(ExternalSchoolVisit, id=visit_id)
    scoped_teacher = current_teacher_scope(request.user)
    if scoped_teacher and scoped_teacher != visit.visitor:
        messages.error(request, 'هذه الزيارة لا تخص حسابك')
        return redirect('dashboard')
    log_action(request.user, 'حذف زيارة إلى مدرسة أخرى', f'{visit.visitor.full_name} ← {visit.host_teacher_name} ({visit.school_name})')
    visit.delete()
    messages.success(request, 'تم حذف الزيارة إلى المدرسة الأخرى')
    return redirect('teacher_visits' if scoped_teacher else 'reciprocal_visit_list')


@login_required
def teacher_visits(request):
    teacher = getattr(request.user, 'teacher_profile', None)
    if not teacher or not _can_use_external_visits(request.user):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    inspection = teacher.inspection_visits.order_by('-visit_date').first()
    supervisor = teacher.supervisor_visits.order_by('-visit_date').first()
    today = date.today()
    visit_entries = list(teacher.visit_program_entries.filter(visit_date__gte=today).order_by('visit_date', '-created_at'))
    inspection_by_date = {}
    for recorded_visit in teacher.inspection_visits.order_by('-created_at'):
        inspection_by_date.setdefault(recorded_visit.visit_date, recorded_visit)
    visit_rows = [
        {'entry': entry, 'report': inspection_by_date.get(entry.visit_date)}
        for entry in visit_entries
    ]
    # Keep every assigned visit visible until the visitor completes its feedback,
    # including overdue visits that are still pending.
    assigned = ReciprocalVisit.objects.filter(visitor=teacher).select_related('host', 'student_class').order_by('-visit_date', '-created_at')
    guest = ReciprocalVisit.objects.filter(host=teacher).select_related('visitor', 'student_class').order_by('-visit_date', '-created_at')
    external_visits = ExternalSchoolVisit.objects.filter(visitor=teacher).order_by('-visit_date', '-created_at')
    from .models import VisitProgramDriveFile
    assigned_files = VisitProgramDriveFile.objects.filter(teacher=teacher).order_by('-created_at')
    info = SchoolInfo.objects.first()
    return render(request, 'school/teacher_visits.html', {
        'teacher': teacher,
        'assigned_files': assigned_files,
        'inspection': inspection,
        'supervisor': supervisor,
        'visit_entries': visit_entries,
        'visit_rows': visit_rows,
        'assigned': assigned,
        'guest': guest,
        'external_visits': external_visits,
        'info': info,
        'today': today,
    })


@login_required
def no_objection_list(request):
    today_date = date.today()
    if today_date.month >= 8:
        default_academic_year = f'{today_date.year}/{today_date.year + 1}'
    else:
        default_academic_year = f'{today_date.year - 1}/{today_date.year}'
    if not has_perm(request.user, 'no_objection', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    if request.method == 'POST' and has_perm(request.user, 'no_objection', 'add'):
        student_name = request.POST.get('student_name', '').strip()
        student_class = request.POST.get('student_class', '').strip()
        sending_school = request.POST.get('sending_school', '').strip()
        if not student_name or not student_class or not sending_school:
            messages.error(request, 'يرجى تعبئة جميع الحقول')
        else:
            obj_data = {
                'student_name': student_name,
                'student_class': student_class,
                'sending_school': sending_school,
                'number': request.POST.get('number', '').strip(),
                'academic_year': request.POST.get('academic_year', '').strip() or default_academic_year,
                'created_by': request.user,
            }
            date_str = request.POST.get('date', '').strip()
            if date_str:
                try:
                    obj_data['date'] = datetime.strptime(date_str, '%Y-%m-%d').date()
                except ValueError:
                    pass
            NoObjection.objects.create(**obj_data)
            messages.success(request, 'تم تسجيل لا مانع بنجاح')
        return redirect('no_objection_list')
    objects = NoObjection.objects.select_related('created_by').order_by('-created_at')
    info = SchoolInfo.objects.first()
    return render(request, 'school/no_objection_list.html', {
        'objects': objects,
        'info': info,
        'academic_year_default': default_academic_year,
        'can_add': has_perm(request.user, 'no_objection', 'add'),
        'can_delete': has_perm(request.user, 'no_objection', 'delete'),
    })


@login_required
def no_objection_print(request, obj_id):
    if not has_perm(request.user, 'no_objection', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    obj = get_object_or_404(NoObjection, id=obj_id)
    info = SchoolInfo.objects.first()
    return render(request, 'school/no_objection_print.html', {
        'obj': obj,
        'info': info,
        'today': date.today(),
    })


@login_required
def no_objection_delete(request, obj_id):
    if not has_perm(request.user, 'no_objection', 'delete'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    obj = get_object_or_404(NoObjection, id=obj_id)
    obj.delete()
    messages.success(request, 'تم حذف لا مانع')
    return redirect('no_objection_list')


@login_required
def health_committee_dashboard(request):
    from .models import HealthCommitteeRecord
    if not has_perm(request.user, 'health_committee', 'view'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى قسم اللجنة الصحية')
        return redirect('dashboard')
    records = HealthCommitteeRecord.objects.all()
    record_type = request.GET.get('type', '').strip()
    status = request.GET.get('status', '').strip()
    query = request.GET.get('q', '').strip()
    if record_type in dict(HealthCommitteeRecord.RECORD_TYPES):
        records = records.filter(record_type=record_type)
    if status in dict(HealthCommitteeRecord.STATUS_CHOICES):
        records = records.filter(status=status)
    if query:
        records = records.filter(Q(title__icontains=query) | Q(details__icontains=query) | Q(recommendations__icontains=query))
    return render(request, 'school/health_committee_dashboard.html', {
        'records': records[:200],
        'total_records': HealthCommitteeRecord.objects.count(),
        'planned_count': HealthCommitteeRecord.objects.filter(status='planned').count(),
        'in_progress_count': HealthCommitteeRecord.objects.filter(status='in_progress').count(),
        'completed_count': HealthCommitteeRecord.objects.filter(status='completed').count(),
        'record_types': HealthCommitteeRecord.RECORD_TYPES,
        'status_choices': HealthCommitteeRecord.STATUS_CHOICES,
        'selected_type': record_type, 'selected_status': status, 'query': query,
        'can_add': has_perm(request.user, 'health_committee', 'add'),
        'can_edit': has_perm(request.user, 'health_committee', 'edit'),
        'can_delete': has_perm(request.user, 'health_committee', 'delete'),
    })


@login_required
def health_committee_record_add(request):
    from .models import HealthCommitteeRecord
    from django.utils.dateparse import parse_date
    if not has_perm(request.user, 'health_committee', 'add'):
        messages.error(request, 'ليس لديك صلاحية لإضافة سجلات اللجنة الصحية')
        return redirect('health_committee_dashboard')
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        record_type = request.POST.get('record_type', 'meeting')
        record_date = parse_date(request.POST.get('record_date', ''))
        due_date = parse_date(request.POST.get('due_date', ''))
        try:
            participant_count = int(request.POST.get('activity_participants_count') or 0)
            if participant_count < 0:
                raise ValueError
        except (TypeError, ValueError):
            participant_count = None
            messages.error(request, 'يرجى إدخال عدد مشاركين صحيح (صفر أو أكثر).')
            return render(request, 'school/health_committee_record_form.html', {
                'record_types': HealthCommitteeRecord.RECORD_TYPES,
                'status_choices': HealthCommitteeRecord.STATUS_CHOICES,
            })
        if not title or not record_date or record_type not in dict(HealthCommitteeRecord.RECORD_TYPES):
            messages.error(request, 'يرجى إدخال عنوان السجل والتاريخ واختيار نوع صحيح.')
        else:
            record = HealthCommitteeRecord(
                title=title, record_type=record_type, record_date=record_date,
                status=request.POST.get('status', 'planned') if request.POST.get('status') in dict(HealthCommitteeRecord.STATUS_CHOICES) else 'planned',
                location=request.POST.get('location', '').strip(),
                participants=request.POST.get('participants', '').strip(),
                details=request.POST.get('details', '').strip(),
                recommendations=request.POST.get('recommendations', '').strip(),
                responsible_person=request.POST.get('responsible_person', '').strip(),
                due_date=due_date, outcome=request.POST.get('outcome', '').strip(),
            meeting_number=request.POST.get('meeting_number', '').strip(),
            agenda=request.POST.get('agenda', '').strip(),
            decisions=request.POST.get('decisions', '').strip(),
            inspection_findings=request.POST.get('inspection_findings', '').strip(),
            corrective_actions=request.POST.get('corrective_actions', '').strip(),
            activity_target=request.POST.get('activity_target', '').strip(),
            activity_participants_count=participant_count or None,
                created_by=request.user,
            )
            record.save()
            log_action(request.user, 'إضافة سجل اللجنة الصحية', record.title)
            messages.success(request, 'تم حفظ سجل اللجنة الصحية بنجاح.')
            return redirect('health_committee_dashboard')
        return render(request, 'school/health_committee_record_form.html', {'record_types': HealthCommitteeRecord.RECORD_TYPES, 'status_choices': HealthCommitteeRecord.STATUS_CHOICES})
    return render(request, 'school/health_committee_record_form.html', {'record_types': HealthCommitteeRecord.RECORD_TYPES, 'status_choices': HealthCommitteeRecord.STATUS_CHOICES})


@login_required
def health_committee_record_edit(request, record_id):
    from .models import HealthCommitteeRecord
    from django.utils.dateparse import parse_date
    record = get_object_or_404(HealthCommitteeRecord, pk=record_id)
    if not has_perm(request.user, 'health_committee', 'edit'):
        messages.error(request, 'ليس لديك صلاحية لتعديل سجلات اللجنة الصحية')
        return redirect('health_committee_dashboard')
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        record_type = request.POST.get('record_type', record.record_type)
        record_date = parse_date(request.POST.get('record_date', ''))
        due_date = parse_date(request.POST.get('due_date', ''))
        try:
            participant_count = int(request.POST.get('activity_participants_count') or 0)
            if participant_count < 0:
                raise ValueError
        except (TypeError, ValueError):
            messages.error(request, 'يرجى إدخال عدد مشاركين صحيح (صفر أو أكثر).')
            return render(request, 'school/health_committee_record_form.html', {
                'record_types': HealthCommitteeRecord.RECORD_TYPES,
                'status_choices': HealthCommitteeRecord.STATUS_CHOICES,
                'record': record,
            })
        if not title or not record_date or record_type not in dict(HealthCommitteeRecord.RECORD_TYPES):
            messages.error(request, 'يرجى إدخال عنوان السجل والتاريخ واختيار نوع صحيح.')
            return render(request, 'school/health_committee_record_form.html', {'record_types': HealthCommitteeRecord.RECORD_TYPES, 'status_choices': HealthCommitteeRecord.STATUS_CHOICES, 'record': record})
        record.title = title
        record.record_type = record_type
        record.record_date = record_date
        record.status = request.POST.get('status', record.status) if request.POST.get('status') in dict(HealthCommitteeRecord.STATUS_CHOICES) else record.status
        record.location = request.POST.get('location', '').strip()
        record.participants = request.POST.get('participants', '').strip()
        record.details = request.POST.get('details', '').strip()
        record.recommendations = request.POST.get('recommendations', '').strip()
        record.responsible_person = request.POST.get('responsible_person', '').strip()
        record.due_date = due_date
        record.outcome = request.POST.get('outcome', '').strip()
        record.meeting_number = request.POST.get('meeting_number', '').strip()
        record.agenda = request.POST.get('agenda', '').strip()
        record.decisions = request.POST.get('decisions', '').strip()
        record.inspection_findings = request.POST.get('inspection_findings', '').strip()
        record.corrective_actions = request.POST.get('corrective_actions', '').strip()
        record.activity_target = request.POST.get('activity_target', '').strip()
        record.activity_participants_count = participant_count or None
        record.save()
        log_action(request.user, 'تعديل سجل اللجنة الصحية', record.title)
        messages.success(request, 'تم تحديث السجل بنجاح.')
        return redirect('health_committee_dashboard')
    return render(request, 'school/health_committee_record_form.html', {'record_types': HealthCommitteeRecord.RECORD_TYPES, 'status_choices': HealthCommitteeRecord.STATUS_CHOICES, 'record': record})


@login_required
def health_committee_record_delete(request, record_id):
    from .models import HealthCommitteeRecord
    record = get_object_or_404(HealthCommitteeRecord, pk=record_id)
    if request.method != 'POST':
        return redirect('health_committee_dashboard')
    if not has_perm(request.user, 'health_committee', 'delete'):
        messages.error(request, 'ليس لديك صلاحية لحذف السجل')
        return redirect('health_committee_dashboard')
    title = record.title
    record.delete()
    log_action(request.user, 'حذف سجل اللجنة الصحية', title)
    messages.success(request, 'تم حذف السجل.')
    return redirect('health_committee_dashboard')


# Official health committee forms transcribed as a catalog from the supplied 25-page source file.
HEALTH_COMMITTEE_FORM_CATALOG = [
    {'key':'health-plan','title':'خطة اللجنة الصحية','page':1,'fields':['العام الدراسي','ملاحظات الأنشطة','ملاحظات']},
    {'key':'committee-formation','title':'تشكيل اللجنة الصحية المدرسية','page':2,'fields':['السنة الدراسية','اسم المدرسة','تاريخ الاجتماع','أعضاء الهيئة الإدارية والتدريسية','أعضاء الطلبة','أعضاء المجتمع المحلي','ملاحظات']},
    {'key':'committee-minutes','title':'محضر اجتماع اللجنة الصحية','page':3,'fields':['اليوم والتاريخ','الزمان','الحضور','أهداف الاجتماع','محاور النقاش','التوصيات','توقيع مقرر اللجنة الصحية والأعضاء','توقيع مدير المدرسة وختمها']},
    {'key':'first-aid-kit','title':'نموذج متابعة صندوق الإسعاف الأولي','page':4,'fields':['الشهر','الشخص المسؤول','تاريخ الفحص','محتويات الصندوق','ملاحظات']},
    {'key':'safety-equipment','title':'نموذج تفقد أدوات السلامة العامة','page':7,'fields':['تاريخ التفقد','طفايات الحريق: غاز الهالون','طفايات الحريق: ثاني أكسيد الكربون CO2','طفايات الحريق: بودرة','عدد الطفايات وحالتها ومكانها','وجود ممر مشاة أمام المدرسة (نعم/لا)','وجود إشارات أمام المدرسة (نعم/لا)','ملاحظات','الفرقة المرورية: اللباس الخاص العاكس','الفرقة المرورية: الطاقية','الفرقة المرورية: الصافرة','الفرقة المرورية: إشارة قف','الإسعاف الأولي: حقيبة الإسعاف الأولي المتنقلة','الإسعاف الأولي: حمالة مرضى','الإسعاف الأولي: خزان إسعاف','الإسعاف الأولي: ستارة','الإسعاف الأولي: غرفة فحص طبي','الإسعاف الأولي: جهاز ضغط','الإسعاف الأولي: جهاز تبخيرة','الإسعاف الأولي: جهاز فحص سكر']},
    {'key':'facilities-followup','title':'نموذج متابعة مرافق المدرسة','page':6,'fields':['تاريخ المتابعة','ساحة المدرسة','حماية المدرسة','المختبر','الوحدة الصحية/الطلاب','ممرات المدرسة','المطبخ','المكتبة','مخازن الحاسوب','مخزن اللوازم','غرفة المعلمين','غرفة المدير','الوحدة الصحية/المعلمين','الغرف الدراسية','الحدائق','ملاحظات']},
    {'key':'educational-meetings','title':'نموذج رصد اللقاءات التثقيفية','page':9,'fields':['اليوم والتاريخ','موضوع اللقاء','الجهة المنفذة','الحضور من الطلبة','الحضور من المعلمين','ملاحظات']},
    {'key':'canteen-followup','title':'نموذج متابعة المقصف المدرسي','page':8,'fields':['التاريخ','رقم الزيارة','رقم الهاتف','عدد الطلبة','أدنى صف','أعلى صف','اللباس الصحي للعاملين','استخدام الكفوف عند تحضير الطعام','اتباع العادات الصحية السليمة','تخزين وبيع المواد الغذائية بطريقة صحية','وجود مواد خطرة أو ممنوعة أو منتهية الصلاحية','بيع الكولا أو المشروبات الغازية/الأغذية غير المطابقة','نظافة أرضية وجدران المقصف','تنظيف الأدوات مباشرة بعد الاستخدام','ملاحظات']},
    {'key':'health-survey','title':'المسح الصحي للعام الدراسي','page':11,'fields':['العام الدراسي','بيانات المسح الصحي كما في النموذج','ملاحظات']},
    {'key':'emergency-diseases','title':'نموذج رصد الأمراض الطارئة والمعدية على الطالب','page':12,'fields':['اسم الطالب','الصف','السنة الدراسية','المرض/الحالة الطارئة أو المعدية','تاريخ الرصد','الإجراء والمتابعة','ملاحظات']},
    {'key':'vaccination-screening-statistics','title':'جداول رصد التطعيمات وفحوصات التقصي والمتابعة','page':14,'fields':['السنة الدراسية','الصف','عدد الطلبة الكلي','عدد الطلبة المطعمين','عدد الطلبة الذين لم يطعموا نهائياً','النسبة المئوية','نوع الفحص','عدد الطلبة المستهدفين','عدد الطلبة المفحوصين','عدد الحالات المحولة','عدد الطلبة الذين استجابوا','عدد الطلبة الذين لم يستجيبوا','عدد الطلبة الذين تم إعادة تحويلهم','ملاحظات']},
    {'key':'medical-referral','title':'نموذج التحويل الطبي','page':15,'fields':['الجهة المحول إليها','اسم الطالب','الصف','سبب التحويل','التاريخ','اسم وتوقيع المعالج/المتابع','المتابعة والنتيجة','ملاحظات']},
    {'key':'injury-summary','title':'تقرير الإصابات المدرسية الشهري','page':16,'fields':['الشهر','المديرية','نوع الإصابة','عدد الإصابات لكل صف','عدد الحالات التي تلقت إسعافات أولية في المدرسة','عدد الحالات المحولة إلى مستشفى/مركز صحي','عدد الحالات التي عولجت بالتأمين الصحي','ملاحظات']},
    {'key':'injury-detail','title':'سجل تفاصيل الإصابات المدرسية','page':17,'fields':['اليوم والتاريخ','اسم الطالب','العمر','الصف','مكان الإصابة','موقع الإصابة','نوع الإصابة','عدد أيام التغيب عن المدرسة','وضع الطالب','ملاحظات']},
    {'key':'guardian-notice','title':'نموذج إشعار ولي الأمر حول الوضع الصحي والفحوصات','page':18,'fields':['اسم ولي الأمر','اسم الطالب/الطالبة','نتيجة الكشف الطبي الدوري','التوصيات والمتابعة المطلوبة','التاريخ','الاسم والتوقيع','ملاحظات']},
    {'key':'health-activities','title':'نموذج رصد الأنشطة الصحية','page':20,'fields':['اليوم والتاريخ','نوع النشاط','الجهة المنفذة','عدد المشاركين من الطلبة','عدد المشاركين من المعلمين','الهدف من النشاط','ملاحظات']},
    {'key':'gifted-students','title':'رصد الطلبة الموهوبين بالمدرسة','page':21,'fields':['اسم الطالب','الصف والشعبة','نوع الموهبة: الرسم أو الأعمال الفنية أو المسرح أو الأناشيد','النشاط/المساهمة','ملاحظات']},
    {'key':'health-occasions','title':'تواريخ المناسبات الصحية العالمية والإقليمية','page':22,'fields':['اسم المناسبة الصحية','التاريخ','ملاحظات']},
    {'key':'health-occasions-cont','title':'استكمال جدول المناسبات الصحية','page':23,'fields':['اسم المناسبة الصحية','التاريخ','ملاحظات']},
    {'key':'partner-contacts','title':'أرقام هواتف المؤسسات الشريكة للصحة المدرسية','page':24,'fields':['اسم المديرية أو المؤسسة','الهاتف','الفاكس','ملاحظات']},
    {'key':'community-contacts','title':'أرقام هواتف المؤسسات والجهات الشريكة','page':25,'fields':['اسم المؤسسة/الجمعية/النادي','الهاتف','الفاكس','ملاحظات']},
]
@login_required
def health_committee_official_forms(request):
    from .models import HealthCommitteeOfficialForm
    if not has_perm(request.user, 'health_committee', 'view'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى قسم اللجنة الصحية')
        return redirect('dashboard')
    selected = request.GET.get('form', '').strip()
    entries = HealthCommitteeOfficialForm.objects.all()
    if selected and selected in {item['key'] for item in HEALTH_COMMITTEE_FORM_CATALOG}:
        entries = entries.filter(form_key=selected)
    return render(request, 'school/health_committee_official_forms.html', {
        'catalog': HEALTH_COMMITTEE_FORM_CATALOG,
        'entries': entries[:150],
        'selected_form': selected,
        'can_add': has_perm(request.user, 'health_committee', 'add'),
        'can_print': has_perm(request.user, 'health_committee', 'print') or has_perm(request.user, 'health_committee', 'view'),
    })

@login_required
def health_committee_official_form_records(request, form_key):
    from .models import HealthCommitteeOfficialForm
    if not has_perm(request.user, 'health_committee', 'view'):
        messages.error(request, 'ليس لديك صلاحية لعرض سجلات اللجنة الصحية')
        return redirect('dashboard')
    item = next((form for form in HEALTH_COMMITTEE_FORM_CATALOG if form['key'] == form_key), None)
    if item is None:
        messages.error(request, 'النموذج المطلوب غير موجود')
        return redirect('health_committee_official_forms')
    entries = list(HealthCommitteeOfficialForm.objects.filter(form_key=item['key']).select_related('created_by').prefetch_related('drive_files').order_by('-entry_date', '-created_at'))
    import json
    from .health_committee_signatures import split_signatures, get_fixed_signatures, FIELD_OFFICER_FORMS
    for entry in entries:
        normalized, entry.signatures = split_signatures(entry.data)
        json_fields = {'committee-formation': {'أعضاء الهيئة الإدارية والتدريسية': 'أعضاء الهيئة الإدارية والتدريسية', 'أعضاء الطلبة': 'أعضاء الطلبة', 'أعضاء المجتمع المحلي': 'أعضاء المجتمع المحلي'}, 'committee-minutes': {'محاور النقاش': 'محاور النقاش', 'التوصيات': 'التوصيات'}}.get(item['key'], {})
        if item['key'] == 'facilities-followup':
            json_fields = {label: label for label in item['fields'][1:-1]}
        for label, key in json_fields.items():
            raw = normalized.get(key, '')
            try:
                parsed = json.loads(raw) if raw else None
            except (TypeError, ValueError):
                parsed = None
            if isinstance(parsed, list):
                lines = []
                for index, member in enumerate(parsed, 1):
                    if isinstance(member, dict):
                        parts = [str(member.get(k, '')).strip() for k in ('name', 'role', 'className', 'profession', 'phone', 'task', 'notes') if member.get(k)]
                        lines.append(f'{index}. ' + ' — '.join(parts))
                    elif str(member).strip():
                        lines.append(f'{index}. {member}')
                normalized[label] = '\n'.join(lines) if lines else '—'
            elif raw:
                # New minutes records use one free-text paragraph; preserve it verbatim.
                normalized[label] = raw
        if item['key'] == 'committee-minutes':
            for index, label in ((0, 'اليوم والتاريخ'), (1, 'الزمان'), (2, 'الحضور'), (3, 'أهداف الاجتماع'), (6, 'توقيع مقرر اللجنة الصحية والأعضاء'), (7, 'توقيع مدير المدرسة وختمها')):
                normalized[label] = normalized.get(item['fields'][index], '')
        if item['key'] == 'guardian-notice':
            try:
                notice_students = json.loads(normalized.get('اسم الطالب/الطالبة', '') or '[]')
            except (TypeError, ValueError):
                notice_students = []
            entry.notice_students = notice_students if isinstance(notice_students, list) else []
            entry.notice_fields = {'parent': normalized.get('اسم ولي الأمر', ''), 'result': normalized.get('نتيجة الكشف الطبي الدوري', ''), 'recommendations': normalized.get('التوصيات والمتابعة المطلوبة', ''), 'signer': normalized.get('الاسم والتوقيع', '')}
        entry.display_data = normalized
    from .models import HealthCommitteePlanFile
    plan_file = HealthCommitteePlanFile.objects.filter(form_key=item['key']).first() if item['key'] == 'committee-minutes' else None
    from .health_committee_official import OFFICIAL_LAYOUT_KEYS, LANDSCAPE_KEYS, official_layout_context
    layout_key = {'health-occasions-cont': 'health-occasions', 'community-contacts': 'partner-contacts'}.get(item['key'], item['key'])
    print_blank = request.GET.get('blank') == '1'
    official_context = {}
    if layout_key in OFFICIAL_LAYOUT_KEYS:
        sibling = {'health-occasions': 'health-occasions-cont', 'partner-contacts': 'community-contacts'}.get(layout_key)
        own_key = layout_key if sibling else item['key']
        own_entries = entries if item['key'] == own_key else list(HealthCommitteeOfficialForm.objects.filter(form_key=own_key).order_by('entry_date', 'created_at'))
        extra = [] if not sibling else (entries if item['key'] == sibling else list(HealthCommitteeOfficialForm.objects.filter(form_key=sibling).order_by('entry_date', 'created_at')))
        official_context = official_layout_context(layout_key, own_entries, blank=print_blank, extra_entries=extra)
    survey_data = None
    if item['key'] == 'health-survey' and has_perm(request.user, 'survey', 'view'):
        survey_data = build_survey_stats_data()
    context = {
        'form_item': item, 'entries': entries, 'total_records': len(entries),
        'survey_data': survey_data,
        'plan_file': plan_file,
        'official_layout': layout_key if layout_key in OFFICIAL_LAYOUT_KEYS else '',
        'landscape': item['key'] in LANDSCAPE_KEYS,
        'print_blank': print_blank,
        **official_context,
        'fixed_signatures': get_fixed_signatures(),
        'needs_field_officer': item['key'] in FIELD_OFFICER_FORMS,
        'can_add': has_perm(request.user, 'health_committee', 'add'),
        'can_edit': has_perm(request.user, 'health_committee', 'edit') or has_perm(request.user, 'health_committee', 'add'),
        'is_admin_user': getattr(getattr(request.user, 'profile', None), 'role', '') == 'admin' or request.user.is_superuser,
        'can_print': has_perm(request.user, 'health_committee', 'print') or has_perm(request.user, 'health_committee', 'view'),
    }
    if request.GET.get('export') == 'word':
        from .health_committee_word import word_document_response
        return word_document_response(request, context)
    return render(request, 'school/health_committee_official_form_records.html', context)


@login_required
def health_committee_official_form_add(request, form_key):
    item = next((form for form in HEALTH_COMMITTEE_FORM_CATALOG if form['key'] == form_key), None)
    if item is None:
        return redirect('health_committee_official_forms')
    if not has_perm(request.user, 'health_committee', 'add'):
        messages.error(request, 'ليس لديك صلاحية لإضافة نماذج اللجنة الصحية')
        return redirect('health_committee_official_forms')
    if item['key'] == 'health-plan':
        return _health_committee_plan_editor(request, item)
    return _health_committee_official_form_editor(request, item)


@login_required
def health_committee_official_form_edit(request, entry_id):
    from .models import HealthCommitteeOfficialForm
    entry = HealthCommitteeOfficialForm.objects.filter(pk=entry_id).first()
    item = next((form for form in HEALTH_COMMITTEE_FORM_CATALOG if entry and form['key'] == entry.form_key), None)
    if entry is None or item is None:
        messages.error(request, 'السجل المطلوب غير موجود')
        return redirect('health_committee_official_forms')
    if not (has_perm(request.user, 'health_committee', 'edit') or has_perm(request.user, 'health_committee', 'add')):
        messages.error(request, 'ليس لديك صلاحية لتعديل نماذج اللجنة الصحية')
        return redirect('health_committee_official_form_records', form_key=item['key'])
    if item['key'] == 'health-plan':
        return _health_committee_plan_editor(request, item, entry)
    return _health_committee_official_form_editor(request, item, entry)


def _health_committee_official_form_editor(request, item, entry=None):
    """Shared add/edit page. Editing updates the same record; unknown keys already saved are kept."""
    import json
    from .models import HealthCommitteeOfficialForm
    from .health_committee_signatures import signatures_from_post, split_signatures, FIELD_OFFICER_FORMS
    from django.utils.dateparse import parse_date
    from django.utils import timezone
    from django.shortcuts import render
    if request.method == 'POST':
        existing = dict(entry.data or {}) if entry else {}
        data = dict(existing)
        data.update({field: request.POST.get('field_' + str(index), '').strip() for index, field in enumerate(item['fields'])})
        data.update(signatures_from_post(request.POST, item['key'], existing))
        date_value = request.POST.get('entry_date', '').strip()
        if not date_value:
            date_field_index = {'committee-formation': 2, 'committee-minutes': 0, 'facilities-followup': 0, 'educational-meetings': 0, 'health-activities': 0, 'safety-equipment': 0, 'canteen-followup': 0, 'guardian-notice': 4, 'first-aid-kit': 2}.get(item['key'], None)
            if date_field_index is not None:
                date_value = request.POST.get('field_' + str(date_field_index), '').strip()
        entry_date = parse_date(date_value) or (entry.entry_date if entry and entry.entry_date else timezone.localdate())
        notes = request.POST.get('notes', '').strip()
        if entry is None:
            HealthCommitteeOfficialForm.objects.create(
                form_key=item['key'], form_title=item['title'], source_page=item['page'],
                entry_date=entry_date, data=data, notes=notes, created_by=request.user,
            )
            log_action(request.user, 'إضافة نموذج اللجنة الصحية الرسمي', item['title'])
            messages.success(request, 'تم حفظ النموذج بنجاح.')
        else:
            entry.data = data
            entry.entry_date = entry_date
            entry.notes = notes
            entry.save(update_fields=['data', 'entry_date', 'notes', 'updated_at'])
            log_action(request.user, 'تعديل نموذج اللجنة الصحية الرسمي', f"{item['title']} #{entry.pk}")
            messages.success(request, 'تم حفظ التعديلات بنجاح.')
        return redirect('health_committee_official_form_records', form_key=item['key'])
    from .models import Teacher, Student, Profile, Class
    from .health_committee_official import FIRST_AID_ITEMS
    teachers = Teacher.objects.select_related('user').order_by('full_name')
    students = Student.objects.select_related('student_class').order_by('display_order', 'full_name')
    administrative_users = User.objects.filter(profile__role__in=['admin', 'vice_principal', 'secretary']).order_by('first_name', 'last_name', 'username')
    classes = Class.objects.order_by('name')
    school_info = SchoolInfo.objects.first()
    initial, signatures = {}, {}
    if entry is not None:
        fields_data, signatures = split_signatures(entry.data)
        initial = {f'field_{index}': fields_data.get(field, '') for index, field in enumerate(item['fields'])}
        if entry.entry_date:
            initial['entry_date'] = entry.entry_date.isoformat()
        initial['notes'] = entry.notes or ''
    return render(request, 'school/health_committee_official_form_entry.html', {
        'form_item': item, 'today': timezone.localdate().isoformat(),
        'teachers': teachers, 'students': students, 'classes': classes,
        'administrative_users': administrative_users,
        'school_name': school_info.name_ar if school_info else '',
        'first_aid_items': FIRST_AID_ITEMS,
        'entry': entry, 'initial': initial,
        'signatures': signatures, 'needs_field_officer': item['key'] in FIELD_OFFICER_FORMS,
    })


def _health_committee_plan_editor(request, item, entry=None):
    """The plan text is fixed from the official file; the coordinator fills only the notes column."""
    import json
    from .models import HealthCommitteeOfficialForm
    from .health_committee_plan import plan_rows, PLAN_TITLE, PLAN_NOTES_FIELD, PLAN_YEAR_FIELD
    from .health_committee_signatures import signatures_from_post, split_signatures
    from django.utils import timezone
    from django.shortcuts import render
    if entry is None:
        entry = HealthCommitteeOfficialForm.objects.filter(form_key=item['key']).order_by('-entry_date', '-created_at').first()
    saved = dict(entry.data or {}) if entry else {}
    try:
        notes = json.loads(saved.get(PLAN_NOTES_FIELD) or '{}')
    except (TypeError, ValueError):
        notes = {}
    if not isinstance(notes, dict):
        notes = {}
    axes = plan_rows(notes)
    if request.method == 'POST':
        for axis in axes:
            for objective in axis['objectives']:
                for activity in objective['activities']:
                    value = request.POST.get('note_' + activity['id'], '').strip()
                    if value:
                        notes[activity['id']] = value
                    else:
                        notes.pop(activity['id'], None)
        data = dict(saved)
        data[PLAN_YEAR_FIELD] = request.POST.get('year', '').strip() or saved.get(PLAN_YEAR_FIELD, '2026-2027')
        data[PLAN_NOTES_FIELD] = json.dumps(notes, ensure_ascii=False)
        data['ملاحظات'] = request.POST.get('general_notes', '').strip()
        data.update(signatures_from_post(request.POST, item['key'], saved))
        if entry is None:
            HealthCommitteeOfficialForm.objects.create(form_key=item['key'], form_title=item['title'], source_page=item['page'],
                                                       entry_date=timezone.localdate(), data=data, created_by=request.user)
            log_action(request.user, 'إضافة خطة اللجنة الصحية', data[PLAN_YEAR_FIELD])
        else:
            entry.data = data
            entry.save(update_fields=['data', 'updated_at'])
            log_action(request.user, 'تعديل ملاحظات خطة اللجنة الصحية', data[PLAN_YEAR_FIELD])
        messages.success(request, 'تم حفظ ملاحظات الخطة.')
        return redirect('health_committee_official_form_records', form_key=item['key'])
    _, signatures = split_signatures(saved)
    return render(request, 'school/health_committee_plan_edit.html', {
        'form_item': item, 'axes': axes, 'plan_title': PLAN_TITLE, 'entry': entry,
        'year': saved.get(PLAN_YEAR_FIELD, '2026-2027'), 'general_notes': saved.get('ملاحظات', ''),
        'signatures': signatures,
        'needs_field_officer': False,
    })


@login_required
def health_committee_signature_settings(request):
    from .health_committee_signatures import (get_fixed_signatures, save_fixed_signatures, PRINCIPAL_SIGNATURE,
                                              SCHOOL_STAMP, MAX_UPLOAD_BYTES)
    from django.shortcuts import render
    if getattr(getattr(request.user, 'profile', None), 'role', '') != 'admin' and not request.user.is_superuser:
        messages.error(request, 'رفع توقيع المدير وختم المدرسة متاح لمدير النظام فقط')
        return redirect('health_committee_official_forms')
    if request.method == 'POST':
        files = {}
        for name in ('principal_signature', 'school_stamp'):
            upload = request.FILES.get(name)
            if upload is None:
                continue
            if upload.size > MAX_UPLOAD_BYTES or not (upload.content_type or '').startswith('image/'):
                messages.error(request, 'يجب أن يكون الملف صورة بحجم أقل من 6MB')
                return redirect('health_committee_signature_settings')
            files[name] = upload
        clear = [key for key, flag in ((PRINCIPAL_SIGNATURE, 'clear_signature'), (SCHOOL_STAMP, 'clear_stamp')) if request.POST.get(flag) == '1']
        try:
            save_fixed_signatures(request.user, principal_file=files.get('principal_signature'), stamp_file=files.get('school_stamp'),
                                  principal_name=request.POST.get('principal_name', ''), clear=clear)
        except Exception:
            messages.error(request, 'تعذرت معالجة الصورة. جرّب صورة أوضح بصيغة JPG أو PNG.')
            return redirect('health_committee_signature_settings')
        log_action(request.user, 'تحديث توقيع المدير وختم المدرسة', 'اللجنة الصحية')
        messages.success(request, 'تم حفظ التوقيع والختم، وسيظهران تلقائيًا على النماذج المطبوعة.')
        return redirect('health_committee_signature_settings')
    return render(request, 'school/health_committee_signature_settings.html', {'fixed': get_fixed_signatures()})


@login_required
def health_committee_official_form_file_upload(request, entry_id):
    from pathlib import Path
    import mimetypes
    from .models import HealthCommitteeOfficialForm, HealthCommitteeDriveFile
    from open_learning.google_drive import GoogleDriveAuthError, GoogleDriveService
    if request.method != 'POST' or not has_perm(request.user, 'health_committee', 'add'):
        messages.error(request, 'ليس لديك صلاحية لرفع الملفات.')
        return redirect('health_committee_official_forms')
    entry = get_object_or_404(HealthCommitteeOfficialForm, pk=entry_id)
    uploaded = request.FILES.get('file')
    if not uploaded:
        messages.error(request, 'اختر ملفًا قبل الرفع.')
        return redirect('health_committee_official_form_records', form_key=entry.form_key)
    allowed = {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.jpg', '.jpeg', '.png'}
    if Path(uploaded.name).suffix.lower() not in allowed or uploaded.size > 10 * 1024 * 1024:
        messages.error(request, 'نوع الملف غير مدعوم أو يتجاوز حجمه 10 ميغابايت.')
        return redirect('health_committee_official_form_records', form_key=entry.form_key)
    service = GoogleDriveService()
    if not service.is_connected():
        messages.error(request, 'Google Drive غير متصل. اربطه من إعدادات التخزين في قسم التعلم المفتوح أولًا.')
        return redirect('health_committee_official_form_records', form_key=entry.form_key)
    try:
        mime_type = uploaded.content_type or mimetypes.guess_type(uploaded.name)[0] or 'application/octet-stream'
        result = service.upload_to_folder_path(Path(uploaded.name).name, uploaded.read(), mime_type, ['ملف اللجنة الصحية', entry.form_title])
        HealthCommitteeDriveFile.objects.create(
            form_entry=entry, file_name=result.get('name') or Path(uploaded.name).name,
            mime_type=result.get('mimeType') or mime_type,
            file_size=int(result.get('size') or uploaded.size or 0) or None,
            google_drive_file_id=result['id'], google_drive_url=result.get('webViewLink', ''),
            uploaded_by=request.user,
        )
        messages.success(request, 'تم رفع الملف إلى Google Drive وربطه بالسجل.')
    except GoogleDriveAuthError:
        messages.error(request, 'انتهى اتصال Google Drive. أعد ربط الحساب ثم حاول مجددًا.')
    except Exception:
        messages.error(request, 'تعذّر رفع الملف إلى Google Drive؛ لم يُسجل الملف في الأرشيف.')
    return redirect('health_committee_official_form_records', form_key=entry.form_key)


@login_required
def health_committee_official_form_file_open(request, file_id):
    from .models import HealthCommitteeDriveFile
    from open_learning.google_drive import GoogleDriveService
    from django.utils.encoding import escape_uri_path
    if not has_perm(request.user, 'health_committee', 'view'):
        messages.error(request, 'ليس لديك صلاحية لفتح ملفات اللجنة الصحية.')
        return redirect('dashboard')
    record = get_object_or_404(HealthCommitteeDriveFile, pk=file_id)
    try:
        content, mime_type, drive_name = GoogleDriveService().download_file(record.google_drive_file_id)
    except Exception:
        messages.error(request, 'تعذّر فتح الملف من Google Drive.')
        return redirect('health_committee_official_form_records', form_key=record.form_entry.form_key)
    disposition = 'attachment' if request.GET.get('download') == '1' else 'inline'
    response = HttpResponse(content, content_type=mime_type or record.mime_type or 'application/octet-stream')
    response['Content-Disposition'] = f"{disposition}; filename*=UTF-8''{escape_uri_path(record.file_name or drive_name)}"
    response['X-Content-Type-Options'] = 'nosniff'
    return response



@login_required
def health_committee_plan_upload(request, form_key):
    from pathlib import Path
    import mimetypes
    from .models import HealthCommitteePlanFile
    from open_learning.google_drive import GoogleDriveAuthError, GoogleDriveService
    if form_key != 'committee-minutes':
        return redirect('health_committee_official_forms')
    if not has_perm(request.user, 'health_committee', 'add'):
        messages.error(request, 'ليس لديك صلاحية لرفع خطة اللجنة الصحية.')
        return redirect('health_committee_official_form_records', form_key=form_key)
    if request.method != 'POST':
        return redirect('health_committee_official_form_records', form_key=form_key)
    if HealthCommitteePlanFile.objects.filter(form_key=form_key).exists():
        messages.info(request, 'تم رفع خطة اللجنة الصحية مسبقًا. يمكنك فتحها أو طباعتها من الصفحة نفسها.')
        return redirect('health_committee_official_form_records', form_key=form_key)
    uploaded = request.FILES.get('file')
    if not uploaded:
        messages.error(request, 'اختر ملف الخطة قبل الرفع.')
        return redirect('health_committee_official_form_records', form_key=form_key)
    if Path(uploaded.name).suffix.lower() not in {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.jpg', '.jpeg', '.png'} or uploaded.size > 10 * 1024 * 1024:
        messages.error(request, 'نوع الملف غير مدعوم أو يتجاوز حجمه 10 ميغابايت.')
        return redirect('health_committee_official_form_records', form_key=form_key)
    service = GoogleDriveService()
    if not service.is_connected():
        messages.error(request, 'Google Drive غير متصل. اربطه من إعدادات التخزين في قسم التعلم المفتوح أولًا.')
        return redirect('health_committee_official_form_records', form_key=form_key)
    try:
        mime_type = uploaded.content_type or mimetypes.guess_type(uploaded.name)[0] or 'application/octet-stream'
        result = service.upload_to_folder_path(Path(uploaded.name).name, uploaded.read(), mime_type, ['ملف اللجنة الصحية', 'خطة اللجنة الصحية'])
        HealthCommitteePlanFile.objects.create(
            form_key=form_key, file_name=result.get('name') or Path(uploaded.name).name,
            mime_type=result.get('mimeType') or mime_type,
            file_size=int(result.get('size') or uploaded.size or 0) or None,
            google_drive_file_id=result['id'], google_drive_url=result.get('webViewLink', ''),
            uploaded_by=request.user,
        )
        messages.success(request, 'تم رفع خطة اللجنة الصحية بنجاح. يمكنك فتحها أو طباعتها لاحقًا.')
    except GoogleDriveAuthError:
        messages.error(request, 'انتهى اتصال Google Drive. أعد ربط الحساب ثم حاول مجددًا.')
    except Exception:
        messages.error(request, 'تعذّر رفع خطة اللجنة الصحية إلى Google Drive.')
    return redirect('health_committee_official_form_records', form_key=form_key)


@login_required
def health_committee_plan_open(request, plan_id):
    from .models import HealthCommitteePlanFile
    from open_learning.google_drive import GoogleDriveService
    from django.utils.encoding import escape_uri_path
    if not has_perm(request.user, 'health_committee', 'view'):
        messages.error(request, 'ليس لديك صلاحية لفتح خطة اللجنة الصحية.')
        return redirect('dashboard')
    record = get_object_or_404(HealthCommitteePlanFile, pk=plan_id)
    try:
        content, mime_type, drive_name = GoogleDriveService().download_file(record.google_drive_file_id)
    except Exception:
        messages.error(request, 'تعذّر فتح الخطة من Google Drive.')
        return redirect('health_committee_official_form_records', form_key=record.form_key)
    disposition = 'attachment' if request.GET.get('download') == '1' else 'inline'
    response = HttpResponse(content, content_type=mime_type or record.mime_type or 'application/octet-stream')
    response['Content-Disposition'] = f"{disposition}; filename*=UTF-8''{escape_uri_path(record.file_name or drive_name)}"
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def service_worker(request):
    """Serve the service worker (static caching and Web Push) at the site root."""
    response = render(request, 'school/sw.js', content_type='application/javascript')
    response['Service-Worker-Allowed'] = '/'
    response['Cache-Control'] = 'no-cache'
    return response
