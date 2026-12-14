import io
import json
import zipfile
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .eschool_sync import class_key, name_key
from .models import Class, Profile, Student, StudentAbsence


class EschoolSyncTests(TestCase):
    def setUp(self):
        self.admin = self.make_user('boss', 'admin')
        self.cls = Class.objects.create(name='1أ')
        self.student = self.make_student('محمد ايمن نعيم رشايدة', '1')
        self.client.force_login(self.admin)

    def make_user(self, username, role):
        user = User.objects.create_user(username, password='x')
        Profile.objects.update_or_create(user=user, defaults={'role': role})
        return User.objects.get(pk=user.pk)

    def make_student(self, name, number):
        return Student.objects.create(
            user=self.make_user('s' + number, 'student'), student_id=number,
            full_name=name, student_class=self.cls)

    def payload(self, name='محمد أيمن نعيم رشايده'):
        return json.dumps({'school_year': '2026-2027', 'classes': [{'name': 'الأول الأساسي أ', 'students': [
            {'name': name, 'count': 2, 'absences': [
                {'date': '2026-09-28', 'reason': 'بغير عذر'},
                {'date': '2026-10-05', 'reason': 'مرض'},
            ]}]}]})

    def test_class_names_match(self):
        self.assertEqual(class_key('الأول الأساسي أ'), class_key('1أ'))
        self.assertEqual(class_key('السادس الأساسي ب'), class_key('6ب'))
        self.assertEqual(class_key('التمهيدي التمهيدي 1'), class_key('تمهيدي'))
        self.assertNotEqual(class_key('الأول الأساسي أ'), class_key('1ب'))
        self.assertEqual(name_key('عبد الله'), name_key('عبدالله'))

    def test_preview_saves_nothing(self):
        response = self.client.post(reverse('eschool_sync'), {'payload': self.payload()})
        self.assertEqual(response.status_code, 200)
        totals = response.context['plan']['totals']
        self.assertEqual((totals['days'], totals['new'], totals['unmatched']), (2, 2, 0))
        self.assertEqual(StudentAbsence.objects.count(), 0)

    def test_merge_adds_only_missing_days_and_never_deletes(self):
        StudentAbsence.objects.create(student=self.student, absence_date=date(2026, 9, 28))
        StudentAbsence.objects.create(student=self.student, absence_date=date(2026, 9, 1))
        for _ in range(2):
            self.client.post(reverse('eschool_sync'), {'payload': self.payload(), 'action': 'merge'})
        self.assertEqual(
            sorted(StudentAbsence.objects.values_list('absence_date', flat=True)),
            [date(2026, 9, 1), date(2026, 9, 28), date(2026, 10, 5)])

    def test_only_missing_days_are_reported_as_a_problem(self):
        for count, expected in ((1, 0), (3, 1)):
            data = json.loads(self.payload())
            data['classes'][0]['students'][0]['count'] = count
            response = self.client.post(reverse('eschool_sync'), {'payload': json.dumps(data)})
            self.assertEqual(len(response.context['plan']['problems']), expected)

    def test_single_day_shows_and_merges_only_that_day(self):
        data = json.loads(self.payload())
        data['classes'][0]['students'][0]['count'] = 2
        day = data['classes'][0]['students'][0]['absences'][0]['date']
        post = {'payload': json.dumps(data), 'day': day}
        plan = self.client.post(reverse('eschool_sync'), post).context['plan']
        self.assertEqual(plan['totals']['days'], 1)
        self.assertEqual(plan['problems'], [])
        before = set(StudentAbsence.objects.values_list('absence_date', flat=True))
        self.client.post(reverse('eschool_sync'), {**post, 'action': 'merge'})
        added = set(StudentAbsence.objects.values_list('absence_date', flat=True)) - before
        self.assertTrue(added <= {date.fromisoformat(day)})

    def test_bad_day_never_merges_everything(self):
        count = StudentAbsence.objects.count()
        post = {'payload': self.payload(), 'day': '2999-01-01', 'action': 'merge'}
        self.assertEqual(self.client.post(reverse('eschool_sync'), post).status_code, 302)
        self.assertEqual(StudentAbsence.objects.count(), count)

    def test_national_id_matches_despite_a_different_name(self):
        data = json.loads(self.payload())
        student = self.student
        entry = data['classes'][0]['students'][0]
        entry.update(name='اسم مكتوب خطأ', national_id=student.student_id)
        data['classes'][0]['roster'] = [{'name': entry['name'], 'national_id': student.student_id}]
        plan = self.client.post(reverse('eschool_sync'), {'payload': json.dumps(data)}).context['plan']
        self.assertTrue(plan['rows'][0]['students'][0]['matched'])
        self.assertEqual(plan['differences'][0]['what'], 'الاسم مكتوب بشكل مختلف')

    def test_unknown_student_is_not_imported(self):
        self.client.post(reverse('eschool_sync'), {'payload': self.payload('طالب آخر'), 'action': 'merge'})
        self.assertEqual(StudentAbsence.objects.count(), 0)

    def test_bad_payload_redirects(self):
        response = self.client.post(reverse('eschool_sync'), {'payload': 'x'})
        self.assertEqual(response.status_code, 302)

    def test_only_admin(self):
        self.client.force_login(self.make_user('t', 'teacher'))
        for name in ('eschool_sync', 'eschool_extension_download'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_download_has_extension_files(self):
        response = self.client.get(reverse('eschool_extension_download'))
        names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
        self.assertIn('schoolhh-eschool-sync/manifest.json', names)
        self.assertEqual(len(names), 3)
