"""جدول النتائج المدرسية الأساسية بتصميم الإيسكول نفسه، قابل للتعديل والحفظ والطباعة.

- المباحث في أعلى الجدول تختلف حسب المرحلة كما في الإيسكول: الصفوف 1-2، والصفوف 3-4،
  والصف الخامس فما فوق (تصميم موحد، ومعه أعمدة فحص الإكمال).
- يُنشأ الجدول أول مرة معبّأً من المنصة: بيانات الطلاب، ومعدل كل مبحث في كل فصل من مزامنة
  الإيسكول، والمعدل السنوي، وأيام الحضور (184 ناقص أيام الغياب المسجلة).
- كل خانة قابلة للتعديل، ويُحفظ الجدول كما هو حتى يُطبع متى شاء المدير.
- تواريخ التوقيع في أسفل الصفحة تُدخل مرة واحدة وتتكرر في كل الصفحات.
"""
import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .marks import APPROX, current_year, subject_summary
from .marks_reports import class_level, family, plain
from .models import Class, ResultsSheet, SchoolInfo, Student, StudentAbsence, StudentMark

SCHOOL_DAYS = 184
PER_PAGE = 25

# أسماء المباحث وترتيبها كما في جدول النتائج في الإيسكول
SUBJECTS = {
    'early': ['التربية الدينية', 'اللغة العربية', 'اللغة الإنجليزية', 'الرياضيات',
              'التربية الوطنية و الحياتية', 'التربية الرياضية'],
    'middle': ['التربية الدينية', 'اللغة العربية', 'اللغة الإنجليزية', 'الرياضيات', 'العلوم والحياة',
               'التنشئة الوطنية الاجتماعية', 'التربية الرياضية'],
    'upper': ['التربية الدينية', 'اللغة العربية', 'اللغة الإنجليزية', 'الرياضيات', 'العلوم والحياة',
              'الدراسات الاجتماعية', 'الفنون والحرف', 'التربية البدنية', 'التربية التكنولوجية والبرمجة'],
}
ORDINAL = {1: 'الأول', 2: 'الثاني', 3: 'الثالث', 4: 'الرابع', 5: 'الخامس', 6: 'السادس',
           7: 'السابع', 8: 'الثامن', 9: 'التاسع', 10: 'العاشر'}
SIGNERS = ['guardian', 'principal', 'director']
DATE_SLOTS = ['1', '2', 'c']             # الفصل الأول، الفصل الثاني، فحص الإكمال
FOOTER_KEYS = [f'{who}_{slot}_{part}' for who in SIGNERS for slot in DATE_SLOTS for part in ('d', 'm', 'y')]
ROW_TEXT_KEYS = ['name', 'national_id', 'nationality', 'birth_place', 'day', 'month', 'year',
                 'respect', 'attendance', 'repeated', 'result', 'notes']
# خيارات النتيجة السنوية كما في «إعادة احتساب النتائج» في الإيسكول
RESULT_CHOICES = ['ناجح ويرفع', 'يرفع', 'لم يستكمل متطلبات النجاح', 'يكلف بمهمة', 'أدى مهماته ويرفع',
                  'لم يرفع بسبب تجاوز نسبة الغياب المسموح', 'انتقل بتاريخ', 'ترك المدرسة بتاريخ']
DATED_CHOICES = ('انتقل بتاريخ', 'ترك المدرسة بتاريخ')     # التاريخ يُكتب في الملاحظات ويظهر في الجدول
PROMOTED_NOTE = 'لعدم الاستفادة من رسوبه.'
RESPECT_DEFAULT = 'جيد'
COMPLETION_MAX = 3                       # الراسب في 3 معدلات سنوية أو أقل يتقدم لفحص الإكمال


def is_admin(user):
    return getattr(getattr(user, 'profile', None), 'role', None) == 'admin'


def guardian_class_id(user):
    """الصف الذي يربيه المعلم، أو None."""
    teacher = getattr(user, 'teacher_profile', None)
    cls = getattr(teacher, 'guardian_class', None) if teacher else None
    return cls.pk if cls else None


def can_edit(user, school_class):
    return is_admin(user) or (guardian_class_id(user) is not None and guardian_class_id(user) == school_class.pk)


def stage(level):
    if level and level <= 2:
        return 'early'
    if level and level <= 4:
        return 'middle'
    return 'upper'


def section_letter(school_class):
    last = school_class.name.strip()[-1:]
    return '' if last.isdigit() else last


def year_range(school_year):
    try:
        start = int(str(school_year)[:4])
    except ValueError:
        start = date.today().year
    return date(start, 8, 1), date(start + 1, 7, 31)


def show(value):
    if value is None or value == '':
        return ''
    if isinstance(value, Decimal):
        value = value.normalize()
        return f'{value:f}'
    return str(value)


def cell_number(value):
    """رقم الخانة، ولو كان تقريبياً «≈76». يرفع استثناءً إن لم يكن رقماً."""
    return Decimal(str(value).strip().removeprefix(APPROX).strip())


def is_approx(value):
    return str(value or '').strip().startswith(APPROX)


def term_value(summary):
    """علامة الفصل في الجدول: المعدل الدقيق، وإلا الرقم التقريبي بعلامة ≈، وإلا التقدير."""
    if summary['average'] is None and summary['estimate'] is not None:
        return APPROX + show(summary['estimate'])
    return show(summary['average']) or summary['grade'] or ''


def annual(first, second):
    """المعدل السنوي كما في الإيسكول: متوسط الفصلين مقرّباً إلى أقرب عدد صحيح (56.5 ← 57)."""
    try:
        a, b = cell_number(first), cell_number(second)
    except Exception:
        return ''
    mean = show(((a + b) / 2).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    return APPROX + mean if is_approx(first) or is_approx(second) else mean


def suggested_result(marks):
    """«ناجح ويرفع» إذا اكتمل المعدل السنوي لكل المباحث ولم يقل أي منها عن 50."""
    values = []
    for triple in marks.values():
        try:
            value = cell_number(triple[2])
        except Exception:
            return ''
        if is_approx(triple[2]) and 48 <= value <= 52:
            return ''                    # قريب من حد النجاح ورقمه تقريبي: القرار للمدرسة
        values.append(value)
    return 'ناجح ويرفع' if values and all(v >= 50 for v in values) else ''


def failed_subjects(marks, subjects):
    """المباحث التي معدلها السنوي أقل من 50 (من خانات الجدول نفسه، بعد أي تعديل)."""
    out = []
    for subject in subjects:
        triple = (marks or {}).get(subject) or ['', '', '']
        try:
            value = cell_number(triple[2])
        except Exception:
            continue
        if value < 50:
            out.append(subject)
    return out


def completion_for(marks, subjects):
    """خانات فحص الإكمال: اسم المبحث والعلامة فارغة، لمن رسب في 1-3 معدلات سنوية فقط."""
    failed = failed_subjects(marks, subjects)
    if not 1 <= len(failed) <= COMPLETION_MAX:
        return [['', ''], ['', ''], ['', '']]
    return [[s, ''] for s in failed] + [['', '']] * (COMPLETION_MAX - len(failed))


def marks_complete(marks, subjects, sheet_stage):
    """اكتملت علامات السنة: معدل سنوي رقمي لكل مبحث (أو تقدير الفصلين إن كُتب نصاً في الصفوف 1-4)."""
    for subject in subjects:
        triple = (marks or {}).get(subject) or ['', '', '']
        try:
            cell_number(triple[2])
        except Exception:
            if sheet_stage == 'upper' or not (str(triple[0]).strip() and str(triple[1]).strip()):
                return False
    return bool(subjects)


def completion_empty(row):
    return not any(str(c).strip() for pair in (row.get('completion') or []) for c in pair)


def choice_of(result):
    """الخيار المحفوظ في النتيجة (الأطول أولاً حتى لا يُقرأ «ناجح ويرفع» على أنه «يرفع»)."""
    text = ' '.join(str(result or '').split())
    for choice in sorted(RESULT_CHOICES, key=len, reverse=True):
        if text.startswith(choice):
            return choice
    return ''


def compose_result(choice, notes):
    if choice in DATED_CHOICES and notes:
        return f'{choice} {notes}'
    return choice


def ensure_defaults(data):
    """مرة واحدة لكل جدول: «جيد» في احترام النظام، ومباحث الإكمال من المعدلات. يعيد True إن تغيّر شيء."""
    if data.get('defaults_v1'):
        return False
    for row in data.get('rows', []):
        if not str(row.get('respect', '')).strip():
            row['respect'] = RESPECT_DEFAULT
        row.setdefault('notes', '')
        if data.get('stage') == 'upper' and completion_empty(row):
            row['completion'] = completion_for(row.get('marks'), data.get('subjects', []))
    data['defaults_v1'] = True
    return True


# ─── العلامات الجزئية (قبل اكتمال امتحانات الفصل) ──────────────────────────────
# عند التفعيل يُكتب في خانة الفصل الفارغة مجموع العلامات المُدخلة حتى الآن، ويُحفظ ما كُتب في
# row['partial'] = {المبحث: {'0'|'1': القيمة}} حتى يُزال بالضبط عند الإلغاء. الخانة التي عدّلها
# المستخدم بيده تخرج من السجل فلا تُمس.

def partial_sources(school_class, school_year, subjects):
    """{student_id: {المبحث في الجدول: [(قيمة، مكتملة؟) للفصل الأول، للثاني]}}"""
    students = list(Student.objects.filter(student_class=school_class).values_list('pk', flat=True))
    grouped = {}
    for m in StudentMark.objects.filter(school_year=school_year, student_id__in=students):
        grouped.setdefault(m.student_id, {}).setdefault(m.subject, {}).setdefault(m.semester, []).append(m)
    out = {}
    for sid, by_subject in grouped.items():
        for subject in subjects:
            source = _match(subject, by_subject)
            pair = []
            for semester in (1, 2):
                rows = by_subject.get(source, {}).get(semester, []) if source else []
                summary = subject_summary(rows)
                full = term_value(summary)
                if full:
                    pair.append((full, True))
                    continue
                marks = [r.mark for r in summary['exams'] if r.mark is not None and not r.grade_text]
                pair.append((show(sum(marks, Decimal(0))), False) if marks else ('', False))
            out.setdefault(sid, {})[subject] = pair
    return out


def apply_partial(data, school_class, school_year):
    """يفعّل العلامات الجزئية أو يحدّثها. يعيد عدد الخانات التي تغيّرت."""
    data.setdefault('header', {})['partial'] = '1'
    sources = partial_sources(school_class, school_year, data.get('subjects', []))
    changed = 0
    for row in data.get('rows', []):
        src = sources.get(row.get('student'))
        record = row.get('partial') or {}
        marks = row.setdefault('marks', {})
        for subject in data.get('subjects', []):
            triple = marks.setdefault(subject, ['', '', ''])
            kept = record.get(subject) or {}
            for i in (0, 1):
                value, complete = (src or {}).get(subject, [('', False), ('', False)])[i]
                current = str(triple[i]).strip()
                key = str(i)
                if key in kept:
                    if current != kept[key]:          # عدّلها المستخدم: صارت له
                        kept.pop(key)
                        continue
                    new = value
                    if complete or not new:
                        kept.pop(key)
                    else:
                        kept[key] = new
                    if new != current:
                        triple[i] = new
                        changed += 1
                elif not current and value:
                    triple[i] = value
                    changed += 1
                    if not complete:
                        kept[key] = value
            if kept:
                record[subject] = kept
            else:
                record.pop(subject, None)
        if record:
            row['partial'] = record
        else:
            row.pop('partial', None)
    return changed


def remove_partial(data):
    """يزيل ما كتبته العلامات الجزئية فقط (ما لم يُعدَّل باليد). يعيد عدد الخانات المُفرغة."""
    data.setdefault('header', {})['partial'] = ''
    cleared = 0
    for row in data.get('rows', []):
        for subject, kept in (row.pop('partial', None) or {}).items():
            triple = (row.get('marks') or {}).get(subject)
            if not triple:
                continue
            for key, value in kept.items():
                i = int(key)
                if str(triple[i]).strip() == value:
                    triple[i] = ''
                    cleared += 1
    return cleared


def carry_partial(old_rows, new_rows):
    """عند الحفظ من المتصفح: يبقى سجل الخانات الجزئية لما لم يتغير فقط."""
    old = {r.get('student'): r.get('partial') for r in old_rows if r.get('student') is not None and r.get('partial')}
    for row in new_rows:
        record = old.get(row.get('student'))
        if not record:
            continue
        kept = {}
        for subject, cells in record.items():
            triple = (row.get('marks') or {}).get(subject) or ['', '', '']
            same = {k: v for k, v in cells.items() if str(triple[int(k)]).strip() == v}
            if same:
                kept[subject] = same
        if kept:
            row['partial'] = kept


# ─── انعكاس تعديل العلامات على الجدول المحفوظ (ومنه الشهادات) ─────────────────

def _same_completion(row, proposed):
    return [list(p) for p in row.get('completion') or []] == [list(p) for p in proposed]


def follow_marks(row, old_marks, subjects, upper):
    """بعد تغيّر العلامات: النتيجة ومباحث الإكمال تتبعها ما لم تُكتب باليد. يعيد True إن تغيّر شيء.

    من رسب في 1-3 معدلات سنوية تُكتب أسماء مباحثه في «فحص الإكمال»، وتبقى النتيجة السنوية فارغة.
    """
    before = (row.get('result', ''), json.dumps(row.get('completion') or []))
    marks = {s: (row.get('marks') or {}).get(s) or ['', '', ''] for s in subjects}
    if str(row.get('result', '')).strip() == suggested_result(old_marks):
        row['result'] = suggested_result(marks)
    if upper and (completion_empty(row) or _same_completion(row, completion_for(old_marks, subjects))):
        row['completion'] = completion_for(marks, subjects)
    return before != (row['result'] if 'result' in row else '', json.dumps(row.get('completion') or []))


def reflect_changes(data, before, after, override=()):
    """ينقل إلى الجدول ما تغيّر بين قراءتين من partial_sources، ويعيد عدد خانات الفصول المتغيّرة.

    الخانة التي كتبها المستخدم في الجدول بيده لا تُمس، إلا إذا كانت في override
    {(الطالب، المبحث، رقم الفصل)}: علامة عدّلها المدير الآن في سجل العلامات، فهي الأحدث.
    المعدل السنوي والنتيجة ومباحث الإكمال تتبع العلامات ما لم تُكتب باليد.
    """
    show_partial = bool(data.get('header', {}).get('partial'))
    subjects, upper = data.get('subjects', []), data.get('stage') == 'upper'
    empty = [('', False), ('', False)]
    changed = 0
    for row in data.get('rows', []):
        sid = row.get('student')
        if sid is None:
            continue
        marks, record = row.setdefault('marks', {}), row.get('partial') or {}
        old_marks = {s: list(marks.get(s) or ['', '', '']) for s in subjects}
        row_changed = False
        for subject in subjects:
            old_pair = before.get(sid, {}).get(subject, empty)
            new_pair = after.get(sid, {}).get(subject, empty)
            triple = marks.setdefault(subject, ['', '', ''])
            kept = record.get(subject) or {}
            for i in (0, 1):
                (old, _), (new, complete), key = old_pair[i], new_pair[i], str(i)
                if old_pair[i] == new_pair[i]:
                    continue
                current = str(triple[i]).strip()
                automatic = current in ('', old) or kept.get(key) == current
                if not automatic and not (complete and (sid, subject, i + 1) in override):
                    continue
                kept.pop(key, None)
                value = new if complete or show_partial else ''
                if value and not complete:
                    kept[key] = value
                if value != current:
                    triple[i] = value
                    changed += 1
                    row_changed = True
            if kept:
                record[subject] = kept
            else:
                record.pop(subject, None)
            previous = old_marks[subject]
            if triple[:2] != previous[:2] and str(previous[2]).strip() in ('', annual(previous[0], previous[1])):
                # المجموع الجزئي ليس علامة فصل: لا معدل سنوي قبل اكتمال الفصلين
                triple[2] = '' if kept else annual(triple[0], triple[1])
        if record:
            row['partial'] = record
        else:
            row.pop('partial', None)
        if row_changed:
            follow_marks(row, old_marks, subjects, upper)
    return changed


def sheet_snapshot(school_class, school_year):
    """يقفل جدول الصف المحفوظ ويقرأ مصادره قبل تغيير العلامات. None إن لم يُنشأ (سيُعبّأ كاملاً عند فتحه)."""
    sheet = ResultsSheet.objects.select_for_update().filter(student_class=school_class, school_year=school_year).first()
    if not sheet or not sheet.data.get('subjects'):
        return None
    return sheet, partial_sources(school_class, school_year, sheet.data['subjects'])


def reflect_marks(snapshot, school_class, school_year, touched=()):
    """بعد تغيير العلامات: يحدّث الجدول المحفوظ. touched = {(الطالب، المبحث كما في الإيسكول، الفصل)}."""
    if not snapshot:
        return 0
    sheet, before = snapshot
    data = sheet.data
    names = {}
    for sid, subject, semester in touched:
        names.setdefault((sid, semester), []).append(subject)
    override = {(sid, s, semester) for (sid, semester), synced in names.items()
                for s in data['subjects'] if _match(s, synced)}
    changed = reflect_changes(data, before, partial_sources(school_class, school_year, data['subjects']), override)
    if changed:
        sheet.save(update_fields=['data', 'updated_at'])
    return changed


def _match(subject, synced):
    """اسم المبحث في الجدول ← اسمه في علامات الإيسكول المزامنة (بالاسم نفسه، ثم بنوع المبحث)."""
    key = plain(subject)
    for name in synced:
        if plain(name) == key:
            return name
    fam = family(subject)
    return next((name for name in synced if fam and family(name) == fam), None)


def student_row(student, subjects, marks_by_subject, absences, days=SCHOOL_DAYS):
    birth = student.birth_date
    marks = {}
    for subject in subjects:
        source = _match(subject, marks_by_subject)
        values = []
        for semester in (1, 2):
            rows = marks_by_subject.get(source, {}).get(semester, []) if source else []
            summary = subject_summary(rows)
            values.append(term_value(summary))
        values.append(annual(values[0], values[1]) if values[0] and values[1] else '')
        marks[subject] = values
    return {
        'student': student.pk, 'name': student.full_name, 'national_id': student.student_id,
        'nationality': 'فلسطينية', 'birth_place': student.birth_place,
        'day': f'{birth.day:02d}' if birth else '', 'month': f'{birth.month:02d}' if birth else '',
        'year': str(birth.year) if birth else '',
        'marks': marks, 'respect': RESPECT_DEFAULT, 'attendance': str(max(days - absences, 0)),
        'auto_attendance': str(max(days - absences, 0)),
        'repeated': '', 'completion': completion_for(marks, subjects), 'result': suggested_result(marks), 'notes': '',
    }


def school_days(data):
    try:
        days = int(str((data or {}).get('header', {}).get('days') or SCHOOL_DAYS))
    except ValueError:
        days = SCHOOL_DAYS
    return days if 1 <= days <= 366 else SCHOOL_DAYS


def platform_rows(school_class, school_year, subjects, days=SCHOOL_DAYS):
    students = list(Student.objects.filter(student_class=school_class).order_by('display_order', 'full_name', 'id'))
    grouped = {}
    for m in StudentMark.objects.filter(school_year=school_year, student__in=students):
        grouped.setdefault(m.student_id, {}).setdefault(m.subject, {}).setdefault(m.semester, []).append(m)
    start, end = year_range(school_year)
    absences = {}
    for sid in StudentAbsence.objects.filter(student__in=students, absence_date__range=(start, end)).values_list('student_id', flat=True):
        absences[sid] = absences.get(sid, 0) + 1
    return [student_row(s, subjects, grouped.get(s.pk, {}), absences.get(s.pk, 0), days) for s in students]


def new_sheet_data(school_class, school_year, days=SCHOOL_DAYS):
    level = class_level(school_class)
    subjects = SUBJECTS[stage(level)]
    info = SchoolInfo.objects.first()
    school_name = (info.name_ar if info else '').replace('مدرسة', '').strip()
    guardian = school_class.guardian.full_name if school_class.guardian_id else ''
    return {
        'stage': stage(level), 'subjects': subjects,
        'header': {
            'title': 'جدول النتائج المدرسية الأساسية', 'year': school_year.replace('-', '\\'),
            'grade': f'الصف {ORDINAL.get(level, level)} الأساسي', 'section': section_letter(school_class),
            'directorate': 'مديرية يطا', 'school': school_name or 'ذكور المنصور الاساسيه',
            'national_number': (info.national_number if info else '') or '23112023',
            'address': 'الخليل/يطا', 'guardian': guardian, 'days': str(days),
        },
        'footer': {k: '' for k in FOOTER_KEYS},
        'rows': _lower_no_completion(platform_rows(school_class, school_year, subjects, days), stage(level)),
        'defaults_v1': True, 'attendance_v1': True,
    }


def _lower_no_completion(rows, sheet_stage):
    # فحص الإكمال في جدول الصف الخامس فما فوق فقط
    if sheet_stage != 'upper':
        for row in rows:
            row['completion'] = [['', ''], ['', ''], ['', '']]
    return rows


def refresh_attendance(data, school_class, school_year, fill_blank=False):
    """حضور كل طالب = أيام الدوام ناقص غيابه المسجل الآن، إلا ما كُتب باليد. يعيد True إن تغيّر شيء.

    auto_attendance آخر رقم كتبته المنصة: ما دام الحضور يساويه فهو محسوب ويتبع الغياب والأيام.
    الجداول المحفوظة قبل هذا الحقل لم يكن فيها حضور مكتوب باليد، فتُحسب كلها مرة واحدة.
    """
    first_time = not data.get('attendance_v1')
    days, absences, changed = school_days(data), absences_by_student(school_class, school_year), first_time
    data['attendance_v1'] = True
    for row in data.get('rows', []):
        if row.get('student') is None:
            continue
        current, value = str(row.get('attendance', '')).strip(), str(max(days - absences.get(row['student'], 0), 0))
        if first_time or (current and current == row.get('auto_attendance')) or (fill_blank and not current):
            changed = changed or (current, row.get('auto_attendance')) != (value, value)
            row['attendance'] = row['auto_attendance'] = value
    return changed


def fill_empty(data, school_class, school_year):
    """يعبّئ الخانات الفارغة فقط من المنصة ويضيف الطلاب الجدد، ولا يمس ما عدّله المدير."""
    fresh = {r['student']: r for r in platform_rows(school_class, school_year, data['subjects'], school_days(data))}
    seen = set()
    added = filled = 0
    for row in data['rows']:
        source = fresh.get(row.get('student'))
        if not source:
            continue
        seen.add(row['student'])
        for key in ROW_TEXT_KEYS:
            if not str(row.get(key, '')).strip() and source.get(key):
                row[key] = source[key]
                filled += 1
        marks = row.setdefault('marks', {})
        for subject, triple in source['marks'].items():
            current = marks.setdefault(subject, ['', '', ''])
            for i in range(3):
                if not str(current[i]).strip() and triple[i]:
                    current[i] = triple[i]
                    filled += 1
        # مباحث الإكمال من المعدلات (بعد تعبئتها)، إن كانت خانات الإكمال فارغة
        if data.get('stage') == 'upper' and completion_empty(row):
            proposed = completion_for(marks, data['subjects'])
            if not completion_empty({'completion': proposed}):
                row['completion'] = proposed
                filled += 1
    for sid, source in fresh.items():
        if sid not in seen:
            if data.get('stage') != 'upper':
                source['completion'] = [['', ''], ['', ''], ['', '']]
            data['rows'].append(source)
            added += 1
    return added, filled


def clean_data(raw, subjects):
    """يقبل من المتصفح نصوصاً قصيرة فقط وبالبنية المعروفة."""
    def text(value, limit=60):
        return str(value if value is not None else '').strip()[:limit]

    header = {k: text(v, 120) for k, v in (raw.get('header') or {}).items() if isinstance(k, str)}
    footer = {k: text((raw.get('footer') or {}).get(k), 4) for k in FOOTER_KEYS}
    rows = []
    for item in (raw.get('rows') or [])[:200]:
        if not isinstance(item, dict):
            continue
        row = {k: text(item.get(k), 120 if k in ('name', 'result', 'notes') else 40) for k in ROW_TEXT_KEYS}
        sid = item.get('student')
        row['student'] = sid if isinstance(sid, int) else None
        row['auto_attendance'] = text(item.get('auto_attendance'), 4)      # كما رآها المستخدم: يُعرف به ما عدّله بيده
        marks = item.get('marks') or {}
        row['marks'] = {s: [text(v, 12) for v in (list(marks.get(s) or []) + ['', '', ''])[:3]] for s in subjects}
        completion = list(item.get('completion') or [])
        row['completion'] = [[text(p[0] if len(p) > 0 else '', 40), text(p[1] if len(p) > 1 else '', 12)]
                             for p in (completion + [[], [], []])[:3] if isinstance(p, list)] or [['', '']] * 3
        rows.append(row)
    return {'header': header, 'footer': footer, 'rows': rows}


def year_days(school_year):
    """عدد أيام الدوام المعتمد لهذا العام: ما حُدد في جداوله، وإلا 184."""
    for data in ResultsSheet.objects.filter(school_year=school_year).values_list('data', flat=True)[:1]:
        return school_days(data)
    return SCHOOL_DAYS


def absences_by_student(school_class, school_year):
    start, end = year_range(school_year)
    counts = {}
    for sid in StudentAbsence.objects.filter(student__student_class=school_class,
                                             absence_date__range=(start, end)).values_list('student_id', flat=True):
        counts[sid] = counts.get(sid, 0) + 1
    return counts


@login_required
def results_sheets(request):
    year = current_year() or ''
    mine = guardian_class_id(request.user)
    if not is_admin(request.user):
        if mine is None:
            messages.error(request, 'الجدول المدرسي متاح للإدارة ولمربي الصف فقط')
            return redirect('dashboard')
        return redirect('results_sheet', class_id=mine)
    classes = [c for c in Class.objects.select_related('guardian').order_by('name') if class_level(c) >= 1]
    saved = {s.student_class_id: s for s in ResultsSheet.objects.filter(school_year=year)}
    items = [{'class': c, 'sheet': saved.get(c.pk), 'stage': stage(class_level(c)),
              'students': c.students.count()} for c in classes]
    return render(request, 'school/results_sheets.html', {
        'items': items, 'year': year, 'sem_days': semester_days(year),
        'signers': [('guardian', 'مربي/ـة الصف'), ('principal', 'مدير/ـة المدرسة'), ('director', 'مدير عام التربية والتعليم')],
        'slots': [('1', 'الفصل الأول'), ('2', 'الفصل الثاني'), ('c', 'فحص الإكمال')],
    })


def semester_days(school_year):
    """(أيام الفصل الأول، أيام الفصل الثاني) المعتمدة للجداول والشهادات معاً.

    مجموعهما هو العدد في رأس الجدول، وأيام الفصل الأول في إعدادات الشهادات؛ وقبل إدخالها يُقسم المجموع نصفين.
    """
    total, first = year_days(school_year), None
    for data in ResultsSheet.objects.filter(school_year=school_year).values_list('data', flat=True):
        saved = str(((data or {}).get('certs') or {}).get('settings', {}).get('sem1_days') or '')
        if saved.isdigit():
            first = int(saved)
            break
    if first is None or not 0 < first < total:
        first = total // 2
    return first, total - first


def parse_semester_days(post):
    """((الأول، الثاني) أو None إن تُركا فارغين، رسالة الخطأ)."""
    raw = [str(post.get(k, '')).strip() for k in ('sem1_days', 'sem2_days')]
    if not any(raw):
        return None, ''
    try:
        days = tuple(int(v) for v in raw)          # يقبل الأرقام العربية أيضاً
    except ValueError:
        return None, 'اكتب عدد أيام الفصل الأول والفصل الثاني معاً بالأرقام'
    if not all(1 <= d <= 200 for d in days):
        return None, 'عدد أيام كل فصل يجب أن يكون بين 1 و200'
    return days, ''


def update_all_sheets(year, user, days=None, dates=None, cert_settings=None):
    """أيام الفصلين وتواريخ التوقيع وإعدادات الشهادات لكل صفوف العام دفعة واحدة. يعيد عدد الجداول.

    الجداول التي لم تُنشأ بعد تُنشأ الآن. وأيام حضور كل طالب تُحسب على العدد الجديد إلا ما عُدّل يدوياً.
    """
    total = sum(days) if days else None
    with transaction.atomic():
        existing = set(ResultsSheet.objects.filter(school_year=year).values_list('student_class_id', flat=True))
        for school_class in Class.objects.select_related('guardian'):
            if class_level(school_class) >= 1 and school_class.pk not in existing:
                ResultsSheet.objects.create(student_class=school_class, school_year=year, updated_by=user,
                                            data=new_sheet_data(school_class, year, total or year_days(year)))
        sheets = list(ResultsSheet.objects.select_for_update().filter(school_year=year).select_related('student_class'))
        settings = next((s.data['certs']['settings'] for s in sheets if (s.data.get('certs') or {}).get('settings')), {})
        settings = {**settings, **(cert_settings or {})}
        if days:
            settings['sem1_days'] = str(days[0])
        for sheet in sheets:
            data = sheet.data
            if days:
                data.setdefault('header', {})['days'] = str(total)
                refresh_attendance(data, sheet.student_class, year, fill_blank=True)
            if settings:
                data.setdefault('certs', {})['settings'] = settings
            data.setdefault('footer', {}).update(dates or {})
            sheet.updated_by = user
            sheet.save()
    return len(sheets)


@login_required
@require_POST
def results_sheets_bulk(request):
    """للإدارة: أيام دوام الفصلين وتواريخ التوقيع لكل جداول العام وشهاداتها دفعة واحدة.

    التواريخ الفارغة في النموذج لا تغيّر شيئاً.
    """
    if not is_admin(request.user):
        messages.error(request, 'هذا الإجراء للإدارة فقط')
        return redirect('dashboard')
    year = current_year() or ''
    days, error = parse_semester_days(request.POST)
    if error:
        messages.error(request, error)
        return redirect('results_sheets')
    dates = {k: request.POST.get(k, '').strip()[:4] for k in FOOTER_KEYS if request.POST.get(k, '').strip()}
    if not days and not dates:
        messages.error(request, 'لم تكتب عدد الأيام ولا أي تاريخ')
        return redirect('results_sheets')
    changed = update_all_sheets(year, request.user, days, dates)
    parts = []
    if days:
        parts.append(f'أيام الدوام ({days[0]} للفصل الأول + {days[1]} للثاني = {sum(days)})')
    if dates:
        parts.append(f'{len(dates)} خانة من تواريخ التوقيع')
    messages.success(request, f'تم تطبيق {" و".join(parts)} على {changed} جدولاً وشهاداتها.')
    return redirect('results_sheets')


@login_required
def results_sheet(request, class_id):
    school_class = get_object_or_404(Class.objects.select_related('guardian'), pk=class_id)
    if not can_edit(request.user, school_class):
        messages.error(request, 'تستطيع فتح جدول الصف الذي تربيه فقط')
        return redirect('dashboard')
    year = current_year() or ''
    if not year:
        messages.error(request, 'لا توجد علامات مزامنة بعد لتحديد السنة الدراسية.')
        return redirect('results_sheets')
    sheet = ResultsSheet.objects.filter(student_class=school_class, school_year=year).first()
    created = sheet is None
    if created:
        sheet = ResultsSheet.objects.create(student_class=school_class, school_year=year, updated_by=request.user,
                                            data=new_sheet_data(school_class, year, year_days(year)))
    else:
        changed = ensure_defaults(sheet.data)
        changed = refresh_attendance(sheet.data, school_class, year) or changed
        # العلامات الجزئية مفعّلة: تُحدَّث بما أُدخل منذ آخر فتح (وتحل محلها العلامة الكاملة حين تكتمل)
        if sheet.data.get('header', {}).get('partial'):
            changed = apply_partial(sheet.data, school_class, year) or changed
        if changed:
            sheet.save(update_fields=['data'])
    return render(request, 'school/results_sheet.html', {
        'sheet': sheet, 'data': sheet.data, 'school_class': school_class, 'created': created,
        'per_page': PER_PAGE, 'logo': '/static/images/palestine_logo.png', 'is_admin': is_admin(request.user),
    })


@login_required
@require_POST
def results_sheet_save(request, class_id):
    sheet = get_object_or_404(ResultsSheet.objects.select_related('student_class'), student_class_id=class_id,
                              school_year=current_year() or '')
    if not can_edit(request.user, sheet.student_class):
        return JsonResponse({'ok': False, 'error': 'ليس لديك صلاحية على هذا الجدول'}, status=403)
    action = request.POST.get('action', 'save')
    data, refresh = sheet.data, False
    if action == 'save':
        try:
            raw = json.loads(request.POST.get('data', '{}'))
        except ValueError:
            return JsonResponse({'ok': False, 'error': 'بيانات غير مفهومة'}, status=400)
        cleaned = clean_data(raw, data['subjects'])
        partial_flag, days = data['header'].get('partial', ''), str(school_days(data))
        data['header'].update(cleaned['header'])
        data['header']['partial'] = partial_flag          # يتغير بزره فقط
        data['header']['days'] = days                     # من إعدادات الإدارة لكل الصفوف فقط
        data['footer'] = cleaned['footer']
        carry_partial(data.get('rows', []), cleaned['rows'])
        old_rows = {r.get('student'): r for r in data.get('rows', []) if r.get('student') is not None}
        for row in cleaned['rows']:
            old = {s: ((old_rows.get(row['student']) or {}).get('marks') or {}).get(s) or ['', '', ''] for s in data['subjects']}
            if row['student'] in old_rows and old != row['marks']:
                refresh = follow_marks(row, old, data['subjects'], data.get('stage') == 'upper') or refresh
        data['rows'] = cleaned['rows']
        refresh_attendance(data, sheet.student_class, sheet.school_year)
        message = 'تم حفظ الجدول.'
    elif action == 'fill':
        added, filled = fill_empty(data, sheet.student_class, sheet.school_year)
        refresh_attendance(data, sheet.student_class, sheet.school_year, fill_blank=True)
        if data.get('header', {}).get('partial'):
            filled += apply_partial(data, sheet.student_class, sheet.school_year)
        message = f'عُبّئت {filled} خانة فارغة من المنصة، وأضيف {added} طالباً جديداً.'
    elif action == 'partial_on':
        changed = apply_partial(data, sheet.student_class, sheet.school_year)
        message = (f'أُدرجت العلامات المُدخلة حتى الآن في {changed} خانة.'
                   if changed else 'فُعّلت العلامات الجزئية، ولا توجد خانات فارغة لها علامات مُدخلة.')
    elif action == 'partial_off':
        cleared = remove_partial(data)
        message = f'أُزيلت العلامات الجزئية من {cleared} خانة. الخانات التي عدّلتها بيدك بقيت كما هي.'
    elif action == 'reset':
        data = new_sheet_data(sheet.student_class, sheet.school_year, school_days(sheet.data))
        data['footer'] = sheet.data.get('footer') or data['footer']
        if sheet.data.get('certs'):
            data['certs'] = sheet.data['certs']      # ملاحظات الشهادات وإعداداتها لا تضيع بإعادة الإنشاء
        if sheet.data.get('header', {}).get('partial'):
            apply_partial(data, sheet.student_class, sheet.school_year)
        message = 'أعيد إنشاء الجدول من بيانات المنصة.'
    else:
        return JsonResponse({'ok': False, 'error': 'إجراء غير معروف'}, status=400)
    with transaction.atomic():
        sheet.data = data
        sheet.updated_by = request.user
        sheet.save()
    if request.headers.get('x-requested-with') == 'fetch':
        return JsonResponse({'ok': True, 'message': message, 'refresh': refresh, 'saved': sheet.updated_at.strftime('%Y/%m/%d %H:%M')})
    messages.success(request, message)
    return redirect('results_sheet', class_id=class_id)


@login_required
def results_decisions(request, class_id):
    """النتيجة السنوية والملاحظات والسمات والصفوف المعادة لكل طالب (مثل «إعادة احتساب النتائج» في الإيسكول)."""
    school_class = get_object_or_404(Class.objects.select_related('guardian'), pk=class_id)
    if not can_edit(request.user, school_class):
        messages.error(request, 'تستطيع فتح جدول الصف الذي تربيه فقط')
        return redirect('dashboard')
    year = current_year() or ''
    sheet = ResultsSheet.objects.filter(student_class=school_class, school_year=year).first()
    if not sheet:
        return redirect('results_sheet', class_id=class_id)
    data = sheet.data
    if ensure_defaults(data):
        sheet.save(update_fields=['data'])
    rows = data.get('rows', [])
    if request.method == 'POST':
        def text(name, i, limit):
            return ' '.join(request.POST.get(f'{name}_{i}', '').split())[:limit]
        with transaction.atomic():
            sheet = ResultsSheet.objects.select_for_update().get(pk=sheet.pk)
            data = sheet.data
            rows = data.get('rows', [])
            for i, row in enumerate(rows):
                if f'choice_{i}' not in request.POST:
                    continue
                choice = text('choice', i, 60)
                notes = text('notes', i, 120)
                row['notes'] = notes
                if choice != '__keep__':        # «كما في الجدول»: نتيجة كُتبت يدوياً وليست من الخيارات
                    row['result'] = compose_result(choice if choice in RESULT_CHOICES else '', notes)
                row['respect'] = text('respect', i, 40)
                row['repeated'] = text('repeated', i, 40)
            sheet.data = data
            sheet.updated_by = request.user
            sheet.save()
        messages.success(request, 'تم حفظ النتائج والملاحظات، وظهرت في الجدول المدرسي.')
        return redirect('results_decisions', class_id=class_id)
    items = []
    for i, row in enumerate(rows):
        choice = choice_of(row.get('result'))
        notes = row.get('notes', '')
        if choice in DATED_CHOICES and not notes:
            notes = str(row.get('result', ''))[len(choice):].strip()
        items.append({
            'i': i, 'name': row.get('name', ''), 'choice': choice, 'notes': notes,
            'free_result': '' if choice else row.get('result', ''),
            'respect': row.get('respect', ''), 'repeated': row.get('repeated', ''),
            'failed': failed_subjects(row.get('marks'), data.get('subjects', [])),
            'complete': marks_complete(row.get('marks'), data.get('subjects', []), data.get('stage')),
            'completion': [p[0] for p in row.get('completion') or [] if p and str(p[0]).strip()],
        })
    return render(request, 'school/results_decisions.html', {
        'school_class': school_class, 'sheet': sheet, 'items': items, 'choices': RESULT_CHOICES,
        'dated': DATED_CHOICES, 'promoted_note': PROMOTED_NOTE, 'upper': data.get('stage') == 'upper',
        'is_admin': is_admin(request.user), 'year': year,
    })
