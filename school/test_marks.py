import json
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import marks
from .models import Class, MarksSubject, Profile, Student, StudentMark, Teacher


def make_student(username, name, cls, sid):
    user = User.objects.create_user(username, password='x')
    Profile.objects.update_or_create(user=user, defaults={'role': 'student'})
    return Student.objects.create(user=user, student_id=sid, full_name=name, student_class=cls)


def payload(rows_a, extra=None):
    return {
        'version': 1, 'mode': 'marks', 'school_year': '2026-2027',
        'classes': [{'name': 'الخامس الأساسي أ', 'marks': {
            'subjects': [
                {'semester': 1, 'subject': 'اللغة الإنجليزية', 'exam_types': ['يومي أول', 'نصف الفصل الأول']},
                {'semester': 1, 'subject': 'الرياضيات', 'exam_types': ['يومي أول']},
                {'semester': 1, 'subject': 'التربية الدينية', 'exam_types': []},
            ],
            'students': [{'name': 'أحمد علي', 'rows': rows_a}] + (extra or []),
        }}],
    }


class MarksSyncTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('boss', password='x')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        self.cls = Class.objects.create(name='5أ')
        self.a = make_student('a', 'أحمد علي', self.cls, '1')
        self.b = make_student('b', 'سامر خالد', self.cls, '2')
        self.row = {'semester': 1, 'subject': 'اللغة الإنجليزية', 'exam_type': 'يومي أول', 'exam_name': 'قصير ١', 'mark': '٧٫٥'}

    def test_compare_matches_by_class_and_name_and_reads_arabic_digits(self):
        result = marks.compare_marks(payload([self.row], [{'name': 'غريب جدا', 'rows': []}]))
        self.assertEqual(result['matched'], 1)
        self.assertEqual(result['new'], 1)
        self.assertEqual(result['rows'][0]['mark'], Decimal('7.50'))
        self.assertEqual(len(result['unmatched']), 1)

    def test_preview_writes_nothing_and_merge_adds_then_updates_without_deleting(self):
        raw = json.dumps(payload([self.row]))
        self.client.post(reverse('eschool_marks'), {'payload': raw})
        self.assertEqual(StudentMark.objects.count(), 0)
        self.client.post(reverse('eschool_marks'), {'payload': raw, 'action': 'apply'})
        self.assertEqual(StudentMark.objects.get().mark, Decimal('7.50'))
        self.assertEqual(MarksSubject.objects.count(), 3)
        changed = dict(self.row, mark='9')
        self.client.post(reverse('eschool_marks'), {'payload': json.dumps(payload([changed])), 'action': 'apply'})
        self.assertEqual(StudentMark.objects.get().mark, Decimal('9.00'))
        self.client.post(reverse('eschool_marks'), {'payload': json.dumps(payload([])), 'action': 'apply'})
        self.assertEqual(StudentMark.objects.count(), 1)

    def test_teacher_cannot_open_sync_page(self):
        teacher = User.objects.create_user('t', password='x')
        Profile.objects.update_or_create(user=teacher, defaults={'role': 'teacher'})
        self.client.force_login(teacher)
        self.assertEqual(self.client.post(reverse('eschool_marks'), {'payload': '{}', 'action': 'apply'}).status_code, 302)
        self.assertEqual(StudentMark.objects.count(), 0)


class MarksReportTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('boss', password='x')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.admin = admin
        self.cls = Class.objects.create(name='5أ')
        self.a = make_student('a', 'أحمد علي', self.cls, '1')
        self.b = make_student('b', 'سامر خالد', self.cls, '2')
        self.c = make_student('c', 'طالب آخر', Class.objects.create(name='6أ'), '3')
        for subject, types in (('اللغة الإنجليزية', 'يومي أول\nنصف الفصل الأول'), ('الرياضيات', 'يومي أول'), ('التربية الدينية', '')):
            MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=self.cls, subject=subject, exam_types=types)
        StudentMark.objects.create(student=self.a, school_year='2026-2027', semester=1, subject='اللغة الإنجليزية', exam_type='يومي أول', exam_name='ق', mark=8)
        StudentMark.objects.create(student=self.b, school_year='2026-2027', semester=1, subject='اللغة الإنجليزية', exam_type='يومي أول', exam_name='ق', mark=0)

    def test_student_table_statuses(self):
        table = marks.student_marks_tables(self.a)['semesters'][1]['subjects']
        status = {s['subject']: s for s in table}
        self.assertEqual(status['اللغة الإنجليزية']['status'], 'partial')
        self.assertEqual(status['اللغة الإنجليزية']['missing'], ['نصف الفصل الأول', 'يومي ثاني', 'التقويم النوعي', 'الاختبار النهائي'])
        self.assertEqual(status['الرياضيات']['status'], 'none')
        self.assertEqual(status['التربية الدينية']['status'], 'none')  # الصف الخامس: الأعمدة المعتمدة تُتوقع دائماً

    def test_class_report_flags_whole_class_and_zero(self):
        report = marks.missing_for_class(self.cls, 1, '2026-2027')
        math = next(s for s in report['subjects'] if s['subject'] == 'الرياضيات')
        self.assertTrue(math['whole_class'])
        english = next(s for s in report['subjects'] if s['subject'] == 'اللغة الإنجليزية')
        self.assertEqual([s.pk for s in english['zero']], [self.b.pk])
        self.assertEqual(report['undefined'], [])

    def test_pages_render_for_admin(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('student_marks_report', args=[self.a.id])), 'كشف العلامات')
        self.assertContains(self.client.get(reverse('marks_missing'), {'class': self.cls.id, 'semester': 1}), 'الرياضيات')
        self.assertContains(self.client.get(reverse('marks_missing'), {'scope': 'student', 'class': self.cls.id, 'student': self.a.id}), 'الرياضيات')
        self.assertContains(self.client.get(reverse('student_detail', args=[self.a.id])), 'نصف الفصل الأول')
        self.assertContains(self.client.get(reverse('student_report', args=[self.a.id])), 'نصف الفصل الأول')

    def test_student_sees_only_own_marks(self):
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get(reverse('my_marks')), 'اللغة الإنجليزية')
        self.assertEqual(self.client.get(reverse('student_marks_report', args=[self.a.id])).status_code, 200)
        self.assertEqual(self.client.get(reverse('student_marks_report', args=[self.b.id])).status_code, 302)
        self.assertEqual(self.client.get(reverse('marks_missing')).status_code, 302)

    def test_teacher_limited_to_own_classes(self):
        teacher = User.objects.create_user('t', password='x')
        Profile.objects.update_or_create(user=teacher, defaults={'role': 'teacher'})
        profile = Teacher.objects.create(user=teacher, full_name='معلم')
        profile.classes.add(self.cls)
        self.client.force_login(teacher)
        self.assertEqual(self.client.get(reverse('student_marks_report', args=[self.a.id])).status_code, 200)
        self.assertEqual(self.client.get(reverse('student_marks_report', args=[self.c.id])).status_code, 302)
        other = self.client.get(reverse('marks_missing'), {'class': self.c.student_class_id})
        self.assertNotContains(other, 'العلامات غير المدخلة — 6أ')


class StandardColumnsAndGradesTests(TestCase):
    def setUp(self):
        self.upper = Class.objects.create(name='5أ')
        self.lower = Class.objects.create(name='2أ')
        self.u = make_student('u', 'طالب كبير', self.upper, '11')
        self.l = make_student('l', 'طالب صغير', self.lower, '12')
        for cls in (self.upper, self.lower):
            MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=cls, subject='اللغة العربية',
                                        exam_types='يومي أول' if cls == self.upper else '')

    def test_upper_grades_always_show_qualitative_and_final(self):
        StudentMark.objects.create(student=self.u, school_year='2026-2027', semester=1, subject='اللغة العربية',
                                   exam_type='يومي أول', mark=5)
        sub = marks.student_marks_tables(self.u)['semesters'][1]['subjects'][0]
        self.assertEqual(sub['status'], 'partial')
        self.assertIn('التقويم النوعي', sub['missing'])
        self.assertIn('الاختبار النهائي', sub['missing'])

    def test_lower_grades_store_text_grade_and_never_count_as_missing(self):
        data = {'version': 1, 'mode': 'marks', 'school_year': '2026-2027', 'classes': [{'name': 'الثاني الأساسي أ', 'marks': {
            'subjects': [{'semester': 1, 'subject': 'اللغة العربية', 'exam_types': []}],
            'students': [{'name': 'طالب صغير', 'rows': [{'semester': 1, 'subject': 'اللغة العربية', 'exam_type': 'تقدير', 'exam_name': '', 'mark': 'ممتاز'}]}]}}]}
        comparison = marks.compare_marks(data)
        marks.apply_marks(comparison)
        saved = StudentMark.objects.get(student=self.l)
        self.assertEqual((saved.grade_text, saved.mark), ('ممتاز', None))
        self.assertEqual(marks.compare_marks(data)['same'], 1)
        report = marks.missing_for_class(self.lower, 1, '2026-2027')
        self.assertEqual(report['subjects'], [])
