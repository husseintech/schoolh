import io
import json
import zipfile
from xml.dom import minidom

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .exam_docx import math_to_omml
from .exam_richtext import sanitize_html
from .models import Class, ExamPaper, Subject, Teacher, Profile

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhWMJbwAAAABJRU5ErkJggg=="


class ExamWriterTests(TestCase):
    def setUp(self):
        self.admin = self._user("boss", "admin")
        self.user = self._user("t1", "teacher")
        self.other = self._user("t2", "teacher")
        self.teacher = Teacher.objects.create(user=self.user, full_name="معلم أول")
        self.teacher2 = Teacher.objects.create(user=self.other, full_name="معلم ثان")
        self.klass = Class.objects.create(name="السابع أ")
        self.subject = Subject.objects.create(name="الرياضيات")
        self.teacher.classes.add(self.klass)
        self.teacher.subjects.add(self.subject)

    def _user(self, name, role):
        user = User.objects.create_user(name, password="x-Test-12345")
        Profile.objects.update_or_create(user=user, defaults={"role": role})
        return User.objects.get(pk=user.pk)

    def payload(self, questions, **extra):
        data = {"exam_name": "اختبار", "subject_id": self.subject.pk, "class_ids": [self.klass.pk], "duration": "40",
                "questions_json": json.dumps(questions)}
        data.update(extra)
        return data

    def save(self, questions, **extra):
        return self.client.post(reverse("exam_writer"), self.payload(questions, **extra), HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    def rich(self):
        return [
            {"type": "عنوان قسم", "html": "<p>القسم الأول</p>", "number": ""},
            {"type": "مقالي", "number": "1", "marks": 5, "lines": 2, "page_break": True,
             "html": '<p style="text-align: center"><strong>احسب</strong> <span data-math="\\كسر{1}{2} + س^2" data-mdir="rtl" data-digits="ar">x</span></p><table border="1"><tbody><tr><td>أ</td></tr></tbody></table><img src="%s" width="100">' % PNG,
             "images": [{"src": PNG, "width": 30, "x": 5, "y": 6}], "table": [["1", "2"]]},
            {"type": "اختيار من متعدد", "number": "2", "html": "<p>اختر</p>", "choices": ["$س^2$", "ب", "ج", "د"]},
            {"type": "صح وخطأ", "number": "3", "html": "<p>ضع</p>", "left": "عبارة\nثانية"},
            {"type": "توصيل", "number": "4", "html": "<p>صل</p>", "left": "a\nb", "right": "c\nd"},
        ]

    def test_save_keeps_rich_content_and_existing_features(self):
        self.client.force_login(self.user)
        response = self.save(self.rich())
        self.assertTrue(response.json()["ok"], response.content)
        paper = ExamPaper.objects.get()
        question = paper.questions[1]
        self.assertIn("data-math", question["html"])
        self.assertIn("<table", question["html"])
        self.assertIn("data:image/png", question["html"])
        self.assertEqual(question["images"][0]["x"], 5)
        self.assertEqual(question["table"], [["1", "2"]])
        self.assertTrue(question["page_break"])
        self.assertIn("احسب", question["text"])
        again = self.save(self.rich(), paper_id=str(paper.pk))
        self.assertTrue(again.json()["ok"])
        self.assertEqual(ExamPaper.objects.count(), 1)

    def test_errors_return_json_without_saving(self):
        self.client.force_login(self.user)
        response = self.save([{"type": "مقالي", "number": ""}])
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        self.assertEqual(ExamPaper.objects.count(), 0)

    def test_html_is_sanitised(self):
        dirty = '<p onclick="x()">a<script>alert(1)</script><img src="https://evil/x.png" onerror="y()"><a href="javascript:z()">l</a><span style="background-image:url(http://e)">s</span></p>'
        clean = sanitize_html(dirty)
        for bad in ("onclick", "script", "evil", "onerror", "javascript", "url("):
            self.assertNotIn(bad, clean)

    def test_legacy_paper_opens_prints_and_exports(self):
        paper = ExamPaper.objects.create(teacher=self.teacher, exam_name="قديم", subject=self.subject,
                                         questions=[{"type": "مقالي", "text": "سطر <b>\nثان", "marks": 2, "lines": 3, "number": "1", "image": PNG}])
        self.client.force_login(self.user)
        page = self.client.get(reverse("exam_writer") + "?edit=%d" % paper.pk)
        self.assertEqual(page.context["editor_data"]["questions"][0]["html"], "<p>سطر &lt;b&gt;<br>ثان</p>")
        self.assertEqual(self.client.get(reverse("exam_paper_print", args=[paper.pk])).status_code, 200)

    def test_word_export_is_valid_docx(self):
        self.client.force_login(self.user)
        self.save(self.rich())
        response = self.client.get(reverse("exam_paper_print", args=[ExamPaper.objects.get().pk]) + "?format=word")
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        for name in archive.namelist():
            if name.endswith((".xml", ".rels")):
                minidom.parseString(archive.read(name))
        document = archive.read("word/document.xml").decode()
        self.assertIn("<m:f>", document)
        self.assertIn("r:embed", document)

    def test_math_parser_survives_bad_input(self):
        for source in ["", "^", "_{", "\\frac{", "{" * 500, "\\مصفوفة{^2 & }", "x^^2", "}", "\\", "\\sqrt["]:
            minidom.parseString('<r xmlns:m="m" xmlns:w="w">%s</r>' % math_to_omml(source))

    def test_other_teacher_cannot_copy_or_read(self):
        paper = ExamPaper.objects.create(teacher=self.teacher, exam_name="خاص", subject=self.subject, questions=[{"type": "مقالي", "text": "سري", "number": "1"}])
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse("exam_paper_duplicate", args=[paper.pk])).status_code, 403)
        items = self.client.get(reverse("exam_question_bank") + "?teacher_id=%d" % self.teacher.pk).json()["items"]
        self.assertEqual(items, [])
        self.assertEqual(self.client.get(reverse("exam_question_bank") + "?paper=%d&index=0" % paper.pk).status_code, 404)

    def test_duplicate_and_bank(self):
        self.client.force_login(self.user)
        self.save(self.rich())
        paper = ExamPaper.objects.get()
        self.client.post(reverse("exam_paper_duplicate", args=[paper.pk]))
        self.assertEqual(ExamPaper.objects.count(), 2)
        copy = ExamPaper.objects.exclude(pk=paper.pk).get()
        self.assertEqual(list(copy.classes.all()), [self.klass])
        bank = self.client.get(reverse("exam_question_bank")).json()
        self.assertEqual(len(bank["items"]), 10)
        one = self.client.get(reverse("exam_question_bank") + "?paper=%d&index=1" % paper.pk).json()
        self.assertIn("data-math", one["question"]["html"])
