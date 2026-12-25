import io
import json
import zipfile
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .eschool_sync import class_key, name_key
from .models import Class, Profile, Student, StudentAbsence, Teacher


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
        response = self.client.post(reverse('eschool_absence'), {'all': '1', 'payload': self.payload()})
        self.assertEqual(response.status_code, 200)
        totals = response.context['plan']['totals']
        self.assertEqual((totals['days'], totals['new'], totals['unmatched']), (2, 2, 0))
        self.assertEqual(StudentAbsence.objects.count(), 0)

    def test_merge_adds_only_missing_days_and_never_deletes(self):
        StudentAbsence.objects.create(student=self.student, absence_date=date(2026, 9, 28))
        StudentAbsence.objects.create(student=self.student, absence_date=date(2026, 9, 1))
        for _ in range(2):
            self.client.post(reverse('eschool_absence'), {'all': '1', 'payload': self.payload(), 'action': 'merge'})
        self.assertEqual(
            sorted(StudentAbsence.objects.values_list('absence_date', flat=True)),
            [date(2026, 9, 1), date(2026, 9, 28), date(2026, 10, 5)])

    def test_only_missing_days_are_reported_as_a_problem(self):
        for count, expected in ((1, 0), (3, 1)):
            data = json.loads(self.payload())
            data['classes'][0]['students'][0]['count'] = count
            response = self.client.post(reverse('eschool_absence'), {'all': '1', 'payload': json.dumps(data)})
            self.assertEqual(len(response.context['plan']['problems']), expected)

    def test_single_day_shows_and_merges_only_that_day(self):
        data = json.loads(self.payload())
        data['classes'][0]['students'][0]['count'] = 2
        day = data['classes'][0]['students'][0]['absences'][0]['date']
        post = {'payload': json.dumps(data), 'day': day}
        plan = self.client.post(reverse('eschool_absence'), post).context['plan']
        self.assertEqual(plan['totals']['days'], 1)
        self.assertEqual(plan['problems'], [])
        before = set(StudentAbsence.objects.values_list('absence_date', flat=True))
        self.client.post(reverse('eschool_absence'), {**post, 'action': 'merge'})
        added = set(StudentAbsence.objects.values_list('absence_date', flat=True)) - before
        self.assertTrue(added <= {date.fromisoformat(day)})

    def test_single_day_read_cannot_be_widened(self):
        data = json.loads(self.payload())
        day = data['day'] = data['classes'][0]['students'][0]['absences'][0]['date']
        context = self.client.post(reverse('eschool_absence'), {'payload': json.dumps(data), 'day': ''}).context
        self.assertEqual(context['only_day'], date.fromisoformat(day))

    def test_class_status_splits_entered_and_missing(self):
        data = json.loads(self.payload())
        day = data['classes'][0]['students'][0]['absences'][0]['date']
        data['classes'].append({'name': 'الثاني الأساسي أ', 'students': []})
        status = self.client.post(reverse('eschool_absence'), {'payload': json.dumps(data), 'day': day}).context['plan']['status']
        self.assertEqual([r['name'] for r in status['entered']], [data['classes'][0]['name']])
        self.assertEqual([r['name'] for r in status['missing']], ['الثاني الأساسي أ'])
        self.assertGreaterEqual(status['absent'], 1)
        teacher = Teacher.objects.create(user=self.make_user('t1', 'teacher'), full_name='المعلم مربي الصف')
        self.cls.guardian = teacher
        self.cls.save()
        status = self.client.post(reverse('eschool_absence'), {'payload': json.dumps(data), 'day': day}).context['plan']['status']
        self.assertEqual(status['entered'][0]['guardian'], 'المعلم مربي الصف')
        self.assertEqual(status['missing'][0]['guardian'], '')

    def test_partial_read_blocks_delete_and_order_and_shows_unread_class(self):
        extra = self.make_student('طالب منقول الى الثالث', '77')
        data = {'mode': 'names', 'classes': [{'name': 'الأول الأساسي أ', 'roster': [
            {'name': self.student.full_name, 'national_id': '1'}]}],
            'failed': [{'name': 'الثالث الأساسي أ', 'whole': True, 'what': 'الصف كاملاً', 'reason': 'خطأ 500'}]}
        post = {'payload': json.dumps(data), 'want': 'names'}
        page = self.client.post(reverse('eschool_names'), post)
        self.assertContains(page, 'الحذف والترتيب متوقفان')
        self.assertNotContains(page, 'name="drop"')
        for action in ({'action': 'delete', 'confirm_delete': '1', 'drop': str(extra.pk)}, {'action': 'order'}):
            self.client.post(reverse('eschool_names'), {**post, **action})
        self.assertTrue(Student.objects.filter(pk=extra.pk).exists())
        full = json.loads(self.payload())
        full['failed'] = data['failed']
        day = full['classes'][0]['students'][0]['absences'][0]['date']
        page = self.client.post(reverse('eschool_absence'), {'payload': json.dumps(full), 'day': day})
        self.assertContains(page, 'تعطلت قراءته')
        self.assertNotIn('الثالث الأساسي أ', [r['name'] for r in page.context['plan']['status']['missing']])

    def test_class_status_survives_after_merge(self):
        data = json.loads(self.payload())
        day = data['classes'][0]['students'][0]['absences'][0]['date']
        post = {'payload': json.dumps(data), 'day': day}
        self.client.post(reverse('eschool_absence'), {**post, 'action': 'merge'})
        status = self.client.post(reverse('eschool_absence'), post).context['plan']['status']
        self.assertEqual(len(status['entered']), 1)

    def test_display_defaults_to_today_even_after_reading_all_days(self):
        data = json.loads(self.payload())
        data['classes'][0]['students'][0]['absences'][0]['date'] = date.today().isoformat()
        context = self.client.post(reverse('eschool_absence'), {'payload': json.dumps(data)}).context
        self.assertEqual(context['only_day'], date.today())
        everything = self.client.post(reverse('eschool_absence'), {'payload': json.dumps(data), 'all': '1'}).context
        self.assertIsNone(everything['only_day'])

    def test_hub_and_sections_render_for_admin(self):
        self.assertContains(self.client.get(reverse('eschool_sync')), reverse('eschool_names'))
        self.assertContains(self.client.get(reverse('eschool_absence')), 'id="eschool-start"')
        names = self.client.get(reverse('eschool_names'))
        self.assertContains(names, 'id="eschool-names"')
        self.assertNotContains(names, 'id="eschool-start"')

    def test_bad_day_never_merges_everything(self):
        count = StudentAbsence.objects.count()
        post = {'payload': self.payload(), 'day': '2999-01-01', 'action': 'merge'}
        self.assertEqual(self.client.post(reverse('eschool_absence'), post).status_code, 302)
        self.assertEqual(StudentAbsence.objects.count(), count)

    def names_payload(self, *roster):
        return json.dumps({'mode': 'names', 'classes': [{
            'name': 'الأول الأساسي أ', 'students': [],
            'roster': [{'name': n, 'national_id': i} for n, i in roster]}]})

    def test_national_id_matches_despite_a_different_name(self):
        data = json.loads(self.payload())
        entry = data['classes'][0]['students'][0]
        entry.update(name='اسم مكتوب خطأ', national_id=self.student.student_id)
        plan = self.client.post(reverse('eschool_absence'), {'all': '1', 'payload': json.dumps(data)}).context['plan']
        self.assertTrue(plan['rows'][0]['students'][0]['matched'])

    def test_after_merge_the_same_read_shows_nothing_new(self):
        self.client.post(reverse('eschool_absence'), {'all': '1', 'payload': self.payload(), 'action': 'merge'})
        response = self.client.post(reverse('eschool_absence'), {'all': '1', 'payload': self.payload()})
        self.assertEqual(response.context['plan']['totals']['new'], 0)
        matched = [s for r in response.context['plan']['rows'] for s in r['students'] if s['matched']]
        self.assertEqual(matched, [])
        response = self.client.post(reverse('eschool_absence'), {'all': '1', 'payload': self.payload(), 'show_all': '1'})
        self.assertTrue(response.context['plan']['rows'])

    def test_name_fixes_apply_only_what_was_chosen_and_reach_zero(self):
        self.student.student_id = '400000001'
        self.student.save()
        payload = self.names_payload(
            ('محمد أيمن نعيم رشايدة', '400000001'), ('طالب جديد', '400000002'))
        url = reverse('eschool_absence')
        names = self.client.post(url, {'payload': payload}).context['names']
        self.assertEqual((len(names['name']), len(names['add']), names['total']), (1, 1, 2))
        self.student.refresh_from_db()
        self.assertEqual(self.student.full_name, 'محمد ايمن نعيم رشايدة')

        names = self.client.post(url, {'payload': payload, 'action': 'apply',
                                       'fix': ['name:400000001']}).context['names']
        self.student.refresh_from_db()
        self.assertEqual(self.student.full_name, 'محمد أيمن نعيم رشايدة')
        self.assertEqual(names['total'], 1)
        self.assertFalse(Student.objects.filter(student_id='400000002').exists())

        names = self.client.post(url, {'payload': payload, 'action': 'apply',
                                       'fix': ['add:400000002']}).context['names']
        self.assertEqual(names['total'], 0)
        added = Student.objects.get(student_id='400000002')
        self.assertEqual(added.student_class, self.cls)
        self.assertTrue(added.user.check_password('000002'))

    def test_wrong_id_is_fixed_without_changing_the_login(self):
        payload = self.names_payload((self.student.full_name, '400000009'))
        username = self.student.user.username
        self.client.post(reverse('eschool_absence'), {'payload': payload, 'action': 'apply',
                                                   'fix': ['id:400000009']})
        self.student.refresh_from_db()
        self.assertEqual((self.student.student_id, self.student.user.username), ('400000009', username))

    def test_platform_only_students_are_listed_never_deleted(self):
        payload = self.names_payload(('طالب آخر تماما', '400000002'))
        names = self.client.post(reverse('eschool_absence'), {'payload': payload}).context['names']
        self.assertEqual([s.pk for s in names['platform_only']], [self.student.pk])
        self.assertTrue(Student.objects.filter(pk=self.student.pk).exists())

    def test_delete_needs_confirmation_and_only_platform_only_students(self):
        extra = self.make_student('طالب زائد هنا', '400000007')
        StudentAbsence.objects.create(student=extra, absence_date=date(2026, 10, 1), created_by=self.admin)
        payload = self.names_payload((self.student.full_name, self.student.student_id))
        url = reverse('eschool_absence')
        names = self.client.post(url, {'payload': payload}).context['names']
        self.assertEqual([(s.pk, s.records) for s in names['platform_only']], [(extra.pk, 1)])
        post = {'payload': payload, 'action': 'delete', 'drop': [str(extra.pk), str(self.student.pk)]}
        self.client.post(url, post)
        self.assertTrue(Student.objects.filter(pk=extra.pk).exists())
        self.client.post(url, {**post, 'confirm_delete': '1'})
        self.assertFalse(Student.objects.filter(pk=extra.pk).exists())
        self.assertFalse(User.objects.filter(pk=extra.user_id).exists())
        self.assertTrue(Student.objects.filter(pk=self.student.pk).exists())

    def test_order_follows_eschool_and_extras_go_last(self):
        second = self.make_student('طالب ثان', '400000002')
        extra = self.make_student('طالب زائد', '400000007')
        Student.objects.filter(pk=extra.pk).update(display_order=1)
        payload = self.names_payload(
            ('طالب ثان', '400000002'), (self.student.full_name, self.student.student_id))
        url = reverse('eschool_absence')
        self.assertTrue(self.client.post(url, {'payload': payload}).context['names']['order']['changed'])
        names = self.client.post(url, {'payload': payload, 'action': 'order'}).context['names']
        self.assertFalse(names['order']['changed'])
        self.assertEqual(list(Student.objects.order_by('display_order').values_list('pk', flat=True)),
                         [second.pk, self.student.pk, extra.pk])

    def test_unknown_student_is_not_imported(self):
        self.client.post(reverse('eschool_absence'), {'all': '1', 'payload': self.payload('طالب آخر'), 'action': 'merge'})
        self.assertEqual(StudentAbsence.objects.count(), 0)

    def test_bad_payload_redirects(self):
        response = self.client.post(reverse('eschool_absence'), {'payload': 'x'})
        self.assertEqual(response.status_code, 302)

    def student_payload(self, **item):
        row = {'name': 'محمد ايمن نعيم رشايدة', 'national_id': '000000001', 'birth_date': '15/03/2015',
               'guardian': 'ايمن رشايدة', 'address': 'يطا'}
        row.update(item)
        return json.dumps({'mode': 'students', 'classes': [{'name': 'الأول الأساسي أ', 'roster': [row]}]})

    def test_student_data_preview_changes_nothing(self):
        self.student.student_id = '000000001'
        self.student.save()
        response = self.client.post(reverse('eschool_students'), {'payload': self.student_payload()})
        self.assertContains(response, 'بيانات ناقصة')
        self.student.refresh_from_db()
        self.assertIsNone(self.student.birth_date)
        self.assertEqual(self.student.parent_name, '')

    def test_student_data_apply_only_chosen(self):
        self.student.student_id = '000000001'
        self.student.save()
        key = f'{self.student.pk}:birth_date'
        self.client.post(reverse('eschool_students'), {'payload': self.student_payload(), 'action': 'apply', 'fix': [key]})
        self.student.refresh_from_db()
        self.assertEqual(self.student.birth_date, date(2015, 3, 15))
        self.assertEqual(self.student.parent_name, '')

    def test_student_data_never_overwrites_without_choice(self):
        self.student.student_id = '000000001'
        self.student.birth_date = date(2014, 1, 1)
        self.student.save()
        response = self.client.post(reverse('eschool_students'), {'payload': self.student_payload()})
        self.assertContains(response, 'تختلف عمّا في المنصة')
        self.client.post(reverse('eschool_students'), {'payload': self.student_payload(), 'action': 'apply', 'fix': []})
        self.student.refresh_from_db()
        self.assertEqual(self.student.birth_date, date(2014, 1, 1))

    def test_birth_date_formats(self):
        from .eschool_sync import parse_birth_date
        self.assertEqual(parse_birth_date('2015-03-15'), date(2015, 3, 15))
        self.assertEqual(parse_birth_date('١٥/٠٣/٢٠١٥'), date(2015, 3, 15))
        self.assertIsNone(parse_birth_date('31/02/2015'))
        self.assertIsNone(parse_birth_date('غير معروف'))

    def test_only_admin(self):
        self.client.force_login(self.make_user('t', 'teacher'))
        for name in ('eschool_sync', 'eschool_absence', 'eschool_names', 'eschool_students', 'eschool_extension_download'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_download_has_extension_files(self):
        response = self.client.get(reverse('eschool_extension_download'))
        names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
        self.assertIn('schoolhh-eschool-sync/manifest.json', names)
        self.assertEqual(len(names), 3)


class BirthPlaceSyncTests(TestCase):
    def test_birth_place_from_eschool_fills_results_sheet(self):
        from django.contrib.auth.models import User
        from .models import Class, Profile, ResultsSheet, Student
        admin = User.objects.create_user('bp_admin')
        Profile.objects.update_or_create(user=admin, defaults={'role': 'admin'})
        self.client.force_login(admin)
        cls = Class.objects.create(name='1أ')
        u = User.objects.create_user('bp_st')
        st = Student.objects.create(user=u, student_id='000000009', full_name='طالب', student_class=cls)
        payload = json.dumps({'mode': 'students', 'classes': [{'name': 'الأول الأساسي أ', 'roster': [
            {'name': 'طالب', 'national_id': '000000009', 'birth_place': 'يطا', 'address': 'الكرمل'}]}]})
        self.client.post(reverse('eschool_students'), {'payload': payload, 'action': 'apply',
                                                       'fix': [f'{st.pk}:birth_place', f'{st.pk}:address']})
        st.refresh_from_db()
        self.assertEqual((st.birth_place, st.address), ('يطا', 'الكرمل'))
        from .models import StudentMark
        StudentMark.objects.create(student=st, school_year='2026-2027', semester=1, subject='الرياضيات', exam_type='يومي أول', mark=5)
        self.client.get(reverse('results_sheet', args=[cls.pk]))
        self.assertEqual(ResultsSheet.objects.get().data['rows'][0]['birth_place'], 'يطا')
