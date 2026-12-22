"""شهادات التقدير للصف التمهيدي فقط: تصميم أزرق للذكور ووردي للإناث، بصورتي المدير كما هما.

- النصوص والتاريخ والتوقيع جزء من الصورتين ولا تُغيَّر؛ المنصة تكتب اسم الطالب فقط.
- المنصة لا تخزّن جنس الطالب، فيُقترح من الاسم الأول، ويُعلَّم غير المؤكد «تأكد»، والمدير يصحّح ويحفظ.
- الحفظ بلا جدول جديد: سطر ResultsSheet للصف التمهيدي بمفتاح سنة خاص (kg-2026) حتى لا يختلط أبداً
  بالجدول المدرسي الذي يقرأ بالسنة الدراسية (2026-2027).
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from .eschool_sync import class_key, normalize
from .models import Class, ResultsSheet, Student, current_academic_year, has_perm

GIRLS = set(map(normalize, '''اسراء ايسل بتول تالا زينة زينب سما عائشة غزل ميار ايلول شام مريم فاطمة سارة ساره نور لين ليان جنى
جنا ملك رهف ريم ريماس حلا هبة اية آية سلمى ليلى خديجة امنة رغد رزان دانا دانة جود جوري تولين ايلين ميرا مرام وعد شهد
ندى هدى منى رنا لانا لارا سيلا سيلين تاليا يارا حور اسيل ابرار الاء دعاء شيماء روان راما ماريا هاجر رؤى صبا سجى تقى ميس
بيان ايمان حنين نغم فرح مرح ميسم'''.split()))
BOYS = set(map(normalize, '''المعتصم ايهم حبيب خضر رامي فؤاد محمد مهند نزار دانيال احمد محمود يوسف عمر علي حسن حسين خالد ابراهيم اسماعيل
عبد عبدالله عبدالرحمن آدم ادم يامن كرم زيد زين حمزة طه اسامة عيسى موسى يحيى مصطفى مؤمن براء معاذ انس اياد سيف ليث كنان
قيس تيم جواد وليد صالح صقر عادل يونس مراد نبيل عزيز فايز سلامة معتز هيثم مجد بشار ياسر خليل اسلام'''.split()))
UNSURE = set(map(normalize, 'ايلول شام ميار ورد وسام يمان نور جود زين مجد بيان اسلام'.split()))


def guess_gender(full_name):
    """(m/f، هل يحتاج تأكيداً) من الاسم الأول."""
    first = (normalize(full_name).split() or [''])[0]
    if first in GIRLS or first in BOYS:
        return ('f' if first in GIRLS else 'm'), first in UNSURE
    return ('f' if first.endswith('ه') or first.endswith('اء') else 'm'), True


def _preschool():
    """شعب التمهيدي، حتى لو أُضيفت شعبة ثانية لاحقاً."""
    return [c for c in Class.objects.order_by('name') if (class_key(c.name) or ('',))[0] == 'تمهيدي']


def _year_key():
    return 'kg-' + current_academic_year()[:4]


def _load(classes):
    genders = {}
    for sheet in ResultsSheet.objects.filter(student_class__in=classes, school_year=_year_key()):
        genders.update(sheet.data.get('genders') or {})
    rows = []
    for s in Student.objects.filter(student_class__in=classes).order_by(
            'student_class__name', 'display_order', 'full_name', 'id'):
        gender, unsure = guess_gender(s.full_name)
        saved = genders.get(str(s.pk))
        rows.append({'student': s, 'gender': saved if saved in ('m', 'f') else gender,
                     'unsure': unsure and saved not in ('m', 'f')})
    return rows


@transaction.atomic
def _save(request, classes, rows):
    for cls in classes:
        genders = {}
        for r in rows:
            if r['student'].student_class_id == cls.pk:
                value = request.POST.get(f"gender_{r['student'].pk}")
                genders[str(r['student'].pk)] = value if value in ('m', 'f') else r['gender']
        ResultsSheet.objects.update_or_create(student_class=cls, school_year=_year_key(),
                                              defaults={'data': {'genders': genders}, 'updated_by': request.user})


@login_required
def preschool_certificates(request):
    if not has_perm(request.user, 'certificates', 'add'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    classes = _preschool()
    if not classes:
        messages.error(request, 'لا يوجد صف تمهيدي في المنصة')
        return redirect('certificates_manage')
    rows = _load(classes)
    if request.method == 'POST':
        _save(request, classes, rows)
        if request.POST.get('action') == 'print':
            ids = [i for i in request.POST.getlist('ids') if i.isdigit()]
            if ids:
                return redirect(reverse('preschool_certificates_print') + '?ids=' + ','.join(ids))
            messages.error(request, 'اختر طالباً واحداً على الأقل للطباعة')
        else:
            messages.success(request, 'تم الحفظ')
        return redirect('preschool_certificates')
    return render(request, 'school/preschool_certificates.html', {
        'rows': rows, 'unsure_count': sum(r['unsure'] for r in rows),
    })


@login_required
def preschool_certificates_print(request):
    if not has_perm(request.user, 'certificates', 'add'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    rows = _load(_preschool())
    ids = {int(i) for i in request.GET.get('ids', '').split(',') if i.isdigit()}
    return render(request, 'school/preschool_certificates_print.html', {
        'rows': [r for r in rows if r['student'].pk in ids]})
