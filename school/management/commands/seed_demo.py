"""Fill the demo database with fake data (wiping it first).

Refuses to run unless DEMO_MODE is on, and on PostgreSQL only when the database name
contains "demo", so it can never touch the real school database.
"""
import random
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from school.models import (
    Agenda, Announcement, Class, LessonLink, Message, Note, Notification, Profile, SchoolInfo, Student,
    StudentAbsence, StudentLateness, StudentLeave, StudentLevel, Subject, Teacher, TeacherScheduleEntry,
)

FIRST = ['محمد', 'أحمد', 'يوسف', 'عمر', 'خالد', 'إبراهيم', 'علي', 'حمزة', 'آدم', 'مصطفى', 'عبد الله', 'كريم',
         'سليم', 'زيد', 'مالك', 'أنس', 'بلال', 'سامي', 'طارق', 'ياسين', 'رامي', 'نور', 'فارس', 'جود', 'تامر', 'وسيم']
FATHER = ['سالم', 'ناصر', 'محمود', 'عادل', 'فؤاد', 'جمال', 'سمير', 'هاني', 'وليد', 'ماجد', 'رائد', 'نبيل', 'حسام', 'عماد']
FAMILY = ['الأمل', 'النور', 'الفجر', 'السلام', 'الوفاء', 'الربيع', 'الهدى', 'الصفاء', 'الريان', 'الياسمين', 'البيان',
          'الضياء', 'الإشراق', 'النجاح']
SUBJECTS = ['اللغة العربية', 'الرياضيات', 'العلوم', 'اللغة الإنجليزية', 'التربية الإسلامية', 'الدراسات الاجتماعية',
            'التكنولوجيا', 'التربية الفنية']
CLASSES = [('الخامس أ', 5), ('الخامس ب', 5), ('السادس أ', 6), ('السابع أ', 7), ('الثامن أ', 8), ('التاسع أ', 9)]
TEACHERS = [
    ('demo_teacher', 'أ. سامي عادل الأمل', 'الرياضيات'),
    ('teacher_02', 'أ. ليث ناصر النور', 'اللغة العربية'),
    ('teacher_03', 'أ. باسل جمال الفجر', 'العلوم'),
    ('teacher_04', 'أ. معاذ فؤاد السلام', 'اللغة الإنجليزية'),
    ('teacher_05', 'أ. هشام وليد الوفاء', 'التربية الإسلامية'),
    ('teacher_06', 'أ. نزار ماجد الربيع', 'الدراسات الاجتماعية'),
    ('teacher_07', 'أ. شادي رائد الهدى', 'التكنولوجيا'),
    ('teacher_08', 'أ. أيمن نبيل الصفاء', 'التربية الفنية'),
]
DAYS = ['الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس']


class Command(BaseCommand):
    help = 'Wipe the DEMO database and fill it with fake data.'

    def handle(self, *args, **options):
        if not getattr(settings, 'DEMO_MODE', False):
            raise CommandError('seed_demo يعمل فقط عندما DEMO_MODE=1 (على موقع التجربة).')
        if connection.vendor == 'postgresql' and 'demo' not in str(connection.settings_dict.get('NAME', '')).lower():
            raise CommandError('اسم قاعدة البيانات لا يحتوي على "demo" — رفضتُ المسح حمايةً للبيانات.')

        call_command('migrate', interactive=False, verbosity=0)
        call_command('flush', interactive=False, verbosity=0)
        rnd = random.Random(2026)
        with transaction.atomic():
            self._seed(rnd)
        self.stdout.write(self.style.SUCCESS('تم تجهيز بيانات التجربة.'))

    def _user(self, username, first_name, role, password_hash):
        user = User.objects.create(username=username, first_name=first_name, password=password_hash)
        Profile.objects.update_or_create(user=user, defaults={'role': role})
        return user

    def _seed(self, rnd):
        today = timezone.localdate()
        # One hash reused for every account keeps seeding fast; nobody signs in with it.
        # Fixed *unusable* password marker ('!' prefix = no password can ever match).
        # It must be identical on every server instance, because the signed-cookie
        # session is tied to it; a random one would sign visitors out between servers.
        pw = '!demo-accounts-have-no-password'

        SchoolInfo.objects.create(
            name_ar='مدرسة النموذج الأساسية (نسخة تجريبية)', name_en='Demo Model Basic School',
            principal_name='أ. أحمد سالم الأمل', national_number='000000',
        )
        subjects = {name: Subject.objects.create(name=name) for name in SUBJECTS}
        classes = [Class.objects.create(name=n, grade_level=g) for n, g in CLASSES]

        admin = self._user('demo_admin', 'المدير التجريبي', 'admin', pw)
        teachers = []
        for i, (username, full_name, spec) in enumerate(TEACHERS):
            u = self._user(username, full_name, 'teacher', pw)
            t = Teacher.objects.create(user=u, full_name=full_name, specialization=spec,
                                       qualification='بكالوريوس', phone=f'0599{100000 + i * 1111:06d}')
            t.subjects.add(subjects[spec])
            t.classes.add(*rnd.sample(classes, 4))
            teachers.append(t)
        demo_teacher = teachers[0]
        demo_teacher.classes.set(classes[:5])
        for t, c in zip(teachers, classes):
            c.guardian = t
            c.save(update_fields=['guardian'])

        students = []
        sid = 900000000
        for c in classes:
            for k in range(18):
                sid += 1
                name = f'{rnd.choice(FIRST)} {rnd.choice(FATHER)} {rnd.choice(FAMILY)}'
                u = self._user(f'st{sid}', name, 'student', pw)
                students.append(Student.objects.create(
                    user=u, student_id=str(sid), full_name=name, student_class=c, display_order=k + 1,
                    parent_name=f'{name.split()[1]} {name.split()[-1]}', parent_phone=f'0598{sid % 1000000:06d}',
                ))

        for title, body, days in [
            ('بدء امتحانات نصف الفصل', 'تبدأ امتحانات نصف الفصل الأسبوع القادم، نرجو من الطلاب الاستعداد الجيد ومراجعة الدروس.', 1),
            ('يوم النشاط الرياضي', 'تقيم المدرسة يوماً رياضياً مفتوحاً يوم الخميس بمشاركة جميع الصفوف.', 3),
            ('اجتماع أولياء الأمور', 'ندعو أولياء الأمور لحضور اجتماع لمناقشة تحصيل الطلاب يوم الثلاثاء الساعة 11 صباحاً.', 5),
            ('مسابقة القراءة', 'انطلاق مسابقة «أنا أقرأ» لطلاب الصفوف الخامس حتى التاسع، التسجيل عند أمين المكتبة.', 8),
        ]:
            a = Announcement.objects.create(title=title, content=body, created_by=admin)
            Announcement.objects.filter(pk=a.pk).update(created_at=timezone.now() - timedelta(days=days))

        LessonLink.objects.create(title='حصة رياضيات مباشرة — الكسور', url='https://meet.google.com/demo-math',
                                  lesson_datetime=timezone.now() + timedelta(days=1))
        LessonLink.objects.create(title='مراجعة اللغة العربية — القواعد', url='https://meet.google.com/demo-arabic',
                                  lesson_datetime=timezone.now() + timedelta(days=2))

        for i, (title, done) in enumerate([
            ('متابعة خطط المعلمين الفصلية', False), ('تجهيز قاعات الامتحانات', False),
            ('زيارة صفية لمعلم الرياضيات', True), ('اجتماع لجنة الصحة المدرسية', False), ('تحديث سجل الوارد والصادر', True),
        ]):
            Agenda.objects.create(title=title, due_date=today + timedelta(days=i - 1), is_completed=done, created_by=admin)

        for d in range(14):
            day = today - timedelta(days=d)
            if day.weekday() in (4, 5):  # Friday, Saturday
                continue
            for s in rnd.sample(students, 3):
                StudentAbsence.objects.create(student=s, absence_date=day, created_by=admin)
            for s in rnd.sample(students, 2):
                StudentLateness.objects.create(student=s, date=day, notes='تأخر عن الطابور الصباحي', created_by=admin)

        note_texts = [('تأديبية', 'كثرة الحديث أثناء الحصة، تم تنبيهه.'), ('أخرى', 'مشاركة متميزة في الإذاعة المدرسية.'),
                      ('أخرى', 'لم يُحضر الواجب البيتي، تم التواصل مع ولي الأمر.'), ('أخرى', 'تحسّن ملحوظ في مادة الرياضيات.')]
        for s in rnd.sample(students, 16):
            kind, text = rnd.choice(note_texts)
            Note.objects.create(student=s, note_type=kind, content=text, created_by=demo_teacher.user)

        levels = ['excellent', 'very_good', 'good', 'acceptable', 'weak']
        month = today.replace(day=1)
        for s in students:
            for subj in ('الرياضيات', 'اللغة العربية'):
                StudentLevel.objects.create(student=s, subject=subjects[subj], assessment_month=month,
                                            level=rnd.choices(levels, weights=[3, 4, 4, 2, 1])[0], created_by=admin)

        for s in rnd.sample(students, 3):
            StudentLeave.objects.create(student=s, leave_time=time(11, 30), reason='موعد طبي بحضور ولي الأمر',
                                        status='approved', approved_by=admin)

        for t in teachers:
            subj = t.subjects.first()
            for day in DAYS:
                for period in rnd.sample(range(1, 8), 4):
                    TeacherScheduleEntry.objects.create(teacher=t, day=day, period=period, subject=subj,
                                                        student_class=rnd.choice(list(t.classes.all())))

        Message.objects.create(sender=admin, recipient=demo_teacher.user, subject='ترحيب',
                               content='أهلاً بك في النسخة التجريبية من النظام المدرسي، جرّب كل الأقسام بحرية.')
        Message.objects.create(sender=demo_teacher.user, recipient=admin, subject='خطة الأسبوع',
                               content='تم رفع خطة الأسبوع لمادة الرياضيات للصف الخامس.')
        for u in (admin, demo_teacher.user):
            Notification.objects.create(user=u, title='مرحباً بك في النسخة التجريبية',
                                        message='كل البيانات هنا وهمية وتعود لحالتها الأصلية كل ليلة.')
