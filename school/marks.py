"""علامات الطلاب من دفاتر العلامات في الإيسكول.

الإضافة تقرأ في متصفح المدير (قراءة فقط): مباحث كل صف مع أنواع امتحاناتها من
دفتر العلامات، والعلامات المُدخلة لكل طالب من كشف علاماته. لا يُحفظ شيء قبل
ضغط «دمج»، والدمج يضيف العلامات ويعدّل المتغيّر منها ولا يحذف شيئاً.

ملاحظة عن «غير المدخل»: دفتر الإيسكول يعرض العلامة غير المدخلة «0» تماماً
كالصفر الحقيقي، أما كشف الطالب فلا يسرد إلا الامتحانات التي لها علامة. لذلك
يُعدّ المبحث/الامتحان «غير مدخل» إذا لم يكن له سجل، و«صفراً» إذا سُجّلت له 0.
"""
from collections import Counter
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from .eschool_sync import admin_only, class_key, failed_summary, name_key, normalize, parse_payload, squeeze
from .models import AuditLog, Class, MarkEdit, MarksSubject, SchoolInfo, Student, StudentMark, Teacher

SEMESTERS = {1: 'الفصل الأول', 2: 'الفصل الثاني'}
FINAL_TYPE = 'الاختبار النهائي'
AVG_TYPE = 'معدل الفصل'          # معدل المبحث كما يحسبه الإيسكول، يُخزَّن كعلامة خاصة
ARTS = 'الفنون والحرف'
PE = 'التربية البدنية'
_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫', '01234567890123456789.')


def parse_mark(value):
    text = str(value or '').translate(_DIGITS).replace(',', '.').strip()
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if number < 0 or number > 1000:
        return None
    return number.quantize(Decimal('0.01'))


def mark_text(mark, grade_text=''):
    """القيمة كما تُعرض وتُكتب: التقدير النصي، أو الرقم بلا أصفار زائدة."""
    if grade_text:
        return grade_text
    return '' if mark is None else f'{Decimal(mark).normalize():f}'


# ─── التقدير ومعه رقم تقريبي (الصفوف 1-4) ─────────────────────────────────────
# حساب المدرسة يرى تقدير المعلم في دفتر العلامات، ويرى في تصدير الجدول المدرسي العلامة ÷ 4 مقرّبة.
# يُحفظ التقدير في grade_text (وهو الرسمي في الشهادة) والرقم التقريبي في mark. وجود grade_text مع mark
# يعني دائماً أن الرقم تقريبي، ويظهر في الجدول المدرسي بعلامة ≈ حتى تصل العلامة الدقيقة فتحل محله.
APPROX = '≈'
GRADE_BANDS = {'ممتاز': (90, 100), 'جيدجدا': (80, 89), 'جيد': (70, 79), 'متوسط': (60, 69), 'مقبول': (50, 59)}


def estimate_mark(grade_text, quarter):
    """أقرب علامة لما أدخله المعلم: ربع العلامة المقرّب × 4 داخل حدود التقدير. الفرق عن الحقيقية علامتان كحد أقصى.

    يعيد None إن لم يوجد الربع أو لم يتفق مع التقدير، فلا نضع رقماً بلا أصل.
    """
    value = parse_mark(quarter)
    key = grade_key(grade_text)
    band = (0, 49) if key.startswith('غير') else GRADE_BANDS.get(key)
    if value is None or value != int(value) or not band:
        return None
    value = int(value)
    possible = [m for m in range(band[0], band[1] + 1) if (m + 2) // 4 == value]
    if not possible or value == 0:
        return None
    return Decimal(min(possible, key=lambda m: abs(m - 4 * value))).quantize(Decimal('0.01'))


def source_text(mark, grade_text=''):
    """قيمة الإيسكول كاملة: «جيد ≈76» للتقدير ورقمه التقريبي، وإلا كما في mark_text."""
    text = mark_text(mark, grade_text)
    return f'{text} {APPROX}{mark_text(mark)}' if grade_text and mark is not None else text


def split_source(text):
    """(التقدير، الرقم التقريبي) من «جيد ≈76»، أو None لأي قيمة أخرى."""
    grade, sign, number = str(text or '').partition(APPROX)
    mark = parse_mark(number) if sign else None
    return (grade.strip(), mark) if grade.strip() and mark is not None else None


def recalc_average(student_id, year, semester, subject):
    """معدل الفصل في الإيسكول = مجموع علامات امتحانات المبحث. يُعاد حسابه للمبحث المعدّل على المنصة."""
    rows = StudentMark.objects.filter(student_id=student_id, school_year=year, semester=semester, subject=subject)
    values = [r.mark for r in rows if r.exam_type != AVG_TYPE and r.mark is not None and not r.grade_text]
    total, average = sum(values, Decimal(0)), rows.filter(exam_type=AVG_TYPE)
    if average.exists():
        average.update(mark=total)
    elif values:
        StudentMark.objects.create(student_id=student_id, school_year=year, semester=semester, subject=subject,
                                   exam_type=AVG_TYPE, exam_name='', mark=total)


def type_key(value):
    """مفتاح نوع الامتحان. الإيسكول يسمي النهائي «نهائي فصل أول»، وهو نفسه «الاختبار النهائي» عندنا."""
    return name_key(FINAL_TYPE) if 'نهائي' in str(value or '') else name_key(value)


def is_final(exam_type):
    return type_key(exam_type) == type_key(FINAL_TYPE)


def _exam_key(key):
    return key[:3] + (type_key(key[3]),)


def _same_exam(key, records, by_exam, alone):
    """سجل الامتحان نفسه: بالمفتاح، أو الوحيد من نوعه إن اختلف الاسم لأن أحدهما بلا اسم أو تغيّرت تسمية النوع."""
    if key in records:
        return key
    found = by_exam.get(_exam_key(key), [])
    if len(found) == 1 and alone and (not key[4] or not found[0][4] or found[0][3] != key[3]):
        return found[0]
    return None


def standard_types(semester):
    half = 'نصف الفصل الأول' if semester == 1 else 'نصف الفصل الثاني'
    return ['يومي أول', half, 'يومي ثاني', 'التقويم النوعي', 'الاختبار النهائي']


def expected_types(school_class, semester, listed):
    """أنواع الامتحانات المتوقعة: ما عرّفه الإيسكول، ومعها الأعمدة المعتمدة من الصف الخامس فما فوق.

    التقويم النوعي والاختبار النهائي لم يُعرَّفا بعد في دفاتر الإيسكول للصف 5 فما فوق، فنعرضهما
    «غير مدخلة» حتى تصل علامتاهما. الصفوف 1-4 لها علامة واحدة من 100 هي نهائي الفصل.
    """
    types = list(listed)
    key = class_key(school_class.name) if school_class else None
    if key and key[0] != 'تمهيدي' and key[0] >= 5:
        have = {type_key(t) for t in types}
        types += [t for t in standard_types(semester) if type_key(t) not in have]
    elif key and key[0] != 'تمهيدي' and not types:
        types = [FINAL_TYPE]
    return types


def grade_for(value):
    """تقدير من معدل مئوي بسلّم الشهادات: ممتاز 90+، جيد جداً 80، جيد 70، متوسط 60، مقبول 50، وغير ذلك غير مرضٍ."""
    if value is None:
        return ''
    value = Decimal(value)
    if value >= 90:
        return 'ممتاز'
    if value >= 80:
        return 'جيد جداً'
    if value >= 70:
        return 'جيد'
    if value >= 60:
        return 'متوسط'
    if value >= 50:
        return 'مقبول'
    return 'غير مرضٍ'


def grade_key(text):
    return normalize(text).replace(' ', '')


def is_excellent(text):
    return grade_key(text) == 'ممتاز'


def subject_summary(rows):
    """يفصل صفوف المبحث: امتحانات فعلية، ومعدل الفصل. ويحسب التقدير فقط إن أُدخلت علامات.

    التقدير من معدل الفصل بعد وصول علامة النهائي. إن لم يرسل الإيسكول معدلاً (الصفوف 1-4)
    فالمعدل مجموع علامات المبحث. وإن وصل تقدير نصي يؤخذ كما هو.
    """
    exams = [r for r in rows if r.exam_type != AVG_TYPE]
    average = next((r.mark for r in rows if r.exam_type == AVG_TYPE and r.mark is not None), None)
    text = next((r.grade_text for r in exams if r.grade_text), '')
    numbers = [r.mark for r in exams if r.mark is not None and not r.grade_text]
    final = any(is_final(r.exam_type) and r.mark is not None and not r.grade_text for r in exams)
    if average is None and final:
        average = sum(numbers, Decimal(0))
    estimate = None
    if text:
        grade, average = text, None         # الرقم المحفوظ مع التقدير تقريبي، وليس معدلاً
        estimate = next((r.mark for r in exams if r.grade_text and r.mark is not None), None) if len(exams) == 1 else None
    elif average is not None and final:
        grade = grade_for(average)      # لا تقدير قبل الاختبار النهائي، فالمعدل قبله جزئي
    else:
        grade = ''
    complete = bool(grade)
    return {'exams': exams, 'average': average if complete else None, 'grade': grade, 'estimate': estimate}


def current_year(default=''):
    """السنة الدراسية الأحدث المخزّنة، ليعرضها تقرير الطالب."""
    row = StudentMark.objects.order_by('-school_year').values_list('school_year', flat=True).first()
    return row or default


# ─── المقارنة والدمج ─────────────────────────────────────────────────────────

def compare_marks(data):
    """يطابق الصفوف والطلاب (بالصف ثم الاسم) ويحسب الجديد والمتغيّر. لا يغير شيئاً."""
    year = squeeze(data.get('school_year'))
    classes = {}
    for cls in Class.objects.all():
        key = class_key(cls.name)
        if key:
            classes.setdefault(key, []).append(cls)
    students = list(Student.objects.select_related('student_class'))
    by_class = {}
    for s in students:
        by_class.setdefault(s.student_class_id, {}).setdefault(name_key(s.full_name), []).append(s)

    existing, existing_by_exam = {}, {}
    for m in StudentMark.objects.filter(school_year=year):
        existing[(m.student_id, m.semester, m.subject, m.exam_type, m.exam_name)] = (m.mark, m.grade_text)
    for k in existing:
        existing_by_exam.setdefault(_exam_key(k), []).append(k)

    # ما عدّله المدير على المنصة: لا تكتب المزامنة فوقه
    edits = {(e.student_id, e.semester, e.subject, e.exam_type, e.exam_name): e
             for e in MarkEdit.objects.filter(school_year=year)}
    edited_subjects = {k[:3] for k in edits}
    edits_by_exam = {}
    for k in edits:
        edits_by_exam.setdefault(_exam_key(k), []).append(k)
    averaged = set()                          # مباحث وصل معدلها من الإيسكول

    subjects, rows, unmatched, per_class = [], [], [], []
    problems = [squeeze(e) for e in data.get('errors') or []]   # ما تعذر على الإضافة قراءته
    seen_students = set()
    for entry in data['classes']:
        eschool_class = squeeze(entry.get('name'))
        marks = entry.get('marks')
        if not marks:
            problems.append(f'لم تصل علامات «{eschool_class}»')
            continue
        found = classes.get(class_key(eschool_class), [])
        school_class = found[0] if len(found) == 1 else None
        if not school_class:
            problems.append(f'لم أجد صفاً مطابقاً في المنصة لـ «{eschool_class}»')
            continue
        pending_averages = []
        for item in marks.get('subjects') or []:
            for avg in item.get('averages') or []:
                pending_averages.append((int(item.get('semester') or 1), squeeze(item.get('subject')), avg))
            subjects.append({
                'class': school_class, 'semester': int(item.get('semester') or 1),
                'subject': squeeze(item.get('subject')),
                'exam_types': [squeeze(t) for t in item.get('exam_types') or [] if squeeze(t)],
            })
        stat = {'class': school_class, 'students': 0, 'matched': 0, 'new': 0, 'changed': 0, 'same': 0, 'kept': 0}
        class_names = by_class.get(school_class.id, {})
        for pupil in marks.get('students') or []:
            stat['students'] += 1
            candidates = class_names.get(name_key(pupil.get('name')), [])
            if len(candidates) != 1 or candidates[0].pk in seen_students:
                unmatched.append(f'{school_class.name}: {squeeze(pupil.get("name"))}')
                continue
            student = candidates[0]
            seen_students.add(student.pk)
            stat['matched'] += 1
            arrived = Counter(_exam_key((student.pk, int(i.get('semester') or 1), squeeze(i.get('subject')),
                                         squeeze(i.get('exam_type')))) for i in pupil.get('rows') or [])
            for item in pupil.get('rows') or []:
                raw_mark = squeeze(item.get('mark'))
                mark = parse_mark(raw_mark)
                grade_text = ''
                subject = squeeze(item.get('subject'))
                if mark is None and raw_mark and len(raw_mark) <= 40 and subject:
                    grade_text = raw_mark          # تقدير نصي (الصفوف 1-4)، ومعه رقم تقريبي إن وصل
                    mark = estimate_mark(grade_text, item.get('quarter'))
                elif mark is None or not subject:
                    problems.append(f'{student.full_name}: علامة «{raw_mark}» في {subject} غير مفهومة')
                    continue
                key = (student.pk, int(item.get('semester') or 1), subject,
                       squeeze(item.get('exam_type')), squeeze(item.get('exam_name')))
                # الامتحان نفسه قد يصل باسم أو بلا اسم، والنهائي قد يتغير اسم نوعه: نطابقه بالسجل الموجود
                # حتى لا تتكرر العلامة، ويبقى ما عدّله المدير محمياً
                alone = arrived[_exam_key(key)] == 1
                edit_key = _same_exam(key, edits, edits_by_exam, alone)
                if edit_key:
                    stat['kept'] += 1
                    rows.append({'student': student, 'key': edit_key, 'mark': mark, 'grade_text': grade_text,
                                 'kind': 'kept', 'edit': edits[edit_key], 'old': edits[edit_key].value,
                                 'shown': source_text(mark, grade_text)})
                    continue
                if key not in existing:
                    same = _same_exam(key, existing, existing_by_exam, alone)
                    if same:
                        key = same
                    elif not key[4] and len(existing_by_exam.get(_exam_key(key), [])) > 1:
                        problems.append(f'{student.full_name}: {subject} — أكثر من امتحان «{key[3]}»؛ استخدم القراءة الكاملة')
                        continue
                if grade_text and key in existing and existing[key][0] is not None and not existing[key][1]:
                    # الإيسكول يحوّل أرقام الصفوف 1-4 إلى تقديرات في كشف الطالب: الرقم المحفوظ أدق، فيبقى
                    stat['same'] += 1
                    continue
                if grade_text and mark is None and key in existing and existing[key][1] == grade_text:
                    mark = existing[key][0]        # التقدير نفسه ولم يصل رقمه هذه المرة: يبقى التقريبي المحفوظ
                if key not in existing:
                    kind = 'new'
                elif existing[key] != (mark, grade_text):
                    kind = 'changed'
                else:
                    kind = 'same'
                stat[kind] += 1
                rows.append({'student': student, 'key': key, 'mark': mark, 'grade_text': grade_text, 'kind': kind,
                             'old': (existing[key][1] or existing[key][0]) if key in existing else None,
                             'shown': grade_text or mark})
        # معدل الفصل لكل مبحث (للتقدير والترتيب) يُحفظ بنوع خاص ولا يظهر كامتحان
        for semester, subject, avg in pending_averages:
            candidates = class_names.get(name_key(avg.get('name')), [])
            value = parse_mark(avg.get('value'))
            if len(candidates) != 1 or value is None:
                continue
            student = candidates[0]
            key = (student.pk, semester, subject, AVG_TYPE, '')
            averaged.add(key[:3])
            if key[:3] in edited_subjects:
                continue                     # معدله يُحسب عندنا من العلامات المعدّلة
            if key in existing and existing[key][0] == value:
                continue
            rows.append({'student': student, 'key': key, 'mark': value, 'grade_text': '',
                         'kind': 'avg', 'old': None, 'shown': value})
        per_class.append(stat)
    return {
        'year': year, 'subjects': subjects, 'rows': rows, 'problems': problems, 'unmatched': unmatched,
        'per_class': per_class,
        'new': sum(1 for r in rows if r['kind'] == 'new'),
        'changed': [r for r in rows if r['kind'] == 'changed'],
        'same': sum(1 for r in rows if r['kind'] == 'same'),
        'kept': [r for r in rows if r['kind'] == 'kept' and r['shown'] != r['old']],
        # مباحث يُحسب معدلها عندنا: المعدّلة على المنصة، وما تغيّرت علامته ولم يصل معدله
        'recalc': {r['key'][:3] for r in rows if r['key'][:3] in edited_subjects or (
            r['kind'] in ('new', 'changed') and r['key'][:3] not in averaged
            and r['key'][:3] + (AVG_TYPE, '') in existing)},
        'averages': sum(1 for r in rows if r['kind'] == 'avg'),
        'matched': len(seen_students),
    }


MERGE_ACTION = 'دمج علامات من الإيسكول'
NO_TEACHER = 'بلا معلم في جدول الحصص'


def changes_by_teacher(comparison):
    """الجديد والمعدّل حسب المعلم ← (مبحث، صف، امتحان) ← الطلاب. المعلم من جدول الحصص، فالإيسكول لا يذكر من أدخل."""
    from .marks_reports import TeacherLookup
    classes = {c['class'].pk: c for c in comparison['per_class']}
    teacher_of, names, groups = TeacherLookup(), {}, {}
    for row in comparison['rows']:
        if row['kind'] not in ('new', 'changed'):
            continue
        _, semester, subject, exam_type, exam_name = row['key']
        stat = classes[row['student'].student_class_id]
        where = (stat['class'].pk, subject)
        if where not in names:
            names[where] = teacher_of(stat['class'], subject) or NO_TEACHER
        item = groups.setdefault(names[where], {}).setdefault((subject, stat['class'].name, semester, exam_type, exam_name), {
            'subject': subject, 'class': stat['class'].name, 'semester': SEMESTERS.get(semester, semester),
            'exam': ' — '.join(x for x in (exam_type, exam_name) if x), 'total': stat['matched'], 'new': [], 'changed': []})
        old = row['old']
        item[row['kind']].append({
            'name': row['student'].full_name, 'mark': row['grade_text'] or mark_text(row['mark']),
            'old': old if isinstance(old, str) else mark_text(old) if old is not None else ''})
    out = []
    for teacher, items in groups.items():
        items = [items[k] for k in sorted(items)]
        out.append({'teacher': teacher, 'unassigned': teacher == NO_TEACHER, 'items_list': items,
                    'new': sum(len(i['new']) for i in items), 'changed': sum(len(i['changed']) for i in items)})
    return sorted(out, key=lambda t: (t['unassigned'], -(t['new'] + t['changed']), t['teacher']))


def merge_details(added, changed, teachers):
    """نص يُحفظ في سجل التعديلات: المجموع، ثم سطر لكل معلم."""
    lines = [f'{added} علامة جديدة، {changed} معدّلة']
    for t in teachers:
        parts = []
        for i in t['items_list']:
            counts = '، '.join(x for x in (f'{len(i["new"])} جديدة' if i['new'] else '',
                                           f'{len(i["changed"])} معدّلة' if i['changed'] else '') if x)
            parts.append(f'{i["subject"]} {i["class"]} ({i["exam"]}): {counts}')
        lines.append(f'{t["teacher"]}: ' + ' | '.join(parts))
    return '\n'.join(lines)


def recent_merges(limit=10):
    return [{'at': log.created_at, 'summary': (log.details.split('\n') or [''])[0], 'lines': log.details.split('\n')[1:]}
            for log in AuditLog.objects.filter(action=MERGE_ACTION)[:limit]]


@transaction.atomic
def apply_marks(comparison):
    from .results_sheet import reflect_marks, sheet_snapshot
    year = comparison['year']
    synced = {c['class'].pk: c['class'] for c in comparison['per_class']}.values()
    snapshots = [(cls, sheet_snapshot(cls, year)) for cls in synced]
    for item in comparison['subjects']:
        MarksSubject.objects.update_or_create(
            school_year=year, semester=item['semester'], student_class=item['class'], subject=item['subject'],
            defaults={'exam_types': '\n'.join(item['exam_types'])},
        )
    added = changed = 0
    for row in comparison['rows']:
        if row['kind'] == 'same':
            continue
        if row['kind'] == 'kept':
            edit = row['edit']
            if row['shown'] == edit.value:           # الإيسكول صار مثل المنصة: لم يعد تعديلاً خاصاً
                edit.delete()
            elif edit.eschool_value != row['shown']:
                edit.eschool_value = row['shown']
                edit.save(update_fields=['eschool_value'])
            continue
        if row['kind'] == 'avg':
            student_id, semester, subject, exam_type, exam_name = row['key']
            StudentMark.objects.update_or_create(
                student_id=student_id, school_year=year, semester=semester, subject=subject,
                exam_type=exam_type, exam_name=exam_name, defaults={'mark': row['mark'], 'grade_text': ''})
            continue
        student_id, semester, subject, exam_type, exam_name = row['key']
        StudentMark.objects.update_or_create(
            student_id=student_id, school_year=year, semester=semester, subject=subject,
            exam_type=exam_type, exam_name=exam_name,
            defaults={'mark': row['mark'], 'grade_text': row['grade_text']},
        )
        if row['kind'] == 'new':
            added += 1
        else:
            changed += 1
    for student_id, semester, subject in comparison['recalc']:
        if StudentMark.objects.filter(student_id=student_id, school_year=year, semester=semester, subject=subject,
                                      mark__isnull=False).exists():
            recalc_average(student_id, year, semester, subject)
    for cls, snapshot in snapshots:              # الجدول المدرسي والشهادات تتبع العلامات
        reflect_marks(snapshot, cls, year)
    return added, changed


@never_cache
@admin_only
def eschool_marks(request):
    context = {'today': timezone.localdate()}
    if request.method == 'POST':
        raw = request.POST.get('payload', '')
        try:
            data = parse_payload(raw)
            comparison = compare_marks(data)
        except (ValueError, AttributeError, TypeError):
            messages.error(request, 'تعذرت قراءة البيانات القادمة من الإضافة')
            return redirect(request.path)
        if request.POST.get('action') == 'apply':
            if not comparison['year']:
                messages.error(request, 'لم تصل السنة الدراسية من الإيسكول')
                return redirect(request.path)
            teachers = changes_by_teacher(comparison)
            added, changed = apply_marks(comparison)
            from .views import log_action
            log_action(request.user, MERGE_ACTION, merge_details(added, changed, teachers))
            messages.success(request, f'تم دمج العلامات: {added} جديدة و{changed} معدّلة')
            return redirect(request.path)
        context.update({'data': comparison, 'teachers': changes_by_teacher(comparison),
                        'two_semesters': len({r['key'][1] for r in comparison['rows']}) > 1, 'failed': failed_summary(data), 'payload': raw})
    context['stored'] = StudentMark.objects.count()
    context['merges'] = recent_merges()
    # خيارات القراءة: الفصل الحالي افتراضياً (آب-كانون الثاني: الأول)، وصف واحد أو كل الصفوف
    from .results_sheet import ORDINAL, section_letter
    from .marks_reports import class_level
    month = timezone.localdate().month
    context['default_semester'] = '1' if month >= 8 or month == 1 else '2'
    context['class_options'] = [
        (f'{ORDINAL[class_level(c)]} الأساسي {section_letter(c)}'.strip(), c.name)
        for c in Class.objects.order_by('name') if class_level(c) in ORDINAL
    ]
    return render(request, 'school/eschool_marks.html', context)


# ─── الصلاحيات ───────────────────────────────────────────────────────────────

def can_view_marks(user, student):
    role = user.profile.role
    if role == 'admin':
        return True
    if role == 'student':
        return getattr(user, 'student_profile', None) == student
    if role == 'teacher':
        try:
            return user.teacher_profile.classes.filter(pk=student.student_class_id).exists()
        except Teacher.DoesNotExist:
            return False
    return False


def teacher_classes(user):
    role = user.profile.role
    if role == 'admin':
        return Class.objects.all().order_by('name')
    if role == 'teacher':
        try:
            return user.teacher_profile.classes.all().order_by('name')
        except Teacher.DoesNotExist:
            return Class.objects.none()
    return Class.objects.none()


# ─── عرض علامات الطالب ───────────────────────────────────────────────────────

def student_marks_tables(student, year=None):
    """علامات الطالب مجمّعة: فصل ← مبحث ← امتحانات، مع المباحث الناقصة.

    كل مبحث: rows (المُدخل)، missing (أنواع امتحانات لا سجل لها)، status:
    entered / partial / none، وzero إن وُجدت علامة صفر.
    """
    year = year or current_year()
    marks = list(StudentMark.objects.filter(student=student, school_year=year))
    subjects = list(MarksSubject.objects.filter(school_year=year, student_class=student.student_class))
    semesters = {}
    for sem in sorted({m.semester for m in marks} | {s.semester for s in subjects}):
        listed = {s.subject: s for s in subjects if s.semester == sem}
        entered = {}
        for m in marks:
            if m.semester == sem:
                entered.setdefault(m.subject, []).append(m)
        table = []
        for name in list(listed) + [n for n in entered if n not in listed]:
            summary = subject_summary(entered.get(name, []))
            rows = summary['exams']
            expected = expected_types(student.student_class, sem, listed[name].exam_type_list()) if name in listed else []
            have = {type_key(r.exam_type) for r in rows}
            missing = [t for t in expected if type_key(t) not in have]
            if not expected and not rows:
                status = 'undefined'      # المبحث بلا امتحانات معرّفة بعد
            elif not rows:
                status = 'none'
            elif missing:
                status = 'partial'
            else:
                status = 'entered'
            table.append({
                'subject': name, 'rows': rows, 'missing': missing, 'status': status, 'expected': expected,
                'grade': summary['grade'], 'average': summary['average'],
                'zero': any(r.mark == 0 and not r.grade_text for r in rows),
            })
        # أعمدة الجدول: أنواع الامتحانات بترتيب ظهورها، وكل مبحث خلية لكل عمود
        columns, keys = [], []
        for sub in table:
            names = sub['expected'] + [r.exam_type for r in sub['rows']]
            for t in names:
                if type_key(t) not in keys:
                    keys.append(type_key(t))
                    columns.append(t or '—')
        for sub in table:
            expected_keys = {type_key(t) for t in sub['expected']}
            sub['cells'] = []
            for k, label in zip(keys, columns):
                found = [r for r in sub['rows'] if type_key(r.exam_type) == k]
                state = 'mark' if found else ('missing' if k in expected_keys else 'na')
                # اسم الامتحان في الإيسكول اختياري (بعض المعلمين يكتبه): لا يلزم إلا للتمييز بين امتحانين من النوع نفسه
                sub['cells'].append({'rows': found, 'state': state, 'label': label, 'show_names': len(found) > 1})
        semesters[sem] = {'label': SEMESTERS.get(sem, f'الفصل {sem}'), 'subjects': table, 'columns': columns}
    return {'year': year, 'semesters': semesters, 'has_marks': any(m.exam_type != AVG_TYPE for m in marks)}


def shows_numbers(student, user):
    """الإدارة والمعلمون يرون الأرقام لكل الصفوف. الطالب وأهله: أرقام من الصف 5 فما فوق، وتقدير للصفوف 1-4."""
    if user.profile.role != 'student':
        return True
    cls = student.student_class
    key = class_key(cls.name) if cls else None
    return not (key and key[0] != 'تمهيدي' and key[0] < 5)


def _render_student_marks(request, student, template):
    tables = student_marks_tables(student)
    return render(request, template, {
        'student': student, 'tables': tables, 'info': SchoolInfo.objects.first(),
        'today': timezone.localdate(), 'show_numbers': shows_numbers(student, request.user),
    })


@login_required
def student_marks_report(request, student_id):
    """كشف علامات رسمي للطباعة."""
    student = get_object_or_404(Student.objects.select_related('student_class'), pk=student_id)
    if not can_view_marks(request.user, student):
        messages.error(request, 'ليس لديك صلاحية لعرض هذه العلامات')
        return redirect('dashboard')
    return _render_student_marks(request, student, 'school/student_marks_report.html')


@login_required
def my_marks(request):
    if request.user.profile.role != 'student' or not hasattr(request.user, 'student_profile'):
        messages.error(request, 'هذه الصفحة للطلاب')
        return redirect('dashboard')
    return _render_student_marks(request, request.user.student_profile, 'school/my_marks.html')


# ─── تقرير العلامات غير المدخلة ──────────────────────────────────────────────

def missing_for_class(school_class, semester, year):
    """لكل مبحث معرّف الامتحانات في الصف: من لم تُدخل له علامة، ومن علامته صفر."""
    subjects = MarksSubject.objects.filter(school_year=year, semester=semester, student_class=school_class)
    students = list(Student.objects.filter(student_class=school_class).order_by('display_order', 'full_name', 'id'))
    marks = {}
    for m in StudentMark.objects.filter(school_year=year, semester=semester, student__in=students).exclude(exam_type=AVG_TYPE):
        marks.setdefault((m.student_id, m.subject), []).append(m)
    undefined, report = [], []
    for subject in subjects:
        expected = expected_types(school_class, semester, subject.exam_type_list())
        if not expected:
            undefined.append(subject.subject)
            continue
        none, zero, partial = [], [], []
        for student in students:
            rows = marks.get((student.pk, subject.subject), [])
            if not rows:
                none.append(student)
                continue
            have = {type_key(r.exam_type) for r in rows}
            lacking = [t for t in expected if type_key(t) not in have]
            if lacking:
                partial.append((student, lacking))
            if all(r.mark == 0 and not r.grade_text for r in rows):
                zero.append(student)
        total = len(students)
        report.append({
            'subject': subject.subject, 'expected': expected, 'none': none, 'zero': zero, 'partial': partial,
            'whole_class': bool(total) and len(none) + len(zero) == total,
            'total': total,
        })
    return {'class': school_class, 'semester': semester, 'subjects': report, 'undefined': undefined,
            'students': len(students)}


@login_required
def marks_missing(request):
    """تقرير منفصل للصف كاملاً أو لطالب واحد."""
    role = request.user.profile.role
    if role not in ('admin', 'teacher'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    classes = teacher_classes(request.user)
    year = current_year()
    try:
        semester = int(request.GET.get('semester', '1'))
    except ValueError:
        semester = 1
    scope = request.GET.get('scope', 'class')
    class_id = request.GET.get('class', '')
    context = {
        'classes': classes, 'year': year, 'semester': semester, 'semesters': SEMESTERS,
        'scope': scope, 'selected_class': class_id, 'today': timezone.localdate(),
        'info': SchoolInfo.objects.first(),
    }
    school_class = classes.filter(pk=class_id).first() if class_id.isdigit() else None
    if school_class:
        context['school_class'] = school_class
        context['class_students'] = Student.objects.filter(student_class=school_class).order_by('display_order', 'full_name', 'id')
        if scope == 'student':
            sid = request.GET.get('student', '')
            student = context['class_students'].filter(pk=sid).first() if sid.isdigit() else None
            context['selected_student'] = student
            if student:
                full = missing_for_class(school_class, semester, year)
                items = []
                for sub in full['subjects']:
                    state = None
                    if student in sub['none']:
                        state = 'none'
                    elif student in sub['zero']:
                        state = 'zero'
                    lacking = next((l for s, l in sub['partial'] if s == student), [])
                    if state or lacking:
                        items.append({'subject': sub['subject'], 'state': state, 'lacking': lacking})
                context['student_items'] = items
                context['undefined'] = full['undefined']
        else:
            context['class_report'] = missing_for_class(school_class, semester, year)
    return render(request, 'school/marks_missing.html', context)
