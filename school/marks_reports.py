"""تقارير العلامات للإدارة: أوائل الصفوف 5 و6، وتقدير الصفوف 1-4. للمدير فقط، وتقرأ ولا تغيّر شيئاً."""
from decimal import Decimal

from django.shortcuts import render
from django.utils import timezone

from .eschool_sync import admin_only, class_key
from .marks import (ARTS, PE, SEMESTERS, SchoolInfo, current_year, grade_for, grade_key, is_excellent,
                    subject_summary)
from .models import Class, MarksSubject, Student, StudentMark


def class_level(school_class):
    key = class_key(school_class.name)
    if not key or key[0] == 'تمهيدي':
        return 0
    return key[0]


def _rows_by_student(school_class, semester, year):
    students = list(Student.objects.filter(student_class=school_class).order_by('display_order', 'full_name', 'id'))
    grouped = {}
    for m in StudentMark.objects.filter(school_year=year, semester=semester, student__in=students):
        grouped.setdefault((m.student_id, m.subject), []).append(m)
    return students, grouped


def top_students(school_class, semester, year, count=4, threshold=None):
    """ترتيب طلاب صف (5 فما فوق) بمعدل مباحثهم. شرط الأوائل أن تبلغ علامتا الفنون والبدنية الحدّ المطلوب."""
    subjects = [s.subject for s in MarksSubject.objects.filter(school_year=year, semester=semester, student_class=school_class)]
    students, grouped = _rows_by_student(school_class, semester, year)
    ranked = []
    per_student = {}
    for student in students:
        per_student[student.pk] = {sub: subject_summary(grouped.get((student.pk, sub), []))['average'] for sub in subjects}
    # الحد المطلوب للفنون والبدنية: رقم يحدده المدير، وإلا أعلى علامة في الصف نفسه
    limits = {}
    for special in (ARTS, PE):
        values = [v[special] for v in per_student.values() if v.get(special) is not None]
        limits[special] = threshold if threshold is not None else (max(values) if values else None)
    for student in students:
        averages, missing = {}, []
        for subject in subjects:
            avg = per_student[student.pk][subject]
            if avg is None:
                missing.append(subject)
            else:
                averages[subject] = avg
        reasons = []
        if missing:
            reasons.append('علامات غير مكتملة: ' + '، '.join(missing))
        for special in (ARTS, PE):
            limit = limits[special]
            if special in subjects and limit is not None and averages.get(special, Decimal('-1')) < limit:
                reasons.append(f'{special} دون {limit:g}')
        overall = (sum(averages.values()) / len(averages)).quantize(Decimal('0.01')) if averages and not missing else None
        ranked.append({'student': student, 'averages': averages, 'overall': overall, 'reasons': reasons,
                       'eligible': not reasons and overall is not None})
    eligible = sorted([r for r in ranked if r['eligible']], key=lambda r: (-r['overall'], r['student'].full_name))
    for place, row in enumerate(eligible, 1):
        row['place'] = place
    others = [r for r in ranked if not r['eligible']]
    return {'class': school_class, 'subjects': subjects, 'limits': limits, 'eligible': eligible, 'top': eligible[:count],
            'others': others, 'students': len(students)}


@admin_only
def marks_top(request):
    year = current_year()
    try:
        semester = int(request.GET.get('semester', '1'))
        count = max(1, min(int(request.GET.get('count', '4')), 20))
        raw = request.GET.get('threshold', '').strip()
        threshold = Decimal(raw) if raw else None
    except (ValueError, ArithmeticError):
        semester, count, threshold = 1, 4, None
    classes = [c for c in Class.objects.all().order_by('name') if class_level(c) >= 5]
    chosen = request.GET.get('class', '')
    reports = []
    for school_class in classes:
        if chosen and str(school_class.pk) != chosen:
            continue
        report = top_students(school_class, semester, year, count, threshold)
        for row in report['eligible'] + report['others']:
            row['grade'] = grade_for(row['overall'])
        reports.append(report)
    return render(request, 'school/marks_top.html', {
        'reports': reports, 'classes': classes, 'selected_class': chosen, 'semester': semester, 'semesters': SEMESTERS,
        'count': count, 'threshold': threshold, 'year': year, 'info': SchoolInfo.objects.first(),
        'today': timezone.localdate(),
    })


def _find(subjects, *words):
    for name in subjects:
        if any(w in name for w in words):
            return name
    return None


def lower_grades(school_class, semester, year):
    """طلاب الصفوف 1-4: الممتازون في كل المواد، ومن ينقصهم مادة أو مادتان، واختلاف تقدير التنشئة."""
    subjects = [s.subject for s in MarksSubject.objects.filter(school_year=year, semester=semester, student_class=school_class)]
    students, grouped = _rows_by_student(school_class, semester, year)
    upbringing = _find(subjects, 'التنشئة', 'الوطنية')
    math, arabic = _find(subjects, 'الرياضيات'), _find(subjects, 'اللغة العربية')
    all_excellent, near, mismatch, graded = [], [], [], 0
    for student in students:
        grades = {sub: subject_summary(grouped.get((student.pk, sub), []))['grade'] for sub in subjects}
        entered = {sub: g for sub, g in grades.items() if g}
        if not subjects or len(entered) < len(subjects):
            continue                      # تقديراته غير مكتملة بعد
        graded += 1
        lacking = {sub: g for sub, g in entered.items() if not is_excellent(g)}
        if not lacking:
            all_excellent.append(student)
        elif len(lacking) <= 2:
            near.append({'student': student, 'lacking': lacking, 'upbringing_lacks': upbringing in lacking})
        if upbringing and math and arabic:
            up, m, a = entered[upbringing], entered[math], entered[arabic]
            if grade_key(up) != grade_key(m) or grade_key(up) != grade_key(a):
                mismatch.append({'student': student, 'upbringing': up, 'math': m, 'arabic': a})
    return {'class': school_class, 'subjects': subjects, 'students': len(students), 'graded': graded,
            'all_excellent': all_excellent, 'near': near, 'mismatch': mismatch,
            'upbringing': upbringing, 'math': math, 'arabic': arabic}


@admin_only
def marks_lower(request):
    year = current_year()
    try:
        semester = int(request.GET.get('semester', '1'))
    except ValueError:
        semester = 1
    classes = [c for c in Class.objects.all().order_by('name') if 0 < class_level(c) < 5]
    chosen = request.GET.get('class', '')
    reports = [lower_grades(c, semester, year) for c in classes if not chosen or str(c.pk) == chosen]
    return render(request, 'school/marks_lower.html', {
        'reports': reports, 'classes': classes, 'selected_class': chosen, 'semester': semester, 'semesters': SEMESTERS,
        'year': year, 'info': SchoolInfo.objects.first(), 'today': timezone.localdate(),
    })
