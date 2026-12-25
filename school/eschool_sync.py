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
from django.contrib.auth.models import User
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.db import IntegrityError, transaction
from django.db.models import Max

from .models import Class, Profile, Student, StudentAbsence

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


def id_key(value):
    # أرقام الهوية قد تصل بأرقام عربية أو مع فراغات أو صفر البداية
    digits = ''.join(str(int(c)) for c in str(value or '') if c.isdecimal())
    return digits.lstrip('0')


def squeeze(value):
    return ' '.join(str(value or '').split())


def failed_summary(data):
    """ملخص ما تعذرت قراءته: صف كامل، أو جزء من صف (مبحث أو فصل)، مع ما قُرئ منه."""
    entries = {squeeze(e.get('name')): e for e in data['classes'] if isinstance(e, dict)}
    rows = {}
    for item in data.get('failed') or []:
        if not isinstance(item, dict):
            continue
        name = squeeze(item.get('name'))
        row = rows.setdefault(name, {'name': name, 'whole': False, 'issues': [], 'read': ''})
        row['whole'] = row['whole'] or bool(item.get('whole'))
        row['issues'].append({'what': squeeze(item.get('what'))[:100], 'reason': squeeze(item.get('reason'))[:300]})
    for name, row in rows.items():
        marks = (entries.get(name) or {}).get('marks')
        if row['whole'] or not marks:
            row['read'] = 'لا شيء' if row['whole'] else ''
            continue
        found = [r for s in marks.get('students') or [] for r in s.get('rows') or []]
        subjects = len({squeeze(r.get('subject')) for r in found})
        row['read'] = f'{len(found)} علامة في {subjects} مبحث' if found else 'لا علامات'
    ordered = sorted(rows.values(), key=lambda r: not r['whole'])
    return {'rows': ordered, 'whole': [r['name'] for r in ordered if r['whole']],
            'read_classes': len(entries)}


def compare_names(data):
    """مقارنة قوائم الإيسكول بقوائم المنصة. لا تغير شيئاً."""
    classes = {}
    for cls in Class.objects.all():
        key = class_key(cls.name)
        if key:
            classes.setdefault(key, []).append(cls)
    students = list(Student.objects.select_related('student_class', 'user'))
    by_id = {id_key(s.student_id): s for s in students if id_key(s.student_id)}

    entries, covered, problems = [], set(), []
    for entry in data['classes']:
        eschool_class = str(entry.get('name', ''))
        matches = classes.get(class_key(eschool_class), [])
        school_class = matches[0] if len(matches) == 1 else None
        if not entry.get('roster'):
            problems.append(f'لم تصل قائمة طلاب «{eschool_class}» فلم تُقارن')
            continue
        if school_class:
            covered.add(school_class.id)
        else:
            problems.append(f'لم أجد صفاً مطابقاً في المنصة لـ «{eschool_class}»')
        for item in entry['roster']:
            entries.append({
                'eschool_class': eschool_class, 'class': school_class,
                'name': squeeze(item.get('name')), 'national_id': squeeze(item.get('national_id')),
                'student': None,
            })

    claimed = set()
    # الهوية أولاً في كل الصفوف، ثم الاسم داخل الصف لمن بقي
    for e in entries:
        student = by_id.get(id_key(e['national_id'])) if id_key(e['national_id']) else None
        if student and student.pk not in claimed:
            e['student'], e['by'] = student, 'id'
            claimed.add(student.pk)
    for e in entries:
        if e['student'] or not e['class']:
            continue
        found = [s for s in students if s.pk not in claimed
                 and s.student_class_id == e['class'].id and name_key(s.full_name) == name_key(e['name'])]
        if len(found) == 1:
            e['student'], e['by'] = found[0], 'name'
            claimed.add(found[0].pk)

    fixes = {'name': [], 'class': [], 'id': [], 'add': [], 'review': []}
    for e in entries:
        student, key = e['student'], id_key(e['national_id'])
        row = {
            'key': key, 'eschool_name': e['name'], 'eschool_id': e['national_id'],
            'eschool_class': e['eschool_class'], 'target': e['class'],
            'student': student,
        }
        valid_id = len(e['national_id']) == 9 and bool(key)
        if student:
            if e['by'] == 'id':
                if squeeze(student.full_name) != e['name']:
                    fixes['name'].append(row)
                if e['class'] and student.student_class_id != e['class'].id:
                    fixes['class'].append(row)
            else:
                if squeeze(student.full_name) != e['name']:
                    fixes['name'].append(row)
                if id_key(student.student_id) != key:
                    row['why'] = '' if valid_id else 'رقم الهوية في الإيسكول غير مكتمل'
                    fixes['id' if valid_id else 'review'].append(row)
            continue
        twin = next((s for s in students if name_key(s.full_name) == name_key(e['name'])), None)
        if not e['class']:
            row['why'] = 'صفه غير موجود في المنصة'
        elif not valid_id:
            row['why'] = 'رقم الهوية في الإيسكول غير مكتمل'
        elif key in by_id or sum(id_key(x['national_id']) == key for x in entries) > 1:
            row['why'] = 'رقم الهوية مكرر'
        elif twin:
            place = twin.student_class.name if twin.student_class else 'بدون صف'
            row['why'] = f'يوجد في المنصة طالب بالاسم نفسه في {place} برقم هوية مختلف'
        elif User.objects.filter(username=e['national_id']).exists():
            row['why'] = 'اسم المستخدم (رقم الهوية) محجوز لحساب آخر'
        fixes['review' if row.get('why') else 'add'].append(row)

    platform_only = [s for s in students if s.pk not in claimed and s.student_class_id in covered]
    missing_here = fixes['add'] + fixes['review']
    for student in platform_only:
        words = normalize(student.full_name).split()
        # تنبيه قبل الحذف: ربما هو الطالب نفسه باسم وهوية مختلفين
        student.similar = next((
            r['eschool_name'] for r in missing_here
            if words and normalize(r['eschool_name']).split()[:1] == words[:1]
            and normalize(r['eschool_name']).split()[-1:] == words[-1:]), '')
        student.records = sum(
            rel.related_model._default_manager.filter(**{rel.field.name: student}).count()
            for rel in Student._meta.related_objects)
    uncovered = [c.name for c in Class.objects.all()
                 if c.id not in covered and c.students.exists()]
    partial = bool(failed_summary(data)['whole'])
    if uncovered:
        problems.append('صفوف في المنصة لم تُقارن: ' + '، '.join(uncovered))
    return {
        **fixes,
        'platform_only': platform_only,
        # صف لم يُقرأ قد يكون نُقل إليه طالب، فلا حذف ولا ترتيب من قراءة ناقصة
        'partial': partial,
        'order': eschool_order(students, entries),
        'problems': problems,
        'eschool_total': len(entries),
        'total': sum(len(v) for v in fixes.values()) + len(platform_only),
    }


def eschool_order(students, entries):
    """ترتيب المنصة كما يصبح لو أخذنا ترتيب الإيسكول. من ليس في الإيسكول يأتي آخر صفه."""
    current = sorted(students, key=lambda s: (s.display_order or 2147483647, s.full_name, s.pk))
    by_class = {}
    for e in entries:
        by_class.setdefault(e['eschool_class'], []).append(e)
    ordered, placed = [], set()
    for rows in by_class.values():
        for e in rows:
            if e['student']:
                ordered.append(e['student'])
                placed.add(e['student'].pk)
        class_id = rows[0]['class'].id if rows[0]['class'] else None
        matched = {e['student'].pk for e in entries if e['student']}
        for s in current:
            if class_id and s.student_class_id == class_id and s.pk not in matched:
                ordered.append(s)
                placed.add(s.pk)
    ordered += [s for s in current if s.pk not in placed]
    changed = [s.pk for s in ordered] != [s.pk for s in current]
    return {'ids': [s.pk for s in ordered], 'changed': changed}


@transaction.atomic
def apply_order(order):
    students = Student.objects.in_bulk(order['ids'])
    for position, pk in enumerate(order['ids'], start=1):
        students[pk].display_order = position
    Student.objects.bulk_update(students.values(), ['display_order'], batch_size=200)


@transaction.atomic
def delete_platform_only(comparison, chosen):
    """يحذف من اختاره المدير، ومن قائمة «غير موجود في الإيسكول» فقط."""
    done = []
    for student in comparison['platform_only']:
        if str(student.pk) not in chosen:
            continue
        done.append(f'{student.full_name} ({student.student_id}) - سجلات: {student.records}')
        account = student.user
        Student.objects.get(pk=student.pk).delete()
        account.delete()
    return done


@transaction.atomic
def apply_fixes(comparison, chosen, user):
    """ينفذ ما اختاره المدير فقط. لا حذف. يرجع قائمة بما تغيّر."""
    done = []
    last_order = Student.objects.aggregate(last=Max('display_order'))['last'] or 0
    for kind in ('name', 'class', 'id', 'add'):
        for row in comparison[kind]:
            if f'{kind}:{row["key"]}' not in chosen:
                continue
            if kind == 'add':
                number = row['eschool_id']
                password = number[-6:]
                account = User.objects.create_user(username=number, password=password)
                Profile.objects.update_or_create(user=account, defaults={'role': 'student'})
                last_order += 1
                Student.objects.create(
                    user=account, student_id=number, full_name=row['eschool_name'],
                    student_class=row['target'], plain_password=password, display_order=last_order)
                done.append(f'إضافة: {row["eschool_name"]} ({row["target"].name})')
                continue
            student = Student.objects.select_related('student_class', 'user').get(pk=row['student'].pk)
            if kind == 'name':
                done.append(f'اسم: {student.full_name} ← {row["eschool_name"]}')
                student.full_name = row['eschool_name']
                student.save(update_fields=['full_name'])
                if student.user.first_name:
                    student.user.first_name = student.full_name
                    student.user.save(update_fields=['first_name'])
            elif kind == 'class':
                old = student.student_class.name if student.student_class else 'بدون صف'
                done.append(f'صف {student.full_name}: {old} ← {row["target"].name}')
                student.student_class = row['target']
                student.save(update_fields=['student_class'])
            else:
                if Student.objects.filter(student_id=row['eschool_id']).exists():
                    continue
                # اسم المستخدم لا يتغير حتى يبقى دخول الطالب كما هو
                done.append(f'هوية {student.full_name}: {student.student_id} ← {row["eschool_id"]}')
                student.student_id = row['eschool_id']
                student.save(update_fields=['student_id'])
    return done


def class_status(data, day):
    """صفوف الإيسكول في يوم محدد: فيها غياب مسجل، أو بلا غياب مسجل.

    الإيسكول لا يحفظ «أُدخل الغياب» للصف الذي كل طلابه حاضرون، فالصف الذي لا
    غياب فيه يعتبر غير مسجل، وقد يكون أُدخل وكلهم حاضرون."""
    guardians = {}
    for cls in Class.objects.select_related('guardian'):
        key = class_key(cls.name)
        if key and cls.guardian_id:
            guardians.setdefault(key, []).append(cls.guardian.full_name)
    entered, missing = [], []
    for entry in data['classes']:
        names = []
        for item in entry.get('students', []):
            if any(_parse_day(a.get('date')) == day for a in item.get('absences', [])):
                names.append(str(item.get('name', '')))
        found = guardians.get(class_key(str(entry.get('name', ''))), [])
        row = {'name': str(entry.get('name', '')), 'students': names,
               'guardian': found[0] if len(found) == 1 else ''}
        (entered if names else missing).append(row)
    return {'entered': entered, 'missing': missing,
            'absent': sum(len(r['students']) for r in entered)}


def build_plan(data, only_day=None, only_new=False):
    classes = {}
    for cls in Class.objects.all():
        key = class_key(cls.name)
        if key:
            classes.setdefault(key, []).append(cls)

    by_class, by_name, by_id = {}, {}, {}
    for student in Student.objects.select_related('student_class'):
        key = name_key(student.full_name)
        by_class.setdefault((student.student_class_id, key), []).append(student)
        by_name.setdefault(key, []).append(student)
        if id_key(student.student_id):
            by_id[id_key(student.student_id)] = student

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
            absences, new_days, student, note, read = [], 0, None, '', 0
            national_id = id_key(item.get('national_id'))
            found = by_class.get((school_class.id, name_key(name)), []) if school_class else []
            if national_id in by_id:
                # رقم الهوية هو الأصدق حتى لو اختلف الاسم أو الشعبة
                student = by_id[national_id]
                if school_class and student.student_class_id != school_class.id:
                    place = student.student_class.name if student.student_class else 'بدون صف'
                    note = f'طابقته بالهوية، وصفه في منصتنا: {place}'
            elif len(found) == 1:
                student = found[0]
                if national_id:
                    note = 'طابقته بالاسم، لكن رقم الهوية في المنصة مختلف'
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
                read += 1
                if only_day and day != only_day:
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
            if isinstance(expected, int) and read < expected:
                problems.append(f'{name}: العدد في الإيسكول {expected} والتواريخ المقروءة {read}')
            if only_new and student:
                absences = [a for a in absences if a['new']]
            if (only_day or only_new) and not absences:
                continue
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
    status = class_status(data, only_day) if only_day else None
    all_students = [s for r in rows for s in r['students']]
    return {
        'rows': rows,
        'status': status,
        'problems': problems,
        'to_create': to_create,
        'totals': {
            'students': len(all_students),
            'days': sum(s['total'] for s in all_students),
            'new': len(to_create),
            'unmatched': sum(not s['matched'] for s in all_students),
        },
    }


def names_page(request, raw, data):
    comparison = compare_names(data)
    action = request.POST.get('action')
    done, title = [], ''
    try:
        if action == 'apply':
            title = 'مطابقة الأسماء مع الإيسكول'
            done = apply_fixes(comparison, set(request.POST.getlist('fix')), request.user)
        elif action in ('delete', 'order') and comparison['partial']:
            messages.error(request, 'لم يتغير شيء: القراءة ناقصة، والحذف والترتيب يحتاجان قراءة كل الصفوف')
        elif action == 'delete':
            title = 'حذف طلاب غير موجودين في الإيسكول'
            if request.POST.get('confirm_delete') != '1':
                messages.error(request, 'لم يُحذف أحد: ضع علامة على مربع تأكيد الحذف أولاً')
            else:
                done = delete_platform_only(comparison, set(request.POST.getlist('drop')))
        elif action == 'order' and comparison['order']['changed']:
            title = 'ترتيب الطلاب حسب الإيسكول'
            apply_order(comparison['order'])
            done = [f'ترتيب {len(comparison["order"]["ids"])} طالب']
    except IntegrityError:
        messages.error(request, 'تعذر التنفيذ بسبب تعارض في البيانات. لم يتغير شيء.')
    else:
        if done:
            from .views import log_action
            log_action(request.user, title, '\n'.join(done))
            messages.success(request, f'تم: {title}' + (f' ({len(done)})' if action != 'order' else ''))
            comparison = compare_names(data)
        elif action == 'apply':
            messages.error(request, 'لم تختر أي تعديل')
    return render(request, 'school/eschool_sync.html', {
        'names': comparison, 'failed': failed_summary(data), 'payload': raw, 'today': timezone.localdate(), 'section': 'names',
    })


DATA_FIELDS = (
    ('birth_date', 'تاريخ الميلاد'),
    ('birth_place', 'مكان الولادة'),
    ('parent_name', 'اسم ولي الأمر'),
    ('address', 'مكان السكن'),
)


def parse_birth_date(value):
    """يقبل yyyy-mm-dd أو dd/mm/yyyy بأرقام عربية أو لاتينية، وإلا يعيد None."""
    text = ''.join(str(int(c)) if c.isdecimal() else c for c in str(value or '')).strip()
    found = re.fullmatch(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})', text)
    if found:
        year, month, day = map(int, found.groups())
    else:
        found = re.fullmatch(r'(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})', text)
        if not found:
            return None
        day, month, year = map(int, found.groups())
    try:
        result = date(year, month, day)
    except ValueError:
        return None
    return result if 1990 <= year and result < timezone.localdate() else None


def compare_student_data(data):
    """يقارن بيانات الإيسكول ببيانات المنصة (بالهوية فقط). لا يغير شيئاً."""
    by_id = {id_key(s.student_id): s for s in Student.objects.select_related('student_class') if id_key(s.student_id)}
    rows, problems, matched, unmatched, seen = [], [], 0, 0, set()
    for entry in data['classes']:
        for item in entry.get('roster') or []:
            student = by_id.get(id_key(item.get('national_id')))
            if not student or student.pk in seen:
                unmatched += 1
                continue
            seen.add(student.pk)
            matched += 1
            raw_date = squeeze(item.get('birth_date'))
            new_values = {
                'birth_date': parse_birth_date(raw_date) if raw_date else None,
                'birth_place': squeeze(item.get('birth_place'))[:100],
                'parent_name': squeeze(item.get('guardian')),
                'address': squeeze(item.get('address')),
            }
            if raw_date and new_values['birth_date'] is None:
                problems.append(f'{student.full_name}: تاريخ الميلاد «{raw_date}» غير مفهوم')
            for field, label in DATA_FIELDS:
                new, old = new_values[field], getattr(student, field)
                if not new or new == old or (field == 'parent_name' and len(new) > 200):
                    continue
                old_text = squeeze(old) if field != 'birth_date' else (old.isoformat() if old else '')
                if field == 'birth_date':
                    new_text = new.isoformat()
                else:
                    new_text = new
                kind = 'fill' if not old_text else 'diff'
                rows.append({'student': student, 'field': field, 'label': label,
                             'old': old_text, 'new': new, 'new_text': new_text, 'kind': kind,
                             'key': f'{student.pk}:{field}'})
    return {
        'rows': rows, 'fill': [r for r in rows if r['kind'] == 'fill'],
        'diff': [r for r in rows if r['kind'] == 'diff'], 'problems': problems,
        'matched': matched, 'unmatched': unmatched,
    }


@transaction.atomic
def apply_student_data(comparison, chosen):
    wanted = {r['key']: r for r in comparison['rows']}
    done = []
    for key in sorted(chosen):
        row = wanted.get(key)
        if not row:
            continue
        setattr(row['student'], row['field'], row['new'])
        row['student'].save(update_fields=[row['field']])
        done.append(f"{row['student'].full_name}: {row['label']} ← {row['new_text']}")
    return done


@never_cache
@admin_only
def eschool_students(request):
    context = {'today': timezone.localdate()}
    if request.method == 'POST':
        raw = request.POST.get('payload', '')
        try:
            data = parse_payload(raw)
            comparison = compare_student_data(data)
        except (ValueError, AttributeError, TypeError):
            messages.error(request, 'تعذرت قراءة البيانات القادمة من الإضافة')
            return redirect(request.path)
        if request.POST.get('action') == 'apply':
            done = apply_student_data(comparison, set(request.POST.getlist('fix')))
            if done:
                from .views import log_action
                log_action(request.user, 'تحديث بيانات الطلاب من الإيسكول', '\n'.join(done))
                messages.success(request, f'تم تحديث {len(done)} بياناً')
                comparison = compare_student_data(data)
            else:
                messages.error(request, 'لم تختر أي تعديل')
        context.update({'data': comparison, 'failed': failed_summary(data), 'payload': raw})
    return render(request, 'school/eschool_student_data.html', context)


@admin_only
def eschool_hub(request):
    return render(request, 'school/eschool_hub.html')


@never_cache
@admin_only
def eschool_sync(request, section='absence'):
    context = {'section': section}
    if request.method == 'POST':
        raw = request.POST.get('payload', '')
        try:
            data = parse_payload(raw)
            # قراءة يوم واحد لا تحوي غيره، فلا يُعرض منها «كل الأيام»
            read_day = str(data.get('day') or '')
            if read_day:
                chosen = read_day
            elif request.POST.get('all') == '1':
                chosen = ''
            else:
                # العرض الافتراضي ليوم الفحص، ولو قُرئت كل الأيام
                chosen = request.POST.get('day', '').strip() or timezone.localdate().isoformat()
            only_day = _parse_day(chosen) if chosen else None
            want_names = request.POST.get('want') == 'names' or data.get('mode') == 'names'
            if want_names:
                return names_page(request, raw, data)
            if chosen and only_day is None:
                messages.error(request, 'التاريخ المختار غير صالح أو في المستقبل')
                return redirect(request.path)
            show_all = request.POST.get('show_all') == '1'
            plan = build_plan(data, only_day, only_new=not show_all)
        except (ValueError, AttributeError, TypeError):
            messages.error(request, 'تعذرت قراءة البيانات القادمة من الإضافة')
            return redirect(request.path)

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
            return redirect(request.path)

        context = {'plan': plan, 'failed': failed_summary(data), 'payload': raw, 'school_year': data.get('school_year', ''), 'only_day': only_day, 'show_all': show_all, 'read_day': read_day, 'section': section}
    context['today'] = timezone.localdate()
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
