"""إدارة المنصة: السجل المركزي لكل جدول يمكن للمدير تفريغه.

قاعدة المشروع: كل ميزة جديدة تخزّن سجلات تُضاف هنا في SECTIONS، أو في KEPT_TABLES مع سبب
الإبقاء عليها. الاختبار test_data_maintenance يفشل إن نُسي أي جدول.
"""
import logging
from dataclasses import dataclass, field

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import connection, transaction
from django.shortcuts import redirect, render

from open_learning import enhancement_models as ol_extra
from open_learning import learning_models as ol_learning
from open_learning import models as ol
from open_learning import progress_models as ol_progress
from open_learning.google_drive import GoogleDriveService

from . import models as m
from .app_models import AppInstall
from .online_exam_models import OnlineExam, OnlineExamAttempt, OnlineExamQuestion
from .public_models import SchoolPublicSettings
from .supervisor_followup_models import SupervisorVisitFollowup
from .teacher_records_models import ClassSubjectMapping, CurriculumProgressRecord, TeacherTrainingRecord

logger = logging.getLogger(__name__)

# الكلمة التي يكتبها المدير بيده؛ YES مقبولة للتوافق مع النماذج السابقة.
CONFIRM_WORD = 'حذف'
CONFIRM_VALUES = (CONFIRM_WORD, 'YES')


class MaintenanceError(RuntimeError):
    """رسالة آمنة تُعرض للمدير عند تعذّر التفريغ دون حذف أي سجل."""


@dataclass(frozen=True)
class Section:
    key: str
    label: str
    models: tuple                       # تُحذف بهذا الترتيب، ومجموعها هو العدد المعروض
    parts: tuple = ()                   # (الموديل، التسمية): تفصيل يُعرض تحت الاسم
    drive: tuple = ()                   # (الموديل، شروط التصفية): ملفات Drive التي تُنقل للسلة
    files: tuple = ()                   # موديلات لها حقل file محفوظ في تخزين الموقع
    note: str = ''


@dataclass(frozen=True)
class Group:
    title: str
    icon: str
    sections: tuple = field(default_factory=tuple)


GROUPS = (
    Group('الطلاب', 'bi-people-fill', (
        Section('leaves', 'أذونات المغادرة', (m.StudentLeave,)),
        Section('notes', 'ملاحظات الطلاب', (m.Note,)),
        Section('lateness', 'تأخيرات الطلاب', (m.StudentLateness,)),
        Section('absence', 'غياب الطلاب', (m.StudentAbsence,)),
        Section('warnings', 'إنذارات الطلاب', (m.StudentWarning,)),
        Section('summons', 'استدعاءات أولياء الأمور', (m.GuardianSummons,)),
        Section('survey', 'المسوح الصحية والاجتماعية', (m.StudentSurvey,)),
        Section('survey_followups', 'متابعة الميداني لتقسيمات المسح', (m.SurveyFieldFollowUp,)),
        Section('guardian_links', 'روابط أولياء الأمور بالطلاب', (ol_extra.GuardianStudentLink,)),
    )),
    Group('العلامات والامتحانات والشهادات', 'bi-award-fill', (
        Section('student_marks', 'علامات الطلاب المسحوبة من الإيسكول', (m.MarkEdit, m.StudentMark, m.MarksSubject),
                parts=((m.StudentMark, 'علامة'), (m.MarksSubject, 'مبحث'), (m.MarkEdit, 'تعديل على المنصة')),
                note='يمكن سحبها من الإيسكول مرة أخرى، أما التعديلات التي أُجريت على المنصة فلا تعود.'),
        Section('results_sheets', 'الجدول المدرسي وشهادات الطلاب', (m.ResultsSheet,),
                note='يحذف التعديلات اليدوية وأيام الدوام وتواريخ التوقيع والملحوظات المحفوظة.'),
        Section('levels', 'مستويات الطلاب', (m.StudentLevel,)),
        Section('exams', 'تحليل الامتحانات', (m.ExamAnalysis,)),
        Section('exam_writer', 'الاختبارات المكتوبة والأسئلة المحفوظة', (m.ExamPaper,)),
        Section('online_exam_attempts', 'نتائج الطلاب في الامتحانات الإلكترونية', (OnlineExamAttempt,),
                note='يحذف إجابات الطلاب وعلاماتهم فقط، وتبقى الامتحانات وأسئلتها.'),
        Section('online_exams', 'الامتحانات الإلكترونية بأسئلتها ونتائجها', (OnlineExam,),
                parts=((OnlineExamQuestion, 'سؤال'), (OnlineExamAttempt, 'محاولة طالب'))),
        Section('exam_fonts', 'خطوط الاختبارات المرفوعة', (m.ExamFont,), files=(m.ExamFont,)),
        Section('nominations', 'ترشيحات المتفوقين', (m.Nomination,)),
        Section('certificates', 'شهادات التقدير', (m.Certificate,)),
    )),
    Group('المعلمون والزيارات', 'bi-person-badge-fill', (
        Section('teacher_notes', 'ملاحظات المعلمين', (m.TeacherNote,)),
        Section('meetings', 'اجتماعات المعلمين', (m.Meeting,)),
        Section('schedule', 'الجدول اليومي للمعلمين', (m.TeacherScheduleEntry,)),
        Section('class_subjects', 'مواد الصفوف', (ClassSubjectMapping,)),
        Section('teacher_followups', 'متابعة المعلمين', (m.TeacherFollowup,)),
        Section('followup_register_settings', 'بنود دفاتر متابعة المعلمين وأوزانها',
                (m.TeacherFollowupRegisterSettings,)),
        Section('curriculum', 'سجل متابعة ما قطع من المنهاج', (CurriculumProgressRecord,)),
        Section('training', 'سجل الدورات', (TeacherTrainingRecord,)),
        Section('visits', 'زيارات المشرفين', (m.SupervisorVisit,), note='يحذف معها متابعات الإدارة لها.'),
        Section('supervisor_followups', 'متابعات الإدارة لزيارات المشرفين', (SupervisorVisitFollowup,)),
        Section('inspection_visits', 'الزيارات الإشرافية', (m.InspectionVisit,)),
        Section('visit_program', 'برنامج الزيارات', (m.VisitProgram,)),
        Section('visit_program_files', 'ملفات برنامج الزيارات', (m.VisitProgramDriveFile,),
                drive=((m.VisitProgramDriveFile, {}),)),
        Section('reciprocal_visits', 'الزيارات التبادلية', (m.ReciprocalVisit,)),
        Section('external_school_visits', 'الزيارات إلى مدارس أخرى', (m.ExternalSchoolVisit,)),
        Section('kindergarten_visits', 'تقارير زيارات مربيات رياض الأطفال', (m.KindergartenVisitReport,),
                parts=((m.KindergartenVisitAttachment, 'مرفق'),), files=(m.KindergartenVisitAttachment,)),
        Section('teacher_plans', 'خطط المعلمين المرفوعة', (ol.TeacherPlan,),
                parts=((ol.TeacherPlanFile, 'ملف'),), drive=((ol.TeacherPlanFile, {}),)),
        Section('weekly_plans', 'الخطط الأسبوعية ومراجعاتها', (ol.WeeklyPlan,)),
    )),
    Group('التعليم المساند', 'bi-life-preserver', (
        Section('support_executions', 'متابعات تنفيذ التعليم المساند', (m.SupportLessonExecution,)),
        Section('support_education', 'تكليفات التعليم المساند ومتابعاتها',
                (m.SupportLessonExecution, m.SupportLessonAssignment),
                parts=((m.SupportLessonAssignment, 'تكليف'), (m.SupportLessonExecution, 'متابعة'))),
        Section('support_attendance', 'بصمات دوام المعلمين المساندين', (m.SupportTeacherAttendance,)),
    )),
    Group('السجلات واللجان', 'bi-journals', (
        Section('incoming', 'سجل الوارد', (m.IncomingLetter,)),
        Section('outgoing', 'سجل الصادر', (m.OutgoingLetter,)),
        Section('no_objections', 'لا مانع', (m.NoObjection,)),
        Section('library_loans', 'إعارات المكتبة', (m.LibraryLoan,)),
        Section('lab_registers', 'سجلات المختبرات', (m.LabRegisterEntry,)),
        Section('health_records', 'سجلات اللجنة الصحية', (m.HealthCommitteeRecord,)),
        Section('health_forms', 'نماذج اللجنة الصحية الرسمية وملفاتها', (m.HealthCommitteeOfficialForm,),
                parts=((m.HealthCommitteeDriveFile, 'ملف'),), drive=((m.HealthCommitteeDriveFile, {}),),
                note='يحذف أيضاً التوقيعات المحفوظة، ومنها توقيع المدير وخاتم المدرسة على شهادات الطلاب.'),
        Section('health_plan', 'ملف خطة اللجنة الصحية', (m.HealthCommitteePlanFile,),
                drive=((m.HealthCommitteePlanFile, {}),)),
        Section('social_committee', 'اللجنة الاجتماعية (المدفوعات والمشتريات)',
                (m.SocialCommitteePayment, m.SocialCommitteeExpense),
                parts=((m.SocialCommitteePayment, 'مدفوعات'), (m.SocialCommitteeExpense, 'مشتريات'))),
        Section('warden_followups', 'متابعات الآذنة', (m.WardenFollowup,)),
        Section('school_radio', 'ملف الإذاعة المدرسية وصورها', (ol.SchoolRadioEntry,),
                parts=((ol.SchoolRadioFile, 'صورة/ملف محفوظ في Google Drive'),),
                note='يحذف مجلد الإذاعة من Google Drive نهائياً.'),
    )),
    Group('التعلم المفتوح ومساعد المنهاج', 'bi-book-half', (
        Section('learning_progress', 'نتائج الطلاب في الدروس المفتوحة', (
            ol_progress.StudentLessonProgress, ol_learning.StudentActivityCompletion, ol_learning.QuizAttempt, ol_learning.AssignmentSubmission,
            ol_extra.LearningAchievement, ol_extra.RemediationPlan, ol_extra.LearningResourceFavorite, ol_extra.LearningResourceRating,
        ), note='يحذف تقدم الطلاب وإجاباتهم فقط، وتبقى الدروس.'),
        Section('learning_lessons', 'دروس التعلم المفتوح بكل محتواها', (ol.LearningLesson,),
                parts=((ol.LearningResource, 'مورد'), (ol_learning.LessonQuiz, 'اختبار'), (ol_learning.LessonAssignment, 'واجب')),
                drive=((ol.LearningResource, {}),), note='يحذف معها نتائج الطلاب فيها.'),
        Section('learning_library', 'مكتبة مصادر التعلم', (ol.LearningResourceLibrary,)),
        Section('ai_usage', 'سجل استخدام الذكاء الاصطناعي', (ol.AIUsageLog,)),
        Section('curriculum_worksheets', 'أوراق عمل المنهاج وحلول الطلاب', (m.CurriculumWorksheet,),
                parts=((m.CurriculumWorksheetSubmission, 'حل'),),
                drive=((m.CurriculumWorksheet, {}), (m.CurriculumWorksheetSubmission, {}))),
        Section('curriculum_conversations', 'محادثات مساعد المنهاج', (m.CurriculumConversation,)),
        Section('curriculum_answers', 'إجابات مساعد المنهاج المخزّنة', (m.CurriculumAnswerCache,)),
        Section('curriculum_sources', 'كتب المنهاج ودروسها وكل محتواها',
                (m.CurriculumConversation, m.CurriculumSource),
                parts=((m.CurriculumSource, 'كتاب'), (m.CurriculumLesson, 'درس'), (m.CurriculumPage, 'صفحة'),
                       (m.CurriculumConversation, 'محادثة')),
                drive=((m.CurriculumSource, {}), (m.CurriculumWorksheet, {}), (m.CurriculumWorksheetSubmission, {})),
                note='يتوقف مساعد المنهاج حتى تُرفع الكتب من جديد.'),
        Section('student_assistant_logs', 'سجل محادثات مساعد الطلاب', (m.StudentAssistantLog,)),
        Section('student_assistant_knowledge', 'إجابات مساعد الطلاب المعتمدة', (m.StudentAssistantKnowledge,)),
    )),
    Group('التواصل والمنصة', 'bi-chat-dots-fill', (
        Section('messages', 'الرسائل', (m.Message,)),
        Section('announcements', 'الإعلانات', (m.Announcement,)),
        Section('agenda', 'الأجندة', (m.Agenda,)),
        Section('notifications', 'الإشعارات', (m.Notification,)),
        Section('parent_messages', 'رسائل تهنئة الأهالي', (m.ParentMessage,)),
        Section('lesson_links', 'روابط الدروس', (m.LessonLink,)),
        Section('whatsapp_groups', 'روابط واتساب الصفوف', (m.WhatsAppGroup,)),
        Section('login_events', 'سجل عمليات الدخول وعدّادها', (m.LoginEvent, m.LoginCounter),
                parts=((m.LoginEvent, 'عملية دخول'),)),
        Section('push_subscriptions', 'اشتراكات إشعارات الأجهزة', (m.PushSubscription,),
                note='تتوقف الإشعارات على الأجهزة حتى يعيد أصحابها تفعيلها.'),
        Section('app_installs', 'إحصاءات تثبيت التطبيق', (AppInstall,)),
        Section('audit_log', 'سجل التعديلات', (m.AuditLog,),
                note='تبقى فيه عملية التفريغ نفسها باسم من نفّذها.'),
    )),
)

SECTIONS = {section.key: section for group in GROUPS for section in group.sections}


@dataclass(frozen=True)
class FullGroup:
    key: str
    label: str
    root: type
    first: tuple                        # سجلات مرتبطة تُحذف قبل الأصل (ومنها ما يمنع حذفه)
    role: str = ''                      # دور الحسابات التي تُحذف معه
    drive: tuple = ()
    files: tuple = ()
    note: str = ''


SUPPORT = (m.SupportLessonExecution, m.SupportLessonAssignment)
WORKSHEET_FILES = ((m.CurriculumWorksheet, {}), (m.CurriculumWorksheetSubmission, {}))

FULL_GROUPS = (
    FullGroup('students', 'الطلاب', m.Student, (
        m.Note, m.StudentLeave, m.StudentLateness, m.StudentAbsence, m.StudentLevel, m.StudentSurvey,
        m.LoginCounter, m.StudentWarning, m.GuardianSummons, m.StudentAssistantLog, m.CurriculumConversation,
    ), role='student', drive=((m.CurriculumWorksheetSubmission, {}),),
        note='يحذف حسابات دخولهم وعلاماتهم وغيابهم وملاحظاتهم ومسوحهم وترشيحاتهم.'),
    FullGroup('teachers', 'المعلمون', m.Teacher, (
        *SUPPORT, m.TeacherNote, m.Meeting, m.SupervisorVisit, m.InspectionVisit, m.VisitProgram,
        m.TeacherScheduleEntry, m.TeacherFollowup, m.ReciprocalVisit, m.ExternalSchoolVisit,
    ), role='teacher', drive=((ol.TeacherPlanFile, {}), (ol.LearningResource, {}),
                              (m.VisitProgramDriveFile, {'teacher__isnull': False})),
        files=(m.KindergartenVisitAttachment,),
        note='يحذف حسابات دخولهم وزياراتهم وخططهم واختباراتهم ودروسهم المفتوحة والتعليم المساند.'),
    FullGroup('classes', 'الصفوف', m.Class, (
        *SUPPORT, CurriculumProgressRecord, m.Student, m.TeacherScheduleEntry, m.WhatsAppGroup,
    ), drive=((ol.TeacherPlanFile, {}), *WORKSHEET_FILES),
        note='يحذف معها جميع الطلاب وعلاماتهم والجدول المدرسي والتعليم المساند وخطط المعلمين.'),
    FullGroup('subjects', 'المواد', m.Subject, (
        *SUPPORT, CurriculumProgressRecord, m.ExamPaper, OnlineExam, m.TeacherScheduleEntry,
    ), drive=((ol.TeacherPlanFile, {}), (ol.LearningResource, {})),
        note='يحذف معها الاختبارات المكتوبة والدروس المفتوحة وخطط المعلمين والتعليم المساند.'),
    FullGroup('wardens', 'الآذنة', m.Warden, (m.WardenFollowup,), role='warden',
              note='يحذف حسابات دخولهم ومتابعاتهم.'),
)

# جداول لا تُفرّغ عمداً: تفريغها يعطّل الدخول أو إعدادات المنصة ولا يدخل في «بداية عام جديد».
KEPT_TABLES = (
    (m.Profile, 'أدوار الحسابات', 'بدونها لا يستطيع أحد الدخول، وتُحذف مع حساب صاحبها.'),
    (m.UserPermission, 'صلاحيات الحسابات', 'تُعدّل من «الحسابات والصلاحيات»، وتُحذف مع حساب صاحبها.'),
    (m.SchoolInfo, 'بيانات المدرسة', 'الاسم والشعار والموقع المستخدمة في كل التقارير.'),
    (SchoolPublicSettings, 'إعدادات الواجهة العامة', 'إعدادات وليست سجلات.'),
    (m.StudentAssistantSettings, 'إعدادات مساعد الطلاب', 'إعدادات وليست سجلات.'),
    (m.CurriculumAssistantSettings, 'إعدادات مساعد المنهاج', 'إعدادات وليست سجلات.'),
    (m.ParentMessageSettings, 'تشغيل رسائل التهنئة', 'إعدادات وليست سجلات.'),
    (ol.GoogleDriveToken, 'ربط Google Drive', 'حذفه يقطع الوصول إلى كل ملفات المنصة.'),
)


def get_clearable_tables():
    """كل الأقسام بالصيغة (المفتاح، التسمية، الموديل الرئيس، [])."""
    return [(s.key, s.label, s.models[0], []) for s in SECTIONS.values()]


def table_counts(model_list):
    """أعداد كل الجداول في استعلام واحد، حتى لا تنتظر الصفحة عشرات الاستعلامات المنفصلة."""
    tables = sorted({model._meta.db_table for model in model_list})
    if not tables:
        return {}
    quote = connection.ops.quote_name
    sql = ' UNION ALL '.join(f'SELECT %s, COUNT(*) FROM {quote(table)}' for table in tables)
    with connection.cursor() as cursor:
        cursor.execute(sql, tables)
        return dict(cursor.fetchall())


def _drive_ids(specs):
    ids = set()
    for model, filters in specs:
        ids.update(model.objects.filter(**filters).exclude(google_drive_file_id='')
                   .values_list('google_drive_file_id', flat=True))
    return sorted(ids)


def _trash_drive_files(specs):
    """ينقل ملفات القسم إلى سلة Drive (تُستعاد خلال 30 يوماً) قبل حذف سجلاتها، ويوقف التفريغ إن تعذّر."""
    ids = _drive_ids(specs)
    if not ids:
        return 0
    service = GoogleDriveService()
    try:
        failed = service.trash_files(ids) if service.is_connected() else None
    except Exception as exc:
        logger.exception('Maintenance: Drive trash failed')
        raise MaintenanceError('تعذّر الوصول إلى Google Drive؛ لم تُحذف سجلات قاعدة البيانات.') from exc
    if failed is None:
        raise MaintenanceError('Google Drive غير متصل؛ أعد ربطه أولاً حتى لا تبقى الملفات دون سجل. لم يُحذف شيء.')
    if failed:
        raise MaintenanceError(
            f'تعذّر نقل {failed} من {len(ids)} ملف إلى سلة Google Drive؛ لم تُحذف سجلات قاعدة البيانات. أعد المحاولة.')
    return len(ids)


def _delete_all(model_list, file_models, role=''):
    """يحذف الكل أو لا شيء، ثم يحذف الملفات المحلية بعد نجاح الحذف."""
    stored = [(f.storage, f.name) for model in file_models
              for f in (row.file for row in model.objects.all()) if f]
    with transaction.atomic():
        for model in model_list:
            model.objects.all().delete()
        if role:
            User.objects.filter(profile__role=role).delete()
    for storage, name in stored:
        try:
            storage.delete(name)
        except Exception:
            logger.exception('Maintenance: stored file delete failed')


def clear_section(section):
    """يفرّغ قسماً واحداً ويعيد رسالة بما حُذف."""
    if section.key == 'school_radio':
        from open_learning.radio_maintenance import SchoolRadioMaintenanceError, clear_school_radio_records
        try:
            result = clear_school_radio_records()
        except SchoolRadioMaintenanceError as exc:
            raise MaintenanceError(str(exc)) from exc
        return f"{section.label}: {result['entry_count']} إذاعة و{result['file_count']} ملف"
    count = sum(table_counts(section.models).values())
    trashed = _trash_drive_files(section.drive)
    _delete_all(section.models, section.files)
    return f'{section.label}: {count} سجل' + (f' و{trashed} ملف إلى سلة Google Drive' if trashed else '')


def clear_full_group(group):
    count = group.root.objects.count()
    trashed = _trash_drive_files(group.drive)
    _delete_all((*group.first, group.root), group.files, group.role)
    return f'{group.label} وجميع بياناتهم المرتبطة: {count}' + (
        f' و{trashed} ملف إلى سلة Google Drive' if trashed else '')


def _rows(counts):
    groups = []
    for group in GROUPS:
        items = []
        for s in group.sections:
            count = sum(counts[model._meta.db_table] for model in s.models)
            items.append({
                'key': s.key, 'label': s.label, 'count': count, 'note': s.note,
                'detail': '، '.join(f'{counts[model._meta.db_table]} {name}' for model, name in s.parts) if count else '',
            })
        groups.append({'title': group.title, 'icon': group.icon, 'items': items,
                       'total': sum(item['count'] for item in items)})
    return groups


@login_required
def reset_data(request):
    from .views import log_action

    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    if request.method == 'POST':
        if request.POST.get('confirm', '').strip() not in CONFIRM_VALUES:
            messages.error(request, f'لم يُحذف شيء: يجب كتابة كلمة «{CONFIRM_WORD}» للتأكيد')
            return redirect('reset_data')
        action, key = request.POST.get('action', ''), request.POST.get('key', '')
        if action == 'flush_one':
            target, clear = SECTIONS.get(key), clear_section
        elif action == 'flush_related':
            target, clear = {g.key: g for g in FULL_GROUPS}.get(key), clear_full_group
        else:
            target = clear = None
        if target is None:
            messages.error(request, 'قسم غير معروف')
            return redirect('reset_data')
        try:
            summary = clear(target)
        except MaintenanceError as exc:
            messages.error(request, str(exc))
        except Exception:
            logger.exception('Maintenance: clearing %s failed', key)
            messages.error(request, f'تعذّر تفريغ «{target.label}»؛ لم تُحذف سجلات قاعدة البيانات.')
        else:
            log_action(request.user, f'تفريغ {target.label}'[:255], summary)
            messages.success(request, f'تم تفريغ {summary}')
        return redirect('reset_data')

    needed = {g.root for g in FULL_GROUPS}
    for section in SECTIONS.values():
        needed.update(section.models)
        needed.update(model for model, _ in section.parts)
    counts = table_counts(needed)
    groups = _rows(counts)
    return render(request, 'school/reset_data.html', {
        'groups': groups,
        'counts': [item for group in groups for item in group['items']],
        'full_groups': [{'key': g.key, 'label': g.label, 'note': g.note,
                         'count': counts[g.root._meta.db_table]} for g in FULL_GROUPS],
        'kept': [{'label': label, 'why': why} for _, label, why in KEPT_TABLES],
        'confirm_word': CONFIRM_WORD,
    })
