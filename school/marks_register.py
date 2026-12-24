"""سجل علامات الصفوف: العلامات المخزّنة لكل صف في جدول واحد، مع تعديلها على المنصة فقط.

- «كل المباحث»: مجموع كل مبحث حتى الآن (الصف 5 فما فوق)، أو تقدير كل مبحث (الصفوف 1-4).
- مبحث واحد: كل امتحاناته، وهنا يكون التعديل للصف 5 فما فوق.
- المدير يعدّل، والمعلم يشاهد صفوفه فقط. لا شيء يُرسل إلى الإيسكول.
- التعديل ينعكس فوراً على الجدول المدرسي المحفوظ، ومنه على الشهادات.
- كل تعديل يُسجّل في MarkEdit فلا تكتب المزامنة فوقه، وفي سجل التعديلات.
"""
import json
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Max
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .marks import (AVG_TYPE, SEMESTERS, current_year, expected_types, grade_key, mark_text, parse_mark,
                    recalc_average, students_have_numbers, teacher_classes, type_key)
from .marks_teachers import default_semester
from .models import Class, MarkEdit, MarksSubject, SchoolInfo, Student, StudentMark
from .results_sheet import reflect_marks, sheet_snapshot

GRADES = ['ممتاز', 'جيد جدا', 'جيد', 'متوسط', 'مقبول', 'غير مرض']
MAX_CHANGES = 1000


def max_mark(exam_type):
    """النهاية العظمى كما في دفاتر الإيسكول: اليومي 10، ونصف الفصل 20. ولا نعرف غيرهما بعد فالحد 100."""
    key = type_key(exam_type)
    if key.startswith(type_key('يومي')):
        return 10
    if key.startswith(type_key('نصف الفصل')):
        return 20
    return 100


def load_class(school_class, semester, year):
    students = list(Student.objects.filter(student_class=school_class).order_by('display_order', 'full_name', 'id'))
    listed = {s.subject: s.exam_type_list() for s in
              MarksSubject.objects.filter(school_year=year, semester=semester, student_class=school_class)}
    marks = {}
    for m in StudentMark.objects.filter(school_year=year, semester=semester, student__in=students):
        marks.setdefault((m.student_id, m.subject), []).append(m)
    subjects = list(listed)
    subjects += sorted({subject for _, subject in marks} - set(subjects))
    edits = {(e.student_id, e.subject, e.exam_type, e.exam_name): e for e in
             MarkEdit.objects.filter(school_year=year, semester=semester, student__in=students).select_related('edited_by')}
    return {'students': students, 'listed': listed, 'marks': marks, 'subjects': subjects, 'edits': edits}


def exam_columns(school_class, semester, data, subject):
    """أنواع امتحانات المبحث: المتوقعة، ثم أي نوع له علامات ولم يُذكر."""
    columns = expected_types(school_class, semester, data['listed'].get(subject, []))
    keys = {type_key(c) for c in columns}
    for (_, name), rows in data['marks'].items():
        for r in rows if name == subject else ():
            if r.exam_type != AVG_TYPE and type_key(r.exam_type) not in keys:
                keys.add(type_key(r.exam_type))
                columns.append(r.exam_type)
    return columns


def _field(data, student, subject, exam_type, exam_name, value):
    edit = data['edits'].get((student.pk, subject, exam_type, exam_name))
    return {'student': student.pk, 'subject': subject, 'type': exam_type, 'name': exam_name, 'value': value, 'edit': edit}


def subject_grid(school_class, semester, data, subject):
    columns = exam_columns(school_class, semester, data, subject)
    rows = []
    for student in data['students']:
        records = [r for r in data['marks'].get((student.pk, subject), []) if r.exam_type != AVG_TYPE]
        cells = []
        for column in columns:
            found = [r for r in records if type_key(r.exam_type) == type_key(column)]
            fields = [_field(data, student, subject, r.exam_type, r.exam_name, mark_text(r.mark, r.grade_text)) for r in found]
            if not fields:
                # خانة أُفرغت على المنصة تبقى بمفتاحها نفسه، وغيرها خانة جديدة
                cleared = next((k for k in data['edits'] if k[:2] == (student.pk, subject)
                                and type_key(k[2]) == type_key(column)), None)
                fields = [_field(data, student, subject, *(cleared[2:] if cleared else (column, '')), '')]
            cells.append({'fields': fields, 'max': max_mark(column)})
        numbers = [r.mark for r in records if r.mark is not None and not r.grade_text]
        rows.append({'student': student, 'cells': cells, 'total': mark_text(sum(numbers, Decimal(0))) if numbers else ''})
    return {'columns': [{'name': c, 'max': max_mark(c)} for c in columns], 'rows': rows}


def overview_grid(data, numbers):
    rows = []
    for student in data['students']:
        cells = []
        for subject in data['subjects']:
            records = [r for r in data['marks'].get((student.pk, subject), []) if r.exam_type != AVG_TYPE]
            edited = any(k[:2] == (student.pk, subject) for k in data['edits'])
            if numbers:
                values = [r.mark for r in records if r.mark is not None and not r.grade_text]
                cells.append({'total': mark_text(sum(values, Decimal(0))) if values else '', 'edited': edited})
            else:
                fields = [_field(data, student, subject, r.exam_type, r.exam_name, mark_text(None, r.grade_text))
                          for r in records if r.grade_text]
                if not fields:
                    cleared = next((k for k in data['edits'] if k[:2] == (student.pk, subject)), None)
                    fields = [_field(data, student, subject, *(cleared[2:] if cleared else ('', '')), '')]
                cells.append({'fields': fields[:1]})
        rows.append({'student': student, 'cells': cells})
    return rows


@never_cache
@login_required
def marks_register(request):
    role = request.user.profile.role
    if role not in ('admin', 'teacher'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    classes = teacher_classes(request.user)
    year = current_year()
    raw = request.GET.get('semester', '')
    semester = int(raw) if raw in ('1', '2') else default_semester()
    class_id = request.GET.get('class', '')
    school_class = classes.filter(pk=class_id).first() if class_id.isdigit() else None
    context = {'classes': classes, 'year': year, 'semester': semester, 'semesters': SEMESTERS,
               'school_class': school_class, 'can_edit': role == 'admin', 'grades': GRADES,
               'info': SchoolInfo.objects.first(), 'today': timezone.localdate(),
               'last_sync': StudentMark.objects.filter(school_year=year).aggregate(at=Max('synced_at'))['at']}
    if school_class and year:
        data = load_class(school_class, semester, year)
        numbers = students_have_numbers(school_class)
        subject = request.GET.get('subject', '')
        if not numbers or subject not in data['subjects']:
            subject = ''
        context.update({'numbers': numbers, 'subjects': data['subjects'], 'subject': subject,
                        'edits_count': len(data['edits']), 'has_students': bool(data['students'])})
        if subject:
            context['grid'] = subject_grid(school_class, semester, data, subject)
        else:
            context['overview'] = overview_grid(data, numbers)
        context['editable'] = role == 'admin' and bool(data['subjects']) and (bool(subject) or not numbers)
    return render(request, 'school/marks_register.html', context)


def clean_value(text, exam_type, numbers):
    """يعيد (علامة، تقدير، خطأ). الفارغ يعني «غير مدخلة»."""
    text = ' '.join(str(text or '').split())
    if not text:
        return None, '', ''
    if numbers:
        mark = parse_mark(text)
        if mark is None:
            return None, '', f'«{text[:20]}» ليست علامة'
        if mark > max_mark(exam_type):
            return None, '', f'العلامة {mark_text(mark)} أكبر من النهاية العظمى {max_mark(exam_type)}'
        return mark, '', ''
    grade = next((g for g in GRADES if grade_key(g) == grade_key(text)), None)
    return (None, grade, '') if grade else (None, '', f'«{text[:20]}» ليس تقديراً معروفاً')


@login_required
@require_POST
def marks_register_save(request, class_id):
    """يحفظ الخانات التي تغيّرت فقط، كلها أو لا شيء منها."""
    if request.user.profile.role != 'admin':
        return JsonResponse({'ok': False, 'error': 'تعديل العلامات للمدير فقط'}, status=403)
    school_class = get_object_or_404(Class, pk=class_id)
    year = current_year()
    try:
        body = json.loads(request.body)
        semester, changes = int(body['semester']), body['changes']
        assert year and semester in SEMESTERS and isinstance(changes, list) and 0 < len(changes) <= MAX_CHANGES
        items = [(int(c['student']), str(c['subject']), str(c['type']), str(c['name']), str(c['old']), c['new'])
                 for c in changes]
    except (ValueError, KeyError, TypeError, AssertionError):
        return JsonResponse({'ok': False, 'error': 'بيانات غير مفهومة'}, status=400)
    numbers = students_have_numbers(school_class)
    log, errors, reflected = [], [], 0
    with transaction.atomic():
        # قفل طلاب الصف: حفظان في الوقت نفسه لا يتداخلان
        list(Student.objects.select_for_update().filter(student_class=school_class).values_list('pk', flat=True))
        snapshot = sheet_snapshot(school_class, year)
        data = load_class(school_class, semester, year)
        students = {s.pk: s for s in data['students']}
        columns, touched = {}, set()
        last_sync = StudentMark.objects.filter(school_year=year).aggregate(at=Max('synced_at'))['at']
        for index, (sid, subject, exam_type, exam_name, old, new) in enumerate(items):
            student = students.get(sid)
            if not student or subject not in data['subjects']:
                errors.append({'index': index, 'error': 'الطالب أو المبحث لم يعد في هذا الصف، حدّث الصفحة'})
                continue
            records = data['marks'].get((sid, subject), [])
            record = next((r for r in records if (r.exam_type, r.exam_name) == (exam_type, exam_name)), None)
            edit = data['edits'].get((sid, subject, exam_type, exam_name))
            if numbers and not record and not edit:
                if subject not in columns:
                    columns[subject] = {type_key(c) for c in exam_columns(school_class, semester, data, subject)}
                known = type_key(exam_type) in columns[subject] and not exam_name
            else:
                known = bool(record or edit) or (exam_type, exam_name) == ('', '')
            if not known or exam_type == AVG_TYPE:
                errors.append({'index': index, 'error': 'امتحان غير معروف في هذا المبحث'})
                continue
            current = mark_text(record.mark, record.grade_text) if record else ''
            same_type = [r for r in records if r is not record and r.exam_type != AVG_TYPE
                         and (not numbers or type_key(r.exam_type) == type_key(exam_type))]
            if current != old or (not record and same_type):
                errors.append({'index': index, 'error': f'تغيّرت علامة {student.full_name} منذ فتح الصفحة، حدّثها ثم عدّل'})
                continue
            # الرجوع إلى قيمة الإيسكول نفسها مقبول دائماً، حتى لو كانت تقديراً لا نعرفه
            if edit and edit.eschool_value and str(new).strip() == edit.eschool_value:
                mark = parse_mark(new) if numbers else None
                grade, error = ('' if mark is not None else edit.eschool_value), ''
            else:
                mark, grade, error = clean_value(new, exam_type, numbers)
            if error:
                errors.append({'index': index, 'error': f'{student.full_name}: {error}'})
                continue
            value = mark_text(mark, grade)
            if value == current:
                continue
            key = {'student': student, 'school_year': year, 'semester': semester, 'subject': subject,
                   'exam_type': exam_type, 'exam_name': exam_name}
            if not value:
                StudentMark.objects.filter(pk=record.pk).delete()
            elif record:
                # update لا يغيّر synced_at، فيبقى «آخر مزامنة» وقت المزامنة الحقيقية
                StudentMark.objects.filter(pk=record.pk).update(mark=mark, grade_text=grade)
            else:
                created = StudentMark.objects.create(**key, mark=mark, grade_text=grade)
                StudentMark.objects.filter(pk=created.pk).update(synced_at=last_sync or created.synced_at)
            origin = edit.eschool_value if edit else current
            if value == origin:
                MarkEdit.objects.filter(**key).delete()
            else:
                MarkEdit.objects.update_or_create(**key, defaults={
                    'eschool_value': origin, 'value': value, 'edited_by': request.user, 'edited_at': timezone.now()})
            touched.add((sid, subject))
            log.append(f'{student.full_name} - {subject} - {exam_type or "التقدير"}: '
                       f'{current or "غير مدخلة"} ← {value or "غير مدخلة"}')
        if errors:
            transaction.set_rollback(True)
        elif touched:
            for sid, subject in touched if numbers else ():
                recalc_average(sid, year, semester, subject)
                StudentMark.objects.filter(student_id=sid, school_year=year, semester=semester, subject=subject,
                                           exam_type=AVG_TYPE, synced_at__gt=last_sync or timezone.now()
                                           ).update(synced_at=last_sync or timezone.now())
            reflected = reflect_marks(snapshot, school_class, year, {(sid, subject, semester) for sid, subject in touched})
    if errors:
        return JsonResponse({'ok': False, 'error': errors[0]['error'], 'errors': errors}, status=400)
    if log:
        from .views import log_action
        log_action(request.user, f'تعديل علامات على المنصة ({school_class.name})', '\n'.join(log))
        text = f'حُفظت {len(log)} علامة على المنصة.'
        if reflected:
            text += f' وتحدّثت {reflected} خانة في الجدول المدرسي، ومنه في الشهادات.'
        messages.success(request, text)
    return JsonResponse({'ok': True, 'saved': len(log), 'reflected': reflected})
