import json
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import marks
from .models import AuditLog, Class, MarkEdit, MarksSubject, Profile, Student, StudentMark, Teacher
from .test_marks import make_student

ENG, EXAM, HALF = 'اللغة الإنجليزية', 'يومي أول', 'نصف الفصل الأول'


class MarksRegisterTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('boss', password='x')
        Profile.objects.update_or_create(user=self.admin, defaults={'role': 'admin'})
        self.client.force_login(self.admin)
        self.cls = Class.objects.create(name='5أ')
        self.low = Class.objects.create(name='2أ')
        self.a = make_student('a', 'أحمد علي', self.cls, '1')
        self.b = make_student('b', 'سامر خالد', self.low, '2')
        for cls, types in ((self.cls, f'{EXAM}\n{HALF}'), (self.low, '')):
            MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=cls, subject=ENG, exam_types=types)
        self.add(EXAM, 7, 'قصير ١')
        self.add(marks.AVG_TYPE, 7)

    def add(self, kind, value, name=''):
        return StudentMark.objects.create(student=self.a, school_year='2026-2027', semester=1, subject=ENG,
                                          exam_type=kind, exam_name=name, mark=value)

    def save(self, *changes, cls=None):
        body = [dict(zip(('student', 'subject', 'type', 'name', 'old', 'new'), c)) for c in changes]
        return self.client.post(reverse('marks_register_save', args=[(cls or self.cls).id]),
                                json.dumps({'semester': 1, 'changes': body}), content_type='application/json')

    def sync(self, rows, averages=(), apply=True, cls='الخامس الأساسي أ', name='أحمد علي'):
        data = {'school_year': '2026-2027', 'classes': [{'name': cls, 'marks': {
            'subjects': [{'semester': 1, 'subject': ENG, 'exam_types': [EXAM, HALF],
                          'averages': [{'name': name, 'value': v} for v in averages]}],
            'students': [{'name': name, 'rows': [{'semester': 1, 'subject': ENG, 'exam_type': t, 'exam_name': n, 'mark': m}
                                                 for t, n, m in rows]}]}}]}
        result = marks.compare_marks(data)
        if apply:
            marks.apply_marks(result)
        return result

    def value(self, kind):
        return StudentMark.objects.get(student=self.a, exam_type=kind).mark

    def test_pages(self):
        url = reverse('marks_register')
        self.assertContains(self.client.get(url), 'اختر صفاً')
        page = self.client.get(url, {'class': self.cls.id, 'semester': 1})
        self.assertContains(page, 'أحمد علي')
        self.assertNotContains(page, 'id="mr-save"')
        page = self.client.get(url, {'class': self.cls.id, 'semester': 1, 'subject': ENG})
        self.assertContains(page, 'data-old="7"')
        self.assertContains(page, 'id="mr-save"')
        self.assertContains(self.client.get(url, {'class': self.low.id, 'semester': 1}), '<select class="mr-in"')
        self.assertContains(self.client.get(url, {'class': self.low.id, 'semester': 2}), 'لا علامات مخزّنة')

    def test_edit_updates_total_log_and_keeps_last_sync(self):
        before = StudentMark.objects.latest('synced_at').synced_at
        self.assertEqual(self.save((self.a.pk, ENG, EXAM, 'قصير ١', '7', '٩٫٥'), (self.a.pk, ENG, HALF, '', '', '15')).json()['saved'], 2)
        self.assertEqual((self.value(EXAM), self.value(HALF), self.value(marks.AVG_TYPE)), (Decimal('9.5'), 15, Decimal('24.5')))
        self.assertEqual(MarkEdit.objects.get(exam_type=EXAM).eschool_value, '7')
        self.assertIn('7 ← 9.5', AuditLog.objects.get(action__contains='تعديل علامات').details)
        self.assertEqual(StudentMark.objects.latest('synced_at').synced_at, before)
        self.assertContains(self.client.get(reverse('marks_register'), {'class': self.cls.id, 'semester': 1, 'subject': ENG}), 'الإيسكول: 7')

    def test_sync_keeps_edit_fast_and_full_and_recalculates(self):
        self.save((self.a.pk, ENG, EXAM, 'قصير ١', '7', '9'))
        result = self.sync([(EXAM, '', '8'), (HALF, '', '20')], averages=['28'])
        self.assertEqual(len(result['kept']), 1)
        self.assertEqual((self.value(EXAM), self.value(marks.AVG_TYPE)), (9, 29))
        self.assertEqual(MarkEdit.objects.get().eschool_value, '8')
        self.sync([(EXAM, 'قصير ١', '9')])                       # الإيسكول صار مثلنا
        self.assertFalse(MarkEdit.objects.exists())
        self.sync([(EXAM, 'قصير ١', '6')], averages=['26'])
        self.assertEqual((self.value(EXAM), self.value(marks.AVG_TYPE)), (6, 26))

    def test_new_manual_mark_is_not_duplicated_by_named_exam(self):
        self.save((self.a.pk, ENG, HALF, '', '', '15'))
        self.sync([(HALF, 'امتحان النصف', '12')])
        self.assertEqual(self.value(HALF), 15)

    def test_cleared_mark_stays_cleared_and_can_be_restored(self):
        self.save((self.a.pk, ENG, EXAM, 'قصير ١', '7', ''))
        self.sync([(EXAM, '', '7')])
        self.assertFalse(StudentMark.objects.filter(exam_type=EXAM).exists())
        self.assertContains(self.client.get(reverse('marks_register'), {'class': self.cls.id, 'semester': 1, 'subject': ENG}), 'data-name="قصير ١"')
        self.assertTrue(self.save((self.a.pk, ENG, EXAM, 'قصير ١', '', '7')).json()['ok'])
        self.assertEqual((self.value(EXAM), self.value(marks.AVG_TYPE), MarkEdit.objects.count()), (7, 7, 0))

    def test_bad_values_save_nothing(self):
        good = (self.a.pk, ENG, HALF, '', '', '15')
        for bad in ((self.a.pk, ENG, EXAM, 'قصير ١', '7', '11'), (self.a.pk, ENG, EXAM, 'قصير ١', '7', 'غ'),
                    (self.a.pk, ENG, EXAM, 'قصير ١', '5', '8'), (self.b.pk, ENG, EXAM, '', '', '8'),
                    (self.a.pk, ENG, marks.AVG_TYPE, '', '7', '90'), (self.a.pk, ENG, 'وهمي', '', '', '8')):
            self.assertEqual(self.save(good, bad).status_code, 400)
        self.assertEqual(self.value(EXAM), 7)
        self.assertEqual((StudentMark.objects.count(), MarkEdit.objects.count()), (2, 0))

    def test_grades_for_lower_classes(self):
        self.assertTrue(self.save((self.b.pk, ENG, '', '', '', 'جيد جدا'), cls=self.low).json()['ok'])
        self.assertEqual(self.save((self.b.pk, ENG, '', '', 'جيد جدا', '90'), cls=self.low).status_code, 400)
        self.sync([('الفصل الأول', 'تقدير', 'ممتاز')], averages=['0'], cls='الثاني الأساسي أ', name='سامر خالد')
        self.assertEqual(StudentMark.objects.get(student=self.b).grade_text, 'جيد جدا')

    def test_teacher_views_own_class_only_and_cannot_save(self):
        user = User.objects.create_user('t', password='x')
        Profile.objects.update_or_create(user=user, defaults={'role': 'teacher'})
        Teacher.objects.create(user=user, full_name='معلم').classes.add(self.cls)
        self.client.force_login(user)
        url = reverse('marks_register')
        page = self.client.get(url, {'class': self.cls.id, 'semester': 1, 'subject': ENG})
        self.assertContains(page, 'أحمد علي')
        self.assertNotContains(page, 'class="mr-in"')
        self.assertNotContains(self.client.get(url, {'class': self.low.id, 'semester': 1}), 'سامر خالد')
        self.assertEqual(self.save((self.a.pk, ENG, EXAM, 'قصير ١', '7', '9')).status_code, 403)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.get(url).status_code, 302)
