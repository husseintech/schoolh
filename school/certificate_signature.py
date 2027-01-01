"""توقيع مدير المدرسة على شهادات الطلاب المدرسية: توقيع واحد محفوظ يظهر على شهادات كل الصفوف.

تفريغ خلفية الصورة والرسم بالفأرة يجريان في المتصفح (_certificate_signature.html) مع معاينة قبل
الحفظ، فلا يصل إلى الخادم إلا PNG شفاف صغير. يُحفظ في سجل مستقل من HealthCommitteeOfficialForm
مثل توقيعات اللجنة الصحية، فلا حاجة لجدول جديد ولا يضيع بإعادة تعبئة الجداول أو تبدّل العام.
"""
import base64
import io

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .health_committee_signatures import CERTIFICATE_SIGNATURE_KEY, clean_signature_data_url
from .models import HealthCommitteeOfficialForm
from .results_sheet import is_admin

MAX_PIXELS = 1200


def get_signature():
    data = HealthCommitteeOfficialForm.objects.filter(form_key=CERTIFICATE_SIGNATURE_KEY).order_by('id').values_list(
        'data', flat=True).first()
    return (data or {}).get('image', '')


def valid_signature(value):
    """رابط PNG سليم يُفتح فعلاً وبأبعاد معقولة، وإلا نص فارغ."""
    from PIL import Image
    value = clean_signature_data_url(value)
    if not value:
        return ''
    try:
        image = Image.open(io.BytesIO(base64.b64decode(value.split(',', 1)[1])))
        if image.format != 'PNG' or max(image.size) > MAX_PIXELS:
            return ''
        image.verify()
    except Exception:
        return ''
    return value


@login_required
@require_POST
def certificate_signature_save(request):
    """حفظ التوقيع أو حذفه (طلب AJAX محمي بـ CSRF). لحساب المدير وحده."""
    from .views import log_action
    if not is_admin(request.user):
        return JsonResponse({'ok': False, 'error': 'توقيع المدير متاح لحساب المدير فقط'}, status=403)
    clear = request.POST.get('clear') == '1'
    image = '' if clear else valid_signature(request.POST.get('image'))
    if not image and not clear:
        return JsonResponse({'ok': False, 'error': 'صورة التوقيع غير صالحة'}, status=400)
    with transaction.atomic():
        entries = HealthCommitteeOfficialForm.objects.select_for_update().filter(form_key=CERTIFICATE_SIGNATURE_KEY)
        if clear:
            entries.delete()
        else:
            entry = entries.order_by('id').first() or HealthCommitteeOfficialForm(
                form_key=CERTIFICATE_SIGNATURE_KEY, form_title='توقيع المدير على شهادات الطلاب', source_page=0,
                entry_date=timezone.localdate(), created_by=request.user)
            entry.data = {'image': image}
            entry.save()
    log_action(request.user, 'حذف توقيع المدير عن الشهادات' if clear else 'حفظ توقيع المدير على الشهادات',
               'شهادات الطلاب المدرسية')
    return JsonResponse({'ok': True})
