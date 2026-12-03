from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Class, Profile, Subject, SupportLessonAssignment, SupportLessonExecution, Teacher


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class SupportIndependentEntryTests(TestCase):
    def _teacher(self, username, role, name):
        user = User.objects.create_user(username, password='x')
        Profile.objects.create(user=user, role=role)
        return user, Teacher.objects.create(user=user, full_name=name)

    def setUp(self):
        self.support_user, self.support = self._teacher('sup', 'support_teacher', 'المساند')
        _, self.original = self._teacher('orig', 'teacher', 'الأصيل')
        self.admin = User.objects.create_user('adm', password='x')
        Profile.objects.create(user=self.admin, role='admin')
        self.klass = Class.objects.create(name='الرابع أ')
        self.subject = Subject.objects.create(name='رياضيات')
        self.url = reverse('support_dashboard')

    def _post(self, **extra):
        self.client.force_login(self.support_user)
        data = {'action': 'independent', 'class_id': self.klass.id, 'subject_id': self.subject.id,
                'lesson_title': 'الكسور', 'notes': 'متابعة فردية'}
        data.update(extra)
        return self.client.post(self.url, data)

    def test_entry_without_original_teacher(self):
        self.assertRedirects(self._post(), self.url)
        entry = SupportLessonAssignment.objects.get()
        self.assertTrue(entry.is_support_entry)
        self.assertEqual(entry.executions.get().notes, 'متابعة فردية')
        self.assertContains(self.client.get(self.url), 'إدخال المساند')
        self.client.force_login(self.admin)
        report = self.client.get(reverse('support_reports'), {'support_teacher': self.support.id})
        self.assertContains(report, 'لم يُدخل الأصيل')
        self.assertContains(report, 'متابعة فردية')

    def test_missing_fields_save_nothing_and_keep_text(self):
        response = self._post(lesson_title='')
        self.assertContains(response, 'متابعة فردية')
        self.assertFalse(SupportLessonAssignment.objects.exists())
        self.assertFalse(SupportLessonExecution.objects.exists())

    def test_own_entry_does_not_hide_original_assignment(self):
        original = SupportLessonAssignment.objects.create(
            class_obj=self.klass, subject=self.subject, original_teacher=self.original,
            lesson_title='درس الأصيل', required_work='تمارين')
        self._post()
        response = self.client.get(self.url, {'class_id': self.klass.id, 'subject_id': self.subject.id})
        self.assertEqual(response.context['assignment'], original)
        self.assertFalse(original.is_support_entry)
