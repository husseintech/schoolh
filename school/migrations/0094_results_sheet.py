import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("school", "0093_parent_message_settings"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ResultsSheet",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("school_year", models.CharField(max_length=9, verbose_name="السنة الدراسية")),
                ("data", models.JSONField(default=dict, verbose_name="بيانات الجدول")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="آخر تعديل")),
                ("student_class", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="results_sheets", to="school.class", verbose_name="الصف")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "جدول نتائج مدرسية", "verbose_name_plural": "جداول النتائج المدرسية"},
        ),
        migrations.AddConstraint(
            model_name="resultssheet",
            constraint=models.UniqueConstraint(fields=("student_class", "school_year"), name="unique_results_sheet"),
        ),
    ]
