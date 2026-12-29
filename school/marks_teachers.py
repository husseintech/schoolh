"""متابعة إدخال المعلمين للعلامات: لكل معلم مباحثه وصفوفه وما لم يُدخل منها.

- معلم كل مبحث في كل صف يُؤخذ من جدول الحصص في المنصة (بنوع المبحث، لأن الأسماء تختلف:
  «عربي» في الجدول و«اللغة العربية» في الإيسكول).
- الصفوف 1-4: لكل مبحث علامة واحدة من 100؛ الحالة: مُدخلة لكل الطلاب / لبعضهم / غير مُدخلة.
- الصف الخامس فما فوق: لكل امتحان (يومي أول، نصف الفصل، يومي ثاني، التقويم النوعي، النهائي) حالته.
  الامتحان الذي لم يُرصد بعد في أي صف من المرحلة يظهر «لم يبدأ» ولا يُحسب على المعلم.
- علامة الصفر تُعدّ مُدخلة، إلا إذا كانت كل علامات الامتحان في الصف أصفاراً (فهي غالباً غير مرصودة).
"""
from django.shortcuts import render
from django.utils import timezone

from .eschool_sync import admin_only
from .marks import AVG_TYPE, SEMESTERS, SchoolInfo, current_year, expected_types, type_key
from .marks_reports import TeacherLookup, class_level
from .models import Class, MarksSubject, Student, StudentMark

UNASSIGNED = 'غير محدد في جدول الحصص'


def _semester(request):
    try:
        value = int(request.GET.get('semester') or 1)
    except ValueError:
        value = 1
    return value if value in SEMESTERS else 1


def cell_state(entered, zeros, total):
    """full / partial / none، مع عدد من لم تُدخل علامته."""
    if not total:
        return {'state': 'empty', 'missing': 0}
    if entered == 0:                         # لا شيء، أو كلها أصفار
        return {'state': 'none', 'missing': total}
    missing = total - entered - zeros
    return {'state': 'full' if missing <= 0 else 'partial', 'missing': max(missing, 0)}


def missing_names(cell, students, done):
    """أسماء من لم تُدخل علامتهم في امتحان أُدخل لبعض الصف. غير المُدخل للصف كله لا تُسرد أسماؤه."""
    return [name for pk, name in students if pk not in done] if cell['state'] == 'partial' else []


def image_data(lines):
    """بيانات صورة النقص لكل معلم: مبحث ← شعبة ← امتحان ← أسماء الطلاب. يرسمها marks_missing_image.js."""
    teachers = {}
    for ln in lines:
        if ln['teacher'] == UNASSIGNED:
            continue
        sections = teachers.setdefault(ln['teacher'], {}).setdefault(ln['subject'], {})
        sections.setdefault(ln['class'], []).append({
            'exam': '' if ln['exam'] == 'العلامة' else ln['exam'], 'whole': ln['state'] == 'none',
            'missing': ln['missing'], 'total': ln['total'], 'names': ln['names']})
    return {teacher: [{'subject': subject, 'sections': [{'name': name, 'exams': exams} for name, exams in sections.items()]}
                      for subject, sections in subjects.items()]
            for teacher, subjects in teachers.items()}


def build(semester, year):
    teacher_of = TeacherLookup()
    classes = [c for c in Class.objects.order_by('name') if class_level(c) >= 1]
    roster = {c.pk: [] for c in classes}      # طلاب كل صف بترتيبهم في المنصة
    for pk, class_id, name in Student.objects.filter(student_class__in=classes).values_list('pk', 'student_class_id', 'full_name'):
        roster[class_id].append((pk, name))
    counts = {class_id: len(students) for class_id, students in roster.items()}
    subjects = {}
    for ms in MarksSubject.objects.filter(school_year=year, semester=semester, student_class__in=classes):
        subjects.setdefault(ms.student_class_id, []).append(ms)

    # من أُدخلت علامته في كل (صف، مبحث، امتحان)، ومن علامته صفر
    entered, zeros = {}, {}
    for m in (StudentMark.objects.filter(school_year=year, semester=semester, student__student_class__in=classes)
              .exclude(exam_type=AVG_TYPE).values('student_id', 'student__student_class_id', 'subject', 'exam_type',
                                                  'mark', 'grade_text')):
        key = (m['student__student_class_id'], m['subject'], type_key(m['exam_type']))
        if m['grade_text'] or (m['mark'] is not None and m['mark'] != 0):
            entered.setdefault(key, set()).add(m['student_id'])
        elif m['mark'] == 0:
            zeros.setdefault(key, set()).add(m['student_id'])
    # الامتحانات التي بدأ رصدها في المرحلة (الخامس فما فوق)
    upper_ids = {c.pk for c in classes if class_level(c) >= 5}
    started = {k[2] for k, v in entered.items() if v and k[0] in upper_ids}

    columns, col_keys = [], []
    junior, senior = {}, {}
    for school_class in classes:
        upper = class_level(school_class) >= 5
        total = counts[school_class.pk]
        for ms in sorted(subjects.get(school_class.pk, []), key=lambda s: s.subject):
            teachers = [t for t in teacher_of(school_class, ms.subject).split('، ') if t] or [UNASSIGNED]
            if upper:
                cells, gaps = {}, []
                for exam in expected_types(school_class, semester, ms.exam_type_list()):
                    k = type_key(exam)
                    if k not in col_keys:
                        col_keys.append(k)
                        columns.append(exam)
                    if k not in started:
                        cells[k] = {'state': 'notyet', 'missing': 0}
                        continue
                    key = (school_class.pk, ms.subject, k)
                    cell = cell_state(len(entered.get(key, ())), len(zeros.get(key, ())), total)
                    cells[k] = cell
                    if cell['state'] in ('none', 'partial'):
                        done = entered.get(key, set()) | zeros.get(key, set())
                        gaps.append({'exam': exam, **cell, 'names': missing_names(cell, roster[school_class.pk], done)})
                row = {'class': school_class, 'subject': ms.subject, 'cells': cells, 'gaps': gaps, 'total': total}
                target = senior
            else:
                got, zero = (set().union(*[v for k, v in source.items() if k[0] == school_class.pk and k[1] == ms.subject])
                             for source in (entered, zeros))
                cell = cell_state(len(got), len(zero - got), total)
                names = missing_names(cell, roster[school_class.pk], got | zero)
                gaps = [{'exam': 'العلامة', **cell, 'names': names}] if cell['state'] in ('none', 'partial') else []
                row = {'class': school_class, 'subject': ms.subject, 'cell': cell, 'gaps': gaps, 'total': total}
                target = junior
            for teacher in teachers:
                target.setdefault(teacher, []).append(row)

    def pack(groups, upper):
        out = []
        for teacher, rows in groups.items():
            missing = [r for r in rows if r['gaps']]
            out.append({'teacher': teacher, 'rows': rows, 'missing_rows': missing,
                        'gap_count': sum(len(r['gaps']) for r in rows), 'unassigned': teacher == UNASSIGNED})
        # الأكثر نقصاً أولاً، وغير المحدد في الجدول في الآخر
        out.sort(key=lambda t: (t['unassigned'], -t['gap_count'], t['teacher']))
        for t in out:
            if upper:
                for r in t['rows']:
                    r['row_cells'] = [r['cells'].get(k, {'state': 'na', 'missing': 0}) for k in col_keys]
        return out

    junior_list, senior_list = pack(junior, False), pack(senior, True)
    lines = []
    for stage, items in (('1-4', junior_list), ('5+', senior_list)):
        for t in items:
            for r in t['missing_rows']:
                for g in r['gaps']:
                    lines.append({'teacher': t['teacher'], 'class': r['class'].name, 'subject': r['subject'],
                                  'exam': g['exam'], 'state': g['state'], 'missing': g['missing'], 'total': r['total'],
                                  'names': g['names']})
    lines.sort(key=lambda ln: (ln['teacher'] == UNASSIGNED, ln['teacher']))
    summary = {}
    for ln in lines:
        summary.setdefault(ln['teacher'], []).append(ln)
    return {
        'junior': junior_list, 'senior': senior_list, 'columns': columns,
        'summary': list(summary.items()),
        'notyet': [c for c, k in zip(columns, col_keys) if k not in started],
        'lines': lines,
        'teachers_behind': len({ln['teacher'] for ln in lines if ln['teacher'] != UNASSIGNED}),
        'teachers_total': len({t['teacher'] for t in junior_list + senior_list if not t['unassigned']}),
    }


@admin_only
def marks_teachers(request):
    year, semester = current_year(), _semester(request)
    show_all = request.GET.get('show') == 'all'
    data = build(semester, year) if year else {'junior': [], 'senior': [], 'columns': [], 'notyet': [], 'lines': [],
                                               'teachers_behind': 0, 'teachers_total': 0}
    info = SchoolInfo.objects.first()
    return render(request, 'school/marks_teachers.html', {
        **data, 'year': year, 'semester': semester, 'semesters': SEMESTERS, 'show_all': show_all,
        'info': info, 'today': timezone.localdate(),
        'image_data': {
            'school': info.name_ar if info else '', 'year': year, 'semester': SEMESTERS[semester],
            'date': timezone.localdate().strftime('%Y/%m/%d'), 'teachers': image_data(data['lines'])},
    })


def default_semester():
    month = timezone.localdate().month
    return 1 if month >= 8 or month == 1 else 2


def teacher_missing(teacher):
    """ملخص قصير لما لم يُدخله المعلم نفسه في الفصلين (للوحة المعلم). None إن لم تكن له مباحث في العلامات."""
    year = current_year()
    if not year:
        return None
    from django.db.models import Max
    name, semesters, any_subject = teacher.full_name, [], False
    for semester in SEMESTERS:
        block = {'name': SEMESTERS[semester], 'items': [], 'subjects': 0, 'started': True}
        # فصل لم يبدأ رصد أي علامة فيه بعد: لا يُحسب على المعلم
        if not StudentMark.objects.filter(school_year=year, semester=semester).exclude(exam_type=AVG_TYPE).exists():
            block['started'] = False
            semesters.append(block)
            continue
        data = build(semester, year)
        mine = [t for t in data['junior'] + data['senior'] if t['teacher'] == name]
        block['subjects'] = sum(len(t['rows']) for t in mine)
        any_subject = any_subject or bool(mine)
        items = {}
        for ln in data['lines']:
            if ln['teacher'] != name:
                continue
            label = 'لم تُدخل' if ln['state'] == 'none' else f'ناقصة لـ {ln["missing"]} من {ln["total"]}'
            items.setdefault((ln['class'], ln['subject']), []).append(f'{ln["exam"]} ({label})')
        block['items'] = [{'class': c, 'subject': s, 'exams': e} for (c, s), e in items.items()]
        semesters.append(block)
    if not any_subject:
        return None
    last = StudentMark.objects.filter(school_year=year).aggregate(at=Max('synced_at'))['at']
    return {'semesters': semesters, 'has_gaps': any(b['items'] for b in semesters), 'last_sync': last}
