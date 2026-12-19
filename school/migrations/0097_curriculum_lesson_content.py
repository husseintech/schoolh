from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0096_curriculum_worksheets'),
    ]

    operations = [
        migrations.CreateModel(
            name='CurriculumLessonContent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('explanation', models.TextField(blank=True, verbose_name='الشرح')),
                ('key_points', models.JSONField(blank=True, default=list, verbose_name='أهم الأفكار')),
                ('examples', models.JSONField(blank=True, default=list, verbose_name='أمثلة محلولة')),
                ('practice_items', models.JSONField(blank=True, default=list, verbose_name='بنود ورقة التدريب')),
                ('is_published', models.BooleanField(default=False, verbose_name='منشور للطلاب')),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('lesson', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='content', to='school.curriculumlesson')),
            ],
            options={'verbose_name': 'محتوى درس', 'verbose_name_plural': 'محتوى الدروس'},
        ),
        migrations.CreateModel(
            name='CurriculumQuizQuestion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('position', models.PositiveSmallIntegerField(default=1, verbose_name='الترتيب')),
                ('text', models.CharField(max_length=400, verbose_name='السؤال')),
                ('options', models.JSONField(default=list, verbose_name='الخيارات')),
                ('correct_index', models.PositiveSmallIntegerField(verbose_name='رقم الإجابة الصحيحة (يبدأ من 0)')),
                ('explanation', models.CharField(blank=True, max_length=400, verbose_name='تفسير الإجابة')),
                ('lesson', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='quiz_questions', to='school.curriculumlesson')),
            ],
            options={'verbose_name': 'سؤال اختبار', 'verbose_name_plural': 'أسئلة الاختبار', 'ordering': ['lesson', 'position']},
        ),
        migrations.AddConstraint(
            model_name='curriculumquizquestion',
            constraint=models.UniqueConstraint(fields=('lesson', 'position'), name='uniq_curr_quiz_position'),
        ),
    ]
