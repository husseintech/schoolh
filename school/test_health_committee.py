from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from school.models import HealthCommitteeRecord, Profile, UserPermission


class HealthCommitteeAccessTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='health-admin', password='safe-password')
        Profile.objects.create(user=self.admin, role='admin')
        self.teacher = User.objects.create_user(username='health-teacher', password='safe-password')
        Profile.objects.create(user=self.teacher, role='teacher')

    def test_admin_can_open_dashboard(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('health_committee_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'ملف اللجنة الصحية المدرسية')

    def test_teacher_without_permission_is_denied(self):
        self.client.force_login(self.teacher)
        response = self.client.get(reverse('health_committee_dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('dashboard'))

    def test_invalid_activity_participant_count_does_not_crash(self):
        UserPermission.objects.create(
            user=self.teacher,
            permissions={'health_committee': ['view', 'add']},
        )
        self.client.force_login(self.teacher)
        response = self.client.post(reverse('health_committee_record_add'), {
            'title': 'نشاط توعوي',
            'record_type': 'activity',
            'record_date': '2026-10-11',
            'status': 'planned',
            'activity_participants_count': 'غير صالح',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'عدد مشاركين صحيح')
        self.assertFalse(HealthCommitteeRecord.objects.filter(title='نشاط توعوي').exists())

    def test_user_with_explicit_permissions_can_create_record(self):
        UserPermission.objects.create(
            user=self.teacher,
            permissions={'health_committee': ['view', 'add']},
        )
        self.client.force_login(self.teacher)
        response = self.client.post(reverse('health_committee_record_add'), {
            'title': 'جولة فحص السلامة',
            'record_type': 'safety',
            'record_date': '2026-10-11',
            'status': 'planned',
        })
        self.assertRedirects(response, reverse('health_committee_dashboard'))
        self.assertTrue(HealthCommitteeRecord.objects.filter(title='جولة فحص السلامة').exists())


from django.test import override_settings


@override_settings(STORAGES={'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'}, 'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class HealthCommitteeOfficialPrintTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='print-admin', password='safe-password')
        Profile.objects.create(user=self.admin, role='admin')
        self.client.force_login(self.admin)

    def _records(self, key, query=''):
        return self.client.get(reverse('health_committee_official_form_records', args=[key]) + query)

    def test_first_aid_blank_form_prints_three_months(self):
        response = self._records('first-aid-kit')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'نموذج متابعة صندوق الإسعاف الأولي')
        for month in ('شهر 9', 'شهر 12', 'شهر 3'):
            self.assertContains(response, month)
        self.assertContains(response, 'Paracetamol Tab')

    def test_first_aid_entry_saves_quantities(self):
        import json
        from school.models import HealthCommitteeOfficialForm
        self.client.post(reverse('health_committee_official_form_add', args=['first-aid-kit']), {
            'field_0': '12', 'field_1': 'المنسق', 'field_2': '2026-12-01',
            'field_3': json.dumps({'cotton': {'qty': '3', 'exp': '05/2027'}}), 'field_4': '',
        })
        entry = HealthCommitteeOfficialForm.objects.get(form_key='first-aid-kit')
        self.assertEqual(entry.data['الشهر'], '12')
        response = self._records('first-aid-kit')
        self.assertContains(response, '05/2027')
        self.assertContains(response, 'المنسق')

    def test_guardian_notice_uses_ministry_of_health_header(self):
        response = self._records('guardian-notice', '?blank=1')
        self.assertContains(response, 'وزارة الصحة – الرعاية الأولية')
        self.assertContains(response, 'نعلمكم بأن فريق الصحة المدرسية')

    def test_occasions_and_contacts_are_prefilled(self):
        self.assertContains(self._records('health-occasions'), 'اليوم العالمي لمكافحة حوادث السير')
        response = self._records('partner-contacts')
        self.assertContains(response, 'هواتف الجمعيات والنوادي')
        self.assertContains(response, '2279502')

    def test_existing_forms_keep_default_layout(self):
        response = self._records('canteen-followup')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'ofp-page')

    def _png(self):
        import io
        from PIL import Image, ImageDraw
        im = Image.new('RGB', (300, 150), (250, 250, 250))
        ImageDraw.Draw(im).line([(20, 120), (150, 20), (280, 120)], fill=(10, 20, 120), width=6)
        buf = io.BytesIO(); im.save(buf, 'PNG')
        return buf.getvalue()

    def test_plan_page_and_notes_saved(self):
        from school.models import HealthCommitteeOfficialForm
        response = self._records('health-plan', '?blank=1')
        self.assertContains(response, 'خطة اللجنة الصحية في مدرسة ذكور المنصور')
        self.assertContains(response, 'المحور الأول')
        self.assertNotContains(response, 'برنامج ارشادي لأنشطة')
        self.client.post(reverse('health_committee_official_form_add', args=['health-plan']), {
            'year': '2026-2027', 'note_1-1-1': 'تم التنفيذ', 'sig_coordinator_name': 'المنسق',
        })
        self.client.post(reverse('health_committee_official_form_add', args=['health-plan']), {
            'year': '2026-2027', 'note_1-1-1': 'تم التنفيذ', 'note_1-1-2': 'جاري',
        })
        self.assertEqual(HealthCommitteeOfficialForm.objects.filter(form_key='health-plan').count(), 1)
        response = self._records('health-plan')
        self.assertContains(response, 'تم التنفيذ')
        self.assertContains(response, 'جاري')

    def test_edit_preserves_record_and_signature(self):
        import base64
        from school.models import HealthCommitteeOfficialForm
        sig = 'data:image/png;base64,' + base64.b64encode(self._png()).decode()
        self.client.post(reverse('health_committee_official_form_add', args=['committee-minutes']), {
            'field_0': '2026-12-01', 'field_3': 'هدف أول', 'sig_coordinator_name': 'المنسق',
            'sig_coordinator_image': sig, 'sig_field_officer_name': 'موظف الصحة', 'sig_field_officer_image': sig,
        })
        entry = HealthCommitteeOfficialForm.objects.get(form_key='committee-minutes')
        url = reverse('health_committee_official_form_edit', args=[entry.id])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {'field_0': '2026-12-02', 'field_3': 'هدف معدل', 'sig_coordinator_name': 'المنسق'})
        entry.refresh_from_db()
        self.assertEqual(HealthCommitteeOfficialForm.objects.filter(form_key='committee-minutes').count(), 1)
        self.assertEqual(entry.data['أهداف الاجتماع'], 'هدف معدل')
        self.assertTrue(entry.data.get('_توقيع_المنسق', '').startswith('data:image/png'))
        response = self._records('committee-minutes')
        self.assertContains(response, 'موظف الصحة الميداني')
        self.assertNotContains(response, '_توقيع_المنسق')

    def test_signature_settings_admin_only_and_processed(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from school.health_committee_signatures import get_fixed_signatures
        url = reverse('health_committee_signature_settings')
        self.client.post(url, {
            'principal_name': 'المدير',
            'principal_signature': SimpleUploadedFile('s.png', self._png(), 'image/png'),
            'school_stamp': SimpleUploadedFile('t.png', self._png(), 'image/png'),
        })
        fixed = get_fixed_signatures()
        self.assertTrue(fixed['principal_signature'].startswith('data:image/png'))
        self.assertTrue(fixed['school_stamp'])
        teacher = User.objects.create_user(username='t-sig', password='x')
        Profile.objects.create(user=teacher, role='teacher')
        self.client.force_login(teacher)
        self.assertNotEqual(self.client.get(url).status_code, 200)

    def test_safety_counts_and_facilities_gardens(self):
        self.client.post(reverse('health_committee_official_form_add', args=['safety-equipment']), {
            'field_0': '2026-12-01', 'field_1': '4', 'field_8': '7', 'field_19': '1',
        })
        response = self._records('safety-equipment')
        self.assertContains(response, 'طفاية حريق غاز الهالترون')
        self.assertContains(response, 'اللباس الخاص العاكس')
        self.assertContains(response, 'جهاز فحص سكر')
        response = self.client.get(reverse('health_committee_official_form_add', args=['facilities-followup']))
        self.assertContains(response, 'الحدائق')

    def test_word_export_is_word_document(self):
        response = self._records('health-plan', '?export=word')
        self.assertEqual(response.status_code, 200)
        self.assertIn('application/msword', response['Content-Type'])
        self.assertIn(b'multipart/related', response.content)
        self.assertIn(b'image/png', response.content)
