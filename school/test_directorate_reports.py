from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Class, Profile, Student, StudentAbsence, StudentLeave


class DirectorateReportTests(TestCase):
    def setUp(self):
        self.admin = self._user('boss', 'admin')
        room = Class.objects.create(name='الخامس أ')
        self.student = Student.objects.create(
            user=self._user('s1', 'student'), student_id='1', full_name='طالب سري', student_class=room)
        StudentAbsence.objects.create(student=self.student, absence_date=date(2026, 10, 5))
        StudentAbsence.objects.create(student=self.student, absence_date=date(2026, 11, 2))
        StudentAbsence.objects.create(student=self.student, absence_date=date(2026, 11, 3))
        StudentLeave.objects.create(student=self.student, leave_time=time(10, 0), reason='سبب خاص')

    def _user(self, username, role):
        user = User.objects.create_user(username, password='x')
        Profile.objects.update_or_create(user=user, defaults={'role': role})
        return user

    def _get(self, **params):
        return self.client.get(reverse('directorate_report'), params)

    def test_months_are_counted_separately_without_names(self):
        self.client.force_login(self.admin)
        response = self._get(month='2026-11')
        sections = {s['key']: s for s in response.context['sections']}
        self.assertEqual(sections['absence']['facts'][0][1], 2)
        self.assertEqual(sections['absence']['rows'], [['الخامس أ', 2, 1]])
        overview = {row[0]: row[1] for row in sections['overview']['rows']}
        self.assertEqual(overview['تشرين الأول 2026'], 1)
        self.assertEqual(overview['تشرين الثاني 2026'], 2)
        self.assertNotContains(response, 'طالب سري')
        self.assertNotContains(response, 'سبب خاص')

    def test_single_section_and_bad_month(self):
        self.client.force_login(self.admin)
        response = self._get(month='bad', section='leaves')
        self.assertEqual([s['key'] for s in response.context['sections']], ['leaves'])

    def test_teacher_is_redirected(self):
        self.client.force_login(self._user('t', 'teacher'))
        self.assertEqual(self._get().status_code, 302)
