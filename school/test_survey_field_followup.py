from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from school.models import Class, Profile, Student, StudentSurvey, SurveyFieldFollowUp


class SurveyFieldFollowUpTests(TestCase):
    def setUp(self):
        self.student_class = Class.objects.create(name='5أ')
        self.admin = User.objects.create_user(username='principal', password='safe-password')
        Profile.objects.create(user=self.admin, role='admin')
        student_user = User.objects.create_user(username='followup-student', password='safe-password')
        Profile.objects.create(user=student_user, role='student')
        self.student_user = student_user
        self.student = Student.objects.create(
            user=student_user, student_id='409999999', full_name='طالب المتابعة',
            student_class=self.student_class, parent_phone='0599000000',
        )
        StudentSurvey.objects.create(student=self.student, condition_asthma=True, chronic_disease=True)
        self.url = reverse('survey_followup_save')

    def test_groups_page_shows_followup_column(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('survey_stats_print', args=['groups']))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'متابعة الميداني')
        self.assertContains(response, 'طالب المتابعة')
        self.assertContains(response, 'followup-input')

    def test_admin_can_save_and_update_followup(self):
        self.client.force_login(self.admin)
        r = self.client.post(self.url, {'student': self.student.pk, 'category': 'الربو', 'note': 'تواصل مع ولي الأمر'})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()['ok'])
        r = self.client.post(self.url, {'student': self.student.pk, 'category': 'الربو', 'note': 'تحويل للممرضة'})
        self.assertEqual(SurveyFieldFollowUp.objects.count(), 1)
        self.assertEqual(SurveyFieldFollowUp.objects.get().note, 'تحويل للممرضة')
        page = self.client.get(reverse('survey_stats_print', args=['groups']))
        self.assertContains(page, 'تحويل للممرضة')

    def test_student_cannot_save_followup(self):
        self.client.force_login(self.student_user)
        r = self.client.post(self.url, {'student': self.student.pk, 'category': 'الربو', 'note': 'x'})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(SurveyFieldFollowUp.objects.exists())

    def test_unknown_category_rejected(self):
        self.client.force_login(self.admin)
        r = self.client.post(self.url, {'student': self.student.pk, 'category': 'فئة مزيفة', 'note': 'x'})
        self.assertEqual(r.status_code, 400)

    def test_get_not_allowed(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 405)
