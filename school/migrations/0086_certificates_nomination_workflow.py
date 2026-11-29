"""نظام شهادات التقدير: ترشيحات متعددة (نوع التقدير/الفصل/العام) مع اعتماد المدير.

- يحوّل ربط الترشيح بالطالب من واحد-لواحد إلى متعدد (الطالب قد يُرشَّح في كل فصل ولأكثر من نوع).
- الشهادة أصبحت SET_NULL بدل CASCADE: حذف الترشيح لا يحذف شهادة صادرة.
- الترشيحات الموجودة سابقاً تُعتبر «معتمدة» (لأنها كانت فعّالة في النظام القديم)،
  وتُنسب إلى العام الدراسي حسب تاريخ إنشائها. لا يُحذف أي سجل.
"""
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def _year_for(dt):
    y = dt.year
    return f'{y}/{y + 1}' if dt.month >= 8 else f'{y - 1}/{y}'


def _term_for(dt):
    return '1' if dt.month >= 8 or dt.month == 1 else '2'


def infer_grade_level(class_name):
    # نسخة ثابتة من school.models.infer_grade_level (حتى لا تتأثر الهجرة بتغييرات لاحقة)
    import re
    name = (class_name or '').strip()
    if not name:
        return None
    if any(w in name for w in ('تمهيدي', 'روضة', 'بستان', 'kg', 'KG')):
        return 0
    digits = name.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789'))
    m = re.match(r'\D*?(\d{1,2})', digits)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(1))
    for word, level in [('العاشر', 10), ('التاسع', 9), ('الثامن', 8), ('السابع', 7), ('السادس', 6),
                        ('الخامس', 5), ('الرابع', 4), ('الثالث', 3), ('الثاني', 2), ('الاول', 1), ('الأول', 1)]:
        if word in name:
            return level
    return None


def backfill(apps, schema_editor):
    Nomination = apps.get_model('school', 'Nomination')
    Certificate = apps.get_model('school', 'Certificate')
    Class = apps.get_model('school', 'Class')

    for n in Nomination.objects.all():
        n.academic_year = _year_for(n.created_at)
        n.term = _term_for(n.created_at)
        n.status = 'approved'
        n.save(update_fields=['academic_year', 'term', 'status'])

    for c in Certificate.objects.all():
        level = None
        if c.nomination_id:
            cls = Class.objects.filter(nominations__id=c.nomination_id).first()
            if cls:
                level = cls.grade_level or infer_grade_level(cls.name)
        if level is None:
            level = infer_grade_level(c.class_name)
        c.grade_level = level
        c.term = _term_for(c.created_at)
        c.save(update_fields=['grade_level', 'term'])


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0085_agenda_completion_note'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='class',
            name='grade_level',
            field=models.PositiveSmallIntegerField(blank=True, choices=[(1, 'الصف الأول'), (2, 'الصف الثاني'), (3, 'الصف الثالث'), (4, 'الصف الرابع'), (5, 'الصف الخامس'), (6, 'الصف السادس'), (7, 'الصف السابع'), (8, 'الصف الثامن'), (9, 'الصف التاسع'), (10, 'الصف العاشر')], help_text='يُستخدم لاختيار تصميم الشهادة المناسب؛ إن تُرك فارغاً يُستنتج من اسم الصف', null=True, verbose_name='المستوى (رقم الصف)'),
        ),
        migrations.AlterField(
            model_name='nomination',
            name='student',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='nominations', to='school.student', verbose_name='الطالب'),
        ),
        migrations.AddField(
            model_name='nomination',
            name='category',
            field=models.CharField(choices=[('excellence', 'تفوق دراسي'), ('behavior', 'سلوك مثالي'), ('attendance', 'مواظبة وانتظام'), ('creativity', 'تحسّن ونشاط وإبداع')], default='excellence', max_length=20, verbose_name='نوع التقدير'),
        ),
        migrations.AddField(
            model_name='nomination',
            name='reason',
            field=models.CharField(blank=True, default='', max_length=300, verbose_name='سبب الترشيح'),
        ),
        migrations.AddField(
            model_name='nomination',
            name='academic_year',
            field=models.CharField(blank=True, default='', max_length=20, verbose_name='العام الدراسي'),
        ),
        migrations.AddField(
            model_name='nomination',
            name='term',
            field=models.CharField(choices=[('1', 'الفصل الأول'), ('2', 'الفصل الثاني')], default='1', max_length=1, verbose_name='الفصل'),
        ),
        migrations.AddField(
            model_name='nomination',
            name='status',
            field=models.CharField(choices=[('pending', 'بانتظار الاعتماد'), ('approved', 'معتمد'), ('rejected', 'مرفوض')], default='pending', max_length=10, verbose_name='الحالة'),
        ),
        migrations.AddField(
            model_name='nomination',
            name='reviewed_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='reviewed_nominations', to=settings.AUTH_USER_MODEL, verbose_name='اعتمده'),
        ),
        migrations.AddField(
            model_name='nomination',
            name='reviewed_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='تاريخ الاعتماد'),
        ),
        migrations.AlterField(
            model_name='certificate',
            name='nomination',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='certificate', to='school.nomination', verbose_name='الترشيح'),
        ),
        migrations.AddField(
            model_name='certificate',
            name='category',
            field=models.CharField(choices=[('excellence', 'تفوق دراسي'), ('behavior', 'سلوك مثالي'), ('attendance', 'مواظبة وانتظام'), ('creativity', 'تحسّن ونشاط وإبداع')], default='excellence', max_length=20, verbose_name='نوع التقدير'),
        ),
        migrations.AddField(
            model_name='certificate',
            name='reason',
            field=models.CharField(blank=True, default='', max_length=300, verbose_name='سبب التكريم'),
        ),
        migrations.AddField(
            model_name='certificate',
            name='term',
            field=models.CharField(choices=[('1', 'الفصل الأول'), ('2', 'الفصل الثاني')], default='1', max_length=1, verbose_name='الفصل'),
        ),
        migrations.AddField(
            model_name='certificate',
            name='grade_level',
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='المستوى'),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='nomination',
            constraint=models.UniqueConstraint(fields=('student', 'category', 'academic_year', 'term'), name='unique_nomination_per_category_term'),
        ),
    ]
