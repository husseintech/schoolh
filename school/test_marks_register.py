import json
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import marks, results_sheet
from .models import AuditLog, Class, MarkEdit, MarksSubject, Profile, ResultsSheet, Student, StudentMark, Teacher
from .test_marks import make_student

ENG, EXAM, HALF = 'اللغة الإنجليزية', 'يومي أول', 'نصف الفصل الأول'


class RegisterBase:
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


class MarksRegisterTests(RegisterBase, TestCase):
    def test_pages(self):
        url = reverse('marks_register')
        self.assertContains(self.client.get(url), 'اختر صفاً')
        page = self.client.get(url, {'class': self.cls.id, 'semester': 1})
        self.assertContains(page, 'أحمد علي')
        self.assertNotContains(page, 'id="mr-save"')
        page = self.client.get(url, {'class': self.cls.id, 'semester': 1, 'subject': ENG})
        self.assertContains(page, 'data-old="7"')
        self.assertContains(page, 'id="mr-save"')
        self.assertContains(self.client.get(url, {'class': self.low.id, 'semester': 1}), 'class="mr-in"')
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

    def low_mark(self, kind='نهائي فصل أول'):
        return StudentMark.objects.get(student=self.b, exam_type=kind).mark

    def test_lower_classes_enter_numbers_in_one_table(self):
        MarksSubject.objects.filter(student_class=self.low).update(exam_types='نهائي فصل أول')
        final = 'نهائي فصل أول'
        self.assertTrue(self.save((self.b.pk, ENG, final, '', '', '85'), cls=self.low).json()['ok'])
        self.assertEqual(self.save((self.b.pk, ENG, final, '', '85', 'ممتاز'), cls=self.low).status_code, 400)
        self.assertEqual(self.save((self.b.pk, ENG, final, '', '85', '101'), cls=self.low).status_code, 400)
        page = self.client.get(reverse('marks_register'), {'class': self.low.id, 'semester': 1})
        self.assertContains(page, 'data-old="85"')
        self.sync([(final, '', '70')], cls='الثاني الأساسي أ', name='سامر خالد')
        self.assertEqual(self.low_mark(), 85)

    def test_lower_average_follows_later_sync(self):
        """الإيسكول لا يرسل معدلاً للصفوف 1-4، فلا يبقى معدل قديم بعد تغيّر العلامة."""
        final = 'نهائي فصل أول'
        low = {'cls': 'الثاني الأساسي أ', 'name': 'سامر خالد'}
        self.save((self.b.pk, ENG, marks.FINAL_TYPE, '', '', '85'), cls=self.low)
        self.sync([(final, '', '85')], **low)                      # تطابقا: لم يعد تعديلاً خاصاً
        self.assertFalse(MarkEdit.objects.exists())
        self.sync([(final, '', '70')], **low)
        self.assertEqual((self.low_mark(marks.FINAL_TYPE), self.low_mark(marks.AVG_TYPE)), (70, 70))
        self.assertEqual(StudentMark.objects.filter(student=self.b).count(), 2)

    def test_final_named_differently_by_eschool_completes_the_semester(self):
        self.save((self.a.pk, ENG, marks.FINAL_TYPE, '', '', '50'))
        self.sync([('نهائي فصل أول', '', '40')])
        self.assertEqual(self.value(marks.FINAL_TYPE), 50)
        self.assertFalse(StudentMark.objects.filter(exam_type='نهائي فصل أول').exists())
        rows = list(StudentMark.objects.filter(student=self.a))
        self.assertEqual(marks.subject_summary(rows)['average'], 57)

    def test_full_read_after_fast_read_does_not_duplicate(self):
        self.sync([(HALF, '', '12')])
        self.sync([(HALF, 'امتحان النصف', '14')])
        self.assertEqual(self.value(HALF), 14)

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


class ReflectOnSheetTests(RegisterBase, TestCase):
    """تعديل العلامة يصل إلى الجدول المدرسي المحفوظ ومنه إلى الشهادة."""
    FINAL = marks.FINAL_TYPE

    def setUp(self):
        super().setUp()
        ms = MarksSubject.objects.get(student_class=self.cls)
        ms.exam_types += f'\n{self.FINAL}'
        ms.save()

    def make_sheet(self, cls=None, partial=False):
        cls = cls or self.cls
        data = results_sheet.new_sheet_data(cls, '2026-2027')
        if partial:
            results_sheet.apply_partial(data, cls, '2026-2027')
        return ResultsSheet.objects.create(student_class=cls, school_year='2026-2027', data=data)

    def cell(self, sheet):
        sheet.refresh_from_db()
        return sheet.data['rows'][0]['marks'][ENG]

    def finals(self):
        self.add(self.FINAL, 50)
        StudentMark.objects.filter(exam_type=marks.AVG_TYPE).update(mark=57)
        for kind, value in ((self.FINAL, 60), (marks.AVG_TYPE, 60)):
            StudentMark.objects.create(student=self.a, school_year='2026-2027', semester=2, subject=ENG, exam_type=kind, mark=value)

    def test_final_mark_updates_sheet_annual_and_certificate(self):
        self.finals()
        sheet = self.make_sheet()
        self.assertEqual(self.cell(sheet), ['57', '60', '59'])
        self.assertEqual(self.save((self.a.pk, ENG, self.FINAL, '', '50', '30')).json()['reflected'], 1)
        self.assertEqual(self.cell(sheet), ['37', '60', '49'])
        self.assertEqual(sheet.data['rows'][0]['completion'][0], [ENG, ''])
        page = self.client.get(reverse('certificates_print', args=[self.cls.id, 1]))
        self.assertContains(page, '37')
        self.assertNotContains(page, '57')

    def test_partial_total_follows_and_incomplete_stays_hidden(self):
        sheet = self.make_sheet(partial=True)
        self.save((self.a.pk, ENG, EXAM, 'قصير ١', '7', '9'))
        self.assertEqual(self.cell(sheet)[0], '9')
        self.assertEqual(sheet.data['rows'][0]['partial'], {ENG: {'0': '9'}})
        sheet.delete()
        sheet = self.make_sheet()
        self.save((self.a.pk, ENG, EXAM, 'قصير ١', '9', '8'))
        self.assertEqual(self.cell(sheet)[0], '')

    def test_first_final_mark_fills_sheet_and_clearing_removes_it(self):
        sheet = self.make_sheet()
        self.save((self.a.pk, ENG, self.FINAL, '', '', '50'))
        self.assertEqual(self.cell(sheet)[0], '57')
        self.save((self.a.pk, ENG, self.FINAL, '', '50', ''))
        self.assertEqual(self.cell(sheet)[0], '')

    def test_hand_written_cell_survives_sync_but_not_new_register_edit(self):
        self.finals()
        sheet = self.make_sheet()
        sheet.data['rows'][0]['marks'][ENG][0] = '80'
        sheet.save()
        self.sync([(self.FINAL, '', '40')], averages=['47'])
        self.assertEqual(self.cell(sheet)[0], '80')
        self.save((self.a.pk, ENG, self.FINAL, '', '40', '45'))
        self.assertEqual(self.cell(sheet)[0], '52')

    def test_sync_updates_untouched_sheet(self):
        self.finals()
        sheet = self.make_sheet()
        self.sync([(self.FINAL, '', '40')], averages=['47'])
        self.assertEqual(self.cell(sheet), ['47', '60', '54'])

    def test_lower_number_reaches_sheet_and_certificate_prints_grade(self):
        sheet = self.make_sheet(self.low)
        self.save((self.b.pk, ENG, marks.FINAL_TYPE, '', '', '92'), cls=self.low)
        self.assertEqual(self.cell(sheet)[0], '92')
        line = next(l for l in self.client.get(reverse('certificates_print', args=[self.low.id, 1])).context['certs'][0]['lines']
                    if l['subject'] == ENG)
        self.assertEqual(line['grade'], 'ممتاز')

    def test_failed_save_leaves_sheet(self):
        self.finals()
        sheet = self.make_sheet()
        self.save((self.a.pk, ENG, self.FINAL, '', '50', '30'), (self.a.pk, ENG, EXAM, 'قصير ١', '7', '11'))
        self.assertEqual(self.cell(sheet)[0], '57')
