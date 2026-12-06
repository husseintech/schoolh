import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("school", "0088_appinstall"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ExternalSchoolVisit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("school_name", models.CharField(max_length=200, verbose_name="اسم المدرسة المزارة")),
                ("host_teacher_name", models.CharField(max_length=200, verbose_name="اسم المعلم المزار")),
                ("visit_date", models.DateField(default=datetime.date.today, verbose_name="تاريخ الزيارة")),
                ("period", models.PositiveIntegerField(default=1, verbose_name="رقم الحصة")),
                ("subject_topic", models.CharField(blank=True, max_length=200, verbose_name="المادة أو موضوع الحصة")),
                ("positive_points", models.TextField(blank=True, verbose_name="أبرز النقاط الإيجابية")),
                ("development_points", models.TextField(blank=True, verbose_name="أبرز النقاط التي تحتاج إلى تطوير")),
                ("agreement", models.TextField(blank=True, verbose_name="ما تم الاتفاق عليه بين المعلم الزائر والمعلم المزار")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ التسجيل")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL, verbose_name="أدخل بواسطة")),
                ("visitor", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="external_school_visits", to="school.teacher", verbose_name="المعلم الزائر")),
            ],
            options={
                "verbose_name": "زيارة إلى مدرسة أخرى",
                "verbose_name_plural": "الزيارات إلى مدارس أخرى",
                "ordering": ["-visit_date", "-created_at"],
            },
        ),
    ]
