import json
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import marks
from .models import Class, MarksSubject, Nomination, Profile, Student, StudentMark, Teacher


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

    def test_failed_class_is_summarised_and_the_rest_is_merged(self):
        data = payload([self.row])
        data['failed'] = [
            {'name': 'الثالث الأساسي أ', 'whole': True, 'what': 'الصف كاملاً', 'reason': 'خطأ من الإيسكول 500'},
            {'name': 'الخامس الأساسي أ', 'whole': False, 'what': 'الرياضيات', 'reason': '<b>خطأ</b>'}]
        response = self.client.post(reverse('eschool_marks'), {'payload': json.dumps(data)})
        rows = response.context['failed']['rows']
        self.assertEqual([(r['name'], r['whole']) for r in rows], [('الثالث الأساسي أ', True), ('الخامس الأساسي أ', False)])
        self.assertIn('1 علامة', rows[1]['read'])
        self.assertContains(response, 'صفوف لم تكتمل قراءتها')
        self.assertNotContains(response, '<b>خطأ</b>')
        self.client.post(reverse('eschool_marks'), {'payload': json.dumps(data), 'action': 'apply'})
        self.assertEqual(StudentMark.objects.get().mark, Decimal('7.50'))

    def test_grade_text_never_replaces_a_stored_number_but_a_number_replaces_text(self):
        row = {'semester': 1, 'subject': 'الرياضيات', 'exam_type': 'نهائي فصل أول', 'exam_name': 'رياضيات', 'mark': 'جيد'}
        url = reverse('eschool_marks')
        self.client.post(url, {'payload': json.dumps(payload([row])), 'action': 'apply'})
        self.assertEqual(StudentMark.objects.get().grade_text, 'جيد')
        number = dict(row, mark='77', exam_name='')          # من جدول العلامات المدرسية
        self.client.post(url, {'payload': json.dumps(payload([number])), 'action': 'apply'})
        saved = StudentMark.objects.get()
        self.assertEqual((saved.mark, saved.grade_text), (Decimal('77.00'), ''))
        self.client.post(url, {'payload': json.dumps(payload([row])), 'action': 'apply'})
        saved = StudentMark.objects.get()
        self.assertEqual((saved.mark, saved.grade_text), (Decimal('77.00'), ''))

    def test_extension_notes_about_a_broken_book_are_shown(self):
        data = payload([self.row])
        data['errors'] = ['الخامس الأساسي أ - الرياضيات: دفتر العلامات معطّل في الإيسكول']
        self.assertEqual(marks.compare_marks(data)['problems'], data['errors'])
        self.assertContains(self.client.post(reverse('eschool_marks'), {'payload': json.dumps(data)}), data['errors'][0])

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

    def test_lower_grades_text_from_eschool_is_kept_and_numeric_final_expected(self):
        data = {'version': 1, 'mode': 'marks', 'school_year': '2026-2027', 'classes': [{'name': 'الثاني الأساسي أ', 'marks': {
            'subjects': [{'semester': 1, 'subject': 'اللغة العربية', 'exam_types': []}],
            'students': [{'name': 'طالب صغير', 'rows': [{'semester': 1, 'subject': 'اللغة العربية', 'exam_type': 'تقدير', 'exam_name': '', 'mark': 'ممتاز'}]}]}}]}
        comparison = marks.compare_marks(data)
        marks.apply_marks(comparison)
        saved = StudentMark.objects.get(student=self.l)
        self.assertEqual((saved.grade_text, saved.mark), ('ممتاز', None))
        self.assertEqual(marks.compare_marks(data)['same'], 1)
        report = marks.missing_for_class(self.lower, 1, '2026-2027')
        self.assertEqual(report['subjects'][0]['expected'], ['الاختبار النهائي'])


class RankingAndGradeViewTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('boss', password='x')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.admin = admin
        self.five = Class.objects.create(name='5أ')
        self.two = Class.objects.create(name='2أ')
        self.s = [make_student(f's{i}', f'طالب {i}', self.five, str(100 + i)) for i in range(4)]
        for subject in ('اللغة العربية', 'الفنون والحرف', 'التربية البدنية'):
            MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=self.five, subject=subject, exam_types='يومي أول')
        table = {  # عربي، فنون، بدنية
            0: (95, 100, 100), 1: (99, 100, 100), 2: (100, 80, 100), 3: (70, 100, 100)}
        for i, vals in table.items():
            for subject, v in zip(('اللغة العربية', 'الفنون والحرف', 'التربية البدنية'), vals):
                StudentMark.objects.create(student=self.s[i], school_year='2026-2027', semester=1, subject=subject, exam_type='يومي أول', mark=v)
                StudentMark.objects.create(student=self.s[i], school_year='2026-2027', semester=1, subject=subject, exam_type='الاختبار النهائي', mark=v)
                StudentMark.objects.create(student=self.s[i], school_year='2026-2027', semester=1, subject=subject, exam_type=marks.AVG_TYPE, mark=v)

    def test_grade_scale(self):
        self.assertEqual([marks.grade_for(v) for v in (95, 90, 89.99, 80, 70, 60, 59, 49)],
                         ['ممتاز', 'ممتاز', 'جيد جداً', 'جيد جداً', 'جيد', 'متوسط', 'مقبول', 'غير مرضٍ'])

    def test_top_ranked_without_arts_pe_and_unequal_marks_flagged_for_teacher(self):
        from . import marks_reports
        report = marks_reports.top_students(self.five, 1, '2026-2027', 5)
        self.assertEqual([r['student'].full_name for r in report['top']][:2], ['طالب 2', 'طالب 1'])  # الترتيب بالعربية فقط
        levels, fixes = marks_reports.senior_levels(1, '2026-2027', 5, None)
        self.assertEqual(levels[0]['refs']['arts'], Decimal('100.00'))       # الأكثر تكراراً
        self.assertEqual([(f['student'].full_name, f['subject']) for f in fixes], [('طالب 2', 'الفنون والحرف')])
        levels, fixes = marks_reports.senior_levels(1, '2026-2027', 5, Decimal('94'))
        self.assertEqual(len(fixes), 8)                                       # كل الأوائل يخالفون 94 في المادتين

    def test_upper_grades_show_numbers_lower_student_sees_grade_and_staff_number(self):
        self.client.force_login(self.s[0].user)
        page = self.client.get(reverse('my_marks'))
        self.assertContains(page, 'يومي أول')
        self.assertContains(page, '95')
        low = make_student('low', 'صغير', self.two, '400')
        MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=self.two, subject='اللغة العربية')
        StudentMark.objects.create(student=low, school_year='2026-2027', semester=1, subject='اللغة العربية', exam_type='نهائي فصل أول', mark=87)
        self.client.force_login(low.user)
        page = self.client.get(reverse('my_marks'))
        self.assertContains(page, 'جيد جداً')
        self.assertNotContains(page, 'mk-num">87')
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('student_marks_report', args=[low.id])), '87')
        self.assertContains(self.client.get(reverse('marks_top')), 'طالب 1')

    def test_exam_name_shown_only_to_tell_two_exams_of_one_type_apart(self):
        def add(subject, name, mark):
            StudentMark.objects.create(student=self.s[0], school_year='2026-2027', semester=1, subject=subject,
                                       exam_type='نصف الفصل الأول', exam_name=name, mark=mark)
        add('اللغة العربية', 'امتحان وحيد', 18)
        add('الفنون والحرف', 'المحاولة أ', 15)
        add('الفنون والحرف', 'المحاولة ب', 16)
        self.client.force_login(self.s[0].user)
        page = self.client.get(reverse('my_marks'))
        self.assertNotContains(page, 'امتحان وحيد')
        self.assertContains(page, 'المحاولة أ')
        self.assertContains(page, 'المحاولة ب')
        self.assertContains(page, 'data-label="نصف الفصل الأول"')

    def test_lower_grades_rules_and_nominees(self):
        from . import marks_reports
        subjects = ('اللغة العربية', 'الرياضيات', 'اللغة الإنجليزية', 'التربية الوطنية و الحياتية', 'التربية الدينية')
        for subject in subjects:
            MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=self.two, subject=subject)
        cases = {
            'كامل': ('ممتاز', 'ممتاز', 'ممتاز', 'ممتاز', 'ممتاز'),          # مرشح
            'جيد جدا واحدة': ('ممتاز', 'ممتاز', 'ممتاز', 'ممتاز', 'جيد جداً'),  # مرشح + مخالف للقاعدة 1
            'تنشئة': ('ممتاز', 'جيد', 'ممتاز', 'جيد جدا', 'ممتاز'),          # مخالف للقاعدة 2 فقط
            'عادي': ('جيد', 'جيد', 'جيد', 'جيد', 'جيد'),
        }
        for i, (name, grades) in enumerate(cases.items()):
            st = make_student(f'l{i}', name, self.two, f'50{i}')
            for subject, g in zip(subjects, grades):
                StudentMark.objects.create(student=st, school_year='2026-2027', semester=1, subject=subject, exam_type='نهائي فصل أول',
                                           mark={'ممتاز': 95, 'جيد جدا': 85, 'جيد جداً': 85, 'جيد': 75}[g])
        r = marks_reports.lower_grades(self.two, 1, '2026-2027')
        self.assertEqual([n['student'].full_name for n in r['nominees']], ['جيد جدا واحدة', 'كامل'])
        self.assertEqual([x['student'].full_name for x in r['rule_all']], ['جيد جدا واحدة'])
        self.assertEqual([x['student'].full_name for x in r['rule_up']], ['تنشئة'])
        self.client.force_login(self.admin)
        page = self.client.get(reverse('marks_lower'))
        self.assertContains(page, 'مذكرة للمعلمين')
        self.assertContains(page, '85 (جيد جداً)')
        # الترشيح: 1-4 من القاعدة، و5+ من معدل 90 فما فوق؛ لا تكرار
        page = self.client.get(reverse('marks_nominate'))
        self.assertContains(page, 'كامل')
        self.assertContains(page, 'طالب 1')
        ids = [str(s.pk) for s in Student.objects.filter(full_name__in=['كامل', 'طالب 1', 'عادي'])]
        self.client.post(reverse('marks_nominate'), {'semester': 1, 'student': ids})
        self.client.post(reverse('marks_nominate'), {'semester': 1, 'student': ids})
        names = sorted(Nomination.objects.filter(status='pending').values_list('student__full_name', flat=True))
        self.assertEqual(names, ['طالب 1', 'كامل'])                       # «عادي» غير مستحق فلا يُرشَّح

    def test_no_grade_before_final_exam(self):
        student = make_student('early', 'مبكر', self.five, '300')
        for t, v in (('يومي أول', 3), (marks.AVG_TYPE, 3)):
            StudentMark.objects.create(student=student, school_year='2026-2027', semester=1, subject='اللغة العربية', exam_type=t, mark=v)
        rows = list(StudentMark.objects.filter(student=student))
        summary = marks.subject_summary(rows)
        self.assertEqual((summary['grade'], summary['average']), ('', None))


class StudentDashboardMarksTests(TestCase):
    def test_student_sees_marks_table_on_dashboard(self):
        five = Class.objects.create(name='5ب')
        st = make_student('dash', 'طالب لوحة', five, '777')
        MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=five, subject='الرياضيات', exam_types='يومي أول')
        StudentMark.objects.create(student=st, school_year='2026-2027', semester=1, subject='الرياضيات', exam_type='يومي أول', mark=18)
        self.client.force_login(st.user)
        page = self.client.get(reverse('dashboard'))
        self.assertContains(page, 'id="myMarks"')
        self.assertContains(page, 'mk-table')
        self.assertContains(page, '>18<')
        self.assertContains(page, 'الاختبار النهائي')      # عمود معتمد يظهر ولو لم يُرصد
        self.assertNotContains(page, 'غير مدخلة')         # الطالب يرى «—» لا حالة الإدخال


class MarksHubTests(TestCase):
    def test_hub_and_menu_for_admin_and_teacher(self):
        admin = User.objects.create_user('hub_admin')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        page = self.client.get(reverse('marks_hub'))
        self.assertContains(page, 'id="collapse-marks"')
        self.assertContains(page, reverse('marks_nominate'))
        self.assertContains(page, reverse('eschool_sync'))
        teacher = User.objects.create_user('hub_teacher')
        Profile.objects.update_or_create(user=teacher, defaults={'role': 'teacher'})
        Teacher.objects.create(user=teacher, full_name='معلم')
        self.client.force_login(teacher)
        page = self.client.get(reverse('marks_hub'))
        self.assertContains(page, reverse('marks_missing'))
        self.assertNotContains(page, reverse('marks_nominate'))
        student = make_student('hub_st', 'طالب', Class.objects.create(name='4أ'), '9')
        self.client.force_login(student.user)
        self.assertEqual(self.client.get(reverse('marks_hub')).status_code, 302)


class FastBookReadTests(TestCase):
    """القراءة السريعة: علامات بلا اسم امتحان (من دفتر العلامات) تطابق السجل الموجود بنوعه."""

    def setUp(self):
        self.cls = Class.objects.create(name='6أ')
        self.st = make_student('fb', 'محمد علي', self.cls, '1')
        StudentMark.objects.create(student=self.st, school_year='2026-2027', semester=1, subject='اللغة الإنجليزية',
                                   exam_type='يومي أول', exam_name='امتحان قصير ١', mark=3)

    def payload(self, rows):
        return {'school_year': '2026-2027', 'classes': [{'name': 'السادس الأساسي أ', 'marks': {
            'subjects': [{'semester': 1, 'subject': 'اللغة الإنجليزية', 'exam_types': ['يومي أول', 'نصف الفصل الأول'], 'averages': []}],
            'students': [{'name': 'محمد علي', 'rows': rows}], 'source': 'books'}}]}

    def test_book_marks_update_existing_by_type_and_add_new(self):
        from .marks import apply_marks, compare_marks
        data = compare_marks(self.payload([
            {'semester': 1, 'subject': 'اللغة الإنجليزية', 'exam_type': 'يومي أول', 'exam_name': '', 'mark': '4'},
            {'semester': 1, 'subject': 'اللغة الإنجليزية', 'exam_type': 'نصف الفصل الأول', 'exam_name': '', 'mark': '17'},
        ]))
        self.assertEqual((data['new'], len(data['changed'])), (1, 1))
        apply_marks(data)
        marks = {(m.exam_type, m.exam_name): m.mark for m in StudentMark.objects.filter(student=self.st)}
        self.assertEqual(marks[('يومي أول', 'امتحان قصير ١')], 4)        # عُدّل السجل نفسه، لم يتكرر
        self.assertEqual(marks[('نصف الفصل الأول', '')], 17)
        self.assertEqual(len(marks), 2)

    def test_two_exams_of_same_type_are_not_guessed(self):
        from .marks import compare_marks
        StudentMark.objects.create(student=self.st, school_year='2026-2027', semester=1, subject='اللغة الإنجليزية',
                                   exam_type='يومي أول', exam_name='امتحان قصير ٢', mark=5)
        data = compare_marks(self.payload([
            {'semester': 1, 'subject': 'اللغة الإنجليزية', 'exam_type': 'يومي أول', 'exam_name': '', 'mark': '4'}]))
        self.assertEqual((data['new'], len(data['changed'])), (0, 0))
        self.assertTrue(any('القراءة الكاملة' in p for p in data['problems']))

    def test_second_student_after_type_match_still_reads(self):
        # خلل سابق: اسم متغير مكرر جعل الطالب الثاني يفشل بعد مطابقة الأول بالنوع
        from .marks import compare_marks
        other = make_student('fb2', 'أحمد خالد', self.cls, '2')
        data = self.payload([
            {'semester': 1, 'subject': 'اللغة الإنجليزية', 'exam_type': 'يومي أول', 'exam_name': '', 'mark': '4'}])
        data['classes'][0]['marks']['students'].append({'name': 'أحمد خالد', 'rows': [
            {'semester': 1, 'subject': 'اللغة الإنجليزية', 'exam_type': 'يومي أول', 'exam_name': '', 'mark': '6'}]})
        result = compare_marks(data)
        self.assertEqual((result['new'], len(result['changed'])), (1, 1))
        self.assertEqual(result['unmatched'], [])

    def test_page_offers_read_options(self):
        admin = User.objects.create_user('fb_admin')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        page = self.client.get(reverse('eschool_marks'))
        self.assertContains(page, 'id="opt-semester"')
        self.assertContains(page, '<option value="السادس الأساسي أ">6أ</option>', html=False)
