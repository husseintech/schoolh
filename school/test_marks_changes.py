"""صفحة قراءة العلامات: من أدخل ومن عدّل، وسجل عمليات الدمج."""
import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import marks
from .models import AuditLog, Class, Profile, Student, StudentMark, Subject, Teacher, TeacherScheduleEntry


def account(username, role):
    user = User.objects.create_user(username)
    Profile.objects.update_or_create(user=user, defaults={'role': role})
    return user


class TeacherChangesTests(TestCase):
    def setUp(self):
        self.client.force_login(account('boss', 'admin'))
        self.cls = Class.objects.create(name='5أ')
        for i, name in enumerate(('أحمد علي', 'سامر خالد')):
            Student.objects.create(user=account(f's{i}', 'student'), student_id=str(i), full_name=name, student_class=self.cls)
        teacher = Teacher.objects.create(user=account('t', 'teacher'), full_name='معلم الرياضيات')
        TeacherScheduleEntry.objects.create(teacher=teacher, day='الأحد', period=1, student_class=self.cls,
                                            subject=Subject.objects.create(name='رياضيات'))
        self.url = reverse('eschool_marks')

    def data(self, first, second=None, subject='الرياضيات'):
        def rows(value):
            return [{'semester': 1, 'subject': subject, 'exam_type': 'يومي أول', 'exam_name': '', 'mark': value}] if value else []
        return {'version': 1, 'mode': 'marks', 'school_year': '2026-2027', 'classes': [{'name': 'الخامس الأساسي أ', 'marks': {
            'subjects': [{'semester': 1, 'subject': subject, 'exam_types': ['يومي أول']}],
            'students': [{'name': 'أحمد علي', 'rows': rows(first)}, {'name': 'سامر خالد', 'rows': rows(second)}]}}]}

    def send(self, data, **extra):
        return self.client.post(self.url, {'payload': json.dumps(data), **extra})

    def test_preview_names_teacher_students_and_marks(self):
        self.send(self.data('7'), action='apply')
        before = StudentMark.objects.count()
        page = self.send(self.data('9', '6'))
        teacher, = page.context['teachers']
        self.assertEqual((teacher['teacher'], teacher['new'], teacher['changed']), ('معلم الرياضيات', 1, 1))
        item, = teacher['items_list']
        self.assertEqual((item['subject'], item['class'], item['exam'], item['total']), ('الرياضيات', '5أ', 'يومي أول', 2))
        self.assertEqual(item['new'], [{'name': 'سامر خالد', 'mark': '6', 'old': ''}])
        self.assertEqual(item['changed'], [{'name': 'أحمد علي', 'mark': '9', 'old': '7'}])
        self.assertContains(page, 'من أدخل ومن عدّل')
        self.assertContains(page, 'سامر خالد')
        self.assertEqual(StudentMark.objects.count(), before)       # المعاينة لا تحفظ

    def test_nothing_new_shows_no_teacher(self):
        self.send(self.data('7'), action='apply')
        self.assertEqual(self.send(self.data('7')).context['teachers'], [])

    def test_subject_without_teacher_is_flagged(self):
        page = self.send(self.data('7', subject='اللغة العربية'))
        self.assertTrue(page.context['teachers'][0]['unassigned'])
        self.assertContains(page, marks.NO_TEACHER)

    def test_merge_history_keeps_teachers(self):
        AuditLog.objects.create(action=marks.MERGE_ACTION, details='5 علامة جديدة، 0 معدّلة')   # عملية قديمة
        self.send(self.data('7', '8'), action='apply')
        merges = self.client.get(self.url).context['merges']
        self.assertEqual(merges[0]['summary'], '2 علامة جديدة، 0 معدّلة')
        self.assertEqual(merges[0]['lines'], ['معلم الرياضيات: الرياضيات 5أ (يومي أول): 2 جديدة'])
        self.assertEqual(merges[1]['lines'], [])

    def test_repeated_merge_does_not_repeat_changes(self):
        data = self.data('7')
        self.send(data, action='apply')
        self.send(data, action='apply')
        self.assertEqual(marks.recent_merges()[0]['summary'], '0 علامة جديدة، 0 معدّلة')
