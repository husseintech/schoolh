"""الامتحانات الإلكترونية: إنشاء الامتحان، حلّه بوقت لكل سؤال، تصحيحه آلياً، ونتائج الصف.

- الوقت والتصحيح على الخادم وحده؛ صفحة الطالب لا تستلم الإجابة الصحيحة أبداً.
- كل إجابة تُحفظ فور اختيارها. إن انتهى وقت السؤال يُصحَّح ما اختاره الطالب، وإن لم يختر شيئاً فصفر.
- من دخل قبل «آخر موعد للدخول» يأخذ وقت أسئلته كاملاً.
- المعاينة للمعلم والمدير تعرض شاشة الطالب نفسها، وحالتها في الجلسة فقط فلا تُنشئ محاولة ولا علامة.
- بعد دخول أول طالب تُقفل نصوص الأسئلة وأوقاتها، ويبقى تصحيح الإجابة الصحيحة والعلامة مع إعادة الحساب.
"""
import json
import random
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import wraps
from secrets import token_hex

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .exam_writer_views import _teacher_classes, _teacher_subjects
from .models import Class, SchoolInfo, Student, Subject, Teacher
from .online_exam_models import OnlineExam, OnlineExamAttempt, OnlineExamQuestion, final_deadline

GRACE = timedelta(seconds=6)            # تأخر الشبكة في وصول الإجابة
MAX_QUESTIONS = 100
MAX_OPTIONS = 10
MIN_SECONDS, MAX_SECONDS = 5, 3600
TRUE_FALSE = ['صح', 'خطأ']
STATUS = {'answered': 'أجاب', 'timeout': 'انتهى الوقت', 'skipped': 'تخطّى السؤال'}


def num(value):
    """العلامة بلا أصفار زائدة: 2 بدل 2.00."""
    return f'{Decimal(value or 0):.2f}'.rstrip('0').rstrip('.')


def duration_text(seconds):
    minutes, rest = divmod(int(seconds or 0), 60)
    parts = ([f'{minutes} د'] if minutes else []) + ([f'{rest} ث'] if rest else [])
    return ' و'.join(parts) or '0 ث'


def _role(user):
    return getattr(getattr(user, 'profile', None), 'role', None)


def _teacher(user):
    return Teacher.objects.filter(user=user).first()


def staff_only(view):
    @never_cache
    @login_required
    @wraps(view)
    def inner(request, *args, **kwargs):
        if _role(request.user) not in ('admin', 'teacher'):
            messages.error(request, 'هذه الصفحة للمعلمين والإدارة فقط')
            return redirect('dashboard')
        return view(request, *args, **kwargs)
    return inner


def staff_exams(user):
    """المدير يرى كل الامتحانات، والمعلم امتحاناته فقط."""
    exams = OnlineExam.objects.select_related('subject', 'teacher')
    return exams if _role(user) == 'admin' else exams.filter(teacher__user=user)


def _choices(user):
    if _role(user) == 'admin':
        return Class.objects.order_by('name'), Subject.objects.order_by('name')
    teacher = _teacher(user)
    if not teacher:
        return Class.objects.none(), Subject.objects.none()
    return _teacher_classes(teacher), _teacher_subjects(teacher)


# ─── التصحيح والتوقيت ────────────────────────────────────────────────────────

def right_order(attempt, question):
    """ترتيب عمود الإجابات في التوصيل لهذا الطالب: خانة العرض ← رقم الزوج الأصلي."""
    order = list(range(len(question.options)))
    random.Random(f'{attempt.seed}:{question.pk}').shuffle(order)
    return order


def clean_value(question, raw):
    """إجابة الطالب بعد التحقق منها، أو None إن لم يجب. التوصيل يُحفظ بخانات العرض."""
    def index(value, size):
        return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < size else None
    if question.kind == 'match':
        size = len(question.options)
        if not isinstance(raw, list) or len(raw) != size:
            return None
        chosen, used = [], set()
        for item in raw:
            item = index(item, size)
            chosen.append(None if item in used else item)
            if item is not None:
                used.add(item)
        return chosen if used else None
    return index(raw, 2 if question.kind == 'truefalse' else len(question.options))


def points_for(attempt, question, value):
    if value is None:
        return Decimal(0)
    if question.kind != 'match':
        return question.points if value == question.correct else Decimal(0)
    order, pairs = right_order(attempt, question), question.options
    hits = sum(1 for i, slot in enumerate(value) if slot is not None and pairs[order[slot]][1] == pairs[i][1])
    return (question.points * hits / len(pairs)).quantize(Decimal('0.01'), ROUND_HALF_UP)


def _close_question(attempt, question, timed_out):
    value = attempt.answers.get(str(question.pk), {}).get('v')
    status = 'answered' if value is not None else 'timeout' if timed_out else 'skipped'
    attempt.answers[str(question.pk)] = {'v': value, 'p': str(points_for(attempt, question, value)), 's': status}
    attempt.position += 1
    attempt.question_started_at = None


def _total(attempt):
    return sum((Decimal(a['p']) for a in attempt.answers.values() if 'p' in a), Decimal(0))


def _finish(attempt, questions, now):
    while attempt.position < len(questions):
        _close_question(attempt, questions[attempt.position], True)
    attempt.question_started_at = None
    attempt.score = _total(attempt)
    attempt.finished_at = now


def advance(attempt, questions, now):
    """ينقل المحاولة إلى السؤال الصحيح: سؤال انتهى وقته يُغلق، ثم يبدأ وقت التالي عند عرضه."""
    if attempt.finished_at:
        return
    if now > final_deadline(attempt.exam, questions):
        _finish(attempt, questions, now)
        return
    if attempt.question_started_at and attempt.position < len(questions):
        question = questions[attempt.position]
        if now > attempt.question_started_at + timedelta(seconds=question.seconds) + GRACE:
            _close_question(attempt, question, True)
    if attempt.position >= len(questions):
        _finish(attempt, questions, now)
    elif attempt.question_started_at is None:
        attempt.question_started_at = now


def close_stale(exam, questions):
    """يُنهي محاولات من خرج ولم يعد بعد انتهاء الامتحان."""
    now = timezone.now()
    if now <= final_deadline(exam, questions):
        return
    with transaction.atomic():
        for attempt in exam.attempts.select_for_update().filter(finished_at=None):
            _finish(attempt, questions, now)
            attempt.save()


def regrade(exam):
    questions = list(exam.questions.all())
    for attempt in exam.attempts.select_for_update():
        for q in questions:
            answer = attempt.answers.get(str(q.pk))
            if answer and 's' in answer:
                answer['p'] = str(points_for(attempt, q, answer['v']))
        attempt.score = _total(attempt) if attempt.finished_at else 0
        attempt.save(update_fields=['answers', 'score'])


# ─── صفحات المعلم والمدير ───────────────────────────────────────────────────

@never_cache
@login_required
def home(request):
    role = _role(request.user)
    if role == 'student':
        return _student_home(request)
    if role not in ('admin', 'teacher'):
        messages.error(request, 'الامتحانات الإلكترونية للمعلمين والإدارة والطلاب فقط')
        return redirect('dashboard')
    exams = list(staff_exams(request.user).prefetch_related('classes', 'questions')
                 .annotate(done=Count('attempts', filter=Q(attempts__finished_at__isnull=False))))
    sizes = dict(Student.objects.filter(student_class__isnull=False).order_by()
                 .values_list('student_class').annotate(n=Count('pk')))
    for exam in exams:
        questions = exam.questions.all()
        exam.q_count = len(questions)
        exam.total = num(sum(q.points for q in questions))
        exam.time_text = duration_text(sum(q.seconds for q in questions))
        exam.expected = sum(sizes.get(c.pk, 0) for c in exam.classes.all())
    counts = {state: sum(e.state == state for e in exams) for state in ('open', 'soon', 'closed', 'draft')}
    return render(request, 'school/online_exams/home.html', {'exams': exams, 'counts': counts})


@staff_only
def edit(request, exam_id=None):
    exam = get_object_or_404(staff_exams(request.user), pk=exam_id) if exam_id else None
    classes, subjects = _choices(request.user)
    if request.method == 'POST':
        return _save(request, exam, classes, subjects)
    chosen = set(exam.classes.values_list('pk', flat=True)) if exam else set()
    if exam:        # ما اختير سابقاً يبقى ظاهراً ولو تغيّر جدول المعلم
        classes = Class.objects.filter(Q(pk__in=classes.values('pk')) | Q(pk__in=chosen)).order_by('name')
        subjects = Subject.objects.filter(Q(pk__in=subjects.values('pk')) | Q(pk=exam.subject_id)).order_by('name')
    return render(request, 'school/online_exams/edit.html', {
        'exam': exam, 'classes': classes, 'subjects': subjects, 'chosen': chosen,
        'teachers': Teacher.objects.order_by('full_name') if _role(request.user) == 'admin' else None,
        'me': _teacher(request.user) if _role(request.user) == 'teacher' else None,
        'locked': bool(exam and exam.attempts.exists()),
        'today': timezone.localdate(),
        'questions': [{'id': q.pk, 'kind': q.kind, 'text': q.text, 'options': q.options, 'correct': q.correct,
                       'points': num(q.points), 'seconds': q.seconds} for q in exam.questions.all()] if exam else [],
    })


def _decimal(raw):
    try:
        value = Decimal(str(raw).strip().replace('٫', '.').replace(',', '.')).quantize(Decimal('0.01'), ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None
    return value if 0 < value <= 1000 else None


def _whole(raw):
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
        return None


def clean_question(raw, strict):
    """يعيد (الحقول، رسالة الخطأ). المسودة تُحفظ ولو كان السؤال ناقصاً."""
    raw = raw if isinstance(raw, dict) else {}
    kind = raw.get('kind') if raw.get('kind') in dict(OnlineExamQuestion.TYPES) else 'choice'
    text = str(raw.get('text') or '').strip()[:3000]
    given = raw.get('options') if isinstance(raw.get('options'), list) else []
    correct, error = _whole(raw.get('correct')), ''
    if kind == 'match':
        pairs = [[str(side or '').strip()[:300] for side in p] for p in given if isinstance(p, list) and len(p) == 2]
        options, correct = [p for p in pairs if any(p)][:MAX_OPTIONS], None
        if len(options) < 2:
            error = 'أضف زوجين على الأقل للتوصيل'
        elif not all(all(p) for p in options):
            error = 'أكمل طرفي كل زوج في التوصيل'
    elif kind == 'truefalse':
        options = TRUE_FALSE
        correct = correct if correct in (0, 1) else None
    else:
        # حذف الخيارات الفارغة مع بقاء الإشارة على الخيار الصحيح نفسه
        kept = [(i, str(o or '').strip()[:300]) for i, o in enumerate(given)]
        kept = [(i, o) for i, o in kept if o][:MAX_OPTIONS]
        options = [o for _, o in kept]
        correct = next((new for new, (old, _) in enumerate(kept) if old == correct), None)
        if len(options) < 2:
            error = 'اكتب خيارين على الأقل'
        elif len(set(options)) < len(options):
            error = 'يوجد خياران متطابقان'
    if kind != 'match' and not text:
        error = 'اكتب نص السؤال' if kind != 'term' else 'اكتب العبارة'
    if not error and kind != 'match' and correct is None:
        error = 'حدد الإجابة الصحيحة'
    points, seconds = _decimal(raw.get('points')), _whole(raw.get('seconds'))
    if points is None:
        error = error or 'اكتب علامة السؤال (أكبر من صفر)'
    if seconds is None or not MIN_SECONDS <= seconds <= MAX_SECONDS:
        error = error or 'وقت السؤال من 5 ثوانٍ إلى 60 دقيقة'
        seconds = None
    return {'kind': kind, 'text': text, 'options': options, 'correct': correct,
            'points': points or Decimal(1), 'seconds': seconds or 60}, error if strict else ''


def _when(day, clock):
    day, clock = parse_date(day or ''), parse_time(clock or '')
    return timezone.make_aware(datetime.combine(day, clock)) if day and clock else None


def _save(request, exam, classes, subjects):
    def fail(text, question=None):
        return JsonResponse({'ok': False, 'error': text, 'question': question}, status=400)
    try:
        data = json.loads(request.body)
        raw_questions = data['questions']
        assert isinstance(raw_questions, list)
    except (ValueError, KeyError, TypeError, AssertionError):
        return fail('تعذّر قراءة البيانات، أعد المحاولة')
    publish = bool(data.get('publish'))
    title = str(data.get('title') or '').strip()[:200]
    if not title:
        return fail('اكتب اسم الامتحان')
    subject_id = _whole(data.get('subject'))
    subject = subjects.filter(pk=subject_id).first()
    if not subject and exam and exam.subject_id == subject_id:
        subject = exam.subject
    if not subject:
        return fail('اختر المادة')
    wanted = {_whole(c) for c in data.get('classes') or []} - {None}
    allowed = set(classes.values_list('pk', flat=True))
    if exam:
        allowed |= set(exam.classes.values_list('pk', flat=True))
    if not wanted:
        return fail('اختر صفاً واحداً على الأقل')
    if wanted - allowed:
        return fail('أحد الصفوف المختارة ليس من صفوفك')
    try:
        opens_at, closes_at = (_when(data.get('date'), data.get(k)) for k in ('open_time', 'close_time'))
    except (ValueError, TypeError):
        opens_at = closes_at = None
    if not opens_at or not closes_at:
        return fail('حدد تاريخ الامتحان ووقت البداية وآخر موعد للدخول')
    if closes_at <= opens_at:
        return fail('آخر موعد للدخول يجب أن يكون بعد وقت البداية')
    teacher = _teacher(request.user)
    if _role(request.user) == 'admin':
        teacher = Teacher.objects.filter(pk=_whole(data.get('teacher'))).first()
    elif not teacher:
        return fail('لا يوجد ملف معلم مرتبط بحسابك')
    if len(raw_questions) > MAX_QUESTIONS:
        return fail(f'أقصى عدد للأسئلة {MAX_QUESTIONS}')

    with transaction.atomic():
        if exam:
            exam = OnlineExam.objects.select_for_update().get(pk=exam.pk)
        else:
            exam = OnlineExam(created_by=request.user)
        locked = bool(exam.pk and exam.attempts.exists())
        if locked:
            publish = True                      # دخله طلاب: لا يعود مسودة
            stored = {q.pk: q for q in exam.questions.all()}
            edits = {_whole(r.get('id')): r for r in raw_questions if isinstance(r, dict)}
            for number, q in enumerate(stored.values(), 1):
                raw = edits.get(q.pk)
                if not raw:
                    continue
                points, correct = _decimal(raw.get('points')), _whole(raw.get('correct'))
                if points is None:
                    return fail('اكتب علامة السؤال (أكبر من صفر)', number - 1)
                if q.kind != 'match':
                    if correct is None or not 0 <= correct < len(q.options):
                        return fail('حدد الإجابة الصحيحة', number - 1)
                    q.correct = correct
                q.points = points
        else:
            cleaned = []
            for number, raw in enumerate(raw_questions):
                fields, error = clean_question(raw, publish)
                if error:
                    return fail(f'السؤال {number + 1}: {error}', number)
                cleaned.append(fields)
            if publish and not cleaned:
                return fail('أضف سؤالاً واحداً على الأقل قبل النشر')
        if publish and not exam.is_published and closes_at <= timezone.now():
            return fail('موعد الامتحان انتهى؛ اختر موعداً قادماً قبل النشر')
        exam.title, exam.subject, exam.teacher = title, subject, teacher
        exam.instructions = str(data.get('instructions') or '').strip()[:2000]
        exam.opens_at, exam.closes_at, exam.is_published = opens_at, closes_at, publish
        exam.save()
        exam.classes.set(wanted)
        if locked:
            OnlineExamQuestion.objects.bulk_update(stored.values(), ['points', 'correct'])
            regrade(exam)
        else:
            exam.questions.all().delete()
            OnlineExamQuestion.objects.bulk_create(
                [OnlineExamQuestion(exam=exam, order=i, **fields) for i, fields in enumerate(cleaned, 1)])
    from .views import log_action
    log_action(request.user, 'نشر امتحان إلكتروني' if publish else 'حفظ مسودة امتحان إلكتروني', title)
    messages.success(request, 'تم حفظ الامتحان ونشره للصفوف المحددة' if publish
                     else 'حُفظ الامتحان مسودةً، ولا يراه الطلاب حتى تنشره')
    target = reverse('etest_preview', args=[exam.pk]) if data.get('preview') else reverse('etest_home')
    return JsonResponse({'ok': True, 'url': target})


@staff_only
@require_POST
def delete(request, exam_id):
    exam = get_object_or_404(staff_exams(request.user), pk=exam_id)
    from .views import log_action
    log_action(request.user, 'حذف امتحان إلكتروني', f'{exam.title} ({exam.attempts.count()} محاولة)')
    exam.delete()
    messages.success(request, 'حُذف الامتحان ونتائجه')
    return redirect('etest_home')


def result_groups(exam, questions):
    """نتائج كل صف بترتيب الطلاب المعتمد على المنصة."""
    close_stale(exam, questions)
    total = sum((q.points for q in questions), Decimal(0))
    attempts = {a.student_id: a for a in exam.attempts.all()}
    classes = list(exam.classes.order_by('name'))
    by_class = defaultdict(list)
    for s in Student.objects.filter(Q(student_class__in=classes) | Q(pk__in=attempts)).select_related('student_class'):
        by_class[s.student_class_id].append(s)
    known = {c.pk for c in classes}
    moved = [s for key, group in by_class.items() if key not in known for s in group]
    groups = []
    for name, students in [(c.name, by_class[c.pk]) for c in classes] + ([('طلاب نُقلوا إلى صف آخر', moved)] if moved else []):
        rows = []
        for student in sorted(students, key=lambda s: (s.display_order, s.full_name, s.pk)):
            attempt = attempts.get(student.pk)
            done = bool(attempt and attempt.finished_at)
            percent = round(attempt.score * 100 / total) if done and total else 0
            rows.append({'student': student, 'attempt': attempt, 'done': done, 'percent': percent,
                         'score': num(attempt.score) if done else '',
                         'level': 'high' if percent >= 80 else 'mid' if percent >= 50 else 'low',
                         'status': 'أنهى' if done else 'قيد الحل' if attempt else 'لم يدخل'})
        scores = [r['attempt'].score for r in rows if r['done']]
        groups.append({'name': name, 'rows': rows, 'done': len(scores),
                       'average': num(sum(scores) / len(scores)) if scores else '—',
                       'top': num(max(scores)) if scores else '—'})
    return groups, num(total)


@staff_only
def results(request, exam_id):
    exam = get_object_or_404(staff_exams(request.user), pk=exam_id)
    questions = list(exam.questions.all())
    groups, total = result_groups(exam, questions)
    return render(request, 'school/online_exams/results.html', {
        'exam': exam, 'groups': groups, 'total': total, 'q_count': len(questions)})


@staff_only
def export(request, exam_id):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    exam = get_object_or_404(staff_exams(request.user), pk=exam_id)
    groups, total = result_groups(exam, list(exam.questions.all()))
    book = Workbook()
    book.remove(book.active)
    line = Side(style='thin', color='B9C5BB')
    for group in groups:
        name = ''.join(c for c in group['name'] if c not in '[]:*?/\\')[:28] or 'صف'
        sheet = book.create_sheet(name)
        sheet.sheet_view.rightToLeft = True
        when = timezone.localtime(exam.opens_at).strftime('%Y/%m/%d')
        sheet.append([f"{exam.title} — {exam.subject.name} — {group['name']} — {when}"])
        sheet.merge_cells('A1:D1')
        sheet['A1'].font = Font(bold=True, size=14)
        sheet.append(['الرقم', 'اسم الطالب', f'العلامة من {total}', 'الحالة'])
        for i, row in enumerate(group['rows'], 1):
            sheet.append([i, row['student'].full_name, float(row['attempt'].score) if row['done'] else None, row['status']])
        sheet['A1'].data_type = 's'
        for cells in sheet.iter_rows(min_row=2):
            for cell in cells:
                if cell.data_type == 'f':           # اسم يبدأ بـ = نصٌ لا معادلة
                    cell.data_type = 's'
                cell.border = Border(left=line, right=line, top=line, bottom=line)
                cell.alignment = Alignment(horizontal='right' if cell.column == 2 else 'center')
                if cell.row == 2:
                    cell.font, cell.fill = Font(bold=True, color='FFFFFF'), PatternFill('solid', fgColor='0A4733')
        for column, width in zip('ABCD', (8, 42, 16, 14)):
            sheet.column_dimensions[column].width = width
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="online-exam-{exam.pk}.xlsx"'
    book.save(response)
    return response


def review_rows(attempt, questions):
    rows = []
    for number, q in enumerate(questions, 1):
        answer = attempt.answers.get(str(q.pk), {})
        value, earned = answer.get('v'), Decimal(answer.get('p', 0))
        row = {'q': q, 'number': number, 'earned': num(earned), 'points': num(q.points),
               'status': STATUS.get(answer.get('s'), 'لم يصل إليه بعد'), 'empty': value is None,
               'mark': 'full' if earned == q.points else 'part' if earned else 'zero'}
        if q.kind == 'match':
            order = right_order(attempt, q)
            chosen = [None if slot is None else q.options[order[slot]][1] for slot in value or [None] * len(q.options)]
            row['pairs'] = [{'left': p[0], 'right': p[1], 'chosen': c, 'ok': c == p[1]} for p, c in zip(q.options, chosen)]
        else:
            row['options'] = [{'text': o, 'chosen': i == value, 'correct': i == q.correct} for i, o in enumerate(q.options)]
        rows.append(row)
    return rows


@staff_only
def answers(request, exam_id, attempt_id):
    exam = get_object_or_404(staff_exams(request.user), pk=exam_id)
    questions = list(exam.questions.all())
    attempt = get_object_or_404(exam.attempts.select_related('student__student_class'), pk=attempt_id)
    return render(request, 'school/online_exams/answers.html', {
        'exam': exam, 'attempt': attempt, 'rows': review_rows(attempt, questions),
        'score': num(attempt.score if attempt.finished_at else _total(attempt)),
        'total': num(sum(q.points for q in questions))})


@staff_only
@require_POST
def reset(request, exam_id, attempt_id):
    """يلغي محاولة طالب (انقطاع كهرباء أو إنترنت) ليدخل من جديد ما دام الدخول مفتوحاً."""
    exam = get_object_or_404(staff_exams(request.user), pk=exam_id)
    attempt = get_object_or_404(exam.attempts.select_related('student'), pk=attempt_id)
    from .views import log_action
    log_action(request.user, 'إعادة امتحان إلكتروني لطالب',
               f'{exam.title} - {attempt.student.full_name} - العلامة الملغاة {num(attempt.score)}')
    attempt.delete()
    messages.success(request, f'أُلغيت محاولة {attempt.student.full_name}، ويستطيع الدخول من جديد قبل آخر موعد للدخول')
    return redirect('etest_results', exam_id=exam.pk)


# ─── صفحات الطالب ───────────────────────────────────────────────────────────

def _student(user):
    return Student.objects.filter(user=user).select_related('student_class').first() if _role(user) == 'student' else None


def _student_exams(student):
    """المنشور لصف الطالب، ومعه ما حلّه سابقاً ولو تغيّر صفه."""
    ids = OnlineExam.objects.filter(
        Q(classes=student.student_class_id, classes__isnull=False) | Q(attempts__student=student)).values('pk')
    return OnlineExam.objects.filter(pk__in=ids, is_published=True)


def _student_home(request):
    student = _student(request.user)
    if not student:
        messages.error(request, 'لا يوجد ملف طالب مرتبط بهذا الحساب')
        return redirect('dashboard')
    now = timezone.now()
    attempts = {a.exam_id: a for a in student.online_exam_attempts.all()}
    groups = {'now': [], 'soon': [], 'done': []}
    for exam in _student_exams(student).select_related('subject', 'teacher').prefetch_related('questions'):
        questions = list(exam.questions.all())
        attempt = attempts.get(exam.pk)
        if attempt and not attempt.finished_at and now > final_deadline(exam, questions):
            close_stale(exam, questions)
            attempt.refresh_from_db()
        total = sum((q.points for q in questions), Decimal(0))
        exam.q_count, exam.total = len(questions), num(total)
        exam.time_text = duration_text(sum(q.seconds for q in questions))
        exam.attempt = attempt
        if attempt and attempt.finished_at:
            exam.score = num(attempt.score)
            exam.percent = round(attempt.score * 100 / total) if total else 0
            groups['done'].append(exam)
        elif attempt or exam.state == 'open':
            groups['now'].append(exam)
        elif exam.state == 'soon':
            groups['soon'].insert(0, exam)
        else:
            groups['done'].append(exam)
    opening = min((e.opens_at for e in groups['soon']), default=None)
    wait = int((opening - now).total_seconds()) + 1 if opening else 0
    return render(request, 'school/online_exams/student_home.html', {
        'student': student, 'groups': groups, 'reload_in': wait if 0 < wait < 6 * 3600 else 0})


def student_alerts(user):
    """امتحانات الطالب المتاحة الآن أو خلال يوم، لبطاقة لوحته والنافذة المنبثقة. أي خطأ هنا لا يعطّل الصفحة."""
    try:
        with transaction.atomic():
            student = _student(user)
            if not student or not student.student_class_id:
                return []
            now = timezone.now()
            mine = {a.exam_id: a for a in student.online_exam_attempts.all()}
            exams = [e for e in OnlineExam.objects.filter(
                is_published=True, classes=student.student_class_id, closes_at__gte=now,
                opens_at__lte=now + timedelta(days=1)).select_related('subject', 'teacher').order_by('opens_at')
                if not (e.pk in mine and mine[e.pk].finished_at)]
            for exam in exams:
                exam.started = exam.pk in mine
                exam.wait = max(0, int((exam.opens_at - now).total_seconds()) + 1) if exam.opens_at > now else 0
                exam.is_today = timezone.localdate(exam.opens_at) == timezone.localdate(now)
            return exams
    except DatabaseError:
        return []


@never_cache
@login_required
def take(request, exam_id):
    """صفحة الاختبار: تعرض المقدمة، ثم يجلب المتصفح سؤالاً واحداً في كل مرة من step."""
    student = _student(request.user)
    if not student:
        return redirect('etest_home')
    exam = get_object_or_404(_student_exams(student).select_related('subject', 'teacher'), pk=exam_id)
    attempt = exam.attempts.filter(student=student).first()
    if not attempt and exam.state != 'open':
        messages.info(request, 'لم يبدأ وقت هذا الاختبار بعد' if exam.state == 'soon' else 'انتهى وقت الدخول إلى هذا الاختبار')
        return redirect('etest_home')
    info = exam.questions.aggregate(n=Count('pk'), time=Sum('seconds'), points=Sum('points'))
    return render(request, 'school/online_exams/take.html', {
        'exam': exam, 'who': f'{student.full_name} — {student.student_class or "بدون صف"}', 'started': bool(attempt),
        'q_count': info['n'], 'time_text': duration_text(info['time']), 'total': num(info['points']),
        'school_info': SchoolInfo.objects.first()})


def _question_payload(attempt, question, count, now):
    """ما يراه الطالب فقط. لا إجابة صحيحة ولا ترتيب أصلي هنا."""
    left = (attempt.question_started_at + timedelta(seconds=question.seconds) - now).total_seconds()
    data = {'id': question.pk, 'number': attempt.position + 1, 'count': count, 'kind': question.kind,
            'text': question.text, 'points': num(question.points), 'seconds': question.seconds,
            'left': max(0, round(left, 1)), 'value': attempt.answers.get(str(question.pk), {}).get('v')}
    if question.kind == 'match':
        data['left_items'] = [p[0] for p in question.options]
        data['right_items'] = [question.options[i][1] for i in right_order(attempt, question)]
    else:
        data['options'] = question.options
    return data


@never_cache
@login_required
@require_POST
def step(request, exam_id):
    """نقطة واحدة لكل خطوات الطالب: بدء، حفظ اختيار (final=false)، إرسال والانتقال للتالي."""
    student = _student(request.user)
    if not student:
        return JsonResponse({'error': 'هذه الصفحة للطلاب فقط'}, status=403)
    exam = get_object_or_404(_student_exams(student), pk=exam_id)
    try:
        body = json.loads(request.body or '{}')
        assert isinstance(body, dict)
    except (ValueError, AssertionError):
        return JsonResponse({'error': 'طلب غير صالح'}, status=400)
    with transaction.atomic():
        if not exam.attempts.filter(student=student).exists():
            # القفل يمنع تعديل الأسئلة في اللحظة نفسها التي يدخل فيها أول طالب
            exam = get_object_or_404(OnlineExam.objects.select_for_update(), pk=exam.pk)
            if exam.state != 'open':
                return JsonResponse({'error': 'الدخول إلى هذا الاختبار غير متاح الآن'}, status=403)
            OnlineExamAttempt.objects.get_or_create(exam=exam, student=student)
        attempt = OnlineExamAttempt.objects.select_for_update().get(exam=exam, student=student)
        attempt.exam = exam
        questions = list(exam.questions.all())
        now = timezone.now()
        if not attempt.finished_at and attempt.question_started_at and attempt.position < len(questions):
            question = questions[attempt.position]
            deadline = attempt.question_started_at + timedelta(seconds=question.seconds)
            if body.get('question') == question.pk and now <= deadline + GRACE:
                attempt.answers[str(question.pk)] = {'v': clean_value(question, body.get('value'))}
                if body.get('final'):
                    _close_question(attempt, question, now >= deadline)
                else:
                    attempt.save()
                    return JsonResponse({'saved': True})
        advance(attempt, questions, now)
        attempt.save()
    if attempt.finished_at:
        total = sum((q.points for q in questions), Decimal(0))
        return JsonResponse({'done': True, 'score': num(attempt.score), 'total': num(total),
                             'percent': round(attempt.score * 100 / total) if total else 0})
    return JsonResponse({'question': _question_payload(attempt, questions[attempt.position], len(questions), now)})


# ─── معاينة المعلم والمدير ───────────────────────────────────────────────────

@staff_only
def preview(request, exam_id):
    exam = get_object_or_404(staff_exams(request.user), pk=exam_id)
    info = exam.questions.aggregate(n=Count('pk'), time=Sum('seconds'), points=Sum('points'))
    if not info['n']:
        messages.info(request, 'أضف سؤالاً واحداً على الأقل لتعاين الاختبار')
        return redirect('etest_edit', exam_id=exam.pk)
    request.session[f'etest_preview_{exam.pk}'] = {'seed': token_hex(), 'position': 0, 'answers': {}}
    return render(request, 'school/online_exams/take.html', {
        'exam': exam, 'preview': True, 'who': f"اسم الطالب — {exam.classes.order_by('name').first() or 'الصف'}",
        'q_count': info['n'], 'numbers': range(1, info['n'] + 1), 'time_text': duration_text(info['time']),
        'total': num(info['points']), 'school_info': SchoolInfo.objects.first()})


@staff_only
@require_POST
def preview_step(request, exam_id):
    """مثل step بلا كتابة في جداول الامتحان، وبلا حكم على الوقت لأن المعاين قد يوقفه أو يقفز بين الأسئلة."""
    exam = get_object_or_404(staff_exams(request.user), pk=exam_id)
    try:
        body = json.loads(request.body or '{}')
        assert isinstance(body, dict)
    except (ValueError, AssertionError):
        return JsonResponse({'error': 'طلب غير صالح'}, status=400)
    key = f'etest_preview_{exam.pk}'
    state, questions = request.session.get(key), list(exam.questions.all())
    if not state or not questions:
        return JsonResponse({'error': 'انتهت المعاينة. أعد فتحها من صفحة الامتحانات.'})
    attempt = OnlineExamAttempt(exam=exam, **state)         # لا يُحفظ أبداً
    attempt.position = min(attempt.position, len(questions))
    jump = _whole(body.get('goto'))
    if jump is not None and 0 <= jump < len(questions):
        attempt.position = jump
    elif attempt.position < len(questions) and body.get('question') == questions[attempt.position].pk:
        question = questions[attempt.position]
        attempt.answers[str(question.pk)] = {'v': clean_value(question, body.get('value'))}
        if body.get('final'):
            _close_question(attempt, question, True)
    request.session[key] = {'seed': attempt.seed, 'position': attempt.position, 'answers': attempt.answers}
    if attempt.position >= len(questions):
        score, total = _total(attempt), sum((q.points for q in questions), Decimal(0))
        return JsonResponse({'done': True, 'score': num(score), 'total': num(total),
                             'percent': round(score * 100 / total) if total else 0})
    attempt.question_started_at = now = timezone.now()
    return JsonResponse({'question': _question_payload(attempt, questions[attempt.position], len(questions), now)})
