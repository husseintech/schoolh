import json
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import student_certificates as sc
from .marks import AVG_TYPE, FINAL_TYPE
from .models import Class, HealthCommitteeOfficialForm, Profile, ResultsSheet, SchoolInfo, Student, StudentAbsence, StudentMark, Teacher


def student(username, name, cls, sid, order=0, address='يطا'):
    user = User.objects.create_user(username)
    Profile.objects.update_or_create(user=user, defaults={'role': 'student'})
    return Student.objects.create(user=user, student_id=sid, full_name=name, student_class=cls, display_order=order,
                                  birth_date=date(2014, 3, 5), birth_place='يطا', address=address)


def mark(st, subject, semester, value=None, text=''):
    StudentMark.objects.create(student=st, school_year='2026-2027', semester=semester, subject=subject,
                               exam_type=FINAL_TYPE, mark=value, grade_text=text)
    if value is not None:
        StudentMark.objects.create(student=st, school_year='2026-2027', semester=semester, subject=subject,
                                   exam_type=AVG_TYPE, mark=value)


class ScaleTests(TestCase):
    def test_ministry_scale_and_annual_text(self):
        self.assertEqual([sc.grade_of(v) for v in (95, 85, 75, 65, 50, 49)],
                         ['ممتاز', 'جيد جدا', 'جيد', 'متوسط', 'مقبول', 'غير مرضٍ'])
        # كما في شهادات الإيسكول: متوسط + جيد جدا = جيد، مقبول + متوسط = مقبول، ممتاز + جيد جدا = جيد جدا
        self.assertEqual(sc.annual_text('متوسط', 'جيد جدا'), 'جيد')
        self.assertEqual(sc.annual_text('مقبول', 'متوسط'), 'مقبول')
        self.assertEqual(sc.annual_text('ممتاز', 'جيد جداً'), 'جيد جدا')
        self.assertEqual(sc.annual_text('ممتاز', ''), '')
        self.assertEqual(sc.text_rank('غير مرض'), 0)


class CertificatesTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('sc_admin')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.admin = admin
        self.client.force_login(admin)
        SchoolInfo.objects.create(name_ar='مدرسة ذكور المنصور الاساسيه', name_en='x', principal_name='حسين عادل حسين حمامده',
                                  national_number='23112023')
        tu = User.objects.create_user('sc_t')
        Profile.objects.update_or_create(user=tu, defaults={'role': 'teacher'})
        self.guardian = Teacher.objects.create(user=tu, full_name='أحمد المربي')
        self.c6 = Class.objects.create(name='6أ', guardian=self.guardian)
        self.c2 = Class.objects.create(name='2ب')
        self.a = student('sca', 'أمير نضال ابو عيد', self.c6, '432895779', 1)
        self.b = student('scb', 'سامي خالد', self.c6, '432895780', 2)
        self.k = student('sck', 'أحمد جهاد رشيد', self.c2, '439876152', 1)
        for subject, v1, v2 in [('التربية الدينية', 32, 26), ('اللغة العربية', 95, 93), ('الرياضيات', 92, 97)]:
            mark(self.a, subject, 1, v1)
            mark(self.a, subject, 2, v2)
        for subject in ('التربية الدينية', 'اللغة العربية', 'الرياضيات'):
            mark(self.b, subject, 1, 96)
        for semester, value in ((1, 65), (2, 86)):                 # كما يرسلها الإيسكول للصفوف 1-4: نهائي بلا معدل
            StudentMark.objects.create(student=self.k, school_year='2026-2027', semester=semester, subject='اللغة العربية',
                                       exam_type='نهائي فصل أول' if semester == 1 else 'نهائي فصل ثاني', mark=value)
        for d in (10, 11, 12):
            StudentAbsence.objects.create(student=self.a, absence_date=date(2026, 9, d))
        StudentAbsence.objects.create(student=self.a, absence_date=date(2027, 3, 1))     # الفصل الثاني

    def test_semester1_upper_from_results_sheet(self):
        page = self.client.get(reverse('certificates_print', args=[self.c6.pk, 1]))
        self.assertEqual(page.status_code, 200)
        certs = page.context['certs']
        a = certs[0]
        self.assertEqual(a['name'], 'أمير نضال ابو عيد')
        self.assertEqual(a['lines'][0], {'subject': 'التربية الدينية', 'mark': '32', 'grade': 'غير مرضٍ', 'level_value': 32})
        self.assertEqual((a['official_days'], a['absent'], a['present']), (92, 3, 89))   # غياب الفصل الأول فقط
        self.assertEqual(a['residence'], 'يطا')
        self.assertContains(page, 'النهاية<br>الصغرى')
        self.assertContains(page, 'حسين عادل حسين حمامده')
        self.assertContains(page, 'size: A4 landscape')

    def test_semester2_upper_annual_and_result(self):
        sheet = self.client.get(reverse('results_sheet', args=[self.c6.pk])) and ResultsSheet.objects.get(student_class=self.c6)
        sheet.data['rows'][0]['result'] = 'يرفع لعدم الاستفادة من رسوبه'
        sheet.save()
        page = self.client.get(reverse('certificates_print', args=[self.c6.pk, 2]) + f'?student={self.a.pk}')
        certs = page.context['certs']
        self.assertEqual(len(certs), 1)
        line = certs[0]['lines'][0]
        self.assertEqual((line['first'], line['second'], line['year'], line['grade']), ('32', '26', '29', 'غير مرضٍ'))
        self.assertEqual((certs[0]['official_days'], certs[0]['present'], certs[0]['absent']), (184, 180, 4))
        self.assertContains(page, 'يرفع لعدم الاستفادة من رسوبه')
        self.assertContains(page, 'size: A4 portrait')
        self.assertContains(page, 'تاريخ إصدار الشهادات')

    def test_lower_grades_numbers_in_sheet_and_grades_on_certificate(self):
        page = self.client.get(reverse('certificates_print', args=[self.c2.pk, 2]))
        line = page.context['certs'][0]['lines'][1]
        self.assertEqual((line['subject'], line['first'], line['second'], line['grade']),
                         ('اللغة العربية', 'متوسط', 'جيد جدا', 'جيد'))
        self.assertContains(page, 'التقديرات')
        sheet = ResultsSheet.objects.get(student_class=self.c2)
        self.assertEqual(sheet.data['rows'][0]['marks']['اللغة العربية'], ['65', '86', '76'])
        self.assertNotContains(page, '>65<')
        self.assertNotContains(page, '>86<')
        sheet.data['rows'][0]['marks']['اللغة العربية'] = ['متوسط', 'جيد جدا', '']       # نص كُتب قديماً في الجدول
        sheet.save()
        page = self.client.get(reverse('certificates_print', args=[self.c2.pk, 2]))
        self.assertEqual(page.context['certs'][0]['lines'][1]['grade'], 'جيد')
        page1 = self.client.get(reverse('certificates_print', args=[self.c2.pk, 1]))
        self.assertEqual(len(page1.context['certs'][0]['lines']), 6)                 # 1-2: ست مباحث

    def test_suggest_notes_by_level_and_save(self):
        url = reverse('certificates_class', args=[self.c6.pk, 1])
        self.client.post(url, {'action': 'suggest_empty'})
        store = ResultsSheet.objects.get(student_class=self.c6).data['certs']['students']
        b_notes = store[str(self.b.pk)]['1']
        self.assertIn(b_notes['guardian'], sc.GUARDIAN_NOTES['top'])                  # 96 في كل المباحث
        self.assertIn(b_notes['principal'], sc.PRINCIPAL_NOTES['top'])
        self.client.post(url, {'action': 'save', f'guardian_{self.b.pk}': 'عبارة خاصة', f'principal_{self.b.pk}': 'عبارة المدير'})
        self.client.post(url, {'action': 'suggest_empty'})                            # لا يستبدل ما كُتب
        store = ResultsSheet.objects.get(student_class=self.c6).data['certs']['students']
        self.assertEqual(store[str(self.b.pk)]['1'], {'guardian': 'عبارة خاصة', 'principal': 'عبارة المدير'})
        page = self.client.get(reverse('certificates_print', args=[self.c6.pk, 1]))
        self.assertContains(page, 'عبارة خاصة')
        self.assertContains(page, 'عبارة المدير')

    def test_guardian_cannot_write_principal_note(self):
        self.client.force_login(self.guardian.user)
        url = reverse('certificates_class', args=[self.c6.pk, 2])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {'action': 'save', f'guardian_{self.a.pk}': 'من المربي', f'principal_{self.a.pk}': 'محاولة',
                               f'clean_{self.a.pk}': 'جيد جداً'})
        entry = ResultsSheet.objects.get(student_class=self.c6).data['certs']['students'][str(self.a.pk)]
        self.assertEqual(entry['2'], {'guardian': 'من المربي'})
        self.assertEqual(entry['clean'], 'جيد جداً')
        self.assertEqual(self.client.get(reverse('certificates_class', args=[self.c2.pk, 1])).status_code, 302)
        self.assertEqual(self.client.get(reverse('certificates_hub')).status_code, 302)     # يُحوَّل إلى صفه

    def test_settings_apply_to_all_and_survive_sheet_reset(self):
        self.client.post(reverse('certificates_hub'), {'sem1_days': '90', 'sem2_days': '80', 'sem1_end': '2026-09-10', 'issue_1': '2027-01-20',
                                                       'issue_2': '', 'next_day': 'الأحد', 'next_d': '1', 'next_m': '9', 'next_y': '2027'})
        self.assertEqual(ResultsSheet.objects.filter(data__certs__settings__sem1_days='90').count(), 2)
        page = self.client.get(reverse('certificates_print', args=[self.c6.pk, 1]))
        a = page.context['certs'][0]
        self.assertEqual((a['official_days'], a['absent'], a['present']), (90, 1, 89))     # حتى 10/9 فقط
        self.assertContains(page, '2027/01/20')
        self.client.post(reverse('certificates_class', args=[self.c6.pk, 1]), {'action': 'suggest_empty'})
        self.client.post(reverse('results_sheet_save', args=[self.c6.pk]), {'action': 'reset'}, HTTP_X_REQUESTED_WITH='fetch')
        data = ResultsSheet.objects.get(student_class=self.c6).data
        self.assertEqual(data['certs']['settings']['sem1_days'], '90')
        self.assertTrue(data['certs']['students'])
        self.assertEqual(data['header']['days'], '170')                                     # الجدول = مجموع الفصلين
        # التغيير من صفحة الجداول يصل إلى الشهادتين ولا يمحو بقية الإعدادات
        self.client.post(reverse('results_sheets_bulk'), {'sem1_days': '88', 'sem2_days': '90'})
        first, final = (self.client.get(reverse('certificates_print', args=[self.c6.pk, s])).context['certs'][0] for s in (1, 2))
        self.assertEqual((first['official_days'], first['present']), (88, 87))
        self.assertEqual((final['official_days'], final['present'], final['absent']), (178, 174, 4))
        self.assertEqual(sc.year_settings('2026-2027')['issue_1'], '2027-01-20')
        self.assertContains(self.client.get(reverse('certificates_hub')), 'value="90"')

    def test_annual_result_with_its_note_on_certificate(self):
        self.client.get(reverse('results_sheet', args=[self.c6.pk]))
        self.client.post(reverse('results_decisions', args=[self.c6.pk]), {
            'choice_0': 'يرفع', 'notes_0': 'لعدم الاستفادة من رسوبه.', 'respect_0': 'جيد', 'repeated_0': '',
            'choice_1': 'انتقل بتاريخ', 'notes_1': '15/3/2027', 'respect_1': 'جيد', 'repeated_1': ''})
        certs = self.client.get(reverse('certificates_print', args=[self.c6.pk, 2])).context['certs']
        self.assertEqual([c['result'] for c in certs], ['يرفع لعدم الاستفادة من رسوبه.', 'انتقل بتاريخ 15/3/2027'])
        self.assertEqual(sc.result_text({'result': '', 'notes': 'بانتظار اللجنة'}), 'بانتظار اللجنة')

    def test_attendance_follows_new_absences_and_days_but_not_hand_edits(self):
        def cert(pupil):
            certs = self.client.get(reverse('certificates_print', args=[self.c6.pk, 2])).context['certs']
            c = next(c for c in certs if c['student'] == pupil.pk)
            return c['present'], c['absent']
        self.assertEqual(cert(self.a), (180, 4))
        StudentAbsence.objects.create(student=self.a, absence_date=date(2027, 3, 2))       # غياب بعد إنشاء الجدول
        self.client.post(reverse('results_sheets_bulk'), {'sem1_days': '95', 'sem2_days': '96'})
        self.assertEqual(cert(self.a), (186, 5))
        page = self.client.get(reverse('results_sheet', args=[self.c6.pk]))
        data = page.context['data']
        next(r for r in data['rows'] if r['student'] == self.b.pk)['attendance'] = '150'
        StudentAbsence.objects.create(student=self.a, absence_date=date(2027, 3, 3))       # غياب والجدول مفتوح
        self.assertEqual(cert(self.a), (185, 6))
        self.client.post(reverse('results_sheet_save', args=[self.c6.pk]), {'action': 'save', 'data': json.dumps(data)},
                         HTTP_X_REQUESTED_WITH='fetch')
        self.assertEqual((cert(self.a), cert(self.b)), ((185, 6), (150, 41)))
        self.client.post(reverse('results_sheets_bulk'), {'sem1_days': '90', 'sem2_days': '90'})
        self.assertEqual((cert(self.a), cert(self.b)), ((174, 6), (150, 30)))

    def test_old_saved_sheet_is_repaired_once(self):
        self.client.get(reverse('results_sheet', args=[self.c6.pk]))
        sheet = ResultsSheet.objects.get(student_class=self.c6)
        del sheet.data['attendance_v1']
        for row in sheet.data['rows']:
            del row['auto_attendance']
            row['attendance'] = '108'                                  # بقي على عدد أيام قديم
        sheet.save()
        certs = self.client.get(reverse('certificates_print', args=[self.c6.pk, 2])).context['certs']
        self.assertEqual([c['absent'] for c in certs], [4, 0])

    def test_guardian_dashboard_card_opens_own_class_only(self):
        from unittest.mock import patch
        self.client.force_login(self.guardian.user)
        with patch('school.marks_teachers.default_semester', return_value=1):
            page = self.client.get(reverse('dashboard'))
            self.assertContains(page, 'بقي 2 من 2 بلا ملحوظة')
            for name, args in (('certificates_class', [self.c6.pk, 1]), ('certificates_print', [self.c6.pk, 1]),
                               ('results_sheet', [self.c6.pk])):
                self.assertContains(page, reverse(name, args=args))
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200)
            self.client.post(reverse('certificates_class', args=[self.c6.pk, 1]),
                             {'action': 'save', f'guardian_{self.a.pk}': 'ملتزم', f'guardian_{self.b.pk}': 'مجتهد'})
            self.assertContains(self.client.get(reverse('dashboard')), 'كُتبت ملحوظات كل الطلاب (2)')
        for name, args in (('certificates_print', [self.c2.pk, 1]), ('results_sheet', [self.c2.pk])):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 302)
        other = User.objects.create_user('sc_other')
        Profile.objects.update_or_create(user=other, defaults={'role': 'teacher'})
        Teacher.objects.create(user=other, full_name='معلم بلا صف')
        self.client.force_login(other)
        self.assertNotContains(self.client.get(reverse('dashboard')), 'guardianCard')

    def _png(self, size=(300, 120), fmt='PNG'):
        import base64
        import io
        from PIL import Image
        out = io.BytesIO()
        Image.new('RGBA' if fmt == 'PNG' else 'RGB', size, (11, 42, 111)).save(out, format=fmt)
        return 'data:image/png;base64,' + base64.b64encode(out.getvalue()).decode()

    def test_principal_signature_on_all_classes_until_deleted(self):
        url, image = reverse('certificate_signature_save'), self._png()
        pages = [reverse('certificates_print', args=[c.pk, s]) for c in (self.c6, self.c2) for s in (1, 2)]
        for page in pages:
            self.assertNotContains(self.client.get(page), 'class="sig"')
        self.assertTrue(self.client.post(url, {'image': image}).json()['ok'])
        newer = self._png((200, 80))
        self.client.post(url, {'image': newer})                                     # التغيير لا ينشئ سجلاً ثانياً
        self.assertEqual(HealthCommitteeOfficialForm.objects.count(), 1)
        self.assertContains(self.client.get(reverse('certificates_hub')), newer)
        for page in pages:
            response = self.client.get(page)
            self.assertContains(response, 'class="sig"', count=len(response.context['certs']))
            self.assertContains(response, 'id="signature-data"', count=1)           # الصورة مرة واحدة في الصفحة
            self.assertEqual(response.context['signature'], newer)
        self.assertNotContains(self.client.get(reverse('health_committee_official_forms')), 'توقيع المدير على شهادات الطلاب')
        self.assertTrue(self.client.post(url, {'clear': '1'}).json()['ok'])
        self.assertNotContains(self.client.get(pages[0]), 'class="sig"')

    def test_principal_signature_rejects_bad_images_and_other_accounts(self):
        url = reverse('certificate_signature_save')
        self.assertEqual(self.client.get(url).status_code, 405)
        for bad in ('', 'data:image/png;base64,AAAA', 'data:image/svg+xml;base64,AAAA', self._png((3000, 10)), self._png(fmt='JPEG')):
            self.assertEqual(self.client.post(url, {'image': bad}).status_code, 400, bad[:40])
        self.client.post(url, {'image': self._png()})
        self.client.force_login(self.guardian.user)
        for data in ({'image': self._png((50, 50))}, {'clear': '1'}):
            self.assertEqual(self.client.post(url, data).status_code, 403)
        # المربي يطبع شهادات صفه وعليها توقيع المدير
        self.assertContains(self.client.get(reverse('certificates_print', args=[self.c6.pk, 1])), 'class="sig"')

    def test_school_stamp_is_independent_of_signature(self):
        url, sig, stamp = reverse('certificate_signature_save'), self._png(), self._png((400, 400))
        self.client.post(url, {'image': sig})
        self.assertTrue(self.client.post(url, {'kind': 'stamp', 'image': stamp}).json()['ok'])
        self.assertEqual(self.client.post(url, {'kind': 'other', 'image': stamp}).status_code, 400)
        for c in (self.c6, self.c2):
            for s in (1, 2):
                page = self.client.get(reverse('certificates_print', args=[c.pk, s]))
                n = len(page.context['certs'])
                self.assertContains(page, 'class="seal"', count=n)
                self.assertContains(page, 'class="sig"', count=n)
                self.assertContains(page, 'id="stamp-data"', count=1)
                self.assertEqual((page.context['signature'], page.context['stamp']), (sig, stamp))
        self.client.post(url, {'clear': '1'})                                       # حذف التوقيع يُبقي الخاتم
        page = self.client.get(reverse('certificates_print', args=[self.c6.pk, 1]))
        self.assertNotContains(page, 'class="sig"')
        self.assertContains(page, 'class="seal"')
        self.client.post(url, {'kind': 'stamp', 'clear': '1'})
        self.assertNotContains(self.client.get(reverse('certificates_print', args=[self.c6.pk, 1])), 'class="seal"')
