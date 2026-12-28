import json

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from school.models import Class, HealthCommitteeOfficialForm, Profile, Student, StudentSurvey, UserPermission


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class HealthFieldOfficerTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='p', password='x')
        Profile.objects.create(user=self.admin, role='admin')
        self.student_user = User.objects.create_user(username='s', password='x')
        Profile.objects.create(user=self.student_user, role='student')
        student = Student.objects.create(user=self.student_user, student_id='409999998', full_name='طالب',
                                         student_class=Class.objects.create(name='5أ'))
        StudentSurvey.objects.create(student=student, condition_asthma=True)
        self.page = reverse('survey_stats_print', args=['official'])
        self.save = reverse('survey_officer_note_save')
        self.client.force_login(self.admin)

    def test_notes_saved_per_disease_and_signature_shown(self):
        page = self.client.get(self.page)
        self.assertContains(page, 'ملاحظات الموظف الميداني')
        self.assertContains(page, 'توقيع الموظف الميداني')
        first, second = [g['title'] for g in page.context['groups']][:2]
        for disease, note in ((first, 'ملاحظة أولى'), (second, 'ملاحظة ثانية'), (first, 'ملاحظة معدلة')):
            self.assertTrue(self.client.post(self.save, {'disease': disease, 'note': note}).json()['ok'])
        page = self.client.get(self.page)
        self.assertContains(page, 'ملاحظة معدلة')
        self.assertContains(page, 'ملاحظة ثانية')
        self.assertNotContains(page, 'ملاحظة أولى')
        self.assertEqual(HealthCommitteeOfficialForm.objects.count(), 1)
        self.assertNotContains(self.client.get(reverse('health_committee_official_forms')), 'ملاحظة معدلة')

    def test_note_save_rejects_bad_requests(self):
        self.assertEqual(self.client.get(self.save).status_code, 405)
        self.assertEqual(self.client.post(self.save, {'disease': 'مزيف', 'note': 'x'}).status_code, 400)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.post(self.save, {'disease': 'الربو', 'note': 'x'}).status_code, 403)

    def test_drawn_signatures(self):
        url = reverse('survey_signature_save')
        png = 'data:image/png;base64,iVBORw0KGgo='
        self.client.post(self.save, {'disease': 'الربو', 'note': 'ملاحظة باقية'})
        for role in ('principal', 'officer'):
            self.assertTrue(self.client.post(url, {'role': role, 'image': png, 'name': 'اسم ' + role}).json()['ok'])
        page = self.client.get(self.page)
        self.assertContains(page, 'src="%s"' % png, count=2)
        self.assertContains(page, 'اسم officer')
        self.assertContains(page, 'ملاحظة باقية')
        self.client.post(url, {'role': 'officer', 'clear': '1', 'name': ''})
        self.assertContains(self.client.get(self.page), 'src="%s"' % png, count=1)
        self.assertEqual(self.client.post(url, {'role': 'officer', 'image': 'javascript:x'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'role': 'x', 'image': png}).status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 405)
        viewer = User.objects.create_user(username='v2', password='x')
        Profile.objects.create(user=viewer, role='teacher')
        UserPermission.objects.create(user=viewer, permissions={'survey': ['view']})
        self.client.force_login(viewer)
        self.assertEqual(self.client.post(url, {'role': 'principal', 'image': png}).status_code, 403)
        self.assertEqual(self.client.post(url, {'role': 'officer', 'image': png}).status_code, 200)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.post(url, {'role': 'officer', 'image': png}).status_code, 403)

    def test_edit_buttons_and_edit_keeps_record(self):
        for key, data in (('first-aid-kit', {'الشهر': '9', 'محتويات الصندوق': json.dumps({'cotton': {'qty': '2', 'exp': ''}})}),
                          ('safety-equipment', {'طفايات الحريق: بودرة': '3'})):
            entry = HealthCommitteeOfficialForm.objects.create(form_key=key, form_title=key, data=data)
            records = reverse('health_committee_official_form_records', args=[key])
            edit = reverse('health_committee_official_form_edit', args=[entry.id])
            html = self.client.get(records).content.decode()
            bar = html.split('id="editSavedRecords"')[1].split('</div>')[0]
            self.assertIn(edit, bar)
            if key == 'first-aid-kit':
                self.assertIn('سجل شهر 9', bar)
            self.assertEqual(self.client.get(edit).status_code, 200)
            field = 'field_1' if key == 'first-aid-kit' else 'field_3'
            self.client.post(edit, {field: '7', 'field_0': '9' if key == 'first-aid-kit' else '2026-12-01'})
            entry.refresh_from_db()
            self.assertIn('7', entry.data.values())
            self.assertEqual(HealthCommitteeOfficialForm.objects.filter(form_key=key).count(), 1)

    def test_view_only_user_has_no_edit_bar(self):
        HealthCommitteeOfficialForm.objects.create(form_key='first-aid-kit', form_title='x', data={'الشهر': '9'})
        viewer = User.objects.create_user(username='v', password='x')
        Profile.objects.create(user=viewer, role='teacher')
        UserPermission.objects.create(user=viewer, permissions={'health_committee': ['view']})
        self.client.force_login(viewer)
        page = self.client.get(reverse('health_committee_official_form_records', args=['first-aid-kit']))
        self.assertNotContains(page, 'editSavedRecords')
