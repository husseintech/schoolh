"""تقارير العلامات للإدارة (للمدير فقط):

- الصفوف 1-4: قاعدتا اتساق التقدير، ومن يستحق شهادة التقدير.
- الصفوف 5 فما فوق: أوائل كل صف، وتوحيد علامتي الفنون والتربية البدنية لأوائل المستوى نفسه.
- ترشيح المستحقين لشهادات التقدير في قسم الترشيحات (بانتظار اعتماد المدير).

التقارير تقرأ فقط، ولا يكتب في قاعدة البيانات إلا زر الترشيح.
"""
from collections import Counter
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone

from .eschool_sync import admin_only, class_key, normalize
from .marks import SEMESTERS, SchoolInfo, current_year, grade_for, grade_key, is_excellent, mark_text, subject_summary
from .models import Class, MarksSubject, Nomination, Student, StudentMark, TeacherScheduleEntry, current_academic_year

NOMINATION_THRESHOLD = Decimal('90')
# تعرّف المبحث من كلمات اسمه، لأن الأسماء تختلف بين الإيسكول («اللغة العربية») وجدول الحصص («عربي»، «E»)
FAMILIES = {
    'math': {'exact': ('رياضيات',)},
    'pe': {'exact': ('رياضه', 'رياضيه'), 'prefix': ('بدني',)},
    'arabic': {'prefix': ('عربي',)},
    'english': {'exact': ('انجليزيه', 'انكليزيه', 'e', 'english')},
    'upbringing': {'exact': ('تنشئه', 'وطنيه')},
    'arts': {'prefix': ('فن',)},
    'religion': {'exact': ('دين', 'دينيه', 'اسلاميه')},
    'science': {'exact': ('علوم',)},
    'technology': {'prefix': ('تكنولوج',)},
    'social': {'exact': ('دراسات',)},
}


def class_level(school_class):
    key = class_key(school_class.name)
    if not key or key[0] == 'تمهيدي':
        return 0
    return key[0]


def plain(text):
    return normalize(text).lower()


def _tokens(name):
    return [t[2:] if t.startswith('ال') and len(t) > 3 else t for t in plain(name).replace('و ', ' ').split()]


def family(name):
    tokens = _tokens(name)
    for fam, rule in FAMILIES.items():
        if any(t in rule.get('exact', ()) or t.startswith(rule.get('prefix', ('\0',))) for t in tokens):
            return fam
    return None


def find_subject(subjects, fam):
    return next((s for s in subjects if family(s) == fam), None)


def _semester(request):
    try:
        value = int(request.GET.get('semester') or request.POST.get('semester') or 1)
    except ValueError:
        value = 1
    return value if value in SEMESTERS else 1


def _students_and_marks(school_class, semester, year):
    subjects = [s.subject for s in MarksSubject.objects.filter(school_year=year, semester=semester, student_class=school_class)]
    students = list(Student.objects.filter(student_class=school_class).order_by('display_order', 'full_name', 'id'))
    grouped = {}
    for m in StudentMark.objects.filter(school_year=year, semester=semester, student__in=students):
        grouped.setdefault((m.student_id, m.subject), []).append(m)
    return subjects, students, grouped


class TeacherLookup:
    """معلم المبحث في الصف من جدول الحصص (بالاسم نفسه، أو بنوع المبحث)."""

    def __init__(self):
        self.entries = {}
        for e in TeacherScheduleEntry.objects.select_related('teacher', 'subject').exclude(subject=None).exclude(student_class=None):
            self.entries.setdefault(e.student_class_id, set()).add((e.subject.name, e.teacher.full_name))

    def __call__(self, school_class, subject):
        fam, key = family(subject), plain(subject)
        names = sorted({t for name, t in self.entries.get(school_class.pk, ())
                        if plain(name) == key or (fam and family(name) == fam)})
        return '، '.join(names)


# ─── الصفوف 1-4 ──────────────────────────────────────────────────────────────

def junior_nominee(grades):
    """ممتاز في كل المواد، أو جيد جداً في مادة واحدة والباقي ممتاز (ويجب أن تكتمل التقديرات)."""
    if not grades or not all(grades.values()):
        return False
    lacking = [g for g in grades.values() if not is_excellent(g)]
    return not lacking or (len(lacking) == 1 and grade_key(lacking[0]) == grade_key('جيد جدا'))


def lower_grades(school_class, semester, year, teacher_of=None):
    subjects, students, grouped = _students_and_marks(school_class, semester, year)
    teacher_of = teacher_of or TeacherLookup()
    math, arabic = find_subject(subjects, 'math'), find_subject(subjects, 'arabic')
    english, upbringing = find_subject(subjects, 'english'), find_subject(subjects, 'upbringing')
    core = [s for s in (math, arabic, english) if s]
    rule_all, rule_up, nominees, graded = [], [], [], 0
    for student in students:
        summaries = {sub: subject_summary(grouped.get((student.pk, sub), [])) for sub in subjects}
        grades = {sub: s['grade'] for sub, s in summaries.items()}
        # «85 (جيد جداً)»: المعلم يُدخل رقماً، والقاعدة على التقدير
        label = {sub: f'{mark_text(s["average"])} ({s["grade"]})' if s['average'] is not None else s['grade']
                 for sub, s in summaries.items()}
        if subjects and all(grades.values()):
            graded += 1
        if junior_nominee(grades):
            nominees.append({'student': student, 'class': school_class,
                             'note': 'ممتاز في كل المواد' if all(is_excellent(g) for g in grades.values())
                             else 'جيد جداً في مادة واحدة والباقي ممتاز'})
        # القاعدة الأولى: ممتاز في الرياضيات والعربية والإنجليزية ← ممتاز في كل المواد
        if len(core) == 3 and all(is_excellent(grades[s]) for s in core):
            lacking = [(sub, label[sub]) for sub, g in grades.items() if g and not is_excellent(g)]
            if lacking:
                rule_all.append({'student': student, 'lacking': [
                    {'subject': sub, 'grade': g, 'teacher': teacher_of(school_class, sub)} for sub, g in lacking]})
        # القاعدة الثانية: ممتاز في العربية ← ممتاز في التنشئة
        if arabic and upbringing and is_excellent(grades[arabic]) and grades[upbringing] and not is_excellent(grades[upbringing]):
            rule_up.append({'student': student, 'grade': label[upbringing],
                            'teacher': teacher_of(school_class, upbringing)})
    return {'class': school_class, 'subjects': subjects, 'students': len(students), 'graded': graded,
            'rule_all': rule_all, 'rule_up': rule_up, 'nominees': nominees, 'core_found': len(core) == 3,
            'math': math, 'arabic': arabic, 'english': english, 'upbringing': upbringing}


def show(value):
    """عرض العلامة أو التقدير في المذكرة: 94 لا 94.00، والنص كما هو."""
    if value is None:
        return 'غير مرصودة'
    if isinstance(value, Decimal):
        return f'{value.normalize():f}'
    return str(value)


def _by_teacher(items):
    """يجمع المطلوب من كل معلم في مذكرة واحدة."""
    memo = {}
    for item in items:
        item['current_text'], item['required_text'] = show(item['current']), show(item['required'])
        memo.setdefault(item['teacher'] or 'معلم غير محدد في الجدول', []).append(item)
    return sorted(memo.items())


@admin_only
def marks_lower(request):
    year, semester = current_year(), _semester(request)
    classes = [c for c in Class.objects.all().order_by('name') if 0 < class_level(c) < 5]
    chosen = request.GET.get('class', '')
    teacher_of = TeacherLookup()
    reports = [lower_grades(c, semester, year, teacher_of) for c in classes if not chosen or str(c.pk) == chosen]
    fixes = []
    for r in reports:
        for row in r['rule_all']:
            for x in row['lacking']:
                fixes.append({'teacher': x['teacher'], 'student': row['student'], 'class': r['class'],
                              'subject': x['subject'], 'current': x['grade'], 'required': '90 فأعلى (ممتاز)',
                              'why': 'ممتاز في الرياضيات والعربية والإنجليزية'})
        for row in r['rule_up']:
            if not any(f['student'] == row['student'] and f['subject'] == r['upbringing'] for f in fixes):
                fixes.append({'teacher': row['teacher'], 'student': row['student'], 'class': r['class'],
                              'subject': r['upbringing'], 'current': row['grade'], 'required': '90 فأعلى (ممتاز)',
                              'why': 'ممتاز في اللغة العربية'})
    return render(request, 'school/marks_lower.html', {
        'reports': reports, 'classes': classes, 'selected_class': chosen, 'semester': semester, 'semesters': SEMESTERS,
        'year': year, 'info': SchoolInfo.objects.first(), 'today': timezone.localdate(), 'memo': _by_teacher(fixes),
    })


# ─── الصفوف 5 فما فوق ────────────────────────────────────────────────────────

def _mean(values):
    return (sum(values) / len(values)).quantize(Decimal('0.01')) if values else None


def senior_rows(school_class, semester, year):
    """لكل طالب: معدل كل مبحث، ومعدله العام، ومعدل المواد دون الفنون والبدنية (أساس الترتيب)."""
    subjects, students, grouped = _students_and_marks(school_class, semester, year)
    arts, pe = find_subject(subjects, 'arts'), find_subject(subjects, 'pe')
    core = [s for s in subjects if s not in (arts, pe)]
    rows = []
    for student in students:
        averages = {sub: subject_summary(grouped.get((student.pk, sub), []))['average'] for sub in subjects}
        missing = [s for s in subjects if averages[s] is None]
        core_done = bool(core) and all(averages[s] is not None for s in core)
        rows.append({
            'student': student, 'class': school_class, 'averages': averages, 'missing': missing,
            'core_avg': _mean([averages[s] for s in core]) if core_done else None,
            'overall': _mean(list(averages.values())) if subjects and not missing else None,
            'arts': averages.get(arts) if arts else None, 'pe': averages.get(pe) if pe else None,
        })
    return {'subjects': subjects, 'arts': arts, 'pe': pe, 'rows': rows, 'students': len(students)}


def _reference(values, threshold):
    """العلامة الموحّدة: ما يحدده المدير، وإلا الأكثر تكراراً بين الأوائل (وعند التساوي الأعلى)."""
    if threshold is not None:
        return threshold
    values = [v for v in values if v is not None]
    if not values:
        return None
    counts = Counter(values)
    return max(counts, key=lambda v: (counts[v], v))


def top_students(school_class, semester, year, count=5, data=None):
    data = data or senior_rows(school_class, semester, year)
    ranked = sorted([r for r in data['rows'] if r['core_avg'] is not None],
                    key=lambda r: (-r['core_avg'], r['student'].full_name))
    top = [dict(r, place=i) for i, r in enumerate(ranked[:count], 1)]
    waiting = [r for r in data['rows'] if r['core_avg'] is None]
    return dict(data, **{'class': school_class, 'top': top, 'waiting': waiting})


def senior_levels(semester, year, count, threshold, chosen=''):
    teacher_of = TeacherLookup()
    levels = {}
    for c in Class.objects.all().order_by('name'):
        if class_level(c) >= 5 and (not chosen or str(c.pk) == chosen):
            levels.setdefault(class_level(c), []).append(top_students(c, semester, year, count))
    result, fixes = [], []
    for level, reports in sorted(levels.items()):
        top = [row for r in reports for row in r['top']]
        refs = {'arts': _reference([r['arts'] for r in top], threshold),
                'pe': _reference([r['pe'] for r in top], threshold)}
        for r in reports:
            for row in r['top']:
                row['flags'] = {}
                for key in ('arts', 'pe'):
                    subject, ref = r[key], refs[key]
                    if subject and ref is not None and row[key] != ref:
                        row['flags'][key] = True
                        fixes.append({'teacher': teacher_of(r['class'], subject), 'student': row['student'],
                                      'class': r['class'], 'subject': subject, 'place': row['place'],
                                      'current': row[key], 'required': ref})
        result.append({'level': level, 'reports': reports, 'refs': refs})
    return result, fixes


@admin_only
def marks_top(request):
    year, semester = current_year(), _semester(request)
    try:
        count = max(1, min(int(request.GET.get('count') or 5), 20))
        raw = request.GET.get('threshold', '').strip()
        threshold = Decimal(raw).quantize(Decimal('0.01')) if raw else None
    except (ValueError, ArithmeticError):
        count, threshold = 5, None
    chosen = request.GET.get('class', '')
    levels, fixes = senior_levels(semester, year, count, threshold, chosen)
    for level in levels:
        for r in level['reports']:
            for row in r['top']:
                row['grade'] = grade_for(row['overall'])
    return render(request, 'school/marks_top.html', {
        'levels': levels, 'classes': [c for c in Class.objects.all().order_by('name') if class_level(c) >= 5],
        'selected_class': chosen, 'semester': semester, 'semesters': SEMESTERS, 'count': count,
        'threshold': threshold, 'year': year, 'info': SchoolInfo.objects.first(), 'today': timezone.localdate(),
        'memo': _by_teacher(fixes),
    })


# ─── الترشيح لشهادات التقدير ─────────────────────────────────────────────────

def nomination_candidates(semester, year):
    teacher_of = TeacherLookup()
    junior, senior = [], []
    for c in Class.objects.all().order_by('name'):
        level = class_level(c)
        if 0 < level < 5:
            junior += lower_grades(c, semester, year, teacher_of)['nominees']
        elif level >= 5:
            for row in senior_rows(c, semester, year)['rows']:
                if row['overall'] is not None and row['overall'] >= NOMINATION_THRESHOLD:
                    senior.append({'student': row['student'], 'class': c, 'note': f'المعدل {row["overall"]:g}',
                                   'overall': row['overall']})
    senior.sort(key=lambda r: (r['class'].name, -r['overall']))
    return junior, senior


@admin_only
def marks_nominate(request):
    year, semester = current_year(), _semester(request)
    academic_year, term = current_academic_year(), str(semester)
    junior, senior = nomination_candidates(semester, year)
    eligible = {row['student'].pk: row for row in junior + senior}
    existing = set(Nomination.objects.filter(category='excellence', academic_year=academic_year, term=term,
                                             student_id__in=eligible).values_list('student_id', flat=True))
    if request.method == 'POST':
        chosen = {int(x) for x in request.POST.getlist('student') if x.isdigit()} & set(eligible) - existing
        with transaction.atomic():
            for sid in chosen:
                row = eligible[sid]
                Nomination.objects.get_or_create(
                    student=row['student'], category='excellence', academic_year=academic_year, term=term,
                    defaults={'student_class': row['class'], 'nominated_by': request.user, 'status': 'pending'})
        messages.success(request, f'تم ترشيح {len(chosen)} طالباً لشهادة التفوق الدراسي، وهم بانتظار اعتمادك في صفحة شهادات التقدير.')
        return redirect(f'{request.path}?semester={semester}')
    for row in junior + senior:
        row['nominated'] = row['student'].pk in existing
    return render(request, 'school/marks_nominate.html', {
        'junior': junior, 'senior': senior, 'semester': semester, 'semesters': SEMESTERS, 'year': year,
        'academic_year': academic_year, 'new_count': len(set(eligible) - existing), 'threshold': NOMINATION_THRESHOLD,
    })


# ─── لوحة قسم العلامات ───────────────────────────────────────────────────────

@login_required
def marks_hub(request):
    """صفحة قسم العلامات: ملخص سريع وكل أدوات العلامات في مكان واحد."""
    role = getattr(getattr(request.user, 'profile', None), 'role', None)
    if role not in ('admin', 'teacher'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    year = current_year()
    marks = StudentMark.objects.filter(school_year=year)
    stats = marks.aggregate(last=Max('synced_at'), students=Count('student', distinct=True))
    stats['classes'] = MarksSubject.objects.filter(school_year=year).values('student_class').distinct().count()
    junior = [c.pk for c in Class.objects.all() if 0 < class_level(c) < 5]
    finals = marks.filter(exam_type__contains='نهائي')
    stats['finals'] = finals.exclude(student__student_class__in=junior).exists()
    stats['junior_graded'] = finals.filter(student__student_class__in=junior).exists()
    stats['pending'] = Nomination.objects.filter(status='pending', academic_year=current_academic_year()).count()
    from .results_sheet import guardian_class_id
    return render(request, 'school/marks_hub.html', {'year': year, 'stats': stats, 'is_admin': role == 'admin',
                                                      'is_guardian': guardian_class_id(request.user) is not None})
