"""شهادات الطلاب المدرسية (الفصل الأول ونهاية العام) كما يصدرها الإيسكول، مع ملحوظات المربي والمدير.

مصدر العلامات والنتيجة والحضور هو «الجدول المدرسي» للصف (ResultsSheet)، وهو نفسه يُعبّأ من علامات
الإيسكول، فلا تختلف الشهادة عن الجدول أبداً. ما يخص الشهادات يُحفظ داخل بيانات الجدول نفسه:

    data['certs'] = {
        'settings': {إعدادات العام: أيام الفصل الأول (والثاني = أيام الجدول ناقصها)، نهايته، تاريخ الإصدار، بداية العام القادم},
        'students': {'<student_id>': {'1': {'guardian', 'principal'}, '2': {...}, 'clean': 'جيد'}},
    }

الأشكال الأربعة (من ملفات الإيسكول):
- الفصل الأول، A4 عرضي من نصفين: النصف الأيمن الترويسة والبيانات والجدول، والأيسر الملاحظات والتوقيعات.
  الصفوف 1-4: المبحث | الفصل الأول (تقدير محسوب من علامة الجدول). الصفوف 5+: المبحث | النهاية العظمى | الصغرى | العلامة | التقدير.
- نهاية العام، A4 طولي: الصفوف 1-4 تقديرات الفصلين والتقدير السنوي، والصفوف 5+ العلامات والمعدل السنوي
  والتقدير السنوي، ثم النتيجة السنوية والحضور واحترام النظام والنظافة، وملحوظات المربي والمدير.
"""
import hashlib
import math
from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from .certificate_signature import get_signature
from .marks import current_year
from .marks_reports import class_level
from .models import Class, ResultsSheet, SchoolInfo, Student, StudentAbsence
from .results_sheet import (ORDINAL, annual, can_edit, cell_number, ensure_defaults, guardian_class_id, is_admin,
                            new_sheet_data, parse_semester_days, refresh_attendance, school_days, section_letter, semester_days, stage,
                            update_all_sheets, year_days, year_range)

SEMESTER_NAMES = {1: 'الفصل الأول', 2: 'نهاية العام الدراسي'}
CLEAN_DEFAULT = 'جيد'

# سلّم الوزارة كما في ذيل الشهادة
SCALE_NOTE = 'ممتاز من 90-100، جيد جداً 80-89، جيد 70-79، متوسط 60-69، مقبول 50-59، غير مُرضٍ 49 فما دون.'
TEXT_GRADES = ['غير مرضٍ', 'مقبول', 'متوسط', 'جيد', 'جيد جدا', 'ممتاز']      # بالترتيب، كما يكتبها الإيسكول
TEXT_PERCENT = {0: 40, 1: 55, 2: 65, 3: 75, 4: 85, 5: 95}                 # لتقدير المستوى العام فقط


def grade_of(value):
    """تقدير العلامة المئوية بسلّم الوزارة."""
    try:
        value = cell_number(value)
    except Exception:
        return ''
    if value >= 90:
        return 'ممتاز'
    if value >= 80:
        return 'جيد جدا'
    if value >= 70:
        return 'جيد'
    if value >= 60:
        return 'متوسط'
    if value >= 50:
        return 'مقبول'
    return 'غير مرضٍ'


def text_rank(text):
    """رتبة التقدير النصي (0-5) أو None. يقبل «جيد جداً» و«غير مرض» بأي شكل."""
    t = ' '.join(str(text or '').replace('ً', '').replace('ٍ', '').replace('ـ', '').split())
    if not t:
        return None
    if t.startswith('غير'):
        return 0
    for rank, name in sorted(enumerate(TEXT_GRADES), key=lambda p: -len(p[1])):
        if t == name.replace('ٍ', ''):
            return rank
    return None


def annual_text(first, second):
    """التقدير السنوي للصفوف 1-4 كما في شهادات الإيسكول: متوسط الرتبتين مقرّباً للأدنى."""
    a, b = text_rank(first), text_rank(second)
    if a is None or b is None:
        return ''
    return TEXT_GRADES[math.floor((a + b) / 2)]


def number(value):
    try:
        return cell_number(value)
    except Exception:
        return None


# ─── الإعدادات ─────────────────────────────────────────────────────────────────

def default_settings(school_year):
    start, _ = year_range(school_year)
    return {
        'sem1_end': date(start.year + 1, 1, 15).isoformat(),
        'issue_1': '', 'issue_2': '',
        'next_day': '', 'next_d': '', 'next_m': '', 'next_y': str(start.year + 1),
    }


SETTING_KEYS = ['sem1_end', 'issue_1', 'issue_2', 'next_day', 'next_d', 'next_m', 'next_y']


def year_settings(school_year):
    settings = default_settings(school_year)
    for data in ResultsSheet.objects.filter(school_year=school_year).values_list('data', flat=True):
        saved = (data or {}).get('certs', {}).get('settings')
        if saved:
            settings.update({k: v for k, v in saved.items() if k in SETTING_KEYS})
            break
    settings['sem1_days'], settings['sem2_days'] = semester_days(school_year)
    return settings


def sem1_end(settings):
    try:
        return date.fromisoformat(settings.get('sem1_end', ''))
    except ValueError:
        return None


def issue_text(value):
    """تاريخ الإصدار كما في الإيسكول: سنة/شهر/يوم م."""
    try:
        d = date.fromisoformat(value)
    except (TypeError, ValueError):
        d = date.today()
    return f'{d.year}/{d.month:02d}/{d.day:02d}'


# ─── ملحوظات المربي والمدير ──────────────────────────────────────────────────

GUARDIAN_NOTES = {
    'top': ['طالب متميز، ملتزم بدوامه وحسن السلوك، نفخر به ونتمنى له دوام التفوق.',
            'مثال للطالب المجتهد المنضبط، محبوب من زملائه ومعلميه، بارك الله فيه.',
            'متفوق في دراسته، منتظم في دوامه، خلوق ومتعاون، إلى الأمام دائماً.'],
    'vgood': ['طالب مجتهد وملتزم، حسن السلوك، وبإمكانه الوصول إلى التميز.',
              'منتظم في دوامه ومتعاون مع زملائه، ونتوقع له مزيداً من التقدم.',
              'مستواه جيد جداً وسلوكه حسن، ونأمل أن يواصل اجتهاده.'],
    'good': ['طالب حسن السلوك، ويحتاج إلى مزيد من المتابعة ليرتقي بمستواه.',
             'ملتزم بدوامه، وبإمكانه أن يكون أفضل بمزيد من الاجتهاد.',
             'لديه قدرات جيدة، ونأمل منه تنظيم وقته ومضاعفة جهده.'],
    'mid': ['يحتاج إلى مزيد من الجد والمتابعة في البيت والمدرسة.',
            'بإمكانه تحسين مستواه بالمثابرة والمراجعة اليومية.',
            'نأمل منه الاهتمام بواجباته ومضاعفة جهده.'],
    'weak': ['يحتاج إلى متابعة حثيثة من الأسرة والمدرسة لتحسين مستواه.',
             'نأمل التعاون بين البيت والمدرسة لرفع مستواه الدراسي.',
             'بحاجة إلى مراجعة يومية واهتمام أكبر بدروسه.'],
    'absent': ['نأمل منه الانتظام في الدوام، فكثرة الغياب تؤثر على تحصيله.',
               'غيابه المتكرر يؤثر على مستواه، ونرجو متابعة انتظامه في الدوام.',
               'بحاجة إلى الالتزام بالدوام اليومي ليحافظ على تقدمه.'],
}
PRINCIPAL_NOTES = {
    'top': ['نبارك لكم تفوق ابنكم، ونتمنى له مستقبلاً مشرقاً.',
            'تفوق يستحق التقدير، نفخر به ونرجو له دوام النجاح.',
            'أحسنت، فأنت قدوة لزملائك، وفقك الله.'],
    'vgood': ['نتائج طيبة تبشر بالخير، وننتظر منه المزيد.',
              'أداء جيد جداً، ونثق بقدرته على بلوغ التميز.',
              'بارك الله في جهده، ونتمنى له التقدم الدائم.'],
    'good': ['أداء جيد، ونأمل بمزيد من الاجتهاد أن يحقق الأفضل.',
             'نشكر جهده، ونتطلع إلى تحسن مستواه.',
             'بالمثابرة سيصل إلى ما يطمح إليه، وفقه الله.'],
    'mid': ['نأمل من ولي الأمر متابعة ابنه لتحسين مستواه.',
            'مستواه بحاجة إلى تحسين، ونتطلع إلى تعاونكم معنا.',
            'نرجو مضاعفة الجهد والمتابعة ليرتقي بمستواه.'],
    'weak': ['نرجو من ولي الأمر مراجعة المدرسة لمتابعة مستوى ابنه.',
             'نأمل التعاون بين الأسرة والمدرسة للنهوض بمستواه.',
             'بحاجة إلى متابعة مكثفة، ونحن معكم لتحقيق ذلك.'],
}
LEVEL_NAMES = {'top': 'متفوق', 'vgood': 'جيد جداً', 'good': 'جيد', 'mid': 'متوسط', 'weak': 'يحتاج متابعة', '': '—'}


def level_of(cert):
    """المستوى العام من علامات الشهادة نفسها (المعدل أو رتب التقديرات)."""
    values = []
    for line in cert['lines']:
        value = line['level_value']
        if value is not None:
            values.append(value)
    if not values:
        return '', None
    average = sum(values) / len(values)
    if average >= 90:
        level = 'top'
    elif average >= 80:
        level = 'vgood'
    elif average >= 70:
        level = 'good'
    elif average >= 60:
        level = 'mid'
    else:
        level = 'weak'
    return level, round(average, 1)


def pick(bank, key, seed, shift=0):
    options = bank.get(key) or []
    if not options:
        return ''
    index = int(hashlib.md5(str(seed).encode()).hexdigest(), 16) + shift
    return options[index % len(options)]


def suggest(cert, shift=0):
    """عبارتان للمربي والمدير حسب العلامات (والغياب للمربي)."""
    level = cert['level']
    if not level:
        return '', ''
    guardian_key = level
    days, absent = cert.get('official_days') or 0, cert.get('absent') or 0
    if days and absent / days >= 0.1:
        guardian_key = 'absent'
    seed = cert['student']
    return pick(GUARDIAN_NOTES, guardian_key, seed, shift), pick(PRINCIPAL_NOTES, level, f'{seed}p', shift)


# ─── بناء الشهادة ─────────────────────────────────────────────────────────────

def sem1_absences(school_class, school_year, settings):
    start, _ = year_range(school_year)
    end = sem1_end(settings) or date(start.year + 1, 1, 15)
    counts = {}
    for sid in StudentAbsence.objects.filter(student__student_class=school_class,
                                             absence_date__range=(start, end)).values_list('student_id', flat=True):
        counts[sid] = counts.get(sid, 0) + 1
    return counts


def result_text(row):
    """النتيجة السنوية كما في الجدول، ومعها ملاحظتها: «يرفع لعدم الاستفادة من رسوبه.»"""
    result, notes = (' '.join(str(row.get(k) or '').split()) for k in ('result', 'notes'))
    return result if not notes or notes in result else f'{result} {notes}'.strip()


def build_cert(row, data, semester, extra, settings, sem1_lost):
    sheet_stage = data.get('stage')
    upper = sheet_stage == 'upper'
    lines = []
    for subject in data.get('subjects', []):
        first, second, year = (list((row.get('marks') or {}).get(subject) or []) + ['', '', ''])[:3]
        first, second, year = str(first).strip(), str(second).strip(), str(year).strip()
        if upper:
            if semester == 1:
                level_value = number(first)
                line = {'subject': subject, 'mark': first, 'grade': grade_of(first)}
            else:
                level_value = number(year)
                line = {'subject': subject, 'first': first, 'second': second, 'year': year, 'grade': grade_of(year)}
        else:
            # الجدول أرقام، والشهادة تقديرات فقط. ما كُتب في الجدول تقديراً يبقى كما هو
            if semester == 1:
                value, year_grade = number(first), grade_of(first) or first
                line = {'subject': subject, 'grade': year_grade}
            else:
                mean = year or annual(first, second)
                # التقدير السنوي من تقديري الفصلين كما في الإيسكول، فلا يتغير حين تحل العلامة الدقيقة محل التقريبية
                value = number(mean)
                by_grades = annual_text(grade_of(first) or first, grade_of(second) or second)
                typed = year and year != annual(first, second)       # معدل كتبه المدير بيده في الجدول
                year_grade = (grade_of(mean) or by_grades) if typed else (by_grades or grade_of(mean))
                line = {'subject': subject, 'first': grade_of(first) or first, 'second': grade_of(second) or second,
                        'grade': year_grade}
            rank = text_rank(year_grade)
            level_value = value if value is not None else Decimal(TEXT_PERCENT[rank]) if rank is not None else None
        line['level_value'] = level_value
        lines.append(line)
    sid = row.get('student')
    if semester == 1:
        official = settings['sem1_days']
        absent = sem1_lost.get(sid, 0)
        present = max(official - absent, 0)
    else:
        official = school_days(data)
        try:
            present = int(str(row.get('attendance', '')).strip())
            absent = max(official - present, 0)
        except ValueError:
            present, absent = '', ''
    mine = (extra or {}).get(str(semester)) or {}
    cert = {
        'student': sid, 'name': row.get('name', ''), 'national_id': row.get('national_id', ''),
        'nationality': row.get('nationality', '') or 'فلسطينية', 'birth_place': row.get('birth_place', ''),
        'birth': f'{row.get("year", "")}/{row.get("month", "")}/{row.get("day", "")}' if row.get('year') else '',
        'lines': lines, 'official_days': official, 'present': present, 'absent': absent,
        'respect': row.get('respect', ''), 'clean': (extra or {}).get('clean', CLEAN_DEFAULT),
        'result': result_text(row),
        'guardian_note': mine.get('guardian', ''), 'principal_note': mine.get('principal', ''),
    }
    cert['level'], cert['average'] = level_of(cert)
    return cert


def class_certs(sheet, semester, only=None):
    data = sheet.data
    settings = year_settings(sheet.school_year)
    lost = sem1_absences(sheet.student_class, sheet.school_year, settings) if semester == 1 else {}
    store = data.get('certs', {}).get('students', {})
    addresses = dict(Student.objects.filter(student_class=sheet.student_class).values_list('pk', 'address'))
    certs = []
    for row in data.get('rows', []):
        sid = row.get('student')
        if not str(row.get('name', '')).strip() or (only and str(sid) != str(only)):
            continue
        cert = build_cert(row, data, semester, store.get(str(sid)), settings, lost)
        cert['residence'] = (addresses.get(sid) or '').strip()
        certs.append(cert)
    return certs


def sheet_for(school_class, user):
    year = current_year() or ''
    sheet = ResultsSheet.objects.filter(student_class=school_class, school_year=year).first()
    if sheet is None and year:
        sheet = ResultsSheet.objects.create(student_class=school_class, school_year=year, updated_by=user,
                                            data=new_sheet_data(school_class, year, year_days(year)))
    elif sheet is not None:
        changed = ensure_defaults(sheet.data)
        if refresh_attendance(sheet.data, school_class, year) or changed:
            sheet.save(update_fields=['data'])
    return sheet


def header_info(sheet):
    data = sheet.data
    head = data.get('header', {})
    level = class_level(sheet.student_class)
    info = SchoolInfo.objects.first()
    guardian = sheet.student_class.guardian
    return {
        'grade': f'الصف {ORDINAL.get(level, level)} الأساسي',
        'grade_short': f'للصف {ORDINAL.get(level, level)} الأساسي',
        'section': head.get('section') or section_letter(sheet.student_class),
        'directorate': head.get('directorate') or 'مديرية يطا',
        'school': head.get('school') or 'ذكور المنصور الاساسيه',
        'year': '/'.join(reversed(str(sheet.school_year).split('-'))),
        'guardian': guardian.full_name if guardian else head.get('guardian', ''),
        'principal': (info.principal_name if info else '') or '',
        'upper': data.get('stage') == 'upper',
    }


def guardian_card(teacher):
    """بطاقة مربي الصف في لوحة المعلم: شهادات صفه وجدوله، وكم طالباً كُتبت ملحوظته. None لغير المربي وللتمهيدي."""
    from .marks_teachers import default_semester
    school_class = getattr(teacher, 'guardian_class', None)
    year = current_year()
    if not school_class or class_level(school_class) < 1 or not year:
        return None
    semester = default_semester()
    ids = set(Student.objects.filter(student_class=school_class).values_list('pk', flat=True))
    data = ResultsSheet.objects.filter(student_class=school_class, school_year=year).values_list('data', flat=True).first()
    store = (data or {}).get('certs', {}).get('students', {})
    written = sum(1 for sid in ids if (store.get(str(sid), {}).get(str(semester)) or {}).get('guardian'))
    return {'class': school_class, 'semester': semester, 'semester_name': SEMESTER_NAMES[semester],
            'students': len(ids), 'written': written, 'left': len(ids) - written}


# ─── الصفحات ──────────────────────────────────────────────────────────────────

@login_required
def certificates_hub(request):
    year = current_year() or ''
    admin = is_admin(request.user)
    mine = guardian_class_id(request.user)
    if not admin:
        if mine is None:
            messages.error(request, 'شهادات الطلاب متاحة للإدارة ولمربي الصف فقط')
            return redirect('dashboard')
        return redirect('certificates_class', class_id=mine, semester=1)
    if request.method == 'POST':
        values = {k: ' '.join(request.POST.get(k, '').split())[:20] for k in SETTING_KEYS}
        for key in ('sem1_end', 'issue_1', 'issue_2'):
            try:
                if values[key]:
                    date.fromisoformat(values[key])
            except ValueError:
                values[key] = ''
        days, error = parse_semester_days(request.POST)
        if error:
            messages.error(request, error)
            return redirect('certificates_hub')
        update_all_sheets(year, request.user, days, cert_settings=values)
        messages.success(request, 'حُفظت إعدادات الشهادات لكل الصفوف.')
        return redirect('certificates_hub')
    classes = [c for c in Class.objects.select_related('guardian').order_by('name') if class_level(c) >= 1]
    sheets = {s.student_class_id: s for s in ResultsSheet.objects.filter(school_year=year)}
    items = []
    for c in classes:
        sheet = sheets.get(c.pk)
        stored = (sheet.data.get('certs', {}).get('students', {}) if sheet else {})
        rows = [r for r in (sheet.data.get('rows', []) if sheet else []) if r.get('student')]
        counts = {s: sum(1 for r in rows if (stored.get(str(r['student']), {}).get(str(s)) or {}).get('guardian'))
                  for s in (1, 2)}
        items.append({'class': c, 'students': len(rows) if sheet else c.students.count(), 'notes': counts,
                      'stage': stage(class_level(c))})
    return render(request, 'school/certificates_hub.html', {
        'items': items, 'settings': year_settings(year), 'year': year, 'scale': SCALE_NOTE,
        'signature': get_signature(),
    })


@login_required
def certificates_class(request, class_id, semester):
    school_class = get_object_or_404(Class.objects.select_related('guardian'), pk=class_id)
    if semester not in (1, 2) or not can_edit(request.user, school_class):
        messages.error(request, 'تستطيع فتح شهادات الصف الذي تربيه فقط')
        return redirect('dashboard')
    sheet = sheet_for(school_class, request.user)
    if sheet is None:
        messages.error(request, 'لا توجد علامات مزامنة بعد لتحديد السنة الدراسية.')
        return redirect('marks_hub')
    admin = is_admin(request.user)
    if request.method == 'POST':
        action = request.POST.get('action', 'save')
        with transaction.atomic():
            sheet = ResultsSheet.objects.select_for_update().get(pk=sheet.pk)
            store = sheet.data.setdefault('certs', {}).setdefault('students', {})
            certs = {str(c['student']): c for c in class_certs(sheet, semester)}
            changed = 0
            for sid, cert in certs.items():
                entry = store.setdefault(sid, {})
                mine = entry.setdefault(str(semester), {})
                if action == 'save':
                    if f'guardian_{sid}' in request.POST:
                        mine['guardian'] = ' '.join(request.POST.get(f'guardian_{sid}', '').split())[:160]
                    if admin and f'principal_{sid}' in request.POST:
                        mine['principal'] = ' '.join(request.POST.get(f'principal_{sid}', '').split())[:160]
                    if f'clean_{sid}' in request.POST:
                        entry['clean'] = ' '.join(request.POST.get(f'clean_{sid}', '').split())[:30]
                    changed += 1
                elif action in ('suggest_empty', 'suggest_all'):
                    guardian, principal = suggest(cert, shift=int(request.POST.get('shift') or 0))
                    if guardian and (action == 'suggest_all' or not mine.get('guardian')):
                        mine['guardian'] = guardian
                        changed += 1
                    if admin and principal and (action == 'suggest_all' or not mine.get('principal')):
                        mine['principal'] = principal
                        changed += 1
            sheet.save(update_fields=['data'])
        if action == 'save':
            messages.success(request, 'حُفظت ملحوظات الشهادات.')
        else:
            messages.success(request, f'كُتبت {changed} عبارة مقترحة حسب العلامات. راجعها وعدّل ما تريد ثم احفظ.')
        return redirect('certificates_class', class_id=class_id, semester=semester)
    certs = class_certs(sheet, semester)
    for cert in certs:
        cert['level_name'] = LEVEL_NAMES.get(cert['level'], '—')
        cert['options_guardian'] = GUARDIAN_NOTES.get(cert['level'], []) + (GUARDIAN_NOTES['absent'] if cert['level'] else [])
        cert['options_principal'] = PRINCIPAL_NOTES.get(cert['level'], [])
    missing = sum(1 for c in certs for line in c['lines'] if not (line.get('grade') or line.get('mark')))
    return render(request, 'school/certificates_class.html', {
        'school_class': school_class, 'semester': semester, 'semester_name': SEMESTER_NAMES[semester],
        'certs': certs, 'head': header_info(sheet), 'is_admin': admin, 'missing': missing,
        'year': sheet.school_year,
    })


@login_required
def certificates_print(request, class_id, semester):
    school_class = get_object_or_404(Class.objects.select_related('guardian'), pk=class_id)
    if semester not in (1, 2) or not can_edit(request.user, school_class):
        messages.error(request, 'تستطيع طباعة شهادات الصف الذي تربيه فقط')
        return redirect('dashboard')
    sheet = sheet_for(school_class, request.user)
    if sheet is None:
        return redirect('marks_hub')
    settings = year_settings(sheet.school_year)
    certs = class_certs(sheet, semester, only=request.GET.get('student'))
    return render(request, 'school/certificates_print.html', {
        'school_class': school_class, 'semester': semester, 'certs': certs, 'head': header_info(sheet),
        'issue': issue_text(settings.get(f'issue_{semester}')), 'settings': settings, 'scale': SCALE_NOTE,
        'next_year': f'{int(str(sheet.school_year)[:4]) + 2}/{int(str(sheet.school_year)[:4]) + 1}'
        if str(sheet.school_year)[:4].isdigit() else '',
        'logo': '/static/images/palestine_logo.png', 'sem1_days': settings['sem1_days'],
        'signature': get_signature(),
    })

