import io
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from school.models import (
    Class,
    CurriculumLesson,
    CurriculumLessonVideo,
    CurriculumPage,
    CurriculumSource,
    CurriculumWorksheet,
    CurriculumWorksheetSubmission,
    Profile,
    Student,
    Subject,
    Teacher,
)

class FakeDrive:
    store = {}
    connected = True
    counter = 0

    def is_connected(self):
        return FakeDrive.connected

    def upload_to_folder_path(self, name, data, mimetype, folders):
        FakeDrive.counter += 1
        file_id = f'fake{FakeDrive.counter}'
        FakeDrive.store[file_id] = (bytes(data), mimetype, name)
        return {'id': file_id}

    def download_file(self, file_id):
        data, mimetype, name = FakeDrive.store[file_id]
        return data, mimetype, name

    def delete_file(self, file_id):
        FakeDrive.store.pop(file_id, None)
        return True


PDF_BYTES = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF'


def photo(width=3000, height=2000, color=(200, 30, 30), fmt='PNG', name='solution.png'):
    buffer = io.BytesIO()
    Image.new('RGB', (width, height), color).save(buffer, format=fmt)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')


def pdf(name='sheet.pdf', data=PDF_BYTES):
    return SimpleUploadedFile(name, data, content_type='application/pdf')


class CurriculumLessonWorksheetTests(TestCase):
    def setUp(self):
        FakeDrive.store = {}
        FakeDrive.connected = True
        patcher = mock.patch('school.curriculum_lessons_views.GoogleDriveService', FakeDrive)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.class_a = Class.objects.create(name='الصف الرابع أ')
        self.class_b = Class.objects.create(name='الصف الرابع ب')
        self.admin = self._user('lw-admin', 'admin')
        self.teacher_user = self._user('lw-math-teacher', 'teacher')
        self.teacher = Teacher.objects.create(user=self.teacher_user, full_name='معلم الرياضيات')
        self.teacher.classes.add(self.class_a)
        self.teacher.subjects.add(Subject.objects.create(name='الرياضيات'))
        self.other_teacher_user = self._user('lw-arabic-teacher', 'teacher')
        other = Teacher.objects.create(user=self.other_teacher_user, full_name='معلم العربي')
        other.classes.add(self.class_a)
        other.subjects.add(Subject.objects.create(name='اللغة العربية'))
        self.student_a = self._student('lw-s1', 'طالب أ', self.class_a, '5001')
        self.student_a2 = self._student('lw-s2', 'طالب أ٢', self.class_a, '5002')
        self.student_b = self._student('lw-s3', 'طالب ب', self.class_b, '5003')

        self.math = CurriculumSource.objects.create(
            grade_level=4, term=1, subject_code='math', subject_name='الرياضيات',
            title='الرياضيات للصف الرابع', original_filename='m.pdf', source_sha256='a' * 64,
            page_count=2, status='published', created_by=self.admin,
        )
        self.lesson = CurriculumLesson.objects.create(
            source=self.math, unit_title='الوحدة الرابعة', unit_order=4, lesson_order=1,
            title='الكسور المتكافئة', start_pdf_page=1, end_pdf_page=2,
        )
        self.lesson2 = CurriculumLesson.objects.create(
            source=self.math, unit_title='الوحدة الرابعة', unit_order=4, lesson_order=2,
            title='مقارنة الكسور', start_pdf_page=3, end_pdf_page=3,
        )
        CurriculumPage.objects.create(source=self.math, lesson=self.lesson, pdf_page_number=1, text='نص')
        self.arabic = CurriculumSource.objects.create(
            grade_level=4, term=1, subject_code='arabic', subject_name='اللغة العربية',
            title='العربية', original_filename='a.pdf', source_sha256='b' * 64,
            page_count=1, status='published', created_by=self.admin,
        )
        self.arabic_lesson = CurriculumLesson.objects.create(
            source=self.arabic, unit_title='وحدة', unit_order=1, lesson_order=1,
            title='درس عربي', start_pdf_page=1, end_pdf_page=1,
        )

    def _user(self, username, role):
        user = User.objects.create_user(username=username, password='pass')
        Profile.objects.create(user=user, role=role)
        return user

    def _student(self, username, name, school_class, sid):
        user = self._user(username, 'student')
        return Student.objects.create(user=user, student_id=sid, full_name=name, student_class=school_class)

    def _sheet(self, published=True, school_class=None, lesson=None, **extra):
        drive_id = FakeDrive().upload_to_folder_path('w.pdf', PDF_BYTES, 'application/pdf', [])['id']
        return CurriculumWorksheet.objects.create(
            lesson=lesson or self.lesson, student_class=school_class or self.class_a,
            title=extra.pop('title', 'ورقة عمل ١'), file_name='w.pdf', content_type='application/pdf',
            file_size=len(PDF_BYTES), google_drive_file_id=drive_id, is_published=published,
            created_by=self.teacher_user, **extra,
        )

    # ───── الطالب ─────

    def test_student_sees_only_published_worksheets_of_own_class(self):
        shown = self._sheet(title='ورقة ظاهرة')
        self._sheet(published=False, title='مسودة مخفية')
        self._sheet(school_class=self.class_b, title='ورقة الشعبة ب')
        self.client.force_login(self.student_a.user)
        page = self.client.get(reverse('curriculum_lesson_student', args=[self.lesson.pk]), {'tab': 'sheets'})
        self.assertContains(page, 'ورقة ظاهرة')
        self.assertNotContains(page, 'مسودة مخفية')
        self.assertNotContains(page, 'ورقة الشعبة ب')
        hub = self.client.get(reverse('curriculum_lessons_hub'))
        self.assertContains(hub, 'مطلوب منك')
        self.assertContains(hub, shown.title)

    def test_lesson_page_tabs_and_video(self):
        CurriculumLessonVideo.objects.create(lesson=self.lesson, title='شرح الكسور', youtube_video_id='abcdefghijk')
        self.client.force_login(self.student_a.user)
        for tab in ('explain', 'video', 'sheets', 'ask', 'bogus'):
            response = self.client.get(reverse('curriculum_lesson_student', args=[self.lesson.pk]), {'tab': tab})
            self.assertEqual(response.status_code, 200, tab)
        video = self.client.get(reverse('curriculum_lesson_student', args=[self.lesson.pk]), {'tab': 'video'})
        self.assertContains(video, 'abcdefghijk')
        self.assertContains(video, 'شرح الكسور')

    def test_other_grade_student_cannot_open_lesson(self):
        class_five = Class.objects.create(name='5 أ')
        student = self._student('lw-s5', 'طالب خامس', class_five, '5005')
        self.client.force_login(student.user)
        response = self.client.get(reverse('curriculum_lesson_student', args=[self.lesson.pk]))
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)

    def test_submit_compresses_photo_and_allows_resubmit_until_graded(self):
        sheet = self._sheet()
        self.client.force_login(self.student_a.user)
        url = reverse('curriculum_worksheet_submit', args=[sheet.pk])
        self.client.post(url, {'solution': photo(), 'student_note': 'حللت الورقة'})
        submission = CurriculumWorksheetSubmission.objects.get(worksheet=sheet, student=self.student_a)
        self.assertEqual(submission.content_type, 'image/jpeg')
        stored = Image.open(io.BytesIO(FakeDrive.store[submission.google_drive_file_id][0]))
        self.assertLessEqual(max(stored.size), 1800)
        self.assertEqual(submission.student_note, 'حللت الورقة')
        self.client.post(url, {'solution': pdf('solution.pdf')})
        submission.refresh_from_db()
        self.assertEqual(submission.content_type, 'application/pdf')
        self.assertEqual(CurriculumWorksheetSubmission.objects.filter(worksheet=sheet).count(), 1)
        submission.score = 8
        submission.save()
        self.client.post(url, {'solution': photo()})
        submission.refresh_from_db()
        self.assertEqual(submission.content_type, 'application/pdf', 'لا يُستبدل حل تم تصحيحه')

    def test_fake_or_oversized_uploads_rejected(self):
        sheet = self._sheet()
        self.client.force_login(self.student_a.user)
        url = reverse('curriculum_worksheet_submit', args=[sheet.pk])
        self.client.post(url, {'solution': SimpleUploadedFile('virus.pdf', b'<script>alert(1)</script>')})
        self.client.post(url, {'solution': SimpleUploadedFile('big.pdf', PDF_BYTES + b'0' * (4 * 1024 * 1024))})
        self.client.post(url, {'solution': SimpleUploadedFile('empty.pdf', b'')})
        self.assertFalse(CurriculumWorksheetSubmission.objects.exists())

    def test_student_cannot_submit_to_other_class_or_draft(self):
        other = self._sheet(school_class=self.class_b)
        draft = self._sheet(published=False)
        self.client.force_login(self.student_a.user)
        self.assertEqual(self.client.post(reverse('curriculum_worksheet_submit', args=[other.pk]), {'solution': pdf()}).status_code, 404)
        self.assertEqual(self.client.post(reverse('curriculum_worksheet_submit', args=[draft.pk]), {'solution': pdf()}).status_code, 404)
        self.assertFalse(CurriculumWorksheetSubmission.objects.exists())

    def test_file_access_rules(self):
        sheet = self._sheet()
        draft = self._sheet(published=False)
        self.client.force_login(self.student_a.user)
        self.client.post(reverse('curriculum_worksheet_submit', args=[sheet.pk]), {'solution': pdf('mine.pdf')})
        submission = CurriculumWorksheetSubmission.objects.get()
        self.assertEqual(self.client.get(reverse('curriculum_worksheet_file', args=[sheet.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('curriculum_worksheet_file', args=[draft.pk])).status_code, 404)
        own = self.client.get(reverse('curriculum_submission_file', args=[submission.pk]))
        self.assertEqual(own.status_code, 200)
        self.assertEqual(own['X-Content-Type-Options'], 'nosniff')
        self.assertIn('sandbox', own['Content-Security-Policy'])
        for user in (self.student_a2.user, self.student_b.user, self.other_teacher_user):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('curriculum_submission_file', args=[submission.pk])).status_code, 404, user.username)
        self.client.force_login(self.student_b.user)
        self.assertEqual(self.client.get(reverse('curriculum_worksheet_file', args=[sheet.pk])).status_code, 404)
        for user in (self.teacher_user, self.admin):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('curriculum_submission_file', args=[submission.pk])).status_code, 200)

    # ───── المعلم ─────

    def test_teacher_creates_publishes_and_grades(self):
        self.client.force_login(self.teacher_user)
        response = self.client.post(reverse('curriculum_worksheets_manage'), {
            'action': 'create', 'title': 'ورقة ٢', 'lesson_id': self.lesson.pk, 'class_id': self.class_a.pk,
            'due_date': '2026-12-27', 'max_score': '10', 'publish': 'on', 'file': pdf(),
        })
        self.assertRedirects(response, reverse('curriculum_worksheets_manage'))
        sheet = CurriculumWorksheet.objects.get(title='ورقة ٢')
        self.assertTrue(sheet.is_published)
        self.assertEqual(sheet.created_by, self.teacher_user)
        self.client.force_login(self.student_a.user)
        self.client.post(reverse('curriculum_worksheet_submit', args=[sheet.pk]), {'solution': photo()})
        submission = CurriculumWorksheetSubmission.objects.get()
        self.client.force_login(self.teacher_user)
        detail = self.client.get(reverse('curriculum_worksheet_detail', args=[sheet.pk]))
        self.assertContains(detail, 'طالب أ')
        self.assertContains(detail, 'طالب أ٢')
        self.assertNotContains(detail, 'طالب ب')
        bad = self.client.post(reverse('curriculum_worksheet_detail', args=[sheet.pk]), {'submission_id': submission.pk, 'score': '11'})
        self.assertEqual(bad.status_code, 302)
        submission.refresh_from_db()
        self.assertIsNone(submission.score)
        self.client.post(reverse('curriculum_worksheet_detail', args=[sheet.pk]), {
            'submission_id': submission.pk, 'score': '9', 'teacher_comment': 'ممتاز',
        })
        submission.refresh_from_db()
        self.assertEqual((submission.score, submission.teacher_comment, submission.graded_by), (9, 'ممتاز', self.teacher_user))
        self.client.force_login(self.student_a.user)
        page = self.client.get(reverse('curriculum_lesson_student', args=[self.lesson.pk]), {'tab': 'sheets'})
        self.assertContains(page, '9 من 10')
        self.assertContains(page, 'ممتاز')

    def test_teacher_scope_limits_subject_and_class(self):
        self.client.force_login(self.teacher_user)
        for lesson, school_class in ((self.arabic_lesson, self.class_a), (self.lesson, self.class_b)):
            self.client.post(reverse('curriculum_worksheets_manage'), {
                'action': 'create', 'title': 'ورقة خارج النطاق', 'lesson_id': lesson.pk,
                'class_id': school_class.pk, 'file': pdf(),
            })
        self.assertFalse(CurriculumWorksheet.objects.exists())
        foreign = self._sheet(school_class=self.class_b, title='ورقة ب')
        self.assertEqual(self.client.get(reverse('curriculum_worksheet_detail', args=[foreign.pk])).status_code, 404)
        arabic_sheet = self._sheet(lesson=self.arabic_lesson, title='ورقة عربي')
        self.assertEqual(self.client.get(reverse('curriculum_worksheet_detail', args=[arabic_sheet.pk])).status_code, 404)
        listing = self.client.get(reverse('curriculum_worksheets_manage'))
        self.assertNotContains(listing, 'ورقة ب')
        self.assertNotContains(listing, 'ورقة عربي')

    def test_student_and_unrelated_users_cannot_use_teacher_pages(self):
        sheet = self._sheet()
        self.client.force_login(self.student_a.user)
        for name, args in (('curriculum_worksheets_manage', []), ('curriculum_worksheet_detail', [sheet.pk])):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 302)
        self.assertEqual(self.client.post(reverse('curriculum_worksheets_manage'), {
            'action': 'create', 'title': 'x', 'lesson_id': self.lesson.pk, 'class_id': self.class_a.pk, 'file': pdf(),
        }).status_code, 302)
        self.assertEqual(CurriculumWorksheet.objects.count(), 1)

    def test_publish_unpublish_and_delete_actions(self):
        sheet = self._sheet(published=False)
        self.client.force_login(self.teacher_user)
        self.client.post(reverse('curriculum_worksheets_manage'), {'action': 'publish', 'worksheet_id': sheet.pk})
        sheet.refresh_from_db()
        self.assertTrue(sheet.is_published)
        self.assertIsNotNone(sheet.published_at)
        self.client.post(reverse('curriculum_worksheets_manage'), {'action': 'unpublish', 'worksheet_id': sheet.pk})
        sheet.refresh_from_db()
        self.assertFalse(sheet.is_published)
        self.client.post(reverse('curriculum_worksheets_manage'), {'action': 'delete', 'worksheet_id': sheet.pk})
        self.assertFalse(CurriculumWorksheet.objects.exists())

    def test_admin_can_preview_lesson_and_open_teacher_pages(self):
        self._sheet()
        self.client.force_login(self.admin)
        preview = self.client.get(reverse('curriculum_lesson_student', args=[self.lesson.pk]), {'tab': 'sheets'})
        self.assertContains(preview, 'ورقة عمل ١')
        self.assertContains(preview, 'معاينة الدرس' if False else 'كما يراه الطالب')
        self.assertEqual(self.client.get(reverse('curriculum_worksheets_manage')).status_code, 200)


class CurriculumAdminOverviewTests(CurriculumLessonWorksheetTests):
    def test_admin_overview_and_lesson_admin(self):
        self._sheet()
        self.client.force_login(self.admin)
        home = self.client.get(reverse('curriculum_assistant_admin'))
        self.assertContains(home, 'الرياضيات')
        sub = self.client.get(reverse('curriculum_assistant_admin'), {'source': self.math.pk})
        self.assertContains(sub, 'الكسور المتكافئة')
        self.assertContains(sub, reverse('curriculum_lesson_admin', args=[self.lesson.pk]))
        page = self.client.get(reverse('curriculum_lesson_admin', args=[self.lesson.pk]))
        self.assertContains(page, 'ورقة عمل ١')
        self.client.force_login(self.teacher_user)
        self.assertEqual(self.client.get(reverse('curriculum_lesson_admin', args=[self.lesson.pk])).status_code, 302)

    def test_add_video_returns_to_lesson_page_and_rejects_external_next(self):
        self.client.force_login(self.admin)
        target = reverse('curriculum_lesson_admin', args=[self.lesson.pk])
        response = self.client.post(reverse('curriculum_assistant_admin'), {
            'action': 'add_video', 'lesson_id': self.lesson.pk, 'video_title': 'شرح',
            'video_url': 'https://www.youtube.com/watch?v=abcdefghijk', 'next': target,
        })
        self.assertRedirects(response, target, fetch_redirect_response=False)
        evil = self.client.post(reverse('curriculum_assistant_admin'), {'action': 'noop', 'next': '//evil.com'})
        self.assertRedirects(evil, reverse('curriculum_assistant_admin'), fetch_redirect_response=False)


class CurriculumDriveStorageTests(CurriculumLessonWorksheetTests):
    def test_files_live_in_drive_not_database(self):
        self.client.force_login(self.student_a.user)
        sheet = self._sheet()
        self.client.post(reverse('curriculum_worksheet_submit', args=[sheet.pk]), {'solution': pdf('a.pdf')})
        first = CurriculumWorksheetSubmission.objects.get()
        first_id = first.google_drive_file_id
        self.assertIn(first_id, FakeDrive.store)
        self.client.post(reverse('curriculum_worksheet_submit', args=[sheet.pk]), {'solution': pdf('b.pdf')})
        first.refresh_from_db()
        self.assertNotEqual(first.google_drive_file_id, first_id)
        self.assertNotIn(first_id, FakeDrive.store, 'يُحذف الحل القديم من Drive عند الاستبدال')

    def test_drive_disconnected_saves_nothing(self):
        FakeDrive.connected = False
        self.client.force_login(self.student_a.user)
        sheet = self._sheet()
        self.client.post(reverse('curriculum_worksheet_submit', args=[sheet.pk]), {'solution': pdf()})
        self.assertFalse(CurriculumWorksheetSubmission.objects.exists())
        self.client.force_login(self.teacher_user)
        self.client.post(reverse('curriculum_worksheets_manage'), {
            'action': 'create', 'title': 'جديدة', 'lesson_id': self.lesson.pk, 'class_id': self.class_a.pk, 'file': pdf(),
        })
        self.assertFalse(CurriculumWorksheet.objects.filter(title='جديدة').exists())

    def test_delete_worksheet_removes_drive_files(self):
        sheet = self._sheet()
        self.client.force_login(self.student_a.user)
        self.client.post(reverse('curriculum_worksheet_submit', args=[sheet.pk]), {'solution': pdf()})
        sub_id = CurriculumWorksheetSubmission.objects.get().google_drive_file_id
        self.client.force_login(self.teacher_user)
        self.client.post(reverse('curriculum_worksheets_manage'), {'action': 'delete', 'worksheet_id': sheet.pk})
        self.assertNotIn(sheet.google_drive_file_id, FakeDrive.store)
        self.assertNotIn(sub_id, FakeDrive.store)


class CurriculumAdminSubjectPageTests(CurriculumLessonWorksheetTests):
    def test_subject_page_lists_units_and_lessons(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse('curriculum_assistant_admin'), {'source': self.math.pk})
        self.assertContains(page, 'الوحدة الرابعة')
        self.assertContains(page, 'مقارنة الكسور')
        self.assertContains(page, reverse('curriculum_lesson_admin', args=[self.lesson.pk]))
        self.assertContains(page, 'data-pdf-upload')
        home = self.client.get(reverse('curriculum_assistant_admin'))
        self.assertContains(home, f'?source={self.math.pk}')
        bad = self.client.get(reverse('curriculum_assistant_admin'), {'source': 'x;drop'})
        self.assertEqual(bad.status_code, 200)

    def test_publish_from_subject_page_returns_there(self):
        self.client.force_login(self.admin)
        target = f"{reverse('curriculum_assistant_admin')}?source={self.math.pk}"
        response = self.client.post(reverse('curriculum_assistant_admin'), {'action': 'archive', 'source_id': self.math.pk, 'next': target})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], target)


class CurriculumLessonContentTests(CurriculumLessonWorksheetTests):
    def _content(self, published):
        from school.models import CurriculumLessonContent, CurriculumQuizQuestion
        CurriculumLessonContent.objects.create(
            lesson=self.lesson, explanation='شرح تجريبي', key_points=['نقطة'],
            examples=[{'q': 'سؤال', 'a': 'جواب'}], practice_items=['بند تدريب'], is_published=published)
        CurriculumQuizQuestion.objects.create(
            lesson=self.lesson, position=1, text='سؤال الاختبار', options=['أ', 'ب'], correct_index=1)

    def test_unpublished_content_hidden_from_students(self):
        self._content(False)
        self.client.force_login(self.student_a.user)
        page = self.client.get(f'/curriculum-assistant/lessons/{self.lesson.pk}/?tab=explain')
        self.assertNotContains(page, 'شرح تجريبي')
        self.assertNotContains(page, 'تدرّب')

    def test_published_content_shown_with_quiz(self):
        self._content(True)
        self.client.force_login(self.student_a.user)
        explain = self.client.get(f'/curriculum-assistant/lessons/{self.lesson.pk}/?tab=explain')
        self.assertContains(explain, 'شرح تجريبي')
        practice = self.client.get(f'/curriculum-assistant/lessons/{self.lesson.pk}/?tab=practice')
        self.assertContains(practice, 'سؤال الاختبار')
        self.assertContains(practice, 'بند تدريب')

    def test_admin_previews_unpublished_content(self):
        self._content(False)
        self.client.force_login(self.admin)
        page = self.client.get(f'/curriculum-assistant/lessons/{self.lesson.pk}/?tab=explain')
        self.assertContains(page, 'شرح تجريبي')

    def test_loader_command_creates_unpublished_pilot(self):
        from django.core.management import call_command
        from school.models import CurriculumLessonContent
        CurriculumLesson.objects.filter(pk=self.lesson2.pk).update(lesson_order=17)
        call_command('load_curriculum_content', verbosity=0)
        content = CurriculumLessonContent.objects.get(lesson=self.lesson2)
        self.assertFalse(content.is_published)
        self.assertEqual(self.lesson2.quiz_questions.count(), 5)


class CurriculumContentNavTests(CurriculumLessonContentTests):
    def test_admin_sees_badge_and_can_publish(self):
        from school.models import CurriculumLessonContent
        self._content(False)
        self.client.force_login(self.admin)
        page = self.client.get(f'/curriculum-assistant/admin/lessons/{self.lesson.pk}/')
        self.assertContains(page, 'نشر للطلاب')
        listing = self.client.get(f'/curriculum-assistant/admin/?source={self.math.pk}')
        self.assertContains(listing, 'بانتظار الاعتماد')
        self.client.post(f'/curriculum-assistant/admin/lessons/{self.lesson.pk}/content/publish/', {'publish': '1'})
        self.assertTrue(CurriculumLessonContent.objects.get(lesson=self.lesson).is_published)

    def test_student_cannot_publish(self):
        from school.models import CurriculumLessonContent
        self._content(False)
        self.client.force_login(self.student_a.user)
        self.client.post(f'/curriculum-assistant/admin/lessons/{self.lesson.pk}/content/publish/', {'publish': '1'})
        self.assertFalse(CurriculumLessonContent.objects.get(lesson=self.lesson).is_published)
