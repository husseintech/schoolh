"""تقسيم قاعات الامتحانات: تبادل عدد متساوٍ من الطلاب بين كل شعبتين.

الصفحة للقراءة والطباعة فقط: لا تغيّر صف أي طالب ولا تحفظ شيئاً في قاعدة البيانات.
"""
import re
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from .models import GRADE_LEVEL_CHOICES, Class, SchoolInfo, Student
from .views import arabic_sort_key, sort_students

MAX_EXAMS = 10
GRADE_NAMES = {number: label.replace('الصف ', '') for number, label in GRADE_LEVEL_CHOICES}
WEEKDAYS = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']
DEFAULT_SUBJECTS = ['تربية إسلامية', 'إنجليزي', 'عربي', 'تكنولوجيا', 'رياضيات', 'دراسات', 'علوم']


def class_section(name):
    """«5أ» ← «أ»، «الخامس ب» ← «ب»."""
    match = re.search(r'(?:^|[\s\d٠-٩/\-])([أ-ي])\s*$', (name or '').strip())
    return match.group(1) if match else ''


def class_label(school_class):
    """الاسم الكامل للطباعة: «5أ» ← «الخامس أ»."""
    grade = GRADE_NAMES.get(school_class.effective_grade_level)
    section = class_section(school_class.name)
    return f'{grade} {section}' if grade and section else school_class.name


def exchange_count(first, second):
    """عدد الطلاب الذين يخرجون من كل شعبة إلى الأخرى.

    يختار العدد الذي يترك أقل عدد من الطلاب دون زميل من الصف الآخر في القاعتين،
    وعند التساوي الأقرب إلى نصف الشعبة الأصغر، فلا تخرج شعبة صغيرة كلها من قاعتها.
    """
    return min(
        range(min(first, second) + 1),
        key=lambda n: (abs(first - 2 * n) + abs(second - 2 * n), abs(2 * n - min(first, second)), n),
    )


def _family_key(name):
    text = re.sub('[أإآ]', 'ا', name).replace('ة', 'ه').replace('ى', 'ي')
    text = re.sub(r'\b(عبد|ابو)\s+', r'\1', text)
    parts = [re.sub('^ال', '', part) for part in text.split()]
    return (parts[1], parts[2], parts[-1]) if len(parts) >= 4 else None


def _separate_brothers(first, second):
    """الرقم نفسه يعني الطاولة نفسها؛ نبدّل مع الجار إذا تقابل أخوان."""
    second = list(second)
    shared = min(len(first), len(second))

    def brothers(i, j):
        key = _family_key(first[i])
        return key is not None and key == _family_key(second[j])

    for i in range(shared):
        if brothers(i, i):
            for j in sorted(range(shared), key=lambda x: abs(x - i)):
                if j != i and not brothers(i, j) and not brothers(j, i):
                    second[i], second[j] = second[j], second[i]
                    break
    return second


def split_pair(first, second):
    """يعيد قائمتي القاعتين: ((باقون من الأول، قادمون من الثاني)، (قادمون من الأول، باقون من الثاني))."""
    n = exchange_count(len(first), len(second))
    first_stay, first_move = first[:len(first) - n], first[len(first) - n:]
    second_stay, second_move = second[:len(second) - n], second[len(second) - n:]
    return (
        (first_stay, _separate_brothers(first_stay, second_move)),
        (first_move, _separate_brothers(first_move, second_stay)),
    )


def _build_hall(host, first_class, second_class, first, second):
    total = len(first) + len(second)
    shared = min(len(first), len(second))
    # ارتفاع الصف بالمليمتر بحيث تبقى القاعة كاملة في ورقة A4 واحدة
    row_height = round(min(6.0, 192 / max(total, 1)), 2)
    larger = first_class if len(first) > len(second) else second_class
    return {
        'title': class_label(host),
        'total': total,
        'sections': [
            {'label': class_label(first_class), 'names': first, 'css': 'first'},
            {'label': class_label(second_class), 'names': second, 'css': 'second'},
        ],
        'row_height': f'{row_height:.2f}',
        'font_size': f'{min(10.5, row_height * 2.18):.2f}',
        'extra_from': shared + 1 if abs(len(first) - len(second)) else None,
        'extra_label': class_label(larger),
        'extra_count': abs(len(first) - len(second)),
    }


def _read_pairs(request, classes):
    pairs, used = [], set()
    for a, b in zip(request.GET.getlist('first'), request.GET.getlist('second')):
        if not a and not b:
            continue
        if a not in classes or b not in classes:
            raise ValueError('اختر القسم الأول والقسم الثاني في كل سطر.')
        if a == b:
            raise ValueError('لا يمكن تقسيم الشعبة مع نفسها.')
        if a in used or b in used:
            raise ValueError('كل شعبة تُستخدم في سطر واحد فقط.')
        used.update((a, b))
        pairs.append((classes[a], classes[b]))
    if not pairs:
        raise ValueError('اختر شعبتين على الأقل.')
    return pairs


def _read_exams(request):
    exams = []
    for subject, raw in zip(request.GET.getlist('subject'), request.GET.getlist('date')):
        subject = subject.strip()[:30]
        if not subject and not raw:
            continue
        day = None
        if raw:
            try:
                day = date.fromisoformat(raw)
            except ValueError:
                raise ValueError(f'تاريخ الامتحان {subject} غير صحيح.')
        exams.append({
            'subject': subject,
            'weekday': WEEKDAYS[day.weekday()] if day else '',
            'date': f'{day.day} / {day.month}' if day else '',
            'sort': day or date.max,
        })
    if not exams:
        raise ValueError('أدخل امتحانًا واحدًا على الأقل.')
    if len(exams) > MAX_EXAMS:
        raise ValueError(f'الحد الأقصى {MAX_EXAMS} امتحانات في الورقة.')
    return sorted(exams, key=lambda exam: exam['sort'])


@login_required
def exam_halls(request):
    if request.user.profile.role != 'admin':
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')

    class_list = sorted(Class.objects.all(), key=lambda c: arabic_sort_key(c.name))
    today = timezone.localdate()
    start_year = today.year if today.month >= 8 else today.year - 1
    default_title = 'الاختبارات النهائية'
    default_term = f'الفصل {"الثاني" if 2 <= today.month <= 7 else "الأول"} {start_year} – {start_year + 1}'

    if request.GET.get('print'):
        try:
            pairs = _read_pairs(request, {str(c.pk): c for c in class_list})
            exams = _read_exams(request)
            wanted = {c.pk for pair in pairs for c in pair}
            names = {pk: [] for pk in wanted}
            for student in sort_students(Student.objects.filter(student_class_id__in=wanted)):
                names[student.student_class_id].append(' '.join(student.full_name.split()))
            halls = []
            for first, second in pairs:
                for school_class in (first, second):
                    if not names[school_class.pk]:
                        raise ValueError(f'لا يوجد طلاب في {class_label(school_class)}.')
                own, other = split_pair(names[first.pk], names[second.pk])
                halls.append(_build_hall(first, first, second, *own))
                halls.append(_build_hall(second, first, second, *other))
        except ValueError as error:
            messages.error(request, str(error))
        else:
            info = SchoolInfo.objects.first()
            school_name = (info.name_ar if info else '') or 'ذكور المنصور الأساسية'
            if not school_name.startswith('مدرسة'):
                school_name = f'مدرسة {school_name}'
            return render(request, 'school/exam_halls_print.html', {
                'halls': halls,
                'exams': exams,
                'info': info,
                'school_name': school_name,
                'title': request.GET.get('title', '').strip()[:60] or default_title,
                'term': request.GET.get('term', '').strip()[:60] or default_term,
                'student_total': sum(hall['total'] for hall in halls),
            })

    counts = {}
    for class_id in Student.objects.filter(student_class__isnull=False).values_list('student_class_id', flat=True):
        counts[class_id] = counts.get(class_id, 0) + 1
    class_options = [{
        'id': c.pk, 'name': c.name, 'label': class_label(c), 'count': counts.get(c.pk, 0),
        'grade': c.effective_grade_level, 'section': class_section(c.name),
        'group': GRADE_NAMES.get(c.effective_grade_level, 'صفوف أخرى'),
    } for c in class_list]
    grades = sorted({o['grade'] for o in class_options if o['grade'] in GRADE_NAMES and o['section']})
    return render(request, 'school/exam_halls.html', {
        'class_options': class_options,
        'grades': [(g, GRADE_NAMES[g]) for g in grades],
        'default_subjects': DEFAULT_SUBJECTS,
        'max_exams': MAX_EXAMS,
        'title': request.GET.get('title') or default_title,
        'term': request.GET.get('term') or default_term,
    })
