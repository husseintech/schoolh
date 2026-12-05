from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .level_analytics_views import REPORT_SECTIONS
from .models import Class, Profile, Student, StudentLevel, Subject


class LevelAnalyticsReportTests(TestCase):
    def setUp(self):
        self.admin = self._user('boss', 'admin')
        self.klass = Class.objects.create(name='الخامس أ')
        self.subject = Subject.objects.create(name='رياضيات')
        for i in range(65):
            student = Student.objects.create(
                user=self._user(f's{i}', 'student'), student_id=str(1000 + i),
                full_name=f'طالب رقم {i:02d}', student_class=self.klass,
            )
            StudentLevel.objects.create(
                student=student, subject=self.subject, level='weak', assessment_month=date(2026, 11, 1),
            )
        self.url = reverse('student_levels_analytics_report')

    def _user(self, name, role):
        user = User.objects.create_user(name, password='x-Test-12345')
        Profile.objects.update_or_create(user=user, defaults={'role': role})
        return User.objects.get(pk=user.pk)

    def test_every_section_renders(self):
        self.client.force_login(self.admin)
        for section, title in REPORT_SECTIONS.items():
            for extra in ({}, {'group': 'class'}):
                response = self.client.get(self.url, {'section': section, **extra})
                self.assertContains(response, title)
        self.assertEqual(self.client.get(reverse('student_levels_analytics')).status_code, 200)

    def test_followup_report_lists_all_students(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url, {'section': 'followup'})
        self.assertContains(response, 'طالب رقم 64')
        self.assertContains(response, 'طالب رقم 00')

    def test_student_cannot_open_report(self):
        self.client.force_login(self._user('pupil', 'student'))
        self.assertEqual(self.client.get(self.url).status_code, 302)
