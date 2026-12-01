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
