from django.conf import settings
from django.db import models


class AppInstall(models.Model):
    """One anonymous browser/device that asked for or installed the web app."""
    device_id = models.UUIDField('معرف الجهاز', unique=True)
    platform = models.CharField('نوع الجهاز', max_length=10, default='other')
    clicked_at = models.DateTimeField('ضغط زر التنزيل', null=True, blank=True)
    installed_at = models.DateTimeField('تاريخ التثبيت', null=True, blank=True)
    last_seen = models.DateTimeField('آخر استخدام', auto_now=True)

    class Meta:
        app_label = 'school'
        verbose_name = 'تثبيت التطبيق'
        verbose_name_plural = 'تثبيتات التطبيق'
