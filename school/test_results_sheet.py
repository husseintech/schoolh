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

    def test_school_days_come_from_admin_settings_only(self):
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
        self.assertEqual(data['header']['days'], '184')            # لا يتغير من داخل الجدول
        self.assertEqual(data['rows'][0]['attendance'], '182')     # 184 - يوما غياب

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
        r = self.client.post(reverse('results_sheets_bulk'), {'sem1_days': '٩٠', 'sem2_days': '86', 'principal_2_d': '15', 'principal_2_m': '6',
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
        self.assertEqual(results_sheet.semester_days('2026-2027'), (90, 86))
        for bad in ({'sem1_days': '90'}, {'sem1_days': '90', 'sem2_days': 'x'}, {'sem1_days': '0', 'sem2_days': '90'}):
            self.client.post(reverse('results_sheets_bulk'), bad)
        self.assertEqual(results_sheet.semester_days('2026-2027'), (90, 86))
        # المربي لا يستطيع التطبيق على الكل
        Profile.objects.update_or_create(user=self.guardian.user, defaults={'role': 'teacher'})
        self.client.force_login(self.guardian.user)
        self.client.post(reverse('results_sheets_bulk'), {'sem1_days': '50', 'sem2_days': '50'})
        self.assertEqual(ResultsSheet.objects.get(student_class=self.c5).data['header']['days'], '176')


class ResultsDecisionsTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('rd_admin')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        self.c5 = Class.objects.create(name='5أ')
        self.c3 = Class.objects.create(name='3أ')
        self.a = student('rda', 'أحمد علي', self.c5, '400000011', 1)
        self.b = student('rdb', 'سامر خالد', self.c5, '400000012', 2)
        self.k = student('rdk', 'كريم سالم', self.c3, '400000013', 1)
        avg_marks(self.a, 'اللغة العربية', 1, 40)       # راسب في مبحثين → إكمال
        avg_marks(self.a, 'اللغة العربية', 2, 44)
        avg_marks(self.a, 'الرياضيات', 1, 30)
        avg_marks(self.a, 'الرياضيات', 2, 35)
        avg_marks(self.a, 'العلوم والحياة', 1, 80)
        avg_marks(self.a, 'العلوم والحياة', 2, 70)
        avg_marks(self.k, 'الرياضيات', 1, 20)          # الصفوف 1-4: لا فحص إكمال
        avg_marks(self.k, 'الرياضيات', 2, 20)

    def test_defaults_respect_good_and_completion_subjects(self):
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        rows = ResultsSheet.objects.get(student_class=self.c5).data['rows']
        self.assertEqual({r['respect'] for r in rows}, {'جيد'})
        self.assertEqual(rows[0]['completion'], [['اللغة العربية', ''], ['الرياضيات', ''], ['', '']])
        self.assertEqual(rows[1]['completion'], [['', ''], ['', ''], ['', '']])
        self.client.get(reverse('results_sheet', args=[self.c3.pk]))
        self.assertEqual(ResultsSheet.objects.get(student_class=self.c3).data['rows'][0]['completion'],
                         [['', ''], ['', ''], ['', '']])

    def test_more_than_three_failures_no_completion(self):
        marks = {s: ['30', '30', '30'] for s in ['أ', 'ب', 'ج', 'د']}
        self.assertEqual(results_sheet.completion_for(marks, list(marks)), [['', ''], ['', ''], ['', '']])
        marks = {s: ['30', '30', '30'] for s in ['أ', 'ب', 'ج']}
        self.assertEqual([p[0] for p in results_sheet.completion_for(marks, list(marks))], ['أ', 'ب', 'ج'])

    def test_old_sheet_gets_defaults_once(self):
        data = results_sheet.new_sheet_data(self.c5, '2026-2027')
        for row in data['rows']:
            row['respect'] = ''
            row['completion'] = [['', ''], ['', ''], ['', '']]
        del data['defaults_v1']
        sheet = ResultsSheet.objects.create(student_class=self.c5, school_year='2026-2027', data=data)
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        sheet.refresh_from_db()
        self.assertEqual(sheet.data['rows'][0]['respect'], 'جيد')
        self.assertEqual(sheet.data['rows'][0]['completion'][0][0], 'اللغة العربية')
        sheet.data['rows'][0]['respect'] = ''          # مسحه المربي عمداً: لا يعود
        sheet.save()
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        sheet.refresh_from_db()
        self.assertEqual(sheet.data['rows'][0]['respect'], '')

    def test_decisions_page_saves_into_sheet(self):
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        url = reverse('results_decisions', args=[self.c5.pk])
        page = self.client.get(url)
        self.assertContains(page, 'لم يرفع بسبب تجاوز نسبة الغياب المسموح')
        self.assertContains(page, 'rd-chip c')                   # مباحث الإكمال ظاهرة
        r = self.client.post(url, {
            'choice_0': 'يرفع', 'notes_0': 'لعدم الاستفادة من رسوبه.', 'respect_0': 'جيد', 'repeated_0': 'الثالث',
            'choice_1': 'ترك المدرسة بتاريخ', 'notes_1': '15/3/2026', 'respect_1': 'جيد جداً', 'repeated_1': '',
        })
        self.assertEqual(r.status_code, 302)
        rows = ResultsSheet.objects.get(student_class=self.c5).data['rows']
        self.assertEqual((rows[0]['result'], rows[0]['notes'], rows[0]['repeated']), ('يرفع', 'لعدم الاستفادة من رسوبه.', 'الثالث'))
        self.assertEqual(rows[1]['result'], 'ترك المدرسة بتاريخ 15/3/2026')
        self.assertEqual(rows[1]['respect'], 'جيد جداً')
        page = self.client.get(url)                               # يُقرأ الخيار والتاريخ من جديد
        self.assertContains(page, '<option value="ترك المدرسة بتاريخ" selected>', html=False)
        self.assertContains(page, 'value="15/3/2026"')

    def test_manual_result_kept_and_choice_parsing(self):
        self.assertEqual(results_sheet.choice_of('ناجح ويرفع'), 'ناجح ويرفع')
        self.assertEqual(results_sheet.choice_of('يرفع'), 'يرفع')
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        sheet = ResultsSheet.objects.get(student_class=self.c5)
        sheet.data['rows'][0]['result'] = 'مكمل'
        sheet.save()
        url = reverse('results_decisions', args=[self.c5.pk])
        self.assertContains(self.client.get(url), 'كما في الجدول: مكمل')
        self.client.post(url, {'choice_0': '__keep__', 'notes_0': '', 'respect_0': 'جيد', 'repeated_0': ''})
        sheet.refresh_from_db()
        self.assertEqual(sheet.data['rows'][0]['result'], 'مكمل')

    def test_guardian_only_own_class(self):
        tu = User.objects.create_user('rd_t')
        Profile.objects.update_or_create(user=tu, defaults={'role': 'teacher'})
        t = Teacher.objects.create(user=tu, full_name='مربي')
        self.c3.guardian = t
        self.c3.save()
        self.client.force_login(tu)
        self.assertEqual(self.client.get(reverse('results_decisions', args=[self.c5.pk])).status_code, 302)
        self.client.get(reverse('results_sheet', args=[self.c3.pk]))
        self.assertEqual(self.client.get(reverse('results_decisions', args=[self.c3.pk])).status_code, 200)


class PartialMarksTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('pm_admin')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        self.c5 = Class.objects.create(name='5أ')
        self.a = student('pma', 'أحمد علي', self.c5, '400000021', 1)

        def mark(subject, exam, value, semester=1):
            StudentMark.objects.create(student=self.a, school_year='2026-2027', semester=semester, subject=subject,
                                       exam_type=exam, mark=value)
        self.mark = mark
        mark('الرياضيات', 'يومي أول', 8)                # بلا نهائي: غير مكتملة
        mark('الرياضيات', 'نصف الفصل الأول', 17)
        mark('الرياضيات', AVG_TYPE, 25)
        avg_marks(self.a, 'اللغة العربية', 1, 70)        # مكتملة (فيها نهائي)
        self.url = reverse('results_sheet_save', args=[self.c5.pk])
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))

    def sheet(self):
        return ResultsSheet.objects.get(student_class=self.c5)

    def test_toggle_inserts_sum_then_removes_it(self):
        row = self.sheet().data['rows'][0]
        self.assertEqual(row['marks']['الرياضيات'][0], '')              # ناقصة: فارغة افتراضياً
        self.assertEqual(row['marks']['اللغة العربية'][0], '70')
        self.client.post(self.url, {'action': 'partial_on'})
        data = self.sheet().data
        self.assertEqual(data['header']['partial'], '1')
        self.assertEqual(data['rows'][0]['marks']['الرياضيات'][0], '25')   # 8 + 17
        self.assertEqual(data['rows'][0]['partial'], {'الرياضيات': {'0': '25'}})
        page = self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        self.assertContains(page, 'العلامات الجزئية ظاهرة')
        self.client.post(self.url, {'action': 'partial_off'})
        data = self.sheet().data
        self.assertEqual(data['rows'][0]['marks']['الرياضيات'][0], '')
        self.assertEqual(data['rows'][0]['marks']['اللغة العربية'][0], '70')   # الكاملة لا تُمس
        self.assertNotIn('partial', data['rows'][0])

    def test_manual_edit_survives_removal(self):
        self.client.post(self.url, {'action': 'partial_on'})
        data = self.sheet().data
        data['rows'][0]['marks']['الرياضيات'][0] = '30'                     # عدّلها المربي
        self.client.post(self.url, {'action': 'save', 'data': json.dumps(data)}, HTTP_X_REQUESTED_WITH='fetch')
        self.assertNotIn('partial', self.sheet().data['rows'][0])
        self.client.post(self.url, {'action': 'partial_off'})
        self.assertEqual(self.sheet().data['rows'][0]['marks']['الرياضيات'][0], '30')

    def test_save_keeps_record_and_refresh_updates_then_completes(self):
        self.client.post(self.url, {'action': 'partial_on'})
        data = self.sheet().data
        data['rows'][0]['partial'] = {}                                     # المتصفح لا يرسل السجل بشكل موثوق
        self.client.post(self.url, {'action': 'save', 'data': json.dumps(data)}, HTTP_X_REQUESTED_WITH='fetch')
        self.assertEqual(self.sheet().data['rows'][0]['partial'], {'الرياضيات': {'0': '25'}})
        self.mark('الرياضيات', 'يومي ثاني', 9)                               # علامة جديدة
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        self.assertEqual(self.sheet().data['rows'][0]['marks']['الرياضيات'][0], '34')
        self.mark('الرياضيات', 'الاختبار النهائي', 40)                       # اكتملت: المعدل الرسمي
        self.client.get(reverse('results_sheet', args=[self.c5.pk]))
        row = self.sheet().data['rows'][0]
        self.assertEqual(row['marks']['الرياضيات'][0], '25')               # معدل الفصل من الإيسكول
        self.assertNotIn('partial', row)
