"""صفحة الدرس للطالب، وأوراق العمل والتسليم والتصحيح للمعلم."""
import logging
from datetime import datetime, time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_POST

from .curriculum_assistant import curriculum_settings, curriculum_video_resource, is_grade_four
from .curriculum_assistant_views import (
    _admin_only,
    _audit,
    _curriculum_permission,
    _managed_curriculum_sources,
    _role,
    _student,
    _student_is_supported,
    _teacher_curriculum_scope,
)
from open_learning.google_drive import GoogleDriveService
from .curriculum_files import UploadRejected, process_upload
from .models import (
    Class,
    CurriculumLesson,
    CurriculumLessonContent,
    CurriculumLessonVideo,
    CurriculumSource,
    CurriculumWorksheet,
    CurriculumWorksheetSubmission,
    Student,
)

logger = logging.getLogger(__name__)

LESSON_TABS = ('explain', 'practice', 'video', 'sheets', 'ask')
MAX_NOTE_LENGTH = 1000


# ───────────────────────── أدوات مشتركة ─────────────────────────

def _worksheet_light():
    return CurriculumWorksheet.objects.all()


def _submission_light():
    return CurriculumWorksheetSubmission.objects.all()


WORKSHEET_FOLDER = 'أوراق عمل المنهاج'


class DriveUnavailable(Exception):
    pass


def _drive_upload(name, content_type, data, folders):
    """يرفع الملف إلى Google Drive ويعيد معرّفه؛ يرفع DriveUnavailable برسالة عربية عند الفشل."""
    service = GoogleDriveService()
    if not service.is_connected():
        raise DriveUnavailable('Google Drive غير متصل بالمنصة حاليًا، فلم يُحفظ الملف. أبلغ الإدارة لإعادة الربط.')
    try:
        result = service.upload_to_folder_path(name, data, content_type, folders)
    except Exception:
        logger.exception('Curriculum worksheet Drive upload failed')
        raise DriveUnavailable('تعذّر حفظ الملف في Google Drive الآن. حاول بعد قليل.')
    return result['id']


def _drive_delete(*file_ids):
    ids = [value for value in file_ids if value]
    if not ids:
        return
    try:
        service = GoogleDriveService()
        for file_id in ids:
            service.delete_file(file_id)
    except Exception:
        logger.exception('Curriculum worksheet Drive delete failed')


def _drive_response(file_id, content_type, filename):
    if not file_id:
        raise Http404()
    try:
        data, _mime, _name = GoogleDriveService().download_file(file_id)
    except Exception:
        logger.exception('Curriculum worksheet Drive download failed')
        raise Http404()
    return _file_response(data, content_type, filename)


def _worksheet_folders(lesson, student_class, kind):
    return [WORKSHEET_FOLDER, f'الصف {lesson.source.grade_level}', lesson.source.subject_name, str(student_class.name), kind]


def _deadline_passed(worksheet, when=None):
    if not worksheet.due_date:
        return False
    when = when or timezone.localtime()
    end_of_day = timezone.make_aware(datetime.combine(worksheet.due_date, time.max))
    return when > end_of_day


def _managed_classes(request):
    """الشعب التي يستطيع المستخدم نشر أوراق لها (الصف الرابع حالياً)."""
    if _admin_only(request):
        return [row for row in Class.objects.order_by('name') if is_grade_four(row.name)]
    teacher, codes = _teacher_curriculum_scope(request)
    if not teacher or not codes:
        return []
    return [row for row in teacher.classes.order_by('name') if is_grade_four(row.name)]


def _can_manage_worksheet(request, worksheet):
    if not _curriculum_permission(request, 'view'):
        return False
    if _admin_only(request):
        return True
    class_ids = {row.pk for row in _managed_classes(request)}
    sources = _managed_curriculum_sources(request, published_only=False)
    return (
        worksheet.student_class_id in class_ids
        and sources.filter(pk=worksheet.lesson.source_id).exists()
    )


def _teacher_gate(request):
    """يعيد redirect إن لم يكن المستخدم معلماً أو مديراً يملك الصلاحية."""
    if not _curriculum_permission(request, 'view') or _role(request) == 'student':
        messages.error(request, 'ليس لديك صلاحية إدارة أوراق عمل المنهاج.')
        return redirect('dashboard')
    return None


def _status_for(worksheet, submission):
    """حالة ورقة عمل عند طالب: pending / late / submitted / graded."""
    if submission and submission.score is not None:
        return 'graded'
    if submission:
        return 'submitted'
    if _deadline_passed(worksheet):
        return 'late'
    return 'pending'


STATUS_LABELS = {
    'pending': ('لم تُسلَّم بعد', 'warn'),
    'late': ('انتهى الموعد ولم تُسلَّم', 'bad'),
    'submitted': ('سُلّمت وبانتظار التصحيح', 'info'),
    'graded': ('تم التصحيح', 'ok'),
}


def _file_response(data, content_type, filename):
    response = HttpResponse(bytes(data), content_type=content_type)
    response['Content-Disposition'] = content_disposition_header(False, filename)
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "sandbox; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'"
    response['Cache-Control'] = 'private, no-store'
    return response


# ───────────────────────── الطالب ─────────────────────────

def _student_gate(request):
    student = _student(request)
    if not student:
        if _admin_only(request):
            return None, redirect('curriculum_assistant_admin')
        if _role(request) == 'teacher':
            return None, redirect('curriculum_worksheets_manage')
        messages.error(request, 'هذه الصفحة لحسابات الطلاب.')
        return None, redirect('dashboard')
    return student, None


def _published_sources():
    return CurriculumSource.objects.filter(grade_level=4, status='published').order_by('term', 'subject_name')


def _student_worksheets(student, lesson_ids=None, lesson=None):
    """أوراق العمل المنشورة لشعبة الطالب، مع تسليمه لكل ورقة."""
    qs = _worksheet_light().filter(
        is_published=True,
        student_class=student.student_class,
        lesson__source__status='published',
        lesson__source__grade_level=4,
    ).select_related('lesson', 'lesson__source')
    if lesson is not None:
        qs = qs.filter(lesson=lesson)
    elif lesson_ids is not None:
        qs = qs.filter(lesson_id__in=lesson_ids)
    sheets = list(qs.order_by('due_date', '-created_at'))
    submissions = {
        row.worksheet_id: row
        for row in _submission_light().filter(student=student, worksheet__in=sheets)
    }
    rows = []
    for sheet in sheets:
        submission = submissions.get(sheet.pk)
        status = _status_for(sheet, submission)
        label, tone = STATUS_LABELS[status]
        rows.append({
            'sheet': sheet,
            'submission': submission,
            'status': status,
            'status_label': label,
            'tone': tone,
            'can_submit': not (submission and submission.score is not None),
        })
    return rows


@login_required
def curriculum_lessons_hub(request):
    student, redirect_response = _student_gate(request)
    if redirect_response:
        return redirect_response
    supported = _student_is_supported(student)
    settings_obj = curriculum_settings()
    sources = list(_published_sources().prefetch_related('lessons')) if supported else []
    source_id = request.GET.get('source')
    selected = next((row for row in sources if str(row.pk) == str(source_id)), None) or next(iter(sources), None)

    lesson_ids = [lesson.pk for row in sources for lesson in row.lessons.all()]
    video_counts = dict(
        CurriculumLessonVideo.objects.filter(lesson_id__in=lesson_ids, is_active=True)
        .values('lesson_id').annotate(n=Count('pk')).values_list('lesson_id', 'n')
    )
    sheet_rows = _student_worksheets(student, lesson_ids=lesson_ids) if supported else []
    by_lesson = {}
    for row in sheet_rows:
        by_lesson.setdefault(row['sheet'].lesson_id, []).append(row)

    units = []
    if selected:
        for lesson in selected.lessons.all():
            rows = by_lesson.get(lesson.pk, [])
            entry = {
                'lesson': lesson,
                'videos': video_counts.get(lesson.pk, 0),
                'sheets': len(rows),
                'open': sum(1 for r in rows if r['status'] in ('pending', 'late')),
                'graded': sum(1 for r in rows if r['status'] == 'graded'),
            }
            if not units or units[-1]['title'] != (lesson.unit_title or 'دروس المادة'):
                units.append({'title': lesson.unit_title or 'دروس المادة', 'lessons': []})
            units[-1]['lessons'].append(entry)

    todo = [r for r in sheet_rows if r['status'] in ('pending', 'late')]
    return render(request, 'school/curriculum_lessons_hub.html', {
        'student': student,
        'supported': supported,
        'assistant_enabled': settings_obj.enabled,
        'sources': sources,
        'selected_source': selected,
        'units': units,
        'todo': todo,
    })


@login_required
def curriculum_lesson_student(request, lesson_id):
    is_preview = False
    student = _student(request)
    if student:
        if not _student_is_supported(student):
            messages.error(request, 'هذا الدرس غير متاح لهذا الحساب.')
            return redirect('dashboard')
    elif _admin_only(request):
        is_preview = True
    else:
        messages.error(request, 'هذه الصفحة لحسابات الطلاب.')
        return redirect('dashboard')

    lesson = get_object_or_404(
        CurriculumLesson.objects.select_related('source'),
        pk=lesson_id, source__grade_level=4, source__status='published',
    )
    tab = request.GET.get('tab')
    tab = tab if tab in LESSON_TABS else 'explain'
    settings_obj = curriculum_settings()

    siblings = list(CurriculumLesson.objects.filter(
        source=lesson.source, unit_order=lesson.unit_order,
    ).order_by('lesson_order'))
    all_lessons = list(lesson.source.lessons.order_by('unit_order', 'lesson_order'))
    index = next((i for i, row in enumerate(all_lessons) if row.pk == lesson.pk), 0)
    previous_lesson = all_lessons[index - 1] if index > 0 else None
    next_lesson = all_lessons[index + 1] if index + 1 < len(all_lessons) else None

    if is_preview:
        sheets = [
            {'sheet': sheet, 'submission': None, 'status': 'pending', 'status_label': '', 'tone': 'warn', 'can_submit': False}
            for sheet in _worksheet_light().filter(lesson=lesson, is_published=True).select_related('student_class')
        ]
    else:
        sheets = _student_worksheets(student, lesson=lesson)

    pages = list(lesson.pages.order_by('pdf_page_number'))
    content = CurriculumLessonContent.objects.filter(lesson=lesson).first()
    if content and not (content.is_published or is_preview):
        content = None
    questions = list(lesson.quiz_questions.all()) if content else []
    return render(request, 'school/curriculum_lesson.html', {
        'content': content,
        'questions': questions,
        'lesson': lesson,
        'source': lesson.source,
        'tab': tab,
        'is_preview': is_preview,
        'pages': pages,
        'videos': curriculum_video_resource(lesson.source, lesson),
        'sheets': sheets,
        'open_sheets': sum(1 for r in sheets if r['status'] in ('pending', 'late')),
        'siblings': siblings,
        'previous_lesson': previous_lesson,
        'next_lesson': next_lesson,
        'assistant_enabled': settings_obj.enabled,
        'max_note_length': MAX_NOTE_LENGTH,
    })


@login_required
@require_POST
def curriculum_worksheet_submit(request, worksheet_id):
    student = _student(request)
    if not _student_is_supported(student):
        messages.error(request, 'لا يمكنك تسليم هذه الورقة.')
        return redirect('dashboard')
    worksheet = get_object_or_404(
        _worksheet_light().select_related('lesson__source'),
        pk=worksheet_id, is_published=True, student_class=student.student_class,
        lesson__source__status='published', lesson__source__grade_level=4,
    )
    back = f"{reverse('curriculum_lesson_student', args=[worksheet.lesson_id])}?tab=sheets"
    existing = _submission_light().filter(worksheet=worksheet, student=student).first()
    if existing and existing.score is not None:
        messages.error(request, 'تم تصحيح حلّك بالفعل، ولا يمكن تغييره.')
        return redirect(back)
    try:
        name, content_type, data = process_upload(request.FILES.get('solution'))
    except UploadRejected as exc:
        messages.error(request, str(exc))
        return redirect(back)
    note = str(request.POST.get('student_note') or '').strip()[:MAX_NOTE_LENGTH]
    try:
        drive_id = _drive_upload(
            f'{student.pk}-{worksheet.pk}-{name}', content_type, data,
            _worksheet_folders(worksheet.lesson, worksheet.student_class, 'حلول الطلاب'),
        )
    except DriveUnavailable as exc:
        messages.error(request, str(exc))
        return redirect(back)
    old_id = existing.google_drive_file_id if existing else ''
    try:
        CurriculumWorksheetSubmission.objects.update_or_create(
            worksheet=worksheet, student=student,
            defaults={
                'file_name': name, 'content_type': content_type, 'file_size': len(data),
                'google_drive_file_id': drive_id, 'student_note': note, 'submitted_at': timezone.now(),
            },
        )
    except Exception:
        _drive_delete(drive_id)
        raise
    _drive_delete(old_id)
    messages.success(request, 'وصل حلّك إلى المعلم. بالتوفيق!')
    return redirect(back)


@login_required
def curriculum_worksheet_file(request, worksheet_id):
    worksheet = get_object_or_404(CurriculumWorksheet.objects.select_related('lesson__source'), pk=worksheet_id)
    allowed = False
    student = _student(request)
    if student:
        allowed = bool(
            worksheet.is_published and _student_is_supported(student)
            and worksheet.student_class_id == student.student_class_id
            and worksheet.lesson.source.status == 'published'
        )
    else:
        allowed = _can_manage_worksheet(request, worksheet)
    if not allowed:
        raise Http404()
    return _drive_response(worksheet.google_drive_file_id, worksheet.content_type, worksheet.file_name)


@login_required
def curriculum_submission_file(request, submission_id):
    submission = get_object_or_404(
        CurriculumWorksheetSubmission.objects.select_related('worksheet__lesson__source', 'student'),
        pk=submission_id,
    )
    student = _student(request)
    if student:
        allowed = submission.student_id == student.pk
    else:
        allowed = _can_manage_worksheet(request, submission.worksheet)
    if not allowed:
        raise Http404()
    return _drive_response(submission.google_drive_file_id, submission.content_type, submission.file_name)


# ───────────────────────── المعلم ─────────────────────────

def _scoped_worksheets(request):
    class_ids = [row.pk for row in _managed_classes(request)]
    sources = _managed_curriculum_sources(request, published_only=False)
    return _worksheet_light().filter(
        student_class_id__in=class_ids, lesson__source__in=sources,
    ).select_related('lesson', 'lesson__source', 'student_class')


@login_required
def curriculum_worksheets_manage(request):
    gate = _teacher_gate(request)
    if gate:
        return gate
    classes = _managed_classes(request)
    class_ids = [row.pk for row in classes]
    sources = _managed_curriculum_sources(request, published_only=False)
    lessons = list(
        CurriculumLesson.objects.filter(source__in=sources).select_related('source')
        .order_by('source__subject_name', 'source__term', 'unit_order', 'lesson_order')
    )
    lesson_map = {row.pk: row for row in lessons}

    if request.method == 'POST':
        action = request.POST.get('action', '')
        if action == 'create':
            return _create_worksheet(request, classes, lesson_map)
        worksheet = get_object_or_404(_scoped_worksheets(request), pk=request.POST.get('worksheet_id'))
        if action in {'publish', 'unpublish'}:
            if not _curriculum_permission(request, 'add'):
                messages.error(request, 'ليس لديك صلاحية نشر أوراق العمل.')
            else:
                worksheet.is_published = action == 'publish'
                if worksheet.is_published and not worksheet.published_at:
                    worksheet.published_at = timezone.now()
                worksheet.save(update_fields=['is_published', 'published_at'])
                _audit(request.user, 'نشر ورقة عمل منهاج' if worksheet.is_published else 'إخفاء ورقة عمل منهاج', str(worksheet))
                messages.success(request, 'تم نشر الورقة للطلاب.' if worksheet.is_published else 'تم إخفاء الورقة عن الطلاب.')
        elif action == 'delete':
            if not _curriculum_permission(request, 'delete'):
                messages.error(request, 'ليس لديك صلاحية حذف أوراق العمل.')
            else:
                details = str(worksheet)
                drive_ids = [worksheet.google_drive_file_id] + list(
                    worksheet.submissions.values_list('google_drive_file_id', flat=True)
                )
                worksheet.delete()
                _drive_delete(*drive_ids)
                _audit(request.user, 'حذف ورقة عمل منهاج', details)
                messages.success(request, 'تم حذف الورقة وتسليماتها.')
        return redirect('curriculum_worksheets_manage')

    worksheets = list(
        _scoped_worksheets(request).annotate(
            submitted=Count('submissions', distinct=True),
            graded=Count('submissions', filter=Q(submissions__score__isnull=False), distinct=True),
        ).order_by('-created_at')
    )
    student_counts = {
        row['student_class_id']: row['n']
        for row in Student.objects.filter(student_class_id__in=class_ids)
        .values('student_class_id').annotate(n=Count('pk'))
    }
    for sheet in worksheets:
        sheet.class_size = student_counts.get(sheet.student_class_id, 0)
        sheet.waiting = sheet.submitted - sheet.graded
    return render(request, 'school/curriculum_worksheets_manage.html', {
        'worksheets': worksheets,
        'lessons': lessons,
        'classes': classes,
        'can_add': _curriculum_permission(request, 'add'),
        'can_delete': _curriculum_permission(request, 'delete'),
        'is_admin': _admin_only(request),
    })


def _create_worksheet(request, classes, lesson_map):
    if not _curriculum_permission(request, 'add'):
        messages.error(request, 'ليس لديك صلاحية رفع أوراق العمل.')
        return redirect('curriculum_worksheets_manage')
    title = str(request.POST.get('title') or '').strip()[:160]
    try:
        lesson = lesson_map.get(int(request.POST.get('lesson_id') or 0))
    except ValueError:
        lesson = None
    student_class = next((row for row in classes if str(row.pk) == str(request.POST.get('class_id'))), None)
    if not title:
        messages.error(request, 'اكتب عنواناً للورقة.')
    elif not lesson:
        messages.error(request, 'اختر الدرس من قائمة دروسك.')
    elif not student_class:
        messages.error(request, 'اختر الشعبة من شعبك.')
    else:
        try:
            name, content_type, data = process_upload(request.FILES.get('file'))
        except UploadRejected as exc:
            messages.error(request, str(exc))
            return redirect('curriculum_worksheets_manage')
        due = None
        raw_due = str(request.POST.get('due_date') or '').strip()
        if raw_due:
            try:
                due = datetime.strptime(raw_due, '%Y-%m-%d').date()
            except ValueError:
                messages.error(request, 'تاريخ التسليم غير صالح.')
                return redirect('curriculum_worksheets_manage')
        try:
            max_score = min(100, max(1, int(request.POST.get('max_score') or 10)))
        except ValueError:
            max_score = 10
        publish = request.POST.get('publish') == 'on'
        try:
            drive_id = _drive_upload(name, content_type, data, _worksheet_folders(lesson, student_class, 'أوراق العمل'))
        except DriveUnavailable as exc:
            messages.error(request, str(exc))
            return redirect('curriculum_worksheets_manage')
        worksheet = CurriculumWorksheet.objects.create(
            lesson=lesson, student_class=student_class, title=title,
            instructions=str(request.POST.get('instructions') or '').strip()[:2000],
            file_name=name, content_type=content_type, file_size=len(data), google_drive_file_id=drive_id,
            due_date=due, max_score=max_score, is_published=publish,
            published_at=timezone.now() if publish else None, created_by=request.user,
        )
        _audit(request.user, 'رفع ورقة عمل منهاج', str(worksheet))
        messages.success(
            request,
            'نُشرت الورقة للطلاب.' if publish else 'حُفظت الورقة مسودة، وستظهر للطلاب عند نشرها.',
        )
    return redirect('curriculum_worksheets_manage')


@login_required
def curriculum_worksheet_detail(request, worksheet_id):
    gate = _teacher_gate(request)
    if gate:
        return gate
    worksheet = get_object_or_404(_scoped_worksheets(request), pk=worksheet_id)

    if request.method == 'POST':
        if not _curriculum_permission(request, 'add'):
            messages.error(request, 'ليس لديك صلاحية تصحيح التسليمات.')
            return redirect('curriculum_worksheet_detail', worksheet_id=worksheet.pk)
        submission = get_object_or_404(
            _submission_light(), pk=request.POST.get('submission_id'), worksheet=worksheet,
        )
        raw_score = str(request.POST.get('score') or '').strip()
        try:
            score = int(raw_score)
        except ValueError:
            score = -1
        if score < 0 or score > worksheet.max_score:
            messages.error(request, f'الدرجة يجب أن تكون بين 0 و{worksheet.max_score}.')
        else:
            submission.score = score
            submission.teacher_comment = str(request.POST.get('teacher_comment') or '').strip()[:1000]
            submission.graded_by = request.user
            submission.graded_at = timezone.now()
            submission.save(update_fields=['score', 'teacher_comment', 'graded_by', 'graded_at'])
            _audit(request.user, 'تصحيح تسليم ورقة عمل', f'{submission.student.full_name} — {worksheet.title}: {score}')
            messages.success(request, f'تم حفظ درجة {submission.student.full_name}.')
        keep = request.POST.get('filter', '')
        suffix = f'?filter={keep}' if keep in ('missing', 'waiting', 'graded') else ''
        return redirect(f"{reverse('curriculum_worksheet_detail', args=[worksheet.pk])}{suffix}")

    submissions = {
        row.student_id: row
        for row in _submission_light().filter(worksheet=worksheet)
    }
    rows = []
    for student in Student.objects.filter(student_class=worksheet.student_class).order_by('display_order', 'full_name'):
        submission = submissions.get(student.pk)
        state = 'missing' if not submission else ('graded' if submission.score is not None else 'waiting')
        rows.append({
            'student': student, 'submission': submission, 'state': state,
            'late': bool(submission and worksheet.due_date and _deadline_passed(worksheet, timezone.localtime(submission.submitted_at))),
        })
    counts = {key: sum(1 for r in rows if r['state'] == key) for key in ('missing', 'waiting', 'graded')}
    flt = request.GET.get('filter')
    visible = [r for r in rows if r['state'] == flt] if flt in counts else rows
    return render(request, 'school/curriculum_worksheet_detail.html', {
        'worksheet': worksheet,
        'rows': visible,
        'counts': counts,
        'total': len(rows),
        'filter': flt if flt in counts else '',
    })
