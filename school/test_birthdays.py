from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .birthdays import birthday_students, post_text, short_name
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

    def test_post_text(self):
        self.student(1, 'محمد ايمن نعيم رشايدة', date(2015, 12, 15))
        text = post_text(date(2026, 12, 15), birthday_students(date(2026, 12, 15)))
        self.assertIn('محمد رشايدة – 1أ', text)
        self.assertEqual(short_name('سالم'), 'سالم')
        self.assertEqual(post_text(date(2026, 12, 15), []), '')

    def test_page_admin_only(self):
        self.student(1, 'محمد ايمن نعيم رشايدة', date(2015, 12, 15))
        self.assertContains(self.client.get(reverse('birthdays'), {'date': '2026-12-15'}), 'محمد رشايدة')
        self.client.logout()
        teacher = User.objects.create_user('t', password='x')
        Profile.objects.update_or_create(user=teacher, defaults={'role': 'teacher'})
        self.client.force_login(teacher)
        self.assertEqual(self.client.get(reverse('birthdays')).status_code, 302)
