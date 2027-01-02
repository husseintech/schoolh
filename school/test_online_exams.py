import json
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import online_exams
from .models import Class, Profile, Student, Subject, Teacher
from .online_exam_models import OnlineExam, OnlineExamAttempt

QUESTIONS = [
    {'kind': 'choice', 'text': 'عاصمة فلسطين؟', 'options': ['يافا', '', 'القدس', 'حيفا'], 'correct': 2, 'points': '4', 'seconds': 30},
    {'kind': 'truefalse', 'text': 'الشمس نجم', 'options': [], 'correct': 0, 'points': '2', 'seconds': 20},
    {'kind': 'match', 'text': '', 'options': [['5', 'خمسة'], ['6', 'ستة'], ['7', 'سبعة']], 'points': '3', 'seconds': 60},
    {'kind': 'term', 'text': 'تحوّل الماء إلى بخار', 'options': ['التجمد', 'التبخر'], 'correct': 1, 'points': '1.5', 'seconds': 40},
]


def person(name, role):
    user = User.objects.create_user(name)
    Profile.objects.update_or_create(user=user, defaults={'role': role})
    return user


class OnlineExamTests(TestCase):
    def setUp(self):
        self.a, self.b, self.c = (Class.objects.create(name=n) for n in ('5أ', '5ب', '6أ'))
        self.subject = Subject.objects.create(name='علوم')
        self.admin = person('oe_admin', 'admin')
        self.teacher, self.other = (Teacher.objects.create(user=person(n, 'teacher'), full_name=n) for n in ('t1', 't2'))
        self.teacher.classes.set([self.a, self.b])
        self.teacher.subjects.add(self.subject)
        self.s1, self.s2, self.s3 = (
            Student.objects.create(user=person(f's{i}', 'student'), student_id=str(i), full_name=name, student_class=k, display_order=o)
            for i, name, k, o in ((1, 'أحمد', self.a, 2), (2, 'زيد', self.a, 1), (3, 'خالد', self.c, 1)))
        self.now = timezone.now()

    def payload(self, **extra):
        start = timezone.localtime(self.now).replace(hour=0, minute=0)
        return {'publish': True, 'title': 'الوحدة الأولى', 'subject': self.subject.pk, 'classes': [str(self.a.pk), str(self.b.pk)],
                'date': start.strftime('%Y-%m-%d'), 'open_time': '00:00', 'close_time': '23:59', 'questions': QUESTIONS, **extra}

    def save(self, url=None, **extra):
        return self.client.post(url or reverse('etest_new'), json.dumps(self.payload(**extra)), content_type='application/json')

    def make(self):
        self.client.force_login(self.teacher.user)
        self.assertEqual(self.save().status_code, 200)
        exam = OnlineExam.objects.get()
        OnlineExam.objects.filter(pk=exam.pk).update(opens_at=self.now - timedelta(minutes=5), closes_at=self.now + timedelta(hours=1))
        return OnlineExam.objects.get()

    def step(self, exam, at=0, **body):
        with patch.object(online_exams.timezone, 'now', return_value=self.now + timedelta(seconds=at)):
            return self.client.post(reverse('etest_step', args=[exam.pk]), json.dumps(body), content_type='application/json')

    def right_match(self, exam, student):
        attempt = OnlineExamAttempt.objects.get(exam=exam, student=student)
        order = online_exams.right_order(attempt, exam.questions.get(kind='match'))
        return [order.index(i) for i in range(3)]

    def test_save_keeps_correct_option_after_blank_removed(self):
        exam = self.make()
        q = exam.questions.first()
        self.assertEqual((q.options, q.correct), (['يافا', 'القدس', 'حيفا'], 1))
        self.assertEqual(set(exam.classes.all()), {self.a, self.b})
        self.assertEqual(exam.teacher, self.teacher)

    def test_publish_validates_but_draft_does_not(self):
        self.client.force_login(self.teacher.user)
        broken = [QUESTIONS[0], {**QUESTIONS[1], 'correct': None}]
        response = self.save(questions=broken)
        self.assertEqual((response.status_code, response.json()['question']), (400, 1))
        self.assertFalse(OnlineExam.objects.exists())
        for bad in ({'classes': [self.c.pk]}, {'classes': []}, {'close_time': '00:00'}, {'questions': []}, {'date': '2026-99-99'}):
            self.assertEqual(self.save(**bad).status_code, 400, bad)
        self.assertEqual(self.save(publish=False, questions=broken).status_code, 200)
        self.client.force_login(self.s1.user)
        self.assertNotContains(self.client.get(reverse('etest_home')), 'الوحدة الأولى')

    def test_full_exam_scores_and_results(self):
        exam = self.make()
        self.client.force_login(self.s1.user)
        self.assertContains(self.client.get(reverse('etest_home')), 'ادخل الاختبار')
        self.assertContains(self.client.get(reverse('dashboard')), 'متاح الآن')
        self.assertContains(self.client.get(reverse('etest_take', args=[exam.pk])), 'ابدأ الاختبار')
        self.assertFalse(OnlineExamAttempt.objects.exists())                    # فتح المقدمة لا يبدأ الوقت
        q = self.step(exam).json()['question']
        self.assertNotIn('correct', json.dumps(q))
        self.assertEqual((q['number'], q['left']), (1, 30))
        q = self.step(exam, 10, question=q['id'], value=1, final=True).json()['question']
        q = self.step(exam, 15, question=q['id'], value=1, final=True).json()['question']     # خطأ
        self.assertEqual(set(q['right_items']), {'خمسة', 'ستة', 'سبعة'})
        value = self.right_match(exam, self.s1)
        value[2] = None                                                         # وصل اثنين من ثلاثة
        q = self.step(exam, 20, question=q['id'], value=value, final=True).json()['question']
        done = self.step(exam, 25, question=q['id'], value=1, final=True).json()
        self.assertEqual((done['score'], done['total']), ('7.5', '10.5'))
        self.assertTrue(self.step(exam, 30).json()['done'])                     # لا يعيد الحل
        self.client.force_login(self.teacher.user)
        page = self.client.get(reverse('etest_results', args=[exam.pk]))
        html = page.content.decode()
        self.assertLess(html.index('زيد'), html.index('أحمد'))                  # ترتيب المنصة لا الأبجدية
        self.assertContains(page, '7.5')
        attempt = exam.attempts.get()
        self.assertContains(page, reverse('etest_answers', args=[exam.pk, attempt.pk]))
        self.assertContains(self.client.get(reverse('etest_answers', args=[exam.pk, attempt.pk])), 'إجابة الطالب')
        from openpyxl import load_workbook
        book = load_workbook(BytesIO(self.client.get(reverse('etest_export', args=[exam.pk])).content))
        self.assertEqual(book.sheetnames, ['5أ', '5ب'])
        self.assertEqual([c.value for c in book['5أ'][4]], [2, 'أحمد', 7.5, 'أنهى'])

    def test_timeout_gives_zero_and_moves_on(self):
        exam = self.make()
        self.client.force_login(self.s1.user)
        first = self.step(exam).json()['question']
        second = self.step(exam, 300, question=first['id'], value=1, final=True).json()['question']   # وصلت متأخرة
        self.assertEqual((second['number'], second['left']), (2, 20))
        attempt = exam.attempts.get()
        self.assertEqual(attempt.answers[str(first['id'])], {'v': None, 'p': '0', 's': 'timeout'})
        # اختيار حُفظ قبل انتهاء الوقت يُحتسب ولو لم يضغط «التالي»
        self.assertTrue(self.step(exam, 310, question=second['id'], value=0).json()['saved'])
        third = self.step(exam, 400).json()['question']
        self.assertEqual(third['number'], 3)
        self.assertEqual(exam.attempts.get().answers[str(second['id'])]['p'], '2.00')
        # إجابة مكررة لسؤال مضى لا تغيّر شيئاً
        again = self.step(exam, 401, question=first['id'], value=1, final=True).json()['question']
        self.assertEqual(again['id'], third['id'])

    def test_abandoned_attempt_is_closed(self):
        exam = self.make()
        self.client.force_login(self.s1.user)
        q = self.step(exam).json()['question']
        self.step(exam, 5, question=q['id'], value=1, final=True)
        OnlineExam.objects.update(opens_at=self.now - timedelta(days=2), closes_at=self.now - timedelta(days=1))
        self.client.force_login(self.teacher.user)
        self.client.get(reverse('etest_results', args=[exam.pk]))
        attempt = exam.attempts.get()
        self.assertIsNotNone(attempt.finished_at)
        self.assertEqual(attempt.score, 4)

    def test_only_target_classes_and_open_time(self):
        exam = self.make()
        self.client.force_login(self.s3.user)
        self.assertNotContains(self.client.get(reverse('etest_home')), 'الوحدة الأولى')
        self.assertEqual(self.client.get(reverse('etest_take', args=[exam.pk])).status_code, 404)
        self.assertEqual(self.step(exam).status_code, 404)
        self.client.force_login(self.s1.user)
        for opens, closes in ((1, 2), (-2, -1)):
            OnlineExam.objects.update(opens_at=self.now + timedelta(hours=opens), closes_at=self.now + timedelta(hours=closes))
            self.assertEqual(self.step(exam).status_code, 403)
            self.assertEqual(self.client.get(reverse('etest_take', args=[exam.pk])).status_code, 302)
        self.assertFalse(OnlineExamAttempt.objects.exists())

    def test_teacher_cannot_touch_others_exam(self):
        exam = self.make()
        attempt = OnlineExamAttempt.objects.create(exam=exam, student=self.s1)
        for user, code in ((self.other.user, 404), (self.s1.user, 302), (self.admin, 200)):
            self.client.force_login(user)
            for url in (reverse('etest_edit', args=[exam.pk]), reverse('etest_results', args=[exam.pk]),
                        reverse('etest_answers', args=[exam.pk, attempt.pk]), reverse('etest_export', args=[exam.pk])):
                self.assertEqual(self.client.get(url).status_code, code, url)
            if code != 200:
                for url in (reverse('etest_delete', args=[exam.pk]), reverse('etest_reset', args=[exam.pk, attempt.pk])):
                    self.assertEqual(self.client.post(url).status_code, code)
        self.assertTrue(OnlineExamAttempt.objects.filter(pk=attempt.pk).exists())
        self.client.post(reverse('etest_reset', args=[exam.pk, attempt.pk]))
        self.assertFalse(OnlineExamAttempt.objects.exists())

    def test_fixing_key_after_start_regrades_without_changing_text(self):
        exam = self.make()
        self.client.force_login(self.s1.user)
        q = self.step(exam).json()['question']
        for i in range(4):
            body = self.step(exam, i + 1, question=q['id'], value=0 if i == 0 else None, final=True).json()
            q = body.get('question')
        self.assertEqual(body['score'], '0')
        self.client.force_login(self.teacher.user)
        sent = [{'id': str(x.pk), 'text': 'تغيير', 'correct': 0 if i == 0 else x.correct, 'points': '5' if i == 0 else str(x.points)}
                for i, x in enumerate(exam.questions.all())]
        self.assertEqual(self.save(reverse('etest_edit', args=[exam.pk]), questions=sent, publish=False).status_code, 200)
        exam.refresh_from_db()
        self.assertTrue(exam.is_published)
        self.assertEqual(exam.questions.first().text, 'عاصمة فلسطين؟')
        self.assertEqual(exam.attempts.get().score, 5)

    def test_preview_shows_student_screen_and_saves_nothing(self):
        exam = self.make()
        OnlineExam.objects.update(is_published=False, closes_at=self.now - timedelta(days=3))      # مسودة وقديم: تُعاين
        url, step = reverse('etest_preview', args=[exam.pk]), reverse('etest_preview_step', args=[exam.pk])
        def send(**body):
            return self.client.post(step, json.dumps(body), content_type='application/json').json()
        self.assertContains(self.client.get(url), 'لا تُحفظ أي نتيجة')
        q = send()['question']
        self.assertNotIn('correct', json.dumps(q))
        q = send(question=q['id'], value=1, final=True)['question']
        self.assertEqual(q['number'], 2)
        q = send(goto=3)['question']
        self.assertEqual((q['number'], q['kind']), (4, 'term'))
        done = send(question=q['id'], value=1, final=True)
        self.assertEqual((done['score'], done['total']), ('5.5', '10.5'))
        self.assertEqual(send(goto=0)['question']['value'], 1)
        self.assertFalse(OnlineExamAttempt.objects.exists())
        for user, code in ((self.other.user, 404), (self.s1.user, 302)):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, code)
            self.assertEqual(self.client.post(step, '{}', content_type='application/json').status_code, code)
        self.assertEqual(self.save(publish=False, preview=True).status_code, 302)                  # الطالب لا يحفظ
        self.client.force_login(self.teacher.user)
        new = self.save(publish=False, preview=True).json()['url']
        self.assertEqual(new, reverse('etest_preview', args=[OnlineExam.objects.latest('id').pk]))

    def test_popup_on_student_pages(self):
        exam = self.make()
        pages = [reverse('dashboard'), reverse('home')]
        def check(user, *texts):
            self.client.force_login(user)
            for url in pages:
                page = self.client.get(url)
                self.assertEqual('id="examPopup"' in page.content.decode(), bool(texts), (user, url))
                for text in texts:
                    self.assertContains(page, text)
        link = f'href="{reverse("etest_take", args=[exam.pk])}"'
        check(self.s1.user, 'الوحدة الأولى', link)
        for other in (self.s3.user, self.teacher.user, self.admin):
            check(other)
        OnlineExam.objects.update(opens_at=self.now + timedelta(minutes=10))
        check(self.s1.user, 'data-wait="', 'الساعة')
        self.assertNotContains(self.client.get(pages[0]), link)
        for change in ({'opens_at': self.now + timedelta(days=3), 'closes_at': self.now + timedelta(days=4)},
                       {'opens_at': self.now - timedelta(days=2), 'closes_at': self.now - timedelta(days=1)}):
            OnlineExam.objects.update(**change)
            check(self.s1.user)
        OnlineExam.objects.update(opens_at=self.now - timedelta(hours=1), closes_at=self.now + timedelta(hours=1))
        attempt = OnlineExamAttempt.objects.create(exam=exam, student=self.s1)
        check(self.s1.user, 'أكمل الاختبار')
        attempt.finished_at = self.now
        attempt.save()
        check(self.s1.user)

    def test_teacher_form_lists_only_own_name_classes_subjects(self):
        other = Subject.objects.create(name='تاريخ')
        self.client.force_login(self.teacher.user)
        page = self.client.get(reverse('etest_new'))
        self.assertEqual(set(page.context['classes']), {self.a, self.b})
        self.assertEqual(list(page.context['subjects']), [self.subject])
        self.assertEqual(page.context['me'], self.teacher)
        self.assertIsNone(page.context['teachers'])
        self.assertEqual(self.save(subject=other.pk).status_code, 400)
