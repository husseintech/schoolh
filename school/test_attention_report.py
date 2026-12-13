from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from school.models import Agenda, Class, Profile, Student, StudentAbsence


class AttentionReportTests(TestCase):
    def _login(self, role):
        user = User.objects.create_user(username=role, password='x')
        Profile.objects.update_or_create(user=user, defaults={'role': role})
        self.client.force_login(User.objects.get(pk=user.pk))

    def setUp(self):
        today = timezone.localdate()
        student = Student.objects.create(
            user=User.objects.create_user(username='s1'), full_name='طالب متكرر', student_class=Class.objects.create(name='الخامس أ'))
        for days in range(3):
            StudentAbsence.objects.create(student=student, absence_date=today - timedelta(days=days))
        Agenda.objects.create(title='مهمة قديمة', due_date=today - timedelta(days=1))

    def test_admin_sees_details_and_dashboard_button_matches(self):
        self._login('admin')
        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(dashboard, reverse('attention_report'))
        self.assertContains(dashboard, '2 تحتاج انتباه')
        report = self.client.get(reverse('attention_report'))
        self.assertEqual(report.context['total'], 2)
        self.assertContains(report, 'طالب متكرر')
        self.assertContains(report, 'مهمة قديمة')

    def test_agenda_titles_hidden_from_secretary(self):
        self._login('secretary')
        report = self.client.get(reverse('attention_report'))
        self.assertEqual(report.status_code, 200)
        self.assertNotContains(report, 'مهمة قديمة')

    def test_teacher_is_redirected(self):
        self._login('teacher')
        response = self.client.get(reverse('attention_report'))
        self.assertEqual(response.status_code, 302)
