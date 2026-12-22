import gzip
import json
from datetime import date
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import models as dj
from django.db import transaction
from django.test import TestCase
from django.urls import reverse

from open_learning.models import GoogleDriveToken, LearningLesson, TeacherPlan, TeacherPlanFile
from school import models as m
from school.data_maintenance import FULL_GROUPS, KEPT_TABLES, SECTIONS
from school.teacher_records_models import CurriculumProgressRecord

DRIVE = 'school.data_maintenance.GoogleDriveService'


def cascade_closure(roots):
    seen, stack = set(), list(roots)
    while stack:
        model = stack.pop()
        if model in seen:
            continue
        seen.add(model)
        stack += [r.related_model for r in model._meta.related_objects if r.on_delete is dj.CASCADE]
    return seen


class RegistryTests(TestCase):
    def test_every_table_is_clearable_or_deliberately_kept(self):
        covered = cascade_closure(model for s in SECTIONS.values() for model in s.models)
        covered |= {g.root for g in FULL_GROUPS} | {row[0] for row in KEPT_TABLES}
        forgotten = [model._meta.label for label in ('school', 'open_learning')
                     for model in apps.get_app_config(label).get_models() if model not in covered]
        self.assertEqual(forgotten, [], 'أضف الجدول إلى SECTIONS أو KEPT_TABLES في school/data_maintenance.py')

    def test_no_section_can_reach_accounts_or_kept_tables(self):
        protected = {row[0] for row in KEPT_TABLES} | {g.root for g in FULL_GROUPS} | {User}
        for section in SECTIONS.values():
            self.assertFalse(cascade_closure(section.models) & protected, section.key)

    def test_every_drive_table_removed_is_declared(self):
        has_drive = {model for model in apps.get_models()
                     if any(f.name == 'google_drive_file_id' for f in model._meta.fields)}
        targets = [(s.key, s.models, s.drive) for s in SECTIONS.values() if s.key != 'school_radio']
        targets += [(g.key, (*g.first, g.root), g.drive) for g in FULL_GROUPS]
        for key, roots, drive in targets:
            self.assertEqual(cascade_closure(roots) & has_drive, {model for model, _ in drive}, key)


class MaintenanceTests(TestCase):
    def setUp(self):
        self.admin = self.user('boss', 'admin')
        self.t_user, self.s_user = self.user('t', 'teacher'), self.user('s', 'student')
        self.w_user = self.user('w', 'warden')
        self.klass = m.Class.objects.create(name='الرابع أ')
        self.subject = m.Subject.objects.create(name='علوم')
        self.teacher = m.Teacher.objects.create(user=self.t_user, full_name='معلم')
        self.student = m.Student.objects.create(user=self.s_user, full_name='طالب', student_class=self.klass)
        self.warden = m.Warden.objects.create(user=self.w_user, full_name='آذن', id_number='1', qualification_type='university')
        m.StudentMark.objects.create(student=self.student, school_year='2026/2027', semester=1, subject='علوم', mark=90)
        m.MarksSubject.objects.create(student_class=self.klass, school_year='2026/2027', semester=1, subject='علوم')
        self.plan = TeacherPlan.objects.create(teacher=self.teacher, student_class=self.klass, subject=self.subject)
        TeacherPlanFile.objects.create(plan=self.plan, file_name='خطة', google_drive_file_id='plan-1')
        # سجلات بعلاقة PROTECT كانت توقف التفريغ الكامل في منتصفه.
        CurriculumProgressRecord.objects.create(
            teacher=self.teacher, subject=self.subject, student_class=self.klass, record_date=date(2026, 12, 1))
        m.ExamPaper.objects.create(teacher=self.teacher, subject=self.subject, exam_name='اختبار')
        self.client.force_login(self.admin)

    def user(self, name, role):
        user = User.objects.create_user(name, password='x')
        m.Profile.objects.create(user=user, role=role)
        return user

    def clear(self, key, action='flush_one', confirm='حذف'):
        return self.client.post(reverse('reset_data'), {'action': action, 'key': key, 'confirm': confirm}, follow=True)

    def support(self):
        fields = {'class_obj': self.klass, 'subject': self.subject, 'original_teacher': self.teacher}
        for f in m.SupportLessonAssignment._meta.fields:
            if f.name in fields or f.has_default() or f.null or f.blank or f.primary_key:
                continue
            fields[f.name] = date(2026, 12, 1) if isinstance(f, dj.DateField) else (
                1 if isinstance(f, dj.IntegerField) else (f.choices[0][0] if f.choices else 'x'))
        return m.SupportLessonAssignment.objects.create(**fields)

    def test_page_lists_every_section_with_few_queries(self):
        page = self.client.get(reverse('reset_data'))
        self.assertEqual({c['key'] for c in page.context['counts']}, set(SECTIONS))
        for section in SECTIONS.values():
            self.assertContains(page, section.label)
        row = next(c for c in page.context['counts'] if c['key'] == 'student_marks')
        self.assertEqual(row['count'], 2)

    def test_every_section_clears_only_itself(self):
        with patch(DRIVE) as drive:
            drive.return_value.trash_files.return_value = 0
            for key, section in SECTIONS.items():
                response = self.clear(key)
                self.assertContains(response, 'تم تفريغ', msg_prefix=key)
                self.assertFalse(any(model.objects.exists() for model in section.models if model is not m.AuditLog), key)
        for model in (m.Student, m.Teacher, m.Class, m.Subject, m.Warden):
            self.assertEqual(model.objects.count(), 1)
        self.assertEqual(User.objects.count(), 4)

    def test_wrong_or_missing_word_deletes_nothing(self):
        for word in ('', 'نعم', 'yes'):
            self.assertContains(self.clear('student_marks', confirm=word), 'لم يُحذف شيء')
        self.assertTrue(m.StudentMark.objects.exists())

    def test_only_admin(self):
        for user in (self.t_user, self.s_user, self.user('vp', 'vice_principal')):
            self.client.force_login(user)
            self.clear('student_marks')
            self.assertNotContains(self.client.get(reverse('home'), follow=True), 'href="/reset-data/"')
        self.assertTrue(m.StudentMark.objects.exists())

    def test_admin_menu_has_link(self):
        self.assertContains(self.client.get(reverse('home'), follow=True), 'href="/reset-data/"')

    def test_audit_log_keeps_who_cleared_it(self):
        m.AuditLog.objects.create(user=self.admin, action='قديم')
        self.clear('audit_log')
        self.assertEqual(m.AuditLog.objects.get().user, self.admin)

    def test_drive_files_go_to_trash_first(self):
        with patch(DRIVE) as drive:
            drive.return_value.trash_files.return_value = 0
            self.clear('teacher_plans')
        drive.return_value.trash_files.assert_called_once_with(['plan-1'])
        self.assertFalse(TeacherPlan.objects.exists())

    def test_drive_problem_keeps_records(self):
        for connected, failed in ((False, 0), (True, 1)):
            with patch(DRIVE) as drive:
                drive.return_value.is_connected.return_value = connected
                drive.return_value.trash_files.return_value = failed
                self.clear('teacher_plans')
                self.clear('teachers', 'flush_related')
            self.assertTrue(TeacherPlanFile.objects.exists())
            self.assertTrue(m.Teacher.objects.exists())

    def test_full_groups_survive_protected_relations(self):
        for group in FULL_GROUPS:
            with self.subTest(group.key), patch(DRIVE) as drive:
                drive.return_value.trash_files.return_value = 0
                self.support()
                try:
                    with transaction.atomic():
                        self.assertContains(self.clear(group.key, 'flush_related'), 'تم تفريغ')
                        self.assertFalse(group.root.objects.exists())
                        if group.role:
                            self.assertFalse(User.objects.filter(profile__role=group.role).exists())
                        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
                        raise RuntimeError('rollback')
                except RuntimeError:
                    pass

    def test_failure_midway_deletes_nothing(self):
        with patch(DRIVE) as drive, patch('school.data_maintenance.User.objects.filter', side_effect=ValueError):
            drive.return_value.trash_files.return_value = 0
            self.clear('students', 'flush_related')
        self.assertTrue(m.Student.objects.exists())
        self.assertTrue(m.StudentMark.objects.exists())

    def test_backup_covers_open_learning_and_restores(self):
        LearningLesson.objects.create(title='درس', subject=self.subject, teacher=self.teacher)
        GoogleDriveToken.objects.create(token_json='secret-token')
        response = self.client.get(reverse('backup_data') + '?download=1')
        raw = gzip.decompress(response.content).decode()
        self.assertNotIn('secret-token', raw)
        self.assertIn('open_learning.learninglesson', {row['model'] for row in json.loads(raw)})
        LearningLesson.objects.all().delete()
        self.clear('student_marks')
        restored = self.client.post(reverse('backup_data'), {
            'backup_file': SimpleUploadedFile('backup.json.gz', response.content)}, follow=True)
        self.assertContains(restored, 'تمت استعادة')
        self.assertTrue(LearningLesson.objects.exists())
        self.assertTrue(m.StudentMark.objects.exists())
