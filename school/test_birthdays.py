from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .birthdays import birthday_students, short_name
from .models import Class, Profile, Student


class BirthdayTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('boss', password='x')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        self.cls = Class.objects.create(name='1أ')

    def student(self, n, name, born):
        user = User.objects.create_user(f's{n}', password='x')
        Profile.objects.update_or_create(user=user, defaults={'role': 'student'})
        return Student.objects.create(user=user, student_id=str(n), full_name=name,
                                      student_class=self.cls, birth_date=born)

    def test_same_day_and_month_only(self):
        self.student(1, 'محمد ايمن نعيم رشايدة', date(2015, 12, 15))
        self.student(2, 'خالد سمير حسن ابو قبيطة', date(2014, 12, 16))
        self.student(3, 'بلا تاريخ', None)
        rows = birthday_students(date(2026, 12, 15))
        self.assertEqual([r['student'].student_id for r in rows], ['1'])
        self.assertEqual(rows[0]['age'], 11)

    def test_leap_day_celebrated_on_28_feb(self):
        self.student(1, 'علي احمد حسن سلامة', date(2016, 2, 29))
        self.assertEqual(len(birthday_students(date(2027, 2, 28))), 1)
        self.assertEqual(len(birthday_students(date(2028, 2, 28))), 0)

    def test_studio_json_and_text(self):
        self.student(1, 'محمد ايمن نعيم رشايدة', date(2015, 12, 15))
        data = self.client.get(reverse('studio_birthdays'), {'date': '2026-12-15'}).json()
        self.assertEqual(data['count'], 1)
        self.assertIn('• محمد ايمن نعيم رشايدة - 1أ', data['text'])
        self.assertLessEqual(len(data['text']), 1200)
        self.assertEqual(self.client.get(reverse('studio_birthdays'), {'date': '2026-01-01'}).json()['text'], '')

    def test_studio_text_stays_under_limit(self):
        from .birthdays import studio_text
        for n in range(80):
            self.student(100 + n, f'طالب{n} اسم ثاني ثالث عائلة{n}', date(2015, 12, 15))
        rows = birthday_students(date(2026, 12, 15))
        self.assertLessEqual(len(studio_text(rows)), 1200)
        self.assertIn('آخرون', studio_text(rows))

    def test_studio_denied_without_permission(self):
        self.client.logout()
        teacher = User.objects.create_user('t', password='x')
        Profile.objects.update_or_create(user=teacher, defaults={'role': 'teacher'})
        self.client.force_login(teacher)
        self.assertEqual(self.client.get(reverse('studio_birthdays')).status_code, 403)

    def test_studio_page_has_birthday_panel_and_announcements_does_not(self):
        from pathlib import Path
        self.assertIn('bdFill', (Path(__file__).resolve().parent.parent / 'templates/school/ad_studio.html').read_text(encoding='utf-8'))
        self.assertNotContains(self.client.get(reverse('announcement_list')), 'أعياد ميلاد')


class StudentReportTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('boss', password='x')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        cls = Class.objects.create(name='1أ')
        user = User.objects.create_user('s1', password='x')
        Profile.objects.update_or_create(user=user, defaults={'role': 'student'})
        Student.objects.create(user=user, student_id='1', full_name='محمد ايمن', student_class=cls,
                               parent_name='ايمن', address='يطا', plain_password='secret99', birth_date=date(2015, 3, 15))

    def test_report_has_details_without_password_by_default(self):
        response = self.client.get(reverse('student_report'))
        for text in ('محمد ايمن', 'ايمن', 'يطا', '2015/03/15'):
            self.assertContains(response, text)
        self.assertNotContains(response, 'secret99')
        self.assertContains(self.client.get(reverse('student_report'), {'passwords': '1'}), 'secret99')

    def test_student_list_has_report_button_and_teacher_cannot_see_passwords(self):
        self.assertContains(self.client.get(reverse('student_list')), reverse('student_report'))
        teacher = User.objects.create_user('t', password='x')
        Profile.objects.update_or_create(user=teacher, defaults={'role': 'teacher'})
        self.client.force_login(teacher)
        self.assertNotContains(self.client.get(reverse('student_report'), {'passwords': '1'}), 'secret99')


class StudentFullReportTests(TestCase):
    """التقرير الشامل لطالب واحد يجب أن يبقى بقالبه الخاص، لا بقالب طباعة كل الطلاب."""

    def test_single_student_report_renders_own_template(self):
        admin = User.objects.create_user('boss2', password='x')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        cls = Class.objects.create(name='2أ')
        user = User.objects.create_user('s2', password='x')
        Profile.objects.update_or_create(user=user, defaults={'role': 'student'})
        student = Student.objects.create(user=user, student_id='22', full_name='خالد سامر', student_class=cls)
        response = self.client.get(reverse('student_report', args=[student.id]))
        self.assertTemplateUsed(response, 'school/student_full_report.html')
        self.assertContains(response, 'خالد سامر')
