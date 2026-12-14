"""مزامنة غياب الطلاب من بوابة الإيسكول عبر إضافة Chrome (للمدير فقط).

الإضافة تقرأ البيانات من متصفح المدير وترسلها إلى هذه الصفحة. لا يُحفظ شيء
قبل ضغط «دمج»، والدمج يضيف أيام الغياب الناقصة فقط ولا يحذف أي سجل.
"""
import io
import json
import re
import zipfile
from datetime import date
from functools import wraps
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from .models import Class, Student, StudentAbsence

EXTENSION_DIR = Path(__file__).resolve().parent / 'eschool_extension'

ORDINALS = {
    'الاول': 1, 'الثاني': 2, 'الثالث': 3, 'الرابع': 4, 'الخامس': 5, 'السادس': 6,
    'السابع': 7, 'الثامن': 8, 'التاسع': 9, 'العاشر': 10,
    'الحادي عشر': 11, 'الثاني عشر': 12,
}


def admin_only(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if getattr(getattr(request.user, 'profile', None), 'role', None) != 'admin':
            messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
            return redirect('dashboard')
        return view(request, *args, **kwargs)
    return wrapper


def normalize(value):
    value = re.sub(r'[ً-ٰٟـ]', '', str(value or ''))
    value = value.translate(str.maketrans('أإآٱىة', 'اااايه'))
    return ' '.join(value.split())


def name_key(value):
    # «عبد الله» و«عبدالله» اسم واحد
    return normalize(value).replace(' ', '')


def class_key(name):
    """«الأول الأساسي أ» (الإيسكول) و«1أ» (منصتنا) يعطيان المفتاح نفسه."""
    text = normalize(name)
    if 'تمهيدي' in text:
        return ('تمهيدي', '')
    compact = re.fullmatch(r'(\d{1,2})\s*[-/]?\s*(\D?)', text)
    if compact:
        return (int(compact.group(1)), compact.group(2).strip())
    # الأطول أولاً حتى لا يُقرأ «الثاني عشر» على أنه «الثاني»
    for word in sorted(ORDINALS, key=len, reverse=True):
        if text.startswith(word + ' '):
            last = text.split()[-1]
            return (ORDINALS[word], last if len(last) == 1 else '')
    return None


def parse_payload(raw):
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get('classes'), list):
        raise ValueError('صيغة غير معروفة')
    return data


def _parse_day(value):
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        return None
    return day if day <= timezone.localdate() else None


def build_plan(data):
    classes = {}
    for cls in Class.objects.all():
        key = class_key(cls.name)
        if key:
            classes.setdefault(key, []).append(cls)

    by_class, by_name = {}, {}
    for student in Student.objects.select_related('student_class'):
        key = name_key(student.full_name)
        by_class.setdefault((student.student_class_id, key), []).append(student)
        by_name.setdefault(key, []).append(student)

    existing = set(StudentAbsence.objects.values_list('student_id', 'absence_date'))
    rows, problems, to_create, seen = [], [], [], set()

    for entry in data['classes']:
        eschool_name = str(entry.get('name', ''))
        matches = classes.get(class_key(eschool_name), [])
        school_class = matches[0] if len(matches) == 1 else None
        if school_class is None:
            problems.append(f'لم أجد صفاً مطابقاً في المنصة لـ «{eschool_name}»')

        students = []
        for item in entry.get('students', []):
            name = str(item.get('name', ''))
            absences, new_days, student, note = [], 0, None, ''
            found = by_class.get((school_class.id, name_key(name)), []) if school_class else []
            if len(found) == 1:
                student = found[0]
            elif len(found) > 1:
                note = 'يوجد أكثر من طالب بهذا الاسم في الصف'
            else:
                elsewhere = by_name.get(name_key(name), [])
                if elsewhere:
                    places = '، '.join(s.student_class.name if s.student_class else 'بدون صف' for s in elsewhere)
                    note = f'موجود في منصتنا في صف آخر: {places}'
                else:
                    note = 'غير موجود في منصتنا بهذا الاسم'

            for absence in item.get('absences', []):
                day = _parse_day(absence.get('date'))
                if day is None:
                    problems.append(f'تاريخ غير صالح للطالب {name}: {absence.get("date")}')
                    continue
                reason = str(absence.get('reason', '')).strip()
                is_new = bool(student) and (student.id, day) not in existing and (student.id, day) not in seen
                if is_new:
                    seen.add((student.id, day))
                    to_create.append((student, day))
                    new_days += 1
                absences.append({
                    'date': day, 'reason': reason, 'note': str(absence.get('note', '')).strip(),
                    'excused': bool(reason) and not any(w in reason for w in ('بغير', 'بدون', 'دون')),
                    'new': is_new,
                })

            expected = item.get('count')
            # عدد الملخص في الإيسكول لا يشمل الغياب بعذر، لذا الخلل هو النقص فقط
            if isinstance(expected, int) and len(absences) < expected:
                problems.append(f'{name}: العدد في الإيسكول {expected} والتواريخ المقروءة {len(absences)}')
            excused = sum(a['excused'] for a in absences)
            students.append({
                'name': name, 'matched': student is not None, 'problem': note,
                'absences': sorted(absences, key=lambda a: a['date']),
                'total': len(absences), 'excused': excused,
                'unexcused': len(absences) - excused, 'new_days': new_days,
            })

        if students:
            rows.append({
                'eschool_name': eschool_name,
                'class_name': school_class.name if school_class else '—',
                'students': students,
            })

    problems.extend(str(e) for e in data.get('errors', []))
    all_students = [s for r in rows for s in r['students']]
    return {
        'rows': rows,
        'problems': problems,
        'to_create': to_create,
        'totals': {
            'students': len(all_students),
            'days': sum(s['total'] for s in all_students),
            'new': len(to_create),
            'unmatched': sum(not s['matched'] for s in all_students),
        },
    }


@admin_only
def eschool_sync(request):
    context = {}
    if request.method == 'POST':
        raw = request.POST.get('payload', '')
        try:
            data = parse_payload(raw)
            plan = build_plan(data)
        except (ValueError, AttributeError, TypeError):
            messages.error(request, 'تعذرت قراءة البيانات القادمة من الإضافة')
            return redirect('eschool_sync')

        if request.POST.get('action') == 'merge':
            before = StudentAbsence.objects.count()
            StudentAbsence.objects.bulk_create(
                [StudentAbsence(student=s, absence_date=d, created_by=request.user) for s, d in plan['to_create']],
                ignore_conflicts=True,
            )
            added = StudentAbsence.objects.count() - before
            from .views import log_action
            log_action(request.user, 'دمج غياب من الإيسكول', f'{added} يوم غياب')
            messages.success(request, f'تم إدخال {added} يوم غياب إلى المنصة')
            return redirect('eschool_sync')

        context = {'plan': plan, 'payload': raw, 'school_year': data.get('school_year', '')}
    return render(request, 'school/eschool_sync.html', context)


@admin_only
def eschool_extension_download(request):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(EXTENSION_DIR.iterdir()):
            if path.is_file():
                archive.write(path, f'schoolhh-eschool-sync/{path.name}')
    response = HttpResponse(buffer.getvalue(), content_type='application/zip')
    response['Content-Disposition'] = 'attachment; filename="schoolhh-eschool-sync.zip"'
    return response
