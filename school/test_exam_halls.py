from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .exam_halls import class_label, class_section, exchange_count, split_pair
from .models import Class, Profile, Student


class ExamHallAlgorithmTests(SimpleTestCase):
    def test_exchange_matches_the_approved_term_one_halls(self):
        self.assertEqual([exchange_count(38, 40), exchange_count(39, 37), exchange_count(37, 40)], [19, 19, 19])

    def test_small_class_is_not_emptied_from_its_own_room(self):
        self.assertEqual([exchange_count(20, 40), exchange_count(5, 40), exchange_count(1, 1)], [10, 3, 0])

    def test_every_student_is_placed_once_and_room_sizes_are_kept(self):
        for a in range(1, 46):
            for b in range(1, 46):
                first, second = [f'أ{i}' for i in range(a)], [f'ب{i}' for i in range(b)]
                (a1, b1), (a2, b2) = split_pair(first, second)
                self.assertEqual(sorted(a1 + a2), sorted(first))
                self.assertEqual(sorted(b1 + b2), sorted(second))
                self.assertEqual((len(a1 + b1), len(a2 + b2)), (a, b))
                self.assertEqual(len(a2), len(b1))

    def test_brothers_do_not_share_a_table(self):
        first = ['مجاهد نضال تيم شريتح', 'سامي حماد محمد حرب', 'طالب علي حسن مر', 'رامي عمر زيد بحيص']
        second = ['كنان وليد سعد رشيد', 'يزن فادي عمر هدار', 'جاد نضال تيم شريتح', 'ليث خالد نور بصل']
        (a1, b1), _ = split_pair(first, second)
        self.assertNotIn(('مجاهد نضال تيم شريتح', 'جاد نضال تيم شريتح'), list(zip(a1, b1)))
        self.assertIn('جاد نضال تيم شريتح', b1)

    def test_labels(self):
        self.assertEqual(class_section('5أ'), 'أ')
        self.assertEqual(class_section('تمهيدي'), '')
        self.assertEqual(class_label(Class(name='6ج')), 'السادس ج')
        self.assertEqual(class_label(Class(name='الخامس ب')), 'الخامس ب')
        self.assertEqual(class_label(Class(name='تمهيدي')), 'تمهيدي')


class ExamHallViewTests(TestCase):
    def setUp(self):
        self.url = reverse('exam_halls')
        self.a, self.b = Class.objects.create(name='5أ'), Class.objects.create(name='6أ')
        for school_class, count in ((self.a, 5), (self.b, 6)):
            for i in range(count):
                sid = f'{school_class.pk}{i:03d}'
                user = User.objects.create_user(f's{sid}', password='x-Test-12345')
                Student.objects.create(user=user, student_id=sid, full_name=f'طالب {school_class.name} {i}', student_class=school_class, display_order=i + 1)

    def _login(self, role):
        user = User.objects.create_user(role, password='x-Test-12345')
        Profile.objects.update_or_create(user=user, defaults={'role': role})
        self.client.force_login(User.objects.get(pk=user.pk))

    def _params(self, **extra):
        return {'print': '1', 'first': [self.a.pk], 'second': [self.b.pk],
                'subject': ['عربي', 'دين'], 'date': ['2027-01-03', '2026-12-28'], **extra}

    def test_only_admin_can_open_and_sees_the_button(self):
        for role in ('student', 'teacher'):
            self._login(role)
            self.assertEqual(self.client.get(self.url, self._params()).status_code, 302)
        self._login('admin')
        self.assertContains(self.client.get(reverse('student_list')), self.url)
        self.assertContains(self.client.get(self.url), 'تقسيم قاعات الامتحانات')

    def test_print_lists_each_student_once_first_grade_above_second_and_changes_nothing(self):
        self._login('admin')
        before = list(Student.objects.order_by('pk').values_list('pk', 'student_class_id', 'full_name', 'display_order'))
        response = self.client.get(self.url, self._params())
        for _, _, name, _ in before:
            self.assertContains(response, f'>{name}</td>', count=1)
        for hall in response.context['halls']:
            self.assertEqual([s['label'] for s in hall['sections']], ['الخامس أ', 'السادس أ'])
        self.assertEqual([(e['subject'], e['weekday'], e['date']) for e in response.context['exams']],
                         [('دين', 'الاثنين', '28 / 12'), ('عربي', 'الأحد', '3 / 1')])
        self.assertEqual(before, list(Student.objects.order_by('pk').values_list('pk', 'student_class_id', 'full_name', 'display_order')))

    def test_any_two_classes_can_be_paired(self):
        self._login('admin')
        pks = []
        for name in ('8أ', '8ب', '8ج', '7أ', '9أ', 'توجيهي'):
            school_class = Class.objects.create(name=name)
            pks.append(school_class.pk)
            for i in range(4):
                sid = f'{school_class.pk}{i:03d}'
                user = User.objects.create_user(f's{sid}', password='x-Test-12345')
                Student.objects.create(user=user, student_id=sid, full_name=f'طالب {name} {i}', student_class=school_class)
        response = self.client.get(self.url, self._params(
            first=[pks[0], pks[1], pks[2]], second=[pks[3], pks[4], pks[5]], subject=['', 'عربي'], date=['2026-12-28', '2027-01-03']))
        self.assertEqual([hall['title'] for hall in response.context['halls']],
                         ['الثامن أ', 'السابع أ', 'الثامن ب', 'التاسع أ', 'الثامن ج', 'توجيهي'])
        self.assertEqual([(e['subject'], e['date']) for e in response.context['exams']], [('', '28 / 12'), ('عربي', '3 / 1')])

    def test_invalid_input_returns_to_the_form(self):
        self._login('admin')
        for bad in ({'second': [self.a.pk]}, {'first': ['x']}, {'date': ['bad', '']}, {'subject': ['', ''], 'date': ['', '']},
                    {'first': [self.a.pk, self.a.pk], 'second': [self.b.pk, self.b.pk]}):
            response = self.client.get(self.url, self._params(**bad))
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, 'school/exam_halls.html')
