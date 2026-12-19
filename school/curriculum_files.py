"""رفع ملفات أوراق العمل وحلول الطلاب وتجهيزها للحفظ في قاعدة البيانات.

خوادم Vercel لا تحفظ الملفات، وGoogle Drive قد يكون غير متصل، لذلك تُحفظ الملفات
الصغيرة داخل قاعدة البيانات بعد التحقق من نوعها الحقيقي وضغط الصور.
"""
import io
import os
import re

from PIL import Image, ImageOps, UnidentifiedImageError

# حد Vercel لحجم الطلب نحو 4.5MB، فنُبقي الملف الخام أصغر منه.
MAX_UPLOAD_BYTES = 4 * 1024 * 1024
MAX_IMAGE_SIDE = 1800
JPEG_QUALITY = 80
Image.MAX_IMAGE_PIXELS = 60_000_000

PDF_TYPE = 'application/pdf'
JPEG_TYPE = 'image/jpeg'


class UploadRejected(ValueError):
    """رسالة آمنة تُعرض للمستخدم عند رفض الملف."""


def _detect_kind(head):
    if head.startswith(b'%PDF-'):
        return 'pdf'
    if head.startswith(b'\xff\xd8\xff') or head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image'
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'image'
    return ''


def safe_display_name(name, fallback='ملف'):
    base = os.path.basename(str(name or '').replace('\\', '/')).strip()
    base = re.sub(r'[\x00-\x1f\x7f"<>|?*:]', '', base)
    return (base or fallback)[:200]


def _compress_image(raw):
    try:
        image = Image.open(io.BytesIO(raw))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError):
        raise UploadRejected('تعذّر قراءة الصورة. التقط صورة أوضح أو ارفع ملف PDF.')
    image = ImageOps.exif_transpose(image)
    if image.mode in ('RGBA', 'LA', 'P'):
        image = image.convert('RGBA')
        background = Image.new('RGB', image.size, (255, 255, 255))
        background.paste(image, mask=image.getchannel('A'))
        image = background
    else:
        image = image.convert('RGB')
    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    out = io.BytesIO()
    image.save(out, format='JPEG', quality=JPEG_QUALITY, optimize=True)
    return out.getvalue()


def process_upload(uploaded, *, allow_pdf=True):
    """يتحقق من الملف المرفوع ويعيد (الاسم، النوع، المحتوى) الجاهز للحفظ."""
    if not uploaded:
        raise UploadRejected('اختر ملفاً أولاً.')
    if getattr(uploaded, 'size', 0) > MAX_UPLOAD_BYTES:
        raise UploadRejected('حجم الملف أكبر من 4 ميغابايت. صغّر الصورة أو قسّم الملف.')
    raw = uploaded.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise UploadRejected('حجم الملف أكبر من 4 ميغابايت. صغّر الصورة أو قسّم الملف.')
    if not raw:
        raise UploadRejected('الملف فارغ.')
    kind = _detect_kind(raw[:16])
    name = safe_display_name(getattr(uploaded, 'name', ''))
    if kind == 'pdf':
        if not allow_pdf:
            raise UploadRejected('ارفع صورة بصيغة JPG أو PNG.')
        if not name.lower().endswith('.pdf'):
            name = f'{os.path.splitext(name)[0] or "ملف"}.pdf'
        return name, PDF_TYPE, raw
    if kind == 'image':
        data = _compress_image(raw)
        stem = os.path.splitext(name)[0] or 'صورة'
        return f'{stem}.jpg', JPEG_TYPE, data
    raise UploadRejected('نوع الملف غير مدعوم. المسموح: PDF أو صورة JPG/PNG.')
