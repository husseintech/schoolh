import json
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import results_sheet
from .marks import AVG_TYPE
from .models import Class, MarksSubject, Profile, ResultsSheet, Student, StudentAbsence, StudentMark, Teacher


def student(username, name, cls, sid, order=0):
    user = User.objects.create_user(username)
    Profile.objects.update_or_create(user=user, defaults={'role': 'student'})
    return Student.objects.create(user=user, student_id=sid, full_name=name, student_class=cls,
                                  display_order=order, birth_date=date(2016, 3, 5))


def avg_marks(st, subject, semester, value):
    for t in ('يومي أول', 'الاختبار النهائي', AVG_TYPE):
        StudentMark.objects.create(student=st, school_year='2026-2027', semester=semester, subject=subject, exam_type=t, mark=value)


class ResultsSheetTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('rs_admin')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        tu = User.objects.create_user('rs_t')
        self.guardian = Teacher.objects.create(user=tu, full_name='أحمد المربي')
        self.c5 = Class.objects.create(name='5أ', guardian=self.guardian)
        self.c1 = Class.objects.create(name='1ب')
        self.c3 = Class.objects.create(name='3أ')
        self.a = student('a', 'أحمد علي', self.c5, '400000001', 1)
        self.b = student('b', 'سامر خالد', self.c5, '400000002', 2)
        MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=self.c5, subject='التربية البدنية')
        avg_marks(self.a, 'اللغة العربية', 1, 55)
        avg_marks(self.a, 'اللغة العربية', 2, 58)
        avg_marks(self.a, 'التربية البدنية', 1, 94)
        StudentAbsence.objects.create(student=self.a, absence_date=date(2026, 9, 10))
        StudentAbsence.objects.create(student=self.a, absence_date=date(2026, 9, 11))

    def test_subject_groups_follow_eschool(self):
        self.assertEqual(len(results_sheet.SUBJECTS['early']), 6)
        self.assertEqual(results_sheet.stage(2), 'early')
        self.assertEqual(results_sheet.stage(4), 'middle')
        self.assertEqual(results_sheet.stage(6), 'upper')
        self.assertEqual(results_sheet.annual('55', '58'), '57')       # 56.5 ← 57 كما في الإيسكول
        self.assertEqual(results_sheet.annual('55', ''), '')

    def test_first_open_fills_from_platform(self):
        page = self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        self.assertEqual(page.status_code, 200)
        data = ResultsSheet.objects.get(student_class=self.c5).data
        self.assertEqual(data['stage'], 'upper')
        self.assertEqual(data['header']['guardian'], 'أحمد المربي')
        self.assertEqual(data['header']['grade'], 'الصف الخامس الأساسي')
        self.assertEqual(data['header']['section'], 'أ')
        row = data['rows'][0]
        self.assertEqual((row['name'], row['day'], row['month'], row['year']), ('أحمد علي', '05', '03', '2016'))
        self.assertEqual(row['marks']['اللغة العربية'], ['55', '58', '57'])
        self.assertEqual(row['marks']['التربية البدنية'][0], '94')
        self.assertEqual(row['attendance'], '182')
        self.assertEqual(len(data['rows']), 2)
        self.assertEqual(len(ResultsSheet.objects.get(student_class=self.c5).data['subjects']), 9)
        self.client.get(reverse('results_sheet', args=[self.c1.pk]))
        self.assertIn('التربية الوطنية و الحياتية', ResultsSheet.objects.get(student_class=self.c1).data['subjects'])

    def test_save_keeps_edits_and_fill_only_touches_empty(self):
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        sheet = ResultsSheet.objects.get(student_class=self.c5)
        data = sheet.data
        data['rows'][0]['marks']['اللغة العربية'] = ['60', '58', '59']
        data['rows'][0]['attendance'] = ''
        data['rows'][0]['result'] = 'ناجح ويرفع'
        data['footer']['principal_1_d'] = '20'
        data['footer']['principal_1_y'] = '2027'
        r = self.client.post(reverse('results_sheet_save', args=[self.c5.pk]),
                             {'action': 'save', 'data': json.dumps(data)}, HTTP_X_REQUESTED_WITH='fetch')
        self.assertTrue(r.json()['ok'])
        student('c', 'طالب جديد', self.c5, '400000003', 3)
        self.client.post(reverse('results_sheet_save', args=[self.c5.pk]), {'action': 'fill'})
        data = ResultsSheet.objects.get(student_class=self.c5).data
        self.assertEqual(data['rows'][0]['marks']['اللغة العربية'], ['60', '58', '59'])   # التعديل باقٍ
        self.assertEqual(data['rows'][0]['attendance'], '182')                           # الفارغ عُبّئ
        self.assertEqual((data['footer']['principal_1_d'], data['footer']['principal_1_y']), ('20', '2027'))
        self.assertEqual([r['name'] for r in data['rows']][-1], 'طالب جديد')

    def test_access_admin_and_own_homeroom_teacher_only(self):
        other = User.objects.create_user('rs_teacher')
        Profile.objects.update_or_create(user=other, defaults={'role': 'teacher'})
        Teacher.objects.create(user=other, full_name='معلم آخر')
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse('results_sheet', args=[self.c5.pk])).status_code, 302)
        self.assertEqual(self.client.get(reverse('results_sheets')).status_code, 302)
        self.assertEqual(ResultsSheet.objects.count(), 0)
        # مربي الصف: يفتح جدول صفه ويعدّله ويعبّئه من المنصة، ولا يفتح غيره
        Profile.objects.update_or_create(user=self.guardian.user, defaults={'role': 'teacher'})
        self.client.force_login(self.guardian.user)
        self.assertRedirects(self.client.get(reverse('results_sheets')), reverse('results_sheet', args=[self.c5.pk]),
                             fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('results_sheet', args=[self.c5.pk])).status_code, 200)
        data = ResultsSheet.objects.get(student_class=self.c5).data
        data['rows'][0]['respect'] = 'ممتاز'
        r = self.client.post(reverse('results_sheet_save', args=[self.c5.pk]),
                             {'action': 'save', 'data': json.dumps(data)}, HTTP_X_REQUESTED_WITH='fetch')
        self.assertTrue(r.json()['ok'])
        self.assertEqual(self.client.post(reverse('results_sheet_save', args=[self.c5.pk]), {'action': 'fill'}).status_code, 302)
        self.assertEqual(self.client.get(reverse('results_sheet', args=[self.c3.pk])).status_code, 302)
        self.assertEqual(self.client.get(reverse('eschool_marks')).status_code, 302)    # الإيسكول للإدارة فقط
        self.assertContains(self.client.get(reverse('marks_hub')), reverse('results_sheets'))

    def test_school_days_editable(self):
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        sheet = ResultsSheet.objects.get(student_class=self.c5)
        data = sheet.data
        self.assertEqual(data['header']['days'], '184')
        data['header']['days'] = '178'
        data['rows'][0]['attendance'] = ''
        self.client.post(reverse('results_sheet_save', args=[self.c5.pk]), {'action': 'save', 'data': json.dumps(data)},
                         HTTP_X_REQUESTED_WITH='fetch')
        self.client.post(reverse('results_sheet_save', args=[self.c5.pk]), {'action': 'fill'})
        data = ResultsSheet.objects.get(student_class=self.c5).data
        self.assertEqual(data['header']['days'], '178')
        self.assertEqual(data['rows'][0]['attendance'], '176')     # 178 - يوما غياب

    def test_list_page(self):
        page = self.client.get(reverse('results_sheets'))
        self.assertContains(page, '5أ')
        self.assertContains(page, 'تصميم الصفوف 1-2')

    def test_bulk_days_and_dates_for_all_sheets(self):
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        sheet = ResultsSheet.objects.get(student_class=self.c5)
        data = sheet.data
        data['rows'][1]['attendance'] = '150'            # عدّله المربي يدوياً
        self.client.post(reverse('results_sheet_save', args=[self.c5.pk]), {'action': 'save', 'data': json.dumps(data)},
                         HTTP_X_REQUESTED_WITH='fetch')
        r = self.client.post(reverse('results_sheets_bulk'), {'days': '176', 'principal_2_d': '15', 'principal_2_m': '6',
                                                             'principal_2_y': '2027'})
        self.assertEqual(r.status_code, 302)
        sheets = ResultsSheet.objects.filter(school_year='2026-2027')
        self.assertEqual(sheets.count(), 3)                            # أُنشئت جداول الصفوف الأخرى أيضاً
        for sh in sheets:
            self.assertEqual(sh.data['header']['days'], '176')
            self.assertEqual(sh.data['footer']['principal_2_m'], '6')
        data = ResultsSheet.objects.get(student_class=self.c5).data
        self.assertEqual(data['rows'][0]['attendance'], '174')         # 176 - يوما غياب
        self.assertEqual(data['rows'][1]['attendance'], '150')         # التعديل اليدوي باقٍ
        # المربي لا يستطيع التطبيق على الكل
        Profile.objects.update_or_create(user=self.guardian.user, defaults={'role': 'teacher'})
        self.client.force_login(self.guardian.user)
        self.client.post(reverse('results_sheets_bulk'), {'days': '100'})
        self.assertEqual(ResultsSheet.objects.get(student_class=self.c5).data['header']['days'], '176')
