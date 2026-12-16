from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("school", "0094_results_sheet"),
    ]

    operations = [
        migrations.AddField(
            model_name="student",
            name="birth_place",
            field=models.CharField(blank=True, default="", max_length=100, verbose_name="مكان الولادة"),
        ),
    ]
