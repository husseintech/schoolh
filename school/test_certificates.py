from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import (
    Certificate, Class, Nomination, Notification, Profile, Student, Teacher,
    current_academic_year, current_term, infer_grade_level,
)


class CertificateWorkflowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='cert_admin', password='pass1234')
        Profile.objects.create(user=self.admin, role='admin')
        t_user = User.objects.create_user(username='cert_teacher', password='pass1234')
        Profile.objects.create(user=t_user, role='teacher')
        self.teacher = Teacher.objects.create(user=t_user, full_name='معلم الصف')
        self.c2 = Class.objects.create(name='الثاني أ', guardian=self.teacher)
        self.c5 = Class.objects.create(name='الصف الخامس')
        self.s1 = self._student('أحمد محمد', self.c2, '1')
        self.s2 = self._student('خالد علي', self.c2, '2')
        self.s5 = self._student('يوسف حسن', self.c5, '5')
        self.year, self.term = current_academic_year(), current_term()

    def _student(self, name, cls, sid):
        u = User.objects.create_user(username=f'st{sid}', password='x')
        Profile.objects.create(user=u, role='student')
        return Student.objects.create(user=u, student_id=sid, full_name=name, student_class=cls)

    def _teacher_post(self, data):
        self.client.login(username='cert_teacher', password='pass1234')
        return self.client.post(reverse('guardian_students'), {'term': self.term, **data})

    def test_grade_inference(self):
        self.assertEqual(infer_grade_level('1ب'), 1)
        self.assertEqual(infer_grade_level('الرابع أ'), 4)
        self.assertEqual(infer_grade_level('الصف السادس'), 6)
        self.assertEqual(self.c2.effective_grade_level, 2)
        self.assertEqual(infer_grade_level('تمهيدي'), 0)
        from .models import certificate_stage
        self.assertEqual(certificate_stage(0), 'junior')
        self.assertEqual(certificate_stage(None), 'senior')

    def test_teacher_nominations_are_pending_and_notify_admin(self):
        self._teacher_post({f'nom_{self.s1.id}': ['excellence', 'behavior'], f'reason_{self.s1.id}': 'متميز'})
        noms = Nomination.objects.filter(student=self.s1)
        self.assertEqual(noms.count(), 2)
        self.assertTrue(all(n.status == 'pending' and n.reason == 'متميز' for n in noms))
        self.assertTrue(Notification.objects.filter(user=self.admin).exists())

    def test_teacher_cannot_nominate_other_class(self):
        self._teacher_post({f'nom_{self.s5.id}': ['excellence']})
        self.assertFalse(Nomination.objects.filter(student=self.s5).exists())

    def test_cannot_print_before_approval(self):
        self._teacher_post({f'nom_{self.s1.id}': ['excellence']})
        n = Nomination.objects.get(student=self.s1)
        self.client.login(username='cert_admin', password='pass1234')
        self.client.get(reverse('certificate_print', args=[n.id]))
        self.assertFalse(Certificate.objects.exists())

    def test_approve_issue_and_stage_templates(self):
        self._teacher_post({f'nom_{self.s1.id}': ['excellence']})
        Nomination.objects.create(student=self.s5, student_class=self.c5, category='behavior',
                                  academic_year=self.year, term=self.term)
        self.client.login(username='cert_admin', password='pass1234')
        manage = self.client.get(reverse('certificates_manage'))
        self.assertContains(manage, 'بانتظار اعتمادك')
        self.client.post(reverse('certificates_manage'), {'action': 'approve', 'scope': 'all_pending',
                                                          'year': self.year, 'term': self.term})
        self.assertEqual(Nomination.objects.filter(status='approved').count(), 2)
        resp = self.client.get(reverse('certificates_print_all') + f'?year={self.year}&term={self.term}')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'cert junior')
        self.assertContains(resp, 'cert senior')
        self.assertContains(resp, 'نجم التفوّق')
        self.assertContains(resp, 'شهادة سلوك مثالي')
        self.assertEqual(Certificate.objects.get(student_name='أحمد محمد').stage, 'junior')
        self.assertEqual(Certificate.objects.get(student_name='يوسف حسن').stage, 'senior')

    def test_issued_certificate_survives_teacher_edit_and_deletion(self):
        """الخلل القديم: حفظ الترشيحات كان يحذف كل الترشيحات ومعها الشهادات الصادرة."""
        n = Nomination.objects.create(student=self.s1, student_class=self.c2, category='excellence',
                                      academic_year=self.year, term=self.term, status='approved')
        self.client.login(username='cert_admin', password='pass1234')
        self.client.get(reverse('certificate_print', args=[n.id]))
        self.assertEqual(Certificate.objects.count(), 1)
        # المعلم يعيد الحفظ دون اختيار الطالب
        self._teacher_post({f'nom_{self.s2.id}': ['attendance']})
        self.assertTrue(Nomination.objects.filter(id=n.id).exists())
        self.assertEqual(Certificate.objects.count(), 1)
        # حتى حذف الترشيح من الإدارة يبقي الشهادة في الأرشيف
        self.client.login(username='cert_admin', password='pass1234')
        self.client.post(reverse('certificates_manage'), {'action': 'delete', 'nomination_ids': [n.id]})
        self.assertFalse(Nomination.objects.filter(id=n.id).exists())
        self.assertEqual(Certificate.objects.count(), 1)

    def test_delete_all_nominations_keeps_issued_certificates(self):
        self._teacher_post({f'nom_{self.s1.id}': ['excellence'], f'nom_{self.s2.id}': ['behavior']})
        n = Nomination.objects.get(student=self.s1)
        Nomination.objects.filter(id=n.id).update(status='approved')
        self.client.login(username='cert_admin', password='pass1234')
        self.client.get(reverse('certificate_print', args=[n.id]))
        self.assertEqual(Certificate.objects.count(), 1)
        self.client.post(reverse('certificates_manage'), {'action': 'delete_all', 'year': self.year, 'term': self.term})
        self.assertEqual(Nomination.objects.count(), 0)
        self.assertEqual(Certificate.objects.count(), 1)

    def test_delete_all_requires_delete_permission(self):
        self._teacher_post({f'nom_{self.s1.id}': ['excellence']})
        self.client.login(username='cert_teacher', password='pass1234')
        self.client.post(reverse('certificates_manage'), {'action': 'delete_all', 'year': self.year, 'term': self.term})
        self.assertEqual(Nomination.objects.count(), 1)

    def test_render_page_has_save_images_button(self):
        self._teacher_post({f'nom_{self.s1.id}': ['excellence']})
        n = Nomination.objects.get(student=self.s1)
        Nomination.objects.filter(id=n.id).update(status='approved')
        self.client.login(username='cert_admin', password='pass1234')
        resp = self.client.get(reverse('certificate_print', args=[n.id]))
        self.assertContains(resp, 'id="saveImages"')
        self.assertContains(resp, 'data-filename=')

    def test_teacher_can_withdraw_pending_only(self):
        self._teacher_post({f'nom_{self.s1.id}': ['excellence'], f'nom_{self.s2.id}': ['behavior']})
        Nomination.objects.filter(student=self.s2).update(status='approved')
        self._teacher_post({})
        self.assertFalse(Nomination.objects.filter(student=self.s1).exists())
        self.assertTrue(Nomination.objects.filter(student=self.s2).exists())

    def test_same_student_can_be_nominated_each_term(self):
        Nomination.objects.create(student=self.s1, student_class=self.c2, category='excellence', academic_year=self.year, term='1')
        Nomination.objects.create(student=self.s1, student_class=self.c2, category='excellence', academic_year=self.year, term='2')
        self.assertEqual(self.s1.nominations.count(), 2)

    def test_export_and_teacher_page_render(self):
        self._teacher_post({f'nom_{self.s1.id}': ['creativity']})
        self.assertEqual(self.client.get(reverse('guardian_students')).status_code, 200)
        self.client.login(username='cert_admin', password='pass1234')
        resp = self.client.get(reverse('certificates_export'))
        self.assertEqual(resp.status_code, 200)

    def test_set_grade_levels(self):
        self.client.login(username='cert_admin', password='pass1234')
        self.client.post(reverse('certificates_manage'), {'action': 'set_grades', f'grade_{self.c5.id}': '3', f'grade_{self.c2.id}': ''})
        self.c5.refresh_from_db()
        self.assertEqual(self.c5.grade_level, 3)

    def _issued(self, student, cls, **extra):
        n = Nomination.objects.create(student=student, student_class=cls, academic_year=self.year, term=self.term,
                                      **{'status': 'approved', 'category': 'excellence', **extra})
        return n, Certificate.objects.create(nomination=n, student_name=student.full_name, class_name=cls.name,
                                             cert_year=self.year, category=n.category, grade_level=cls.effective_grade_level)

    def test_student_sees_popup_only_after_his_certificate_is_issued(self):
        n = Nomination.objects.create(student=self.s1, student_class=self.c2, category='excellence', status='approved',
                                      academic_year=self.year, term=self.term)
        self.client.force_login(self.s1.user)
        self.assertNotContains(self.client.get(reverse('dashboard')), 'id="certPopup"')
        from .certificate_views import issue_certificates
        issue_certificates([n], self.admin)
        page = self.client.get(reverse('dashboard'))
        self.assertContains(page, 'id="certPopup"')
        self.assertContains(page, 'ألف مبارك يا أحمد')
        self.client.force_login(self.s2.user)
        self.assertNotContains(self.client.get(reverse('dashboard')), 'id="certPopup"')

    def test_student_opens_only_his_own_certificate(self):
        _, mine = self._issued(self.s1, self.c2)
        _, other = self._issued(self.s5, self.c5, category='behavior')
        self.client.force_login(self.s1.user)
        page = self.client.get(reverse('my_certificate', args=[mine.pk]))
        self.assertContains(page, 'نجم التفوّق')
        self.assertEqual(page['X-Frame-Options'], 'SAMEORIGIN')
        self.assertEqual(self.client.get(reverse('my_certificate', args=[other.pk])).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('my_certificate', args=[mine.pk])).status_code, 404)


from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class CertificateMigrationTests(TransactionTestCase):
    """الترشيحات والشهادات القديمة تبقى كما هي بعد الترقية، وتُعتبر معتمدة."""
    migrate_from = [('school', '0085_agenda_completion_note')]
    migrate_to = [('school', '0086_certificates_nomination_workflow')]

    def test_existing_records_preserved(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_from)
        old = executor.loader.project_state(self.migrate_from).apps
        U = old.get_model('auth', 'User')
        C = old.get_model('school', 'Class')
        S = old.get_model('school', 'Student')
        N = old.get_model('school', 'Nomination')
        Cert = old.get_model('school', 'Certificate')
        cls = C.objects.create(name='الثالث ب')
        st = S.objects.create(user=U.objects.create(username='mig_st'), student_id='m1', full_name='طالب قديم', student_class=cls)
        n = N.objects.create(student=st, student_class=cls)
        Cert.objects.create(nomination=n, student_name='طالب قديم', class_name='الثالث ب', cert_year='2026/2027')

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(self.migrate_to)
        new = executor.loader.project_state(self.migrate_to).apps
        N2 = new.get_model('school', 'Nomination')
        Cert2 = new.get_model('school', 'Certificate')
        n2 = N2.objects.get(id=n.id)
        self.assertEqual(n2.status, 'approved')
        self.assertTrue(n2.academic_year)
        cert = Cert2.objects.get(nomination_id=n.id)
        self.assertEqual(cert.grade_level, 3)
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())
