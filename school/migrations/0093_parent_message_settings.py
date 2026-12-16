from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("school", "0092_marks_grade_text"),
    ]

    operations = [
        migrations.CreateModel(
            name="ParentMessageSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("enabled", models.BooleanField(default=False, verbose_name="مفعّل")),
            ],
        ),
    ]
