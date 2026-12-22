from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Class, Profile, ResultsSheet, Student, current_academic_year
from .preschool_certificates import guess_gender


class PreschoolCertificateTests(TestCase):
    def setUp(self):
        self.kg, self.first = Class.objects.create(name='تمهيدي'), Class.objects.create(name='1أ')
        self.boy, self.girl = self.student('محمد احمد', self.kg), self.student('زينه سالم', self.kg)
        self.other = self.student('خالد الأول', self.first)
        self.user('kg_admin', 'admin')
        self.url = reverse('preschool_certificates')

    def user(self, name, role):
        user = User.objects.create_user(name)
        Profile.objects.update_or_create(user=user, defaults={'role': role})
        self.client.force_login(user)

    def student(self, name, cls):
        n = str(Student.objects.count() + 1)
        return Student.objects.create(user=User.objects.create_user('kg' + n), student_id=n, full_name=name, student_class=cls)

    def test_guess(self):
        self.assertEqual(guess_gender('عائشه سالم'), ('f', False))
        self.assertEqual(guess_gender('المعتصم سالم'), ('m', False))
        self.assertTrue(guess_gender('ورد سالم')[1])

    def test_page_lists_preschool_only(self):
        self.assertContains(self.client.get(reverse('certificates_manage')), self.url)
        page = self.client.get(self.url)
        self.assertContains(page, 'زينه سالم')
        self.assertNotContains(page, 'خالد الأول')

    def test_save_and_print_use_corrected_gender(self):
        r = self.client.post(self.url, {'action': 'print', 'ids': [self.boy.pk, self.girl.pk, self.other.pk],
                                        f'gender_{self.boy.pk}': 'm', f'gender_{self.girl.pk}': 'm'})
        page = self.client.get(r.url)
        self.assertContains(page, 'boy.jpg', count=2)
        self.assertNotContains(page, 'خالد الأول')
        self.client.post(self.url, {'action': 'save', f'gender_{self.girl.pk}': 'f'})
        page = self.client.get(r.url)
        self.assertContains(page, 'girl.jpg', count=1)

    def test_storage_never_mixes_with_results_sheets(self):
        self.client.post(self.url, {'action': 'save'})
        key = ResultsSheet.objects.get().school_year
        self.assertNotIn(key, (current_academic_year(), current_academic_year().replace('/', '-')))
        self.assertLessEqual(len(key), 9)

    def test_students_and_teachers_blocked(self):
        for role in ('teacher', 'student'):
            self.user('x' + role, role)
            for name in ('preschool_certificates', 'preschool_certificates_print'):
                self.assertEqual(self.client.get(reverse(name)).status_code, 302)
