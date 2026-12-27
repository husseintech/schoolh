"""الصفوف 1-4: التقدير من دفتر العلامات، ورقم تقريبي في الجدول حتى تصل علامة المعلم الدقيقة."""
import json
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import marks, results_sheet as rs, student_certificates as sc
from .models import Class, MarkEdit, Profile, ResultsSheet, Student, StudentMark

YEAR = '2026-2027'


class EstimateTests(TestCase):
    def test_every_possible_mark_is_within_two_and_keeps_its_grade(self):
        for real in range(2, 101):
            grade = marks.grade_for(real)
            got = marks.estimate_mark(grade, str((real + 2) // 4))     # كما يقرّب الإيسكول
            self.assertLessEqual(abs(got - real), 2, real)
            self.assertEqual(marks.grade_for(got), grade, real)

    def test_no_number_is_invented(self):
        self.assertIsNone(marks.estimate_mark('ممتاز', ''))
        self.assertIsNone(marks.estimate_mark('ممتاز', None))
        self.assertIsNone(marks.estimate_mark('ممتاز', '13'))          # لا يتفق مع التقدير
        self.assertIsNone(marks.estimate_mark('كلمة أخرى', '20'))
        self.assertIsNone(marks.estimate_mark('غير مرضٍ', '0'))


class LowerGradesFlowTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('boss')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        self.cls = Class.objects.create(name='3أ')
        user = User.objects.create_user('kid')
        Profile.objects.update_or_create(user=user, defaults={'role': 'student'})
        self.kid = Student.objects.create(user=user, student_id='1', full_name='طالب أول', student_class=self.cls)

    def merge(self, mark, quarter=None, semester=1, subject='الرياضيات'):
        row = {'semester': semester, 'subject': subject, 'exam_name': '', 'mark': mark,
               'exam_type': 'نهائي فصل أول' if semester == 1 else 'نهائي فصل ثاني'}
        if quarter:
            row['quarter'] = quarter
        data = {'version': 1, 'mode': 'marks', 'school_year': YEAR, 'classes': [{'name': 'الثالث الأساسي أ', 'marks': {
            'subjects': [{'semester': semester, 'subject': subject, 'exam_types': [row['exam_type']]}],
            'students': [{'name': 'طالب أول', 'rows': [row]}]}}]}
        response = self.client.post(reverse('eschool_marks'), {'payload': json.dumps(data), 'action': 'apply'})
        self.assertEqual(response.status_code, 302)

    def cells(self):
        self.client.get(reverse('results_sheet', args=[self.cls.pk]))
        return ResultsSheet.objects.get(student_class=self.cls).data['rows'][0]['marks']['الرياضيات']

    def cert(self, semester):
        lines = sc.class_certs(ResultsSheet.objects.get(student_class=self.cls), semester)[0]['lines']
        return next(line for line in lines if line['subject'] == 'الرياضيات')

    def test_grade_is_official_and_number_is_marked_approximate(self):
        self.merge('جيد', '19')
        saved = StudentMark.objects.get()
        self.assertEqual((saved.grade_text, saved.mark), ('جيد', Decimal('76.00')))
        self.assertEqual(self.cells(), ['≈76', '', ''])
        self.assertEqual(self.cert(1)['grade'], 'جيد')
        self.client.force_login(self.kid.user)
        page = self.client.get(reverse('my_marks')).content.decode()
        self.assertIn('>جيد<', page)
        self.assertNotIn('76', page[page.index('class="mk-wrap'):page.index('data-mk-tab]')])

    def test_grade_without_number_shows_the_grade(self):
        self.merge('ممتاز')
        self.assertEqual(self.cells(), ['ممتاز', '', ''])
        self.merge('ممتاز', '23')                     # وصل الرقم في قراءة لاحقة
        self.assertEqual(self.cells()[0], '≈92')
        self.merge('ممتاز')                           # ثم قراءة بلا رقم: لا يضيع
        self.assertEqual(self.cells()[0], '≈92')

    def test_exact_marks_at_year_end_replace_estimates_and_certificate_stays(self):
        self.merge('ممتاز', '24')
        self.merge('جيد جدا', '22', semester=2)
        self.assertEqual(self.cells(), ['≈96', '≈88', '≈92'])
        before = (self.cert(1)['grade'], self.cert(2)['first'], self.cert(2)['second'], self.cert(2)['grade'])
        self.assertEqual(before, ('ممتاز', 'ممتاز', 'جيد جدا', 'جيد جدا'))
        self.merge('95')                              # الجدول الرسمي من الإيسكول
        self.merge('87', semester=2)
        self.assertEqual(self.cells(), ['95', '87', '91'])
        after = (self.cert(1)['grade'], self.cert(2)['first'], self.cert(2)['second'], self.cert(2)['grade'])
        self.assertEqual(before, after)
        self.merge('ممتاز', '24')                     # تقدير لاحق لا يمحو الدقيق
        self.assertEqual(self.cells()[0], '95')

    def test_mark_typed_in_the_sheet_is_not_overwritten(self):
        self.merge('جيد', '19')
        self.cells()
        sheet = ResultsSheet.objects.get(student_class=self.cls)
        sheet.data['rows'][0]['marks']['الرياضيات'][0] = '75'
        sheet.save()
        self.merge('77')
        self.assertEqual(self.cells()[0], '75')

    def test_borderline_estimate_does_not_decide_the_result(self):
        self.assertEqual(rs.suggested_result({'أ': ['≈50', '≈50', '≈50']}), '')
        self.assertEqual(rs.suggested_result({'أ': ['≈60', '≈60', '≈60']}), 'ناجح ويرفع')
        self.assertEqual(rs.suggested_result({'أ': ['50', '50', '50']}), 'ناجح ويرفع')
        self.assertEqual(rs.annual('≈76', '80'), '≈78')

    def save(self, old, new):
        body = {'semester': 1, 'changes': [{'student': self.kid.pk, 'subject': 'الرياضيات', 'type': 'نهائي فصل أول',
                                            'name': '', 'old': old, 'new': new}]}
        return self.client.post(reverse('marks_register_save', args=[self.cls.pk]), json.dumps(body),
                                content_type='application/json').json()

    def test_register_shows_numbers_and_edit_can_be_reverted(self):
        self.merge('جيد', '19')
        url, query = reverse('marks_register'), {'class': self.cls.pk, 'semester': 1}
        self.assertContains(self.client.get(url, query), 'value="76"')
        self.assertTrue(self.save('76', '77')['ok'])
        saved = StudentMark.objects.exclude(exam_type=marks.AVG_TYPE).get()
        self.assertEqual((saved.mark, saved.grade_text), (Decimal('77.00'), ''))
        self.assertEqual(self.cells()[0], '77')
        self.assertContains(self.client.get(url, query), 'data-back="76"')
        self.merge('جيد', '19')                       # المزامنة لا تكتب فوق تعديل المدير
        self.assertEqual(self.cells()[0], '77')
        self.assertEqual(MarkEdit.objects.get().eschool_value, 'جيد ≈76')
        self.assertTrue(self.save('77', '76')['ok'])
        saved = StudentMark.objects.exclude(exam_type=marks.AVG_TYPE).get()
        self.assertEqual((saved.mark, saved.grade_text), (Decimal('76.00'), 'جيد'))
        self.assertFalse(MarkEdit.objects.exists())
        self.assertEqual(self.cells()[0], '≈76')

    def test_other_marks_pages_open(self):
        self.merge('جيد', '19')
        for name, args, query in [('marks_register', [], {'class': self.cls.pk, 'semester': 1}), ('marks_lower', [], {}),
                                  ('marks_missing', [], {'class': self.cls.pk}), ('student_marks_report', [self.kid.pk], {}),
                                  ('student_detail', [self.kid.pk], {})]:
            self.assertEqual(self.client.get(reverse(name, args=args), query).status_code, 200, name)
