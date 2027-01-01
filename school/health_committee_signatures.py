"""Signatures and stamp for health committee forms.

The principal's signature and the school stamp are uploaded once, their white
background is removed, and they are kept as PNG data URLs inside the existing
HealthCommitteeOfficialForm table (form_key below), so no new table is needed.
Per-record signatures (coordinator, field health officer) live in the record's
own JSON data under keys starting with "_", which the normal field display skips.
"""
import base64
import io

SETTINGS_FORM_KEY = 'settings-signatures'
PRINCIPAL_SIGNATURE = 'principal_signature'
SCHOOL_STAMP = 'school_stamp'
PRINCIPAL_NAME = 'principal_name'

# Per-record signature keys stored in entry.data
SIG_COORDINATOR = '_توقيع_المنسق'
SIG_COORDINATOR_NAME = '_اسم_المنسق'
SIG_FIELD_OFFICER = '_توقيع_موظف_الصحة'
SIG_FIELD_OFFICER_NAME = '_اسم_موظف_الصحة'
SIGNATURE_KEYS = (SIG_COORDINATOR, SIG_COORDINATOR_NAME, SIG_FIELD_OFFICER, SIG_FIELD_OFFICER_NAME)
FIELD_OFFICER_FORMS = ('committee-minutes', 'health-survey')

MAX_UPLOAD_BYTES = 6 * 1024 * 1024
MAX_SIDE = 700
MAX_DATA_URL_CHARS = 400_000


def remove_background(raw_bytes, threshold=215):
    """Return PNG bytes with the light paper background made transparent and trimmed."""
    from PIL import Image, ImageOps

    image = Image.open(io.BytesIO(raw_bytes))
    image = ImageOps.exif_transpose(image).convert('RGBA')
    image.thumbnail((1200, 1200))
    width, height = image.size
    soft = 35

    def to_alpha(light):
        if light >= threshold:
            return 0
        if light > threshold - soft:
            return int(255 * (threshold - light) / soft)
        return 255

    from PIL import ImageChops
    mask = image.convert('L').point(to_alpha)
    image.putalpha(ImageChops.multiply(image.getchannel('A'), mask))
    box = image.getchannel('A').getbbox()
    if box:
        pad = 6
        box = (max(box[0] - pad, 0), max(box[1] - pad, 0), min(box[2] + pad, width), min(box[3] + pad, height))
        image = image.crop(box)
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    image.save(out, format='PNG', optimize=True)
    return out.getvalue()


def to_data_url(png_bytes):
    return 'data:image/png;base64,' + base64.b64encode(png_bytes).decode('ascii')


def clean_signature_data_url(value):
    """Accept only a PNG data URL of reasonable size from the signature pad."""
    value = (value or '').strip()
    if not value.startswith('data:image/png;base64,') or len(value) > MAX_DATA_URL_CHARS:
        return ''
    try:
        base64.b64decode(value.split(',', 1)[1], validate=True)
    except (ValueError, IndexError):
        return ''
    return value


def get_settings_entry():
    from .models import HealthCommitteeOfficialForm
    return HealthCommitteeOfficialForm.objects.filter(form_key=SETTINGS_FORM_KEY).order_by('-updated_at').first()


def get_fixed_signatures():
    entry = get_settings_entry()
    data = (entry.data or {}) if entry else {}
    return {
        'principal_signature': data.get(PRINCIPAL_SIGNATURE, ''),
        'school_stamp': data.get(SCHOOL_STAMP, ''),
        'principal_name': data.get(PRINCIPAL_NAME, ''),
    }


def save_fixed_signatures(user, principal_file=None, stamp_file=None, principal_name=None, clear=()):
    from django.utils import timezone
    from .models import HealthCommitteeOfficialForm

    entry = get_settings_entry()
    if entry is None:
        entry = HealthCommitteeOfficialForm(form_key=SETTINGS_FORM_KEY, form_title='توقيع المدير وختم المدرسة',
                                            source_page=0, entry_date=timezone.localdate(), data={}, created_by=user)
    data = dict(entry.data or {})
    for key in clear:
        data.pop(key, None)
    if principal_file is not None:
        data[PRINCIPAL_SIGNATURE] = to_data_url(remove_background(principal_file.read()))
    if stamp_file is not None:
        data[SCHOOL_STAMP] = to_data_url(remove_background(stamp_file.read(), threshold=225))
    if principal_name is not None:
        data[PRINCIPAL_NAME] = principal_name.strip()
    entry.data = data
    entry.save()
    return entry


def split_signatures(data):
    """Return (fields_without_signatures, signatures_dict) for display."""
    data = dict(data or {})
    signatures = {
        'coordinator': data.pop(SIG_COORDINATOR, ''),
        'coordinator_name': data.pop(SIG_COORDINATOR_NAME, ''),
        'field_officer': data.pop(SIG_FIELD_OFFICER, ''),
        'field_officer_name': data.pop(SIG_FIELD_OFFICER_NAME, ''),
    }
    return data, signatures


def signatures_from_post(post, form_key, existing=None):
    """Read signature inputs from a submitted form; keep the saved image when none was drawn."""
    existing = existing or {}
    result = {}
    pairs = [(SIG_COORDINATOR, SIG_COORDINATOR_NAME, 'sig_coordinator')]
    if form_key in FIELD_OFFICER_FORMS:
        pairs.append((SIG_FIELD_OFFICER, SIG_FIELD_OFFICER_NAME, 'sig_field_officer'))
    for image_key, name_key, prefix in pairs:
        result[name_key] = (post.get(prefix + '_name') or '').strip()
        if post.get(prefix + '_clear') == '1':
            result[image_key] = ''
        else:
            drawn = clean_signature_data_url(post.get(prefix + '_image'))
            result[image_key] = drawn or existing.get(image_key, '')
    return result


# ---- ملاحظات الموظف الميداني في نموذج المديرية (المسح الصحي) ----
# سجل واحد في الجدول نفسه: data = {اسم المرض: الملاحظة}، فلا حاجة لجدول جديد.
OFFICER_NOTES_KEY = 'survey-officer-notes'
# توقيع المدير على شهادات الطلاب (certificate_signature.py)؛ لا يُعرض مع نماذج اللجنة.
CERTIFICATE_SIGNATURE_KEY = 'certificates-principal-signature'


def get_officer_notes():
    from .models import HealthCommitteeOfficialForm
    entry = HealthCommitteeOfficialForm.objects.filter(form_key=OFFICER_NOTES_KEY).order_by('id').first()
    return dict(entry.data or {}) if entry else {}


def save_officer_note(user, disease, note):
    """يحفظ ملاحظة مرض واحد دون المساس بملاحظات بقية الأمراض."""
    return update_survey_official_data(user, {disease: note})


def update_survey_official_data(user, changes):
    """يدمج التغييرات في سجل نموذج المديرية ويُبقي بقية المحفوظ كما هو."""
    from django.db import transaction
    from django.utils import timezone
    from .models import HealthCommitteeOfficialForm
    with transaction.atomic():
        entry = HealthCommitteeOfficialForm.objects.select_for_update().filter(form_key=OFFICER_NOTES_KEY).order_by('id').first()
        if entry is None:
            entry = HealthCommitteeOfficialForm(
                form_key=OFFICER_NOTES_KEY, form_title='ملاحظات الموظف الميداني - المسح الصحي',
                source_page=0, entry_date=timezone.localdate(), data={}, created_by=user)
        entry.data = {**(entry.data or {}), **changes}
        entry.save()
    return entry


# توقيعات النموذج نفسه بالرسم؛ المفاتيح تبدأ بـ "_" فلا تختلط بأسماء الأمراض.
# الدور: (مفتاح الصورة، مفتاح الاسم، عنوان الاسم، عنوان التوقيع)
SURVEY_SIGNATURES = {
    'principal': ('_توقيع_المدير', '_اسم_المدير', 'اسم مدير المدرسة', 'التوقيع والختم'),
    'officer': (SIG_FIELD_OFFICER, SIG_FIELD_OFFICER_NAME, 'اسم الموظف الميداني', 'توقيع الموظف الميداني'),
}


def can_sign_survey(user, role):
    """توقيع المدير لحساب المدير وحده؛ وتوقيع الموظف لكل من يفتح النموذج."""
    if role == 'principal':
        return user.is_superuser or getattr(getattr(user, 'profile', None), 'role', '') == 'admin'
    return role in SURVEY_SIGNATURES


def survey_signature_blocks(user, data):
    return [{
        'role': role, 'image': data.get(image_key, ''), 'name': data.get(name_key, ''),
        'name_label': name_label, 'sign_label': sign_label, 'can_sign': can_sign_survey(user, role),
    } for role, (image_key, name_key, name_label, sign_label) in SURVEY_SIGNATURES.items()]


def save_survey_signature(user, role, image, name):
    image_key, name_key = SURVEY_SIGNATURES[role][:2]
    return update_survey_official_data(user, {image_key: image, name_key: name})
