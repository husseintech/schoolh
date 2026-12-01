"""Official print layouts for health committee forms.

Reference data below is transcribed from the Ministry's paper forms so the
printed reports match the originals. Saved records are never modified here;
these helpers only shape existing data for display.
"""
import json
from datetime import date

ARABIC_DIGITS = str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩')


def arabic_number(value):
    return str(value).translate(ARABIC_DIGITS)


# ---------------------------------------------------------------- first aid
# Ordered right-to-left exactly as in the Ministry form.
FIRST_AID_ITEMS = [
    {'key': 'gauze_pad', 'en': 'Gauze Pad', 'ar': 'قطع شاش مربعة'},
    {'key': 'gauze_wrap', 'en': 'Gauze Wrap', 'ar': 'لفافة شاش'},
    {'key': 'white_adhesive', 'en': 'White Adhesive', 'ar': 'شريط طبي لاصق'},
    {'key': 'antiseptic', 'en': 'Antiseptic solution', 'ar': 'محلول مطهر للجروح'},
    {'key': 'plaster', 'en': 'Plaster Wound', 'ar': 'شريط جروح لاصق'},
    {'key': 'cotton', 'en': 'Cotton Wool', 'ar': 'قطن'},
    {'key': 'burn_ointment', 'en': 'Burn Ointment', 'ar': 'مرهم ملطف للجلد في حالات الحروق'},
    {'key': 'alcohol', 'en': 'Alcohol', 'ar': 'كحول طبي'},
    {'key': 'antihistamine', 'en': 'Anti-histamine Cream', 'ar': 'مرهم مضاد للحساسية'},
    {'key': 'bandage_6', 'en': 'Elastic grip Bandage 6 cm', 'ar': 'رباط ضماد 6 سم'},
    {'key': 'bandage_10', 'en': 'Elastic grip Bandage 10 cm', 'ar': 'رباط ضماد 10 سم'},
    {'key': 'paracetamol_syrup', 'en': 'Paracetamol syrup', 'ar': 'محلول شراب مسكن للآلام'},
    {'key': 'paracetamol_tab', 'en': 'Paracetamol Tab', 'ar': 'حبوب مسكنة للآلام'},
    {'key': 'other', 'en': '', 'ar': 'مواد أخرى'},
]
FIRST_AID_DEFAULT_MONTHS = ['9', '12', '3']
FIRST_AID_FIELDS = ['الشهر', 'الشخص المسؤول', 'تاريخ الفحص', 'محتويات الصندوق', 'ملاحظات']


def _load_json(raw, default):
    if isinstance(raw, (list, dict)):
        return raw
    try:
        value = json.loads(raw) if raw else default
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default


def first_aid_block(entry=None, month=''):
    data = (entry.data or {}) if entry is not None else {}
    contents = _load_json(data.get('محتويات الصندوق', ''), {})
    cells = []
    for item in FIRST_AID_ITEMS:
        values = contents.get(item['key']) or {}
        cells.append({'item': item, 'qty': values.get('qty', ''), 'exp': values.get('exp', '')})
    return {
        'signature': data.get('_توقيع_المنسق', ''),
        'signature_name': data.get('_اسم_المنسق', ''),
        'month': data.get('الشهر', '') or month,
        'responsible': data.get('الشخص المسؤول', ''),
        'check_date': data.get('تاريخ الفحص', ''),
        'notes': data.get('ملاحظات', ''),
        'cells': cells,
    }


def first_aid_pages(entries, blank=False):
    """Two inspection blocks per landscape page; the Ministry header on page one."""
    if blank or not entries:
        blocks = [first_aid_block(month=m) for m in FIRST_AID_DEFAULT_MONTHS]
    else:
        blocks = [first_aid_block(entry) for entry in sorted(entries, key=lambda e: (e.entry_date or date.min, e.id or 0))]
    return [blocks[i:i + 2] for i in range(0, len(blocks), 2)]


# ---------------------------------------------------------------- occasions
# (name, day, month[, end_day, end_month]) as written in the official list.
HEALTH_OCCASIONS = [
    ('اليوم العالمي للسرطان', 4, 2),
    ('اليوم العالمي لسرطان الأطفال', 15, 2),
    ('اليوم العالمي للأمراض النادرة', 28, 2),
    ('اليوم العالمي للكلى', 11, 3),
    ('اليوم العالمي للسل (التدرن)', 24, 3),
    ('يوم الصحة العالمي', 7, 4),
    ('اليوم العالمي لشلل الرعاش', 11, 4),
    ('اليوم العالمي لنزف الدم الوراثي (الهيموفيليا)', 17, 4),
    ('اليوم العالمي للملاريا', 25, 4),
    ('اليوم العالمي للربو', 6, 5),
    ('اليوم العالمي للثلاسيميا', 8, 5),
    ('اليوم العالمي للتمريض', 12, 5),
    ('اليوم العالمي لارتفاع ضغط الدم', 17, 5),
    ('اليوم العالمي لمرض الكبد الفيروسي', 19, 5),
    ('اليوم العالمي لمكافحة التدخين', 31, 5),
    ('يوم البيئة العالمي', 5, 6),
    ('اليوم العالمي للتبرع بالدم', 14, 6),
    ('اليوم العالمي لمكافحة المخدرات', 26, 6),
    ('أسبوع الرضاعة الطبيعية', 1, 8, 7, 8),
    ('اليوم العالمي لمنع الانتحار', 10, 9),
    ('اليوم العالمي لسرطان الغدد اللمفاوية', 15, 9),
    ('اليوم العالمي للزهايمر', 21, 9),
    ('اليوم العالمي للقلب', 27, 9),
    ('اليوم العالمي لداء الكلب', 28, 9),
    ('اليوم العالمي للمسنين', 1, 10),
    ('يوم الرؤية (البصر) العالمي', 8, 10),
    ('اليوم العالمي للصحة النفسية', 10, 10),
    ('شهر التوعية بسرطان الثدي', 1, 10, 31, 10),
    ('يوم الغذاء العالمي', 16, 10),
    ('اليوم العالمي لمرض هشاشة العظام', 20, 10),
    ('اليوم العالمي لشلل الأطفال', 24, 10),
    ('أسبوع أمراض الدم الوراثية', 25, 10, 31, 10),
    ('شهر التوعية بسرطان الرئة', 1, 11, 30, 11),
    ('اليوم العالمي لمرض السكري', 14, 11),
    ('اليوم العالمي لمرض الرئة الانسدادي', 16, 11),
    ('اليوم العالمي لمكافحة حوادث السير', 15, 11),
]


def academic_start_year(today=None):
    today = today or date.today()
    return today.year if today.month >= 8 else today.year - 1


def _fmt(day, month, year):
    return arabic_number(f'{day:02d}/{month}/{year}')


def health_occasion_rows(entries=(), today=None):
    """Official list dated for the current academic year, then any added rows."""
    start = academic_start_year(today)
    rows = []
    for occasion in HEALTH_OCCASIONS:
        name, day, month = occasion[:3]
        year = start if month >= 8 else start + 1
        text = _fmt(day, month, year)
        if len(occasion) == 5:
            text = f'{text} - {_fmt(occasion[3], occasion[4], year)}'
        rows.append({'name': name, 'date': text})
    for entry in entries:
        data = entry.data or {}
        name = (data.get('اسم المناسبة الصحية') or '').strip()
        if name:
            rows.append({'name': name, 'date': arabic_number(data.get('التاريخ', '')), 'added': True})
    return rows


# ---------------------------------------------------------------- contacts
# Each row: (name, phone, phone2, fax, mobile)
CONTACT_TABLES = [
    {'title': 'المديريات', 'split_phone': False, 'rows': [
        ('مديرية الخليل', '2226429', '', '', '2228990'),
        ('مديرية شمال الخليل', '2292892-3', '', '2216234-2', '2292891'),
        ('مديرية الجنوب', '2282773-4', '', 'لوازم 2282992', '2282366'),
        ('مديرية بيت لحم', '2744392', '', '2745262', ''),
        ('مديرية رام الله', '2404714', '', '2404706', ''),
        ('مديرية اريحا', '2321244', '', '2324488', '2321278'),
        ('مديرية القدس', '2348627-8', '', '2344455', '6270727'),
        ('مديرية نابلس', '2382820', '', '', ''),
        ('مديرية قباطية', '042522602', '', '042522603', '042522604'),
    ]},
    {'title': 'هواتف الوزارات', 'split_phone': True, 'rows': [
        ('دائرة السير -يطا', '2274111-0', '', '', ''),
        ('وزارة الصحة -يطا', '2272856-66', '', '', ''),
        ('وزارة العمل -يطا', '2279382', '', '', ''),
        ('مجلس الخدمات المشتركة', '2279044', '', '', ''),
    ]},
    {'title': 'هواتف المؤسسات والشركات', 'split_phone': True, 'rows': [
        ('محافظة الخليل', '2290771', '', '2290770', ''),
        ('الشرطة -يطا', '2279510', '', '2272183', ''),
        ('شرطة الخليل', '2226375', '', '2226371', ''),
        ('امن المؤسسات -الخليل', '2226959', '2226919', '', ''),
        ('الامن الوقائي- يطا', '2279017', '', '', ''),
        ('الامن الوقائي-الخليل', '2226442', '2226824', '2226918-9', ''),
        ('الامن الوطني - يطا', '2272505', '', '', ''),
        ('الامن الوطني – الخليل', '2226043', '2226038', '', ''),
        ('الدفاع المدني- يطا', '2279607', '', '', ''),
        ('الارتباط المدني- يطا', '2273401', '2273402', '', ''),
        ('الرؤيا العالمية', '2299303', '', '2218443', ''),
        ('الامديسيت -رام الله', '2405980', '', '2405990', ''),
        ('الهيدرولوجيين', '2223110', '', '', ''),
        ('شركة كهرباء الجنوب', '', '', '', ''),
    ]},
    {'title': 'هواتف البلديات والبنوك', 'split_phone': True, 'rows': [
        ('بلدية يطا', '2279502', '2279394', '2279606', ''),
        ('بلدية الكرمل', '2270474', '', '2270424', ''),
        ('بلدية خلة المية', '2275041', '', '', ''),
        ('مجلس خدمات ريف يطا', '2279044', '', '', ''),
        ('مجلس قروي بيت عمرة', '2273060', '', '', ''),
    ]},
    {'title': 'هواتف الجمعيات والنوادي', 'split_phone': True, 'rows': [
        ('مستشفى ابو حسن القاسم', '2271017-9', '', '2271018', ''),
        ('جمعية سيدات يطا', '', '', '', '0595784556'),
        ('جمعية المرأة العاملة', '2273070', '', '', ''),
        ('جمعية يطا الخيرية', '2270703', '2279633', '', ''),
        ('جمعية ارض الاطفال-يطا', '2273174', '2270339', '', ''),
        ('جمعية الجنوب للمعاقين', '2272333', '', '', ''),
        ('جمعية الهلال الاحمر ي/خ', '2270855', '2293320', '', ''),
        ('جمعية فلسطين الخيرية', '2988327', '', '', ''),
        ('مركز مجتمعي', '2270330', '', '', ''),
        ('مسرح نعم', '2291559', '', '2255416', ''),
        ('نرسان الثقافي', '2271489', '', '', ''),
        ('نادي شباب يطا', '2270655', '', '', ''),
        ('نادي شباب الكرمل', '2270783', '', '', ''),
    ]},
]
CONTACT_FORM_KEYS = ('partner-contacts', 'community-contacts')


def contact_tables(entries=()):
    tables = []
    for table in CONTACT_TABLES:
        rows = [{'num': arabic_number(i), 'name': r[0], 'phone': r[1], 'phone2': r[2], 'fax': r[3], 'mobile': r[4], 'notes': ''}
                for i, r in enumerate(table['rows'], 1)]
        tables.append({'title': table['title'], 'split_phone': table['split_phone'], 'rows': rows})
    added = []
    for entry in entries:
        data = entry.data or {}
        name = (data.get('اسم المديرية أو المؤسسة') or data.get('اسم المؤسسة/الجمعية/النادي') or '').strip()
        if name:
            added.append({'num': arabic_number(len(added) + 1), 'name': name, 'phone': data.get('الهاتف', ''),
                          'phone2': '', 'fax': data.get('الفاكس', ''), 'mobile': '', 'notes': data.get('ملاحظات', '')})
    if added:
        tables.append({'title': 'هواتف جهات مضافة', 'split_phone': True, 'rows': added})
    return tables


# ---------------------------------------------------------------- guardian
def guardian_notices(entries, blank=False):
    """One notice per student; printed two per A4 page like the original."""
    notices = []
    if not blank:
        for entry in entries:
            data = entry.data or {}
            students = _load_json(data.get('اسم الطالب/الطالبة', ''), [])
            advice = ' '.join(x for x in (data.get('نتيجة الكشف الطبي الدوري', ''), data.get('التوصيات والمتابعة المطلوبة', '')) if x).strip()
            base = {'advice': advice, 'date': entry.entry_date, 'signer': data.get('الاسم والتوقيع', '') or data.get('_اسم_المنسق', ''),
                    'signature': data.get('_توقيع_المنسق', '')}
            names = [s.get('name', '') for s in students if isinstance(s, dict)] or [data.get('اسم ولي الأمر', '')]
            for name in names:
                notices.append(dict(base, student=name))
    if not notices:
        notices = [{'student': '', 'advice': '', 'date': None, 'signer': '', 'signature': ''} for _ in range(2)]
    return [notices[i:i + 2] for i in range(0, len(notices), 2)]


# ---------------------------------------------------------------- safety equipment
SAFETY_GROUPS = [
    {'title': 'أنواع طفايات الحريق الموجودة في المدرسة', 'items': [
        ('طفايات الحريق: غاز الهالون', 'طفاية حريق غاز الهالترون'),
        ('طفايات الحريق: ثاني أكسيد الكربون CO2', 'طفاية حريق CO₂'),
        ('طفايات الحريق: بودرة', 'طفاية حريق بودرة')]},
    {'title': 'أدوات الفرق المرورية', 'items': [
        ('الفرقة المرورية: اللباس الخاص العاكس', 'اللباس الخاص العاكس'),
        ('الفرقة المرورية: الطاقية', 'الطاقية'),
        ('الفرقة المرورية: الصافرة', 'الصافرة'),
        ('الفرقة المرورية: إشارة قف', 'إشارة قف')]},
    {'title': 'أدوات الإسعاف الأولي', 'items': [
        ('الإسعاف الأولي: حقيبة الإسعاف الأولي المتنقلة', 'حقيبة الإسعاف الأولي متنقلة'),
        ('الإسعاف الأولي: حمالة مرضى', 'حمالة مرضى'),
        ('الإسعاف الأولي: خزان إسعاف', 'خزان إسعاف'),
        ('الإسعاف الأولي: ستارة', 'ستارة'),
        ('الإسعاف الأولي: غرفة فحص طبي', 'غرفة فحص طبي'),
        ('الإسعاف الأولي: جهاز ضغط', 'جهاز ضغط'),
        ('الإسعاف الأولي: جهاز تبخيرة', 'جهاز تبخيرة'),
        ('الإسعاف الأولي: جهاز فحص سكر', 'جهاز فحص سكر')]},
]


def safety_pages(entries, blank=False):
    source = [None] if blank or not entries else list(entries)
    pages = []
    for entry in source:
        data = (entry.data or {}) if entry is not None else {}
        groups = [{'title': g['title'], 'cells': [{'label': label, 'value': data.get(key, '')} for key, label in g['items']]}
                  for g in SAFETY_GROUPS]
        pages.append({
            'date': data.get('تاريخ التفقد', ''), 'groups': groups,
            'crossing': data.get('وجود ممر مشاة أمام المدرسة (نعم/لا)', ''),
            'signs': data.get('وجود إشارات أمام المدرسة (نعم/لا)', ''),
            'details': data.get('عدد الطفايات وحالتها ومكانها', ''), 'notes': data.get('ملاحظات', ''),
            'signature': data.get('_توقيع_المنسق', ''), 'signature_name': data.get('_اسم_المنسق', ''),
        })
    return pages


def plan_context(entries, blank=False):
    from .health_committee_plan import plan_rows, PLAN_TITLE, PLAN_NOTES_FIELD, PLAN_YEAR_FIELD, PLAN_PROGRAM, PLAN_PROGRAM_TITLE
    entry = None if blank or not entries else sorted(entries, key=lambda e: (e.entry_date or date.min, e.id or 0))[-1]
    data = (entry.data or {}) if entry is not None else {}
    notes = _load_json(data.get(PLAN_NOTES_FIELD, ''), {})
    return {'plan_axes': plan_rows(notes), 'plan_title': PLAN_TITLE, 'plan_entry': entry,
            'plan_general_notes': data.get('ملاحظات', ''), 'plan_program': PLAN_PROGRAM,
            'plan_program_title': PLAN_PROGRAM_TITLE,
            'plan_signature': data.get('_توقيع_المنسق', ''), 'plan_signature_name': data.get('_اسم_المنسق', '')}


OFFICIAL_LAYOUT_KEYS = ('first-aid-kit', 'guardian-notice', 'health-occasions', 'partner-contacts', 'safety-equipment', 'health-plan')
LANDSCAPE_KEYS = ('facilities-followup', 'first-aid-kit', 'health-plan')


def official_layout_context(form_key, entries, blank=False, extra_entries=()):
    if form_key == 'first-aid-kit':
        return {'first_aid_pages': first_aid_pages(entries, blank)}
    if form_key == 'guardian-notice':
        return {'notice_pages': guardian_notices(entries, blank)}
    if form_key == 'health-occasions':
        return {'occasion_rows': health_occasion_rows([] if blank else list(entries) + list(extra_entries))}
    if form_key == 'safety-equipment':
        return {'safety_pages': safety_pages(entries, blank)}
    if form_key == 'health-plan':
        return plan_context(entries, blank)
    if form_key == 'partner-contacts':
        return {'contact_tables': contact_tables([] if blank else list(entries) + list(extra_entries))}
    return {}
