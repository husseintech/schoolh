from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import marks_teachers
from .models import (Class, MarksSubject, Profile, Student, StudentMark, Subject, Teacher, TeacherScheduleEntry)


def teacher(username, name):
    user = User.objects.create_user(username)
    Profile.objects.update_or_create(user=user, defaults={'role': 'teacher'})
    return Teacher.objects.create(user=user, full_name=name)


class MarksTeachersTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user('mt_admin')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        self.c5, self.c3 = Class.objects.create(name='5أ'), Class.objects.create(name='3أ')
        self.math_t, self.ar_t = teacher('m', 'معلم الرياضيات'), teacher('a', 'معلم العربي')
        slot = [0]

        def teach(t, cls, subject):
            slot[0] += 1
            TeacherScheduleEntry.objects.create(teacher=t, day='الأحد', period=slot[0], student_class=cls,
                                                subject=Subject.objects.get_or_create(name=subject)[0])
        teach(self.math_t, self.c5, 'رياضيات')
        teach(self.ar_t, self.c5, 'عربي')
        teach(self.ar_t, self.c3, 'عربي')
        self.students5 = []
        for i in range(3):
            u = User.objects.create_user(f's5{i}')
            self.students5.append(Student.objects.create(user=u, student_id=f'5{i}', full_name=f'ط{i}', student_class=self.c5))
        u = User.objects.create_user('s3')
        self.s3 = Student.objects.create(user=u, student_id='30', full_name='ط3', student_class=self.c3)
        for subj in ('الرياضيات', 'اللغة العربية'):
            MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=self.c5, subject=subj,
                                        exam_types='يومي أول\nنصف الفصل الأول')
        MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=self.c3, subject='اللغة العربية')
        MarksSubject.objects.create(school_year='2026-2027', semester=1, student_class=self.c3, subject='الرياضيات')

        def mark(st, subject, exam, value):
            StudentMark.objects.create(student=st, school_year='2026-2027', semester=1, subject=subject, exam_type=exam, mark=value)
        for st in self.students5:                       # الرياضيات: يومي أول مكتمل، ونصف الفصل لطالبين فقط
            mark(st, 'الرياضيات', 'يومي أول', 8)
        mark(self.students5[0], 'الرياضيات', 'نصف الفصل الأول', 20)
        mark(self.students5[1], 'الرياضيات', 'نصف الفصل الأول', 0)   # صفر يُعدّ مُدخلاً
        for st in self.students5:                       # العربية: يومي أول أصفار كلها = غير مُدخل
            mark(st, 'اللغة العربية', 'يومي أول', 0)
        StudentMark.objects.create(student=self.s3, school_year='2026-2027', semester=1, subject='اللغة العربية',
                                   exam_type='نهائي فصل أول', mark=95)

    def test_report_attributes_gaps_to_teachers(self):
        data = marks_teachers.build(1, '2026-2027')
        lines = {(ln['teacher'], ln['class'], ln['subject'], ln['exam'], ln['state'], ln['missing']) for ln in data['lines']}
        self.assertIn(('معلم الرياضيات', '5أ', 'الرياضيات', 'نصف الفصل الأول', 'partial', 1), lines)
        self.assertIn(('معلم العربي', '5أ', 'اللغة العربية', 'يومي أول', 'none', 3), lines)
        self.assertIn(('معلم العربي', '5أ', 'اللغة العربية', 'نصف الفصل الأول', 'none', 3), lines)
        self.assertIn((marks_teachers.UNASSIGNED, '3أ', 'الرياضيات', 'العلامة', 'none', 1), lines)  # لا معلم في الجدول
        self.assertNotIn('يومي أول', [ln['exam'] for ln in data['lines'] if ln['subject'] == 'الرياضيات'])
        self.assertFalse([ln for ln in data['lines'] if ln['class'] == '3أ' and ln['subject'] == 'اللغة العربية'])
        self.assertIn('الاختبار النهائي', data['notyet'])            # لم يبدأ في أي صف: لا يُحسب على أحد
        self.assertFalse([ln for ln in data['lines'] if ln['exam'] == 'الاختبار النهائي'])

    def test_page_admin_only(self):
        page = self.client.get(reverse('marks_teachers'))
        self.assertContains(page, 'معلم الرياضيات')
        self.assertContains(page, '5أ · اللغة العربية · يومي أول — غير مُدخل')
        self.client.force_login(self.math_t.user)
        self.assertEqual(self.client.get(reverse('marks_teachers')).status_code, 302)

    def test_teacher_dashboard_lists_own_missing_only(self):
        if True:
            self.client.force_login(self.math_t.user)
            page = self.client.get(reverse('dashboard'))
            self.assertContains(page, 'id="myMissingMarks"')
            self.assertContains(page, 'الفصل الثاني')
            self.assertContains(page, 'لم يبدأ رصد علاماته بعد')
            self.assertContains(page, '5أ — الرياضيات:')
            self.assertContains(page, 'نصف الفصل الأول (ناقصة لـ 1 من 3)')
            self.assertNotContains(page, 'اللغة العربية:')          # ليست من مباحثه
            self.client.force_login(self.ar_t.user)
            page = self.client.get(reverse('dashboard'))
            self.assertContains(page, '5أ — اللغة العربية:')
            self.assertContains(page, 'يومي أول (لم تُدخل)')

    def test_teacher_without_marks_subjects_sees_no_panel(self):
        other = teacher('o', 'معلم آخر')
        if True:
            self.client.force_login(other.user)
            self.assertNotContains(self.client.get(reverse('dashboard')), 'id="myMissingMarks"')

    def test_teacher_all_entered_sees_thanks(self):
        StudentMark.objects.filter(subject='الرياضيات', exam_type='نصف الفصل الأول').delete()
        for st in self.students5:
            StudentMark.objects.create(student=st, school_year='2026-2027', semester=1, subject='الرياضيات',
                                       exam_type='نصف الفصل الأول', mark=15)
        result = marks_teachers.build(1, '2026-2027')
        self.assertFalse([ln for ln in result['lines'] if ln['teacher'] == 'معلم الرياضيات'])
        self.client.force_login(self.math_t.user)
        self.assertContains(self.client.get(reverse('dashboard')), 'أدخلت كل علامات مباحثك')

    def test_second_semester_gaps_shown_once_started(self):
        MarksSubject.objects.create(school_year='2026-2027', semester=2, student_class=self.c5, subject='الرياضيات',
                                    exam_types='يومي أول')
        StudentMark.objects.create(student=self.students5[0], school_year='2026-2027', semester=2,
                                   subject='الرياضيات', exam_type='يومي أول', mark=7)
        result = marks_teachers.teacher_missing(self.math_t)
        second = result['semesters'][1]
        self.assertTrue(second['started'])
        self.assertEqual(second['items'][0]['exams'], ['يومي أول (ناقصة لـ 2 من 3)'])

    def test_image_lists_names_of_students_missing_in_partly_entered_exams(self):
        page = self.client.get(reverse('marks_teachers'))
        teachers = page.context['image_data']['teachers']
        self.assertEqual(teachers['معلم الرياضيات'], [{'subject': 'الرياضيات', 'sections': [{'name': '5أ', 'exams': [
            {'exam': 'نصف الفصل الأول', 'whole': False, 'missing': 1, 'total': 3, 'names': ['ط2']}]}]}])   # الصفر مُدخل
        whole = teachers['معلم العربي'][0]['sections'][0]['exams']
        self.assertTrue(all(e['whole'] and not e['names'] for e in whole))
        self.assertNotIn(marks_teachers.UNASSIGNED, teachers)
        self.assertContains(page, 'data-missing-image="معلم الرياضيات"')
        self.assertContains(page, 'data-missing-all')
        self.assertNotContains(page, f'data-missing-image="{marks_teachers.UNASSIGNED}"')

    def test_image_lists_names_for_lower_grades_single_mark(self):
        u = User.objects.create_user('s3b')
        Student.objects.create(user=u, student_id='31', full_name='طالب ناقص', student_class=self.c3)
        exams = marks_teachers.image_data(marks_teachers.build(1, '2026-2027')['lines'])['معلم العربي']
        found = [e for s in exams for c in s['sections'] if c['name'] == '3أ' for e in c['exams']]
        self.assertEqual(found, [{'exam': '', 'whole': False, 'missing': 1, 'total': 2, 'names': ['طالب ناقص']}])

    def test_page_opens_without_any_marks(self):
        StudentMark.objects.all().delete()
        page = self.client.get(reverse('marks_teachers'))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, ' data-missing-all')
