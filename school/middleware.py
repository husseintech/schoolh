import re

from django.contrib import messages
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.utils.cache import add_never_cache_headers


class DynamicHtmlNoCacheMiddleware:
    """Never retain HTML pages that may contain private data or CSRF tokens."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        content_type = response.get('Content-Type', '').lower()
        if content_type.startswith('text/html'):
            add_never_cache_headers(response)
        return response


class StudentRecordAccessMiddleware:
    """Protect direct student-record URLs and selected state-changing endpoints."""

    _student_record_re = re.compile(r'^/students/(\d+)/(detail|report)/$')
    _student_lateness_re = re.compile(r'^/lateness/student/(\d+)/$')
    _student_survey_re = re.compile(r'^/survey/(\d+)/$')

    _message_delete_re = re.compile(r'^/messages/(?:\d+/delete/|delete-all(?:-sent|-received)?/)$')
    _visit_program_delete_re = re.compile(r'^/visit-program/\d+/delete/$')
    _whatsapp_group_delete_re = re.compile(r'^/whatsapp-groups/\d+/delete/$')
    _secretary_delete_re = re.compile(r'^/secretary/(?:incoming|outgoing)/\d+/delete/$')
    _followup_delete_re = re.compile(r'^/followups/\d+/delete/$')
    _no_objection_delete_re = re.compile(r'^/secretary/no-objection/\d+/delete/$')
    _reciprocal_visit_delete_re = re.compile(r'^/reciprocal-visits/(?:external/)?\d+/delete/$')
    _agenda_mutation_re = re.compile(r'^/agenda/\d+/(?:complete|uncomplete|delete)/$')

    _open_learning_confirm_re = re.compile(
        r'^/open-learning/lessons/\d+/(?:submit|approve|publish|archive)/$'
    )
    _open_learning_resource_delete_re = re.compile(
        r'^/open-learning/lessons/\d+/resources/\d+/delete/$'
    )
    _ol_question_delete_re = re.compile(r'^/open-learning/questions/(\d+)/delete/$')
    _ol_quiz_delete_re = re.compile(r'^/open-learning/quizzes/(\d+)/delete/$')
    _ol_assignment_delete_re = re.compile(r'^/open-learning/assignments/(\d+)/delete/$')

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def _can_access_student(user, student_id):
        role = getattr(getattr(user, 'profile', None), 'role', None)
        if role == 'admin':
            return True
        if role == 'student':
            student_profile = getattr(user, 'student_profile', None)
            return bool(student_profile and student_profile.id == student_id)

        from .models import Student, has_perm
        if role in ('vice_principal', 'secretary'):
            return has_perm(user, 'students', 'view')
        if role == 'teacher':
            if not has_perm(user, 'students', 'view'):
                return False
            teacher = getattr(user, 'teacher_profile', None)
            if teacher:
                return Student.objects.filter(
                    id=student_id,
                    student_class__in=teacher.classes.all(),
                ).exists()
        return False

    @staticmethod
    def _protect_learning_history(request, question_match, quiz_match, assignment_match):
        """Refuse destructive deletes once students have historical work attached."""
        if request.method != 'POST':
            return HttpResponseNotAllowed(['POST'])

        from open_learning.learning_models import LessonAssignment, LessonQuiz, QuizQuestion

        if question_match:
            question = QuizQuestion.objects.filter(pk=int(question_match.group(1))).first()
            if question and question.answers.exists():
                messages.error(request, 'لا يمكن حذف السؤال لأنه مرتبط بإجابات طلاب سابقة. أوقف نشر الاختبار بدلاً من الحذف.')
                return redirect('ol_lesson_builder', lesson_id=question.quiz.lesson_id)
        elif quiz_match:
            quiz = LessonQuiz.objects.filter(pk=int(quiz_match.group(1))).first()
            if quiz and quiz.attempts.exists():
                messages.error(request, 'لا يمكن حذف الاختبار لأنه يحتوي على نتائج ومحاولات طلاب سابقة. يمكنك إيقاف نشره مع إبقاء السجل محفوظاً.')
                return redirect('ol_lesson_builder', lesson_id=quiz.lesson_id)
        elif assignment_match:
            assignment = LessonAssignment.objects.filter(pk=int(assignment_match.group(1))).first()
            if assignment and assignment.submissions.exists():
                messages.error(request, 'لا يمكن حذف الواجب لأنه يحتوي على تسليمات طلاب سابقة. يمكنك إيقاف نشره مع إبقاء السجل محفوظاً.')
                return redirect('ol_lesson_builder', lesson_id=assignment.lesson_id)
        return None

    def __call__(self, request):
        protected_mutation = (
            self._message_delete_re.match(request.path)
            or self._visit_program_delete_re.match(request.path)
            or self._whatsapp_group_delete_re.match(request.path)
            or self._secretary_delete_re.match(request.path)
            or self._followup_delete_re.match(request.path)
            or self._no_objection_delete_re.match(request.path)
            or self._reciprocal_visit_delete_re.match(request.path)
            or self._agenda_mutation_re.match(request.path)
        )
        if protected_mutation and request.method != 'POST':
            return HttpResponseNotAllowed(['POST'])

        open_learning_mutation = (
            self._open_learning_confirm_re.match(request.path)
            or self._open_learning_resource_delete_re.match(request.path)
        )
        if open_learning_mutation:
            if request.method == 'GET':
                return render(request, 'school/security_confirm.html')
            if request.method != 'POST':
                return HttpResponseNotAllowed(['GET', 'POST'])

        question_delete = self._ol_question_delete_re.match(request.path)
        quiz_delete = self._ol_quiz_delete_re.match(request.path)
        assignment_delete = self._ol_assignment_delete_re.match(request.path)
        if question_delete or quiz_delete or assignment_delete:
            protected_response = self._protect_learning_history(
                request, question_delete, quiz_delete, assignment_delete
            )
            if protected_response is not None:
                return protected_response

        user = getattr(request, 'user', None)
        if user and user.is_authenticated:
            role = getattr(getattr(user, 'profile', None), 'role', None)

            # Guardian accounts are deliberately read-only and scoped to the
            # dedicated guardian portal. This prevents a guardian account from
            # falling through generic "non-student" branches in legacy views.
            if role == 'guardian' and request.path.startswith('/open-learning/'):
                if not request.path.startswith('/open-learning/guardian/'):
                    return redirect('ol_guardian_portal')

            match = self._student_record_re.match(request.path)
            if match:
                student_id = int(match.group(1))
                page_type = match.group(2)
                if page_type == 'report':
                    if role != 'admin':
                        messages.error(request, 'ليس لديك صلاحية للوصول إلى تقرير هذا الطالب')
                        return redirect('dashboard')
                elif not self._can_access_student(user, student_id):
                    messages.error(request, 'ليس لديك صلاحية للوصول إلى بيانات هذا الطالب')
                    return redirect('dashboard')

            sensitive_matches = (
                self._student_lateness_re.match(request.path),
                self._student_survey_re.match(request.path),
            )
            for sensitive_match in sensitive_matches:
                if sensitive_match:
                    student_id = int(sensitive_match.group(1))
                    if not self._can_access_student(user, student_id):
                        messages.error(request, 'ليس لديك صلاحية للوصول إلى بيانات هذا الطالب')
                        return redirect('dashboard')
                    break

        return self.get_response(request)


class WordExportMiddleware:
    """يحول أي صفحة HTML تُطلب بـ ?export=word إلى ملف Word (.doc) قابل للتحميل."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.GET.get('export') != 'word':
            return response
        if not response.get('Content-Type', '').startswith('text/html'):
            return response
        slug = re.sub(r'[^a-zA-Z0-9_-]+', '_', request.path.strip('/')).strip('_') or 'report'
        response['Content-Type'] = 'application/msword'
        response['Content-Disposition'] = f'attachment; filename="{slug}.doc"'
        if hasattr(response, 'content') and isinstance(response.content, bytes):
            try:
                html = response.content.decode('utf-8')
                head_end = html.find('</head>')
                if head_end != -1:
                    inject = (
                        '<meta name="ProgId" content="Word.Document">'
                        '<!--[if gte mso 9]><xml>'
                        '<w:WordDocument><w:View>Print</w:View><w:Zoom>100</w:Zoom></w:WordDocument>'
                        '</xml><![endif]-->'
                    )
                    html = html[:head_end] + inject + html[head_end:]
                    response.content = html.encode('utf-8')
            except (UnicodeDecodeError, AttributeError):
                pass
        return response


class RequestPerformanceMiddleware:
    """Log per-request duration and database query timing without exposing SQL or data."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        import logging
        import re
        import time
        from django.db import connection

        logger = logging.getLogger('school.performance')
        started = time.perf_counter()
        query_count = 0
        query_time = 0.0
        status_code = 500

        def record_query(execute, sql, params, many, context):
            nonlocal query_count, query_time
            query_count += 1
            query_started = time.perf_counter()
            try:
                return execute(sql, params, many, context)
            finally:
                query_time += time.perf_counter() - query_started

        try:
            with connection.execute_wrapper(record_query):
                response = self.get_response(request)
            status_code = response.status_code
            return response
        finally:
            total_time = time.perf_counter() - started
            # Keep logs useful while avoiding SQL text, parameters, user identifiers,
            # query strings, and other potentially sensitive request data.
            if total_time >= 0.1 or query_count:
                logger.info(
                    'REQUEST_PERFORMANCE method=%s path=%s status=%s total_ms=%.1f db_queries=%s db_ms=%.1f',
                    request.method,
                    re.sub(r'(?<=/)\\d+(?=/|$)', ':id', request.path[:180]),
                    status_code,
                    total_time * 1000,
                    query_count,
                    query_time * 1000,
                )
