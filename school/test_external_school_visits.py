from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from school.models import ExternalSchoolVisit, Profile, Teacher, UserPermission
from school.views import get_clearable_tables


class ExternalSchoolVisitTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('xv-admin', password='pw-12345')
        Profile.objects.create(user=self.admin, role='admin')
        self.t1_user = User.objects.create_user('xv-t1', password='pw-12345')
        Profile.objects.create(user=self.t1_user, role='teacher')
        self.t1 = Teacher.objects.create(user=self.t1_user, full_name='معلم أول')
        self.t2_user = User.objects.create_user('xv-t2', password='pw-12345')
        Profile.objects.create(user=self.t2_user, role='teacher')
        self.t2 = Teacher.objects.create(user=self.t2_user, full_name='معلم ثان')
        for u in (self.t1_user, self.t2_user):
            UserPermission.objects.create(user=u, permissions={'reciprocal_visits': ['view']})
        self.data = {
            'school_name': 'مدرسة الأمل', 'host_teacher_name': 'أحمد', 'visit_date': '2026-12-01',
            'periods': ['3'], 'subject_topic': 'رياضيات', 'positive_points': 'جيد',
            'development_points': 'تطوير', 'agreement': 'اتفاق',
        }

    def test_teacher_creates_own_visit(self):
        self.client.force_login(self.t1_user)
        r = self.client.post(reverse('reciprocal_visit_external_new'), self.data)
        self.assertRedirects(r, reverse('teacher_visits'))
        v = ExternalSchoolVisit.objects.get()
        self.assertEqual(v.visitor, self.t1)
        self.assertEqual(v.period, 3)
        self.assertEqual(v.agreement, 'اتفاق')

    def test_teacher_cannot_view_or_edit_other_teachers_visit(self):
        v = ExternalSchoolVisit.objects.create(visitor=self.t2, visit_date=date(2026, 12, 1), school_name='س', host_teacher_name='م')
        self.client.force_login(self.t1_user)
        self.assertRedirects(self.client.get(reverse('reciprocal_visit_external_report', args=[v.id])), reverse('dashboard'))
        self.client.post(reverse('reciprocal_visit_external_edit', args=[v.id]), self.data)
        v.refresh_from_db()
        self.assertEqual(v.school_name, 'س')

    def test_admin_picks_visitor_and_sees_report_and_list(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('reciprocal_visit_external_new')).status_code, 200)
        r = self.client.post(reverse('reciprocal_visit_external_new'), {**self.data, 'visitor_id': self.t2.id, 'after': 'report'})
        v = ExternalSchoolVisit.objects.get()
        self.assertRedirects(r, reverse('reciprocal_visit_external_report', args=[v.id]))
        page = self.client.get(reverse('reciprocal_visit_external_report', args=[v.id]))
        self.assertContains(page, 'مدرسة الأمل')
        lst = self.client.get(reverse('reciprocal_visit_list'))
        self.assertContains(lst, 'الزيارات إلى مدارس أخرى')
        self.assertEqual(self.client.get(reverse('reciprocal_visit_external_edit', args=[v.id])).status_code, 200)

    def test_validation_rejects_missing_school(self):
        self.client.force_login(self.t1_user)
        self.client.post(reverse('reciprocal_visit_external_new'), {**self.data, 'school_name': ''})
        self.assertEqual(ExternalSchoolVisit.objects.count(), 0)

    def test_teacher_page_lists_own_visits_only(self):
        ExternalSchoolVisit.objects.create(visitor=self.t1, visit_date=date(2026, 12, 1), school_name='مدرسة ظاهرة', host_teacher_name='م')
        ExternalSchoolVisit.objects.create(visitor=self.t2, visit_date=date(2026, 12, 1), school_name='مدرسة مخفية', host_teacher_name='م')
        self.client.force_login(self.t1_user)
        page = self.client.get(reverse('teacher_visits'))
        self.assertContains(page, 'مدرسة ظاهرة')
        self.assertNotContains(page, 'مدرسة مخفية')

    def test_delete_requires_post_and_permission(self):
        v = ExternalSchoolVisit.objects.create(visitor=self.t1, visit_date=date(2026, 12, 1), school_name='س', host_teacher_name='م')
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('reciprocal_visit_external_delete', args=[v.id])).status_code, 405)
        self.assertTrue(ExternalSchoolVisit.objects.exists())
        self.client.post(reverse('reciprocal_visit_external_delete', args=[v.id]))
        self.assertFalse(ExternalSchoolVisit.objects.exists())
        v2 = ExternalSchoolVisit.objects.create(visitor=self.t1, visit_date=date(2026, 12, 1), school_name='س', host_teacher_name='م')
        self.client.force_login(self.t1_user)
        self.client.post(reverse('reciprocal_visit_external_delete', args=[v2.id]))
        self.assertTrue(ExternalSchoolVisit.objects.exists())

    def test_registered_in_reset_registry(self):
        self.assertIn('external_school_visits', {row[0] for row in get_clearable_tables()})


class HostSeesVisitorReportTests(TestCase):
    def setUp(self):
        from school.models import ReciprocalVisit
        self.v_user = User.objects.create_user('hv-v', password='pw-12345')
        Profile.objects.create(user=self.v_user, role='teacher')
        self.visitor = Teacher.objects.create(user=self.v_user, full_name='الزائر')
        self.h_user = User.objects.create_user('hv-h', password='pw-12345')
        Profile.objects.create(user=self.h_user, role='teacher')
        self.host = Teacher.objects.create(user=self.h_user, full_name='المزار')
        for u in (self.v_user, self.h_user):
            UserPermission.objects.create(user=u, permissions={'reciprocal_visits': ['view']})
        self.done = ReciprocalVisit.objects.create(visitor=self.visitor, host=self.host, positive_points='نقطة إيجابية', completed=True)
        self.pending = ReciprocalVisit.objects.create(visitor=self.visitor, host=self.host, completed=False)

    def test_host_gets_report_link_only_when_completed(self):
        self.client.force_login(self.h_user)
        page = self.client.get(reverse('teacher_visits'))
        self.assertContains(page, reverse('reciprocal_visit_report', args=[self.done.id]))
        self.assertNotContains(page, reverse('reciprocal_visit_report', args=[self.pending.id]))

    def test_host_can_open_visitor_report(self):
        self.client.force_login(self.h_user)
        self.assertContains(self.client.get(reverse('reciprocal_visit_report', args=[self.done.id])), 'نقطة إيجابية')


class TeacherExternalVisitAlwaysAllowedTests(TestCase):
    def test_teacher_with_custom_empty_permissions_can_register(self):
        user = User.objects.create_user('xv-t3', password='pw-12345')
        Profile.objects.create(user=user, role='teacher')
        teacher = Teacher.objects.create(user=user, full_name='معلم ثالث')
        UserPermission.objects.create(user=user, permissions={'reciprocal_visits': []})
        self.client.force_login(user)
        page = self.client.get(reverse('teacher_visits'))
        self.assertContains(page, 'تسجيل زيارة إلى مدرسة أخرى')
        r = self.client.post(reverse('reciprocal_visit_external_new'), {
            'school_name': 'مدرسة الأمل', 'host_teacher_name': 'أحمد', 'visit_date': '2026-12-01', 'periods': ['2'],
        })
        self.assertRedirects(r, reverse('teacher_visits'))
        self.assertEqual(ExternalSchoolVisit.objects.get().visitor, teacher)


class ExternalVisitSidebarAndAdminListTests(TestCase):
    def test_button_in_admin_section_and_visit_listed_for_admin(self):
        admin = User.objects.create_user('xv-a2', password='pw-12345')
        Profile.objects.create(user=admin, role='admin')
        user = User.objects.create_user('xv-t4', password='pw-12345')
        Profile.objects.create(user=user, role='teacher')
        teacher = Teacher.objects.create(user=user, full_name='معلم رابع')
        self.client.force_login(user)
        html = self.client.get(reverse('teacher_visits')).content.decode()
        admin_start = html.index('id="collapse-admin"')
        link_pos = html.index(reverse('reciprocal_visit_external_new'), admin_start)
        self.assertLess(link_pos - admin_start, 6000)
        self.assertNotIn('collapse-visits">\n        <a href="/teacher-visits/" class="nav-link', '')
        self.client.post(reverse('reciprocal_visit_external_new'), {
            'school_name': 'مدرسة النور', 'host_teacher_name': 'خالد', 'visit_date': '2026-12-02', 'periods': ['1']})
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse('reciprocal_visit_list')), 'مدرسة النور')


class ExternalVisitMultiPeriodTests(TestCase):
    def test_teacher_registers_two_periods(self):
        user = User.objects.create_user('xv-t5', password='pw-12345')
        Profile.objects.create(user=user, role='teacher')
        Teacher.objects.create(user=user, full_name='معلم خامس')
        self.client.force_login(user)
        self.client.post(reverse('reciprocal_visit_external_new'), {
            'school_name': 'مدرسة الأمل', 'host_teacher_name': 'أحمد', 'visit_date': '2026-12-01',
            'periods': ['2', '1']})
        v = ExternalSchoolVisit.objects.get()
        self.assertEqual(v.periods_list, [1, 2])
        self.assertEqual(v.periods_label, 'الحصص 1، 2')
        form = self.client.get(reverse('reciprocal_visit_external_edit', args=[v.id])).content.decode()
        self.assertIn('id="period-1"', form)
        self.assertRegex(form, r'value="2"[^>]*checked')
        self.assertContains(self.client.get(reverse('reciprocal_visit_external_report', args=[v.id])), 'الحصص 1، 2')

    def test_requires_at_least_one_period(self):
        user = User.objects.create_user('xv-t6', password='pw-12345')
        Profile.objects.create(user=user, role='teacher')
        Teacher.objects.create(user=user, full_name='معلم سادس')
        self.client.force_login(user)
        self.client.post(reverse('reciprocal_visit_external_new'), {
            'school_name': 'م', 'host_teacher_name': 'أ', 'visit_date': '2026-12-01'})
        self.assertEqual(ExternalSchoolVisit.objects.count(), 0)

    def test_legacy_single_period_label(self):
        u = User.objects.create_user('xv-old', password='pw-12345')
        t = Teacher.objects.create(user=u, full_name='قديم')
        v = ExternalSchoolVisit.objects.create(visitor=t, school_name='س', host_teacher_name='م', period=3)
        self.assertEqual(v.periods_label, 'الحصة 3')


class TeacherSeesOwnExternalReportTests(TestCase):
    def test_report_text_and_edit_on_teacher_page_without_delete(self):
        user = User.objects.create_user('xv-t7', password='pw-12345')
        Profile.objects.create(user=user, role='teacher')
        t = Teacher.objects.create(user=user, full_name='معلم سابع')
        v = ExternalSchoolVisit.objects.create(visitor=t, school_name='مدرسة الأمل', host_teacher_name='أحمد',
                                               positive_points='إدارة صفية ممتازة', development_points='تنويع الأنشطة', agreement='تبادل خطط')
        self.client.force_login(user)
        page = self.client.get(reverse('teacher_visits'))
        for text in ('إدارة صفية ممتازة', 'تنويع الأنشطة', 'تبادل خطط', 'تعديل التقرير'):
            self.assertContains(page, text)
        self.assertContains(page, reverse('reciprocal_visit_external_edit', args=[v.id]))
        self.assertNotContains(page, reverse('reciprocal_visit_external_delete', args=[v.id]))


class ShareReportPdfButtonTests(TestCase):
    def test_share_pdf_button_on_teacher_report(self):
        user = User.objects.create_user('xv-t8', password='pw-12345')
        Profile.objects.create(user=user, role='teacher')
        t = Teacher.objects.create(user=user, full_name='معلم ثامن')
        v = ExternalSchoolVisit.objects.create(visitor=t, school_name='س', host_teacher_name='م')
        self.client.force_login(user)
        page = self.client.get(reverse('reciprocal_visit_external_report', args=[v.id]))
        self.assertContains(page, 'data-share-pdf="#reportArea"')
        self.assertContains(page, 'share_pdf')
        self.assertContains(page, 'تقرير زيارة إلى مدرسة أخرى')
