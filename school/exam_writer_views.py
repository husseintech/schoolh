import json
import os
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import escape

from .exam_docx import build_exam_docx
from .exam_richtext import MAX_HTML, plain_text, sanitize_html, text_to_html
from .models import Class, ExamFont, ExamPaper, SchoolInfo, Subject, Teacher, TeacherScheduleEntry, has_perm


def _role(user):
    return getattr(getattr(user, "profile", None), "role", None)


def _teacher_classes(teacher):
    """Classes assigned directly to the teacher or present in their saved timetable."""
    direct_ids = set(teacher.classes.values_list("id", flat=True))
    scheduled_ids = set(
        TeacherScheduleEntry.objects.filter(
            teacher=teacher, student_class__isnull=False
        ).values_list("student_class_id", flat=True)
    )
    return Class.objects.filter(id__in=direct_ids | scheduled_ids).order_by("name")


def _teacher_subjects(teacher):
    direct_ids = set(teacher.subjects.values_list("id", flat=True))
    scheduled_ids = set(
        TeacherScheduleEntry.objects.filter(
            teacher=teacher, subject__isnull=False
        ).values_list("subject_id", flat=True)
    )
    return Subject.objects.filter(id__in=direct_ids | scheduled_ids).order_by("name")


NO_NUMBER_TYPES = ("عنوان قسم", "تعليمات")


def _is_ajax(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest"


def _fail(request, text, status=400):
    """Report a save problem without losing what the teacher typed (AJAX keeps the page)."""
    if _is_ajax(request):
        return JsonResponse({"ok": False, "error": text}, status=status)
    messages.error(request, text)
    return redirect("exam_writer")


def _question_html(question):
    if "html" in question:
        return sanitize_html(question.get("html"))
    return text_to_html(question.get("text"))


def _paper_data(paper, school_info):
    """Everything the shared renderer (browser) and the Word builder need."""
    questions = []
    for index, question in enumerate(paper.questions or [], 1):
        if not isinstance(question, dict):
            continue
        item = dict(question)
        item["number"] = item.get("number") or item.get("display_number") or ("" if item.get("type") in NO_NUMBER_TYPES else str(index))
        item["html"] = _question_html(question)
        questions.append(item)
    logo = ""
    if school_info:
        logo = str(school_info.ministry_logo or school_info.school_logo or "")
    return {
        "title": paper.exam_name,
        "subject": paper.subject.name,
        "classes": "، ".join(c.name for c in paper.classes.all()),
        "duration": paper.duration_minutes,
        "teacher": paper.teacher.full_name,
        "school": (school_info.name_ar if school_info else "") or "اسم المدرسة",
        "logo": logo,
        "direction": paper.exam_direction,
        "font": paper.font_name,
        "fontSize": paper.font_size,
        "header": {
            "size": paper.header_font_size, "weight": paper.header_font_weight, "family": paper.header_font_family,
            "align": paper.header_text_align, "line": paper.header_line_height, "letter": paper.header_letter_spacing,
            "padding": paper.header_padding, "left": paper.header_left_offset, "right": paper.header_right_offset,
        },
        "questions": questions,
    }


def _may_open(user, paper):
    return _role(user) == "admin" or (_role(user) == "teacher" and paper.teacher.user_id == user.id)


def _teacher_for_request(request):
    if _role(request.user) == "teacher":
        return Teacher.objects.filter(user=request.user).first()
    teacher_id = request.POST.get("teacher_id") or request.GET.get("teacher_id")
    if teacher_id and str(teacher_id).isdigit():
        return Teacher.objects.filter(pk=int(teacher_id)).first()
    return None


@login_required
def exam_writer(request):
    role = _role(request.user)
    if role not in ("admin", "teacher"):
        messages.error(request, "أداة كتابة الاختبارات متاحة للمعلمين والإدارة فقط.")
        return redirect("dashboard")

    if not has_perm(request.user, "exam_writer", "view"):
        messages.error(request, "ليس لديك صلاحية للوصول إلى أداة كتابة الاختبارات.")
        return redirect("dashboard")

    teacher = _teacher_for_request(request)
    if role == "teacher" and teacher is None:
        messages.error(request, "لا يوجد ملف معلم مرتبط بحسابك. يرجى مراجعة الإدارة.")
        return redirect("dashboard")

    teachers = Teacher.objects.order_by("full_name") if role == "admin" else []
    exam_fonts = ExamFont.objects.all()
    selected_classes = _teacher_classes(teacher) if teacher else Class.objects.none()
    selected_subjects = _teacher_subjects(teacher) if teacher else Subject.objects.none()
    school_info = SchoolInfo.objects.first()

    if request.method == "POST":
        requested_paper_id = request.POST.get("paper_id", "")
        required_action = "edit" if requested_paper_id.isdigit() else "add"
        if not has_perm(request.user, "exam_writer", required_action):
            return _fail(request, "ليس لديك صلاحية لحفظ أو تعديل الاختبارات.", 403)
        if role == "admin":
            teacher_id = request.POST.get("teacher_id", "")
            teacher = Teacher.objects.filter(pk=teacher_id).first() if teacher_id.isdigit() else None
            if not teacher:
                return _fail(request, "اختر المعلم الذي سيُنسب إليه الاختبار.")
            selected_classes = _teacher_classes(teacher)
            selected_subjects = _teacher_subjects(teacher)

        title = request.POST.get("exam_name", "").strip()
        subject_id = request.POST.get("subject_id", "")
        exam_type = request.POST.get("exam_type", "").strip()[:100]
        exam_direction = request.POST.get("exam_direction", "rtl")
        if exam_direction not in ("rtl", "ltr"):
            exam_direction = "rtl"
        if exam_type == "اختبار مخصص":
            exam_type = request.POST.get("exam_type_custom", "").strip()[:100] or "اختبار مخصص"
        duration_raw = request.POST.get("duration", "40")
        font_name = request.POST.get("font_name", "Traditional Arabic")[:80]
        font_size_raw = request.POST.get("font_size", "16")
        header_font_size_raw = request.POST.get("header_font_size", "9")
        header_font_weight_raw = request.POST.get("header_font_weight", "400")
        header_font_family = request.POST.get("header_font_family", "Traditional Arabic")[:80]
        header_text_align = request.POST.get("header_text_align", "center")
        header_line_height_raw = request.POST.get("header_line_height", "1.3")
        header_letter_spacing_raw = request.POST.get("header_letter_spacing", "0")
        header_padding_raw = request.POST.get("header_padding", "0")
        header_left_offset_raw = request.POST.get("header_left_offset", "0")
        header_right_offset_raw = request.POST.get("header_right_offset", "0")
        class_ids = request.POST.getlist("class_ids")
        questions_raw = request.POST.get("questions_json", "[]")

        try:
            duration = int(duration_raw)
            font_size = int(font_size_raw)
            questions = json.loads(questions_raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            return _fail(request, "تعذر قراءة بعض بيانات الاختبار. راجع المدة والأسئلة ثم حاول مجددًا.")

        # Parse optional typography settings defensively; malformed values must not
        # turn a normal save into a server error.
        try:
            header_font_size = float(header_font_size_raw)
        except (TypeError, ValueError):
            header_font_size = 9
        try:
            header_font_weight = int(header_font_weight_raw)
        except (TypeError, ValueError):
            header_font_weight = 400
        try:
            header_line_height = float(header_line_height_raw)
        except (TypeError, ValueError):
            header_line_height = 1.3
        try:
            header_letter_spacing = float(header_letter_spacing_raw)
        except (TypeError, ValueError):
            header_letter_spacing = 0
        try:
            header_padding = float(header_padding_raw)
        except (TypeError, ValueError):
            header_padding = 0

        valid_class_ids = set(selected_classes.filter(pk__in=class_ids).values_list("id", flat=True))
        subject = selected_subjects.filter(pk=subject_id).first()
        if not title or not subject or not valid_class_ids or duration < 1 or duration > 600:
            return _fail(request, "يرجى إدخال اسم الاختبار والمدة واختيار مبحث وشعبة واحدة على الأقل من الشعب المسندة للمعلم.")
        if not isinstance(questions, list):
            return _fail(request, "صيغة الأسئلة غير صحيحة.")

        safe_questions = []
        for question in questions[:100]:
            if not isinstance(question, dict):
                continue
            kind = str(question.get("type", "مقالي"))[:40]
            text = str(question.get("text", ""))[:10000]
            try:
                marks = max(0, min(1000, float(question.get("marks") or 0)))
            except (TypeError, ValueError):
                marks = 0
            try:
                lines = max(1, min(20, int(question.get("lines") or 3)))
            except (TypeError, ValueError):
                lines = 3
            choices = question.get("choices", [])
            if not isinstance(choices, list):
                choices = []
            number = str(question.get("number", "")).strip()[:20]
            if not number and kind not in NO_NUMBER_TYPES:
                return _fail(request, "رقم السؤال إجباري. يرجى إدخال رقم لكل سؤال.")
            if len(str(question.get("html", ""))) > MAX_HTML:
                return _fail(request, "أحد الأسئلة كبير جدًا. قلّل حجم الصور داخل نصه.")
            html = _question_html(question)
            if "html" in question:
                text = plain_text(html)[:10000]
            display_number = number
            safe_questions.append({
                "type": kind,
                "text": text,
                "html": html,
                "page_break": bool(question.get("page_break")),
                "marks": marks,
                "lines": lines,
                "number": number,
                "display_number": display_number,
                "choices": [str(x)[:1000] for x in choices[:6]],
                "left": str(question.get("left", ""))[:5000],
                "right": str(question.get("right", ""))[:5000],
                "images": [
                    {
                        "src": str(image.get("src", ""))[:2200000],
                        "width": max(10, min(90, int(image.get("width", 40) or 40))),
                        "x": max(-2000, min(2000, int(image.get("x", 0) or 0))),
                        "y": max(-2000, min(2000, int(image.get("y", 0) or 0))),
                    }
                    for image in question.get("images", [])[:10]
                    if isinstance(image, dict) and str(image.get("src", "")).startswith("data:image/")
                ] if isinstance(question.get("images", []), list) else (
                    [{"src": str(question.get("image", ""))[:2200000],
                      "width": max(10, min(90, int(question.get("imageWidth", 40) or 40))),
                      "x": 0, "y": 0}]
                    if str(question.get("image", "")).startswith("data:image/") else []
                ),
                "table": [[str(cell)[:500] for cell in row[:10]] for row in question.get("table", [])[:20] if isinstance(row, list)] if isinstance(question.get("table", []), list) else [],
            })

        try:
            left_offset = int(float(header_left_offset_raw or 0))
            right_offset = int(float(header_right_offset_raw or 0))
        except (TypeError, ValueError, OverflowError):
            left_offset = right_offset = 0

        paper_id = request.POST.get("paper_id", "")
        paper = None
        if paper_id.isdigit():
            paper = ExamPaper.objects.filter(pk=int(paper_id), teacher=teacher).first()
        if paper is None:
            paper = ExamPaper(teacher=teacher, created_by=request.user)
        paper.exam_name = title
        paper.subject = subject
        paper.duration_minutes = duration
        paper.exam_type = exam_type
        paper.exam_direction = exam_direction
        paper.questions = safe_questions
        paper.font_name = font_name
        paper.font_size = max(10, min(24, font_size))
        paper.header_font_size = max(7, min(30, header_font_size))
        paper.header_font_weight = header_font_weight if header_font_weight in (300, 400, 600, 700, 900) else 400
        paper.header_font_family = header_font_family
        paper.header_text_align = header_text_align if header_text_align in ("left", "center", "right") else "center"
        paper.header_line_height = max(1, min(2, header_line_height))
        paper.header_letter_spacing = max(0, min(3, header_letter_spacing))
        paper.header_padding = max(0, min(16, header_padding))
        paper.header_left_offset = max(-150, min(150, left_offset))
        paper.header_right_offset = max(-150, min(150, right_offset))
        paper.save()
        paper.classes.set(valid_class_ids)
        if _is_ajax(request):
            return JsonResponse({
                "ok": True, "id": paper.pk,
                "url": f"{reverse('exam_writer')}?edit={paper.pk}&teacher_id={paper.teacher_id}",
                "print_url": reverse("exam_paper_print", args=[paper.pk]),
            })
        messages.success(request, "تم حفظ الاختبار. يمكنك معاينته وطباعته أو تصديره إلى Word.")
        return redirect("exam_writer_edit", paper_id=paper.pk)

    papers = ExamPaper.objects.filter(teacher=teacher).select_related("subject").prefetch_related("classes") if teacher else ExamPaper.objects.none()
    edit_id = request.GET.get("edit")
    editing = None
    if edit_id and str(edit_id).isdigit():
        editing = papers.filter(pk=int(edit_id)).first()
    editor_data = {
        "user": request.user.pk,
        "teacher": teacher.full_name if teacher else "",
        "teacherId": teacher.pk if teacher else None,
        "paperId": editing.pk if editing else None,
        "updated": editing.updated_at.timestamp() if editing else 0,
        "school": (school_info.name_ar if school_info else "") or "اسم المدرسة",
        "logo": str((school_info.ministry_logo or school_info.school_logo or "") if school_info else ""),
        "questions": _paper_data(editing, school_info)["questions"] if editing else [],
        "bankUrl": reverse("exam_question_bank"),
        "tinymce": static("vendor/tinymce/tinymce.min.js"),
        "contentCss": static("school/css/exam_paper.css"),
    }
    return render(request, "school/exam_writer.html", {
        "editor_data": editor_data,
        "teachers": teachers,
        "teacher": teacher,
        "classes": selected_classes,
        "subjects": selected_subjects,
        "school_info": school_info,
        "papers": papers[:200],
        "editing": editing,
        "editing_class_ids": set(editing.classes.values_list("id", flat=True)) if editing else set(),
        "exam_fonts": exam_fonts,
    })


@login_required
def exam_writer_edit(request, paper_id):
    if not has_perm(request.user, "exam_writer", "edit"):
        return HttpResponseForbidden("ليس لديك صلاحية تعديل الاختبارات.")
    paper = get_object_or_404(ExamPaper.objects.select_related("teacher", "subject").prefetch_related("classes"), pk=paper_id)
    if _role(request.user) != "admin" and paper.teacher.user_id != request.user.id:
        return HttpResponseForbidden("ليس لديك صلاحية الوصول إلى هذا الاختبار.")
    if _role(request.user) == "admin":
        return redirect(f"{reverse('exam_writer')}?edit={paper.pk}&teacher_id={paper.teacher_id}")
    return redirect(f"{reverse('exam_writer')}?edit={paper.pk}")


@login_required
def exam_paper_print(request, paper_id):
    if not has_perm(request.user, "exam_writer", "print"):
        return HttpResponseForbidden("ليس لديك صلاحية طباعة الاختبارات.")
    paper = get_object_or_404(ExamPaper.objects.select_related("teacher", "subject").prefetch_related("classes"), pk=paper_id)
    if _role(request.user) != "admin" and paper.teacher.user_id != request.user.id:
        return HttpResponseForbidden("ليس لديك صلاحية الوصول إلى هذا الاختبار.")
    school_info = SchoolInfo.objects.first()
    data = _paper_data(paper, school_info)
    if request.GET.get("format") == "word":
        response = HttpResponse(
            build_exam_docx(data),
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        response["Content-Disposition"] = "attachment; filename=\"school-exam.docx\"; filename*=UTF-8''%s.docx" % quote(paper.exam_name[:80])
        return response
    return render(request, "school/exam_paper_print.html", {
        "paper": paper,
        "paper_data": data,
        "exam_fonts": ExamFont.objects.all(),
    })


@login_required
def exam_paper_duplicate(request, paper_id):
    if not has_perm(request.user, "exam_writer", "add"):
        return HttpResponseForbidden("ليس لديك صلاحية إضافة الاختبارات.")
    if request.method != "POST":
        return redirect("exam_writer")
    paper = get_object_or_404(ExamPaper.objects.select_related("teacher"), pk=paper_id)
    if not _may_open(request.user, paper):
        return HttpResponseForbidden("ليس لديك صلاحية نسخ هذا الاختبار.")
    classes = list(paper.classes.all())
    paper.pk = None
    paper._state.adding = True
    paper.exam_name = ("نسخة من " + paper.exam_name)[:200]
    paper.created_by = request.user
    paper.save()
    paper.classes.set(classes)
    messages.success(request, "تم إنشاء نسخة من الاختبار. عدّلها ثم احفظ.")
    return redirect(f"{reverse('exam_writer')}?edit={paper.pk}&teacher_id={paper.teacher_id}")


@login_required
def exam_question_bank(request):
    """Questions from the teacher's saved papers, for reuse."""
    if _role(request.user) not in ("admin", "teacher") or not has_perm(request.user, "exam_writer", "view"):
        return JsonResponse({"ok": False, "error": "لا توجد صلاحية."}, status=403)
    teacher = _teacher_for_request(request)
    if teacher is None:
        return JsonResponse({"ok": False, "error": "اختر المعلم أولاً."}, status=400)
    papers = ExamPaper.objects.filter(teacher=teacher).select_related("subject")
    paper_id, index = request.GET.get("paper", ""), request.GET.get("index", "")
    if paper_id.isdigit() and index.isdigit():
        paper = get_object_or_404(papers, pk=int(paper_id))
        questions = paper.questions or []
        if int(index) >= len(questions) or not isinstance(questions[int(index)], dict):
            return JsonResponse({"ok": False, "error": "السؤال غير موجود."}, status=404)
        question = dict(questions[int(index)])
        question["html"] = _question_html(question)
        return JsonResponse({"ok": True, "question": question})
    items = []
    for paper in papers[:100]:
        for position, question in enumerate(paper.questions or []):
            if not isinstance(question, dict):
                continue
            items.append({
                "paper": paper.pk, "index": position, "exam": paper.exam_name, "subject": paper.subject.name,
                "type": question.get("type", ""),
                "text": (question.get("text") or plain_text(question.get("html", "")))[:180],
            })
            if len(items) >= 1000:
                break
    return JsonResponse({"ok": True, "items": items})


@login_required
def exam_font_upload(request):
    if request.method != "POST":
        return redirect("exam_writer")
    if _role(request.user) != "admin":
        return HttpResponseForbidden("رفع الخطوط متاح للإدارة فقط.")
    uploaded = request.FILES.get("font_file")
    name = request.POST.get("font_display_name", "").strip()[:100]
    if not uploaded or not name:
        messages.error(request, "أدخل اسم الخط واختر ملفًا لرفعه.")
        return redirect("exam_writer")
    ext = os.path.splitext(uploaded.name)[1].lower()
    if ext not in (".ttf", ".otf", ".woff", ".woff2"):
        messages.error(request, "صيغة الخط غير مدعومة. استخدم TTF أو OTF أو WOFF أو WOFF2.")
        return redirect("exam_writer")
    if uploaded.size > 5 * 1024 * 1024:
        messages.error(request, "حجم ملف الخط يجب ألا يتجاوز 5 ميغابايت.")
        return redirect("exam_writer")
    font, created = ExamFont.objects.get_or_create(name=name, defaults={"file": uploaded, "uploaded_by": request.user})
    if not created:
        messages.error(request, "يوجد خط بهذا الاسم بالفعل. اختر اسمًا آخر.")
        return redirect("exam_writer")
    messages.success(request, "تم رفع الخط وحفظه في مكتبة خطوط الاختبارات.")
    return redirect("exam_writer")


@login_required
def exam_paper_delete(request, paper_id):
    if not has_perm(request.user, "exam_writer", "delete"):
        return HttpResponseForbidden("ليس لديك صلاحية حذف الاختبارات.")
    if request.method != "POST":
        return redirect("exam_writer")
    paper = get_object_or_404(ExamPaper.objects.select_related("teacher"), pk=paper_id)
    if _role(request.user) != "admin" and paper.teacher.user_id != request.user.id:
        return HttpResponseForbidden("ليس لديك صلاحية حذف هذا الاختبار.")
    teacher_id = paper.teacher_id
    paper_name = paper.exam_name
    paper.delete()
    messages.success(request, f"تم حذف الاختبار «{paper_name}».")
    if _role(request.user) == "admin":
        return redirect(f"{reverse('exam_writer')}?teacher_id={teacher_id}")
    return redirect("exam_writer")
