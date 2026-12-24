from django.db import models
from django.contrib.auth.models import User
from datetime import date, datetime
from django.utils import timezone
from django.core.validators import MinValueValidator
from decimal import Decimal


def current_month_start():
    """Default month for legacy imports and newly created level records."""
    return timezone.localdate().replace(day=1)


def has_perm(user, module, action):
    if user.profile.role == 'admin':
        return True
    try:
        perms = user.custom_permissions
        stored = perms.permissions.get(module)
        if stored is not None:
            return action in stored
        # module not configured yet → fall back to the role's defaults
        return action in DEFAULT_PERMISSIONS.get(user.profile.role, {}).get(module, [])
    except User.custom_permissions.RelatedObjectDoesNotExist:
        # Accounts created by imports or older workflows may not have a custom
        # permissions row. They should still receive the role baseline.
        return action in DEFAULT_PERMISSIONS.get(user.profile.role, {}).get(module, [])


def can_view(user, module):
    return has_perm(user, module, 'view')


class Profile(models.Model):
    ROLE_CHOICES = [
        ('admin', 'مدير'),
        ('vice_principal', 'نائب مدير'),
        ('secretary', 'سكرتير'),
        ('teacher', 'معلم'),
        ('support_teacher', 'معلم مساند'),
        ('student', 'طالب'),
        ('warden', 'آذن'),
    ]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField('الدور', max_length=20, choices=ROLE_CHOICES, default='student')
    phone = models.CharField('رقم الهاتف', max_length=20, blank=True)

    def __str__(self):
        return f'{self.user.username} - {self.get_role_display()}'


# Default permissions by role
DEFAULT_PERMISSIONS = {
    'admin': {
        'ad_studio': ['view', 'publish'],
        'registers': ['view', 'add', 'edit', 'delete', 'print'],
        'library_register': ['view', 'add', 'edit', 'delete', 'print'],
        'science_lab_register': ['view', 'add', 'edit', 'delete', 'print'],
        'computer_lab_register': ['view', 'add', 'edit', 'delete', 'print'],
        'health_committee': ['view', 'add', 'edit', 'delete', 'print', 'monitor'],
        'exam_writer': ['view', 'add', 'edit', 'delete', 'print'],
        'students': ['view', 'add', 'edit', 'delete', 'import', 'export'],
        'teachers': ['view', 'add', 'edit', 'delete', 'notes'],
        'classes': ['view', 'add', 'delete'],
        'subjects': ['view', 'add', 'delete'],
        'announcements': ['view', 'add', 'delete'],
        'agenda': ['view', 'add', 'complete', 'delete'],
        'leaves': ['view', 'add', 'delete'],
        'levels': ['view', 'add'],
        'exams': ['view', 'add'],
        'messages': ['view', 'send'],
        'reports': ['view'],
        'settings': ['whatsapp', 'accounts', 'links'],
        'notes': ['view', 'add'],
        'discipline': ['view', 'add'],
        'lateness': ['view', 'add'],
        'meetings': ['view', 'add'],
        'supervisor_visits': ['view', 'add', 'edit', 'delete'],
        'inspection_visits': ['view', 'add', 'edit', 'delete'],
        'visit_program': ['view', 'add', 'edit', 'delete'],
        'absence': ['view', 'add'],
        'schedule': ['view', 'add', 'edit', 'delete', 'generate', 'export', 'print', 'manage_constraints', 'manage_settings'],
        'survey': ['view', 'add'],
        'certificates': ['view', 'add', 'delete'],
        'guardians': ['view', 'add', 'edit', 'delete'],
        'nominations': ['view', 'add', 'delete'],
        'incoming': ['view', 'add', 'edit', 'delete'],
        'outgoing': ['view', 'add', 'edit', 'delete'],
        'teacher_followup': ['view', 'add', 'edit', 'delete'],
        'reciprocal_visits': ['view', 'add', 'edit', 'delete'],
        'no_objection': ['view', 'add', 'edit', 'delete'],
        'open_learning': ['view', 'add', 'edit', 'delete', 'review'],
        'school_radio': ['view', 'add', 'edit', 'delete', 'generate', 'review'],
        'curriculum_assistant': ['view', 'add', 'delete', 'monitor'],
        'social_committee': ['view', 'add', 'edit', 'delete', 'print'],
        'wardens': ['view', 'add', 'edit', 'delete', 'print', 'monitor'],
    },
    'vice_principal': {
        'registers': ['view', 'add', 'edit', 'print'],
        'library_register': [],
        'science_lab_register': [],
        'computer_lab_register': [],
        'library_register': [],
        'science_lab_register': [],
        'computer_lab_register': [],
        'students': ['view', 'add', 'edit', 'import', 'export'],
        'teachers': ['view', 'notes'],
        'classes': ['view'],
        'subjects': ['view'],
        'announcements': ['view', 'add', 'delete'],
        'agenda': ['view', 'add', 'complete'],
        'leaves': ['view', 'add'],
        'levels': ['view', 'add'],
        'exams': ['view', 'add'],
        'messages': ['view', 'send'],
        'reports': ['view'],
        'settings': [],
        'notes': ['view', 'add'],
        'discipline': ['view', 'add'],
        'absence': ['view', 'add'],
        'schedule': ['view', 'add', 'edit', 'generate', 'export', 'print'],
        'reciprocal_visits': ['view', 'add', 'edit', 'delete'],
        'no_objection': ['view', 'add'],
    },
    'secretary': {
        'registers': ['view', 'add', 'edit', 'print'],
        'students': ['view', 'add', 'edit', 'import', 'export'],
        'teachers': ['view'],
        'classes': ['view'],
        'subjects': ['view'],
        'announcements': ['view', 'add'],
        'agenda': ['view'],
        'leaves': ['view', 'add', 'delete'],
        'levels': ['view'],
        'exams': ['view'],
        'messages': ['view'],
        'reports': [],
        'settings': [],
        'notes': ['view', 'add'],
        'lateness': ['view', 'add'],
        'absence': ['view', 'add'],
        'schedule': ['view', 'add', 'edit', 'generate', 'export', 'print'],
        'incoming': ['view', 'add', 'edit', 'delete'],
        'outgoing': ['view', 'add', 'edit', 'delete'],
        'reciprocal_visits': ['view'],
        'no_objection': ['view', 'add', 'edit', 'delete'],
        'wardens': ['view', 'add', 'edit', 'delete', 'print', 'monitor'],
        'messages': ['view', 'send'],
    },
    'teacher': {
        'library_register': [],
        'science_lab_register': [],
        'computer_lab_register': [],
        'students': ['view'],
        'teachers': [],
        'classes': ['view'],
        'subjects': ['view'],
        'announcements': ['view'],
        'agenda': [],
        'leaves': [],
        'schedule': ['view'],
        'levels': ['view', 'add'],
        'exams': ['view', 'add'],
        'messages': ['send'],
        'reports': [],
        'settings': [],
        'notes': ['view', 'add'],
        'nominations': ['view', 'add'],
        'survey': ['add'],
        'reciprocal_visits': ['view'],
        'open_learning': ['view', 'add', 'edit', 'delete'],
        'exam_writer': ['view', 'add', 'edit', 'delete', 'print'],
        'curriculum_assistant': ['view', 'add', 'delete', 'monitor'],
    },
    'warden': {
        'messages': ['view'],
    },
    'student': {
        'library_register': [],
        'science_lab_register': [],
        'computer_lab_register': [],
        'students': [],
        'teachers': [],
        'classes': [],
        'subjects': [],
        'announcements': ['view'],
        'agenda': [],
        'leaves': [],
        'levels': [],
        'exams': [],
        'messages': ['send'],
        'reports': [],
        'settings': [],
        'notes': ['view'],
        'survey': ['add'],
        'open_learning': ['view'],
    },
}


class UserPermission(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='custom_permissions')
    permissions = models.JSONField('الصلاحيات', default=dict, blank=True)

    class Meta:
        verbose_name = 'صلاحية'
        verbose_name_plural = 'الصلاحيات'

    def get_permissions(self, module):
        return self.permissions.get(module, [])

    def has_perm(self, module, action):
        return action in self.permissions.get(module, [])

    def __str__(self):
        return f'{self.user.username} - صلاحيات'

    @staticmethod
    def get_defaults(role):
        return DEFAULT_PERMISSIONS.get(role, {})


GRADE_LEVEL_CHOICES = [(i, f'الصف {w}') for i, w in enumerate(
    ['الأول', 'الثاني', 'الثالث', 'الرابع', 'الخامس', 'السادس', 'السابع', 'الثامن', 'التاسع', 'العاشر'], start=1)]

_GRADE_WORDS = [
    ('العاشر', 10), ('التاسع', 9), ('الثامن', 8), ('السابع', 7), ('السادس', 6),
    ('الخامس', 5), ('الرابع', 4), ('الثالث', 3), ('الثاني', 2), ('الاول', 1), ('الأول', 1),
]


def infer_grade_level(class_name):
    """Best-effort grade number from a class name such as «الأول أ» or «1ب»."""
    import re
    name = (class_name or '').strip()
    if not name:
        return None
    if any(w in name for w in ('تمهيدي', 'روضة', 'بستان', 'kg', 'KG')):
        return 0  # رياض الأطفال: تأخذ تصميم الصغار
    digits = name.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789'))
    m = re.match(r'\D*?(\d{1,2})', digits)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(1))
    for word, level in _GRADE_WORDS:
        if word in name:
            return level
    return None


class Class(models.Model):
    name = models.CharField('اسم الصف', max_length=100, unique=True)
    guardian = models.OneToOneField('Teacher', on_delete=models.SET_NULL, null=True, blank=True, related_name='guardian_class', verbose_name='مربي الصف')
    grade_level = models.PositiveSmallIntegerField('المستوى (رقم الصف)', choices=GRADE_LEVEL_CHOICES, null=True, blank=True,
                                                   help_text='يُستخدم لاختيار تصميم الشهادة المناسب؛ إن تُرك فارغاً يُستنتج من اسم الصف')

    class Meta:
        verbose_name = 'صف'
        verbose_name_plural = 'الصفوف'

    def __str__(self):
        return self.name

    @property
    def effective_grade_level(self):
        return self.grade_level if self.grade_level else infer_grade_level(self.name)


class Subject(models.Model):
    name = models.CharField('اسم المادة', max_length=100, unique=True)

    class Meta:
        verbose_name = 'مادة'
        verbose_name_plural = 'المواد'

    def __str__(self):
        return self.name


class Teacher(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='teacher_profile')
    full_name = models.CharField('الاسم الكامل', max_length=200)
    email = models.EmailField('البريد الإلكتروني', blank=True)
    phone = models.CharField('رقم الهاتف', max_length=20, blank=True)
    id_number = models.CharField('رقم الهوية', max_length=50, blank=True, help_text='رقم هوية المعلم الوطني')
    hire_date = models.DateField('تاريخ التعيين', null=True, blank=True)
    birth_date = models.DateField('تاريخ الميلاد', null=True, blank=True)
    qualification = models.CharField('المؤهل العلمي', max_length=200, blank=True, help_text='مثال: بكالوريوس، ماجستير، دكتوراه')
    specialization = models.CharField('التخصص', max_length=200, blank=True, help_text='مثال: رياضيات، فيزياء، لغة عربية')
    classes = models.ManyToManyField(Class, verbose_name='الصفوف', blank=True, related_name='teachers')
    support_classes = models.ManyToManyField(Class, verbose_name='الصفوف المكلف بها كمساند', blank=True, related_name='support_teachers')
    subjects = models.ManyToManyField(Subject, verbose_name='المواد', blank=True, related_name='teachers')
    plain_password = models.CharField('كلمة المرور', max_length=100, blank=True, help_text='تظهر لمدير المدرسة فقط')
    created_at = models.DateTimeField('تاريخ الإضافة', auto_now_add=True)

    class Meta:
        verbose_name = 'معلم'
        verbose_name_plural = 'المعلمون'

    def __str__(self):
        return self.full_name


class SocialCommitteePayment(models.Model):
    teacher = models.ForeignKey(Teacher, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name='social_committee_payments', verbose_name='المعلم')
    teacher_name = models.CharField('اسم المعلم وقت الدفع', max_length=200)
    year = models.PositiveSmallIntegerField('السنة')
    month = models.PositiveSmallIntegerField('الشهر')
    amount = models.DecimalField('المبلغ المدفوع', max_digits=10, decimal_places=2,
                                 default=Decimal('0.00'), validators=[MinValueValidator(Decimal('0.00'))])
    notes = models.CharField('ملاحظات', max_length=500, blank=True)
    updated_at = models.DateTimeField('آخر تحديث', auto_now=True)

    class Meta:
        verbose_name = 'مدفوعات اللجنة الاجتماعية'
        verbose_name_plural = 'مدفوعات اللجنة الاجتماعية'
        ordering = ['year', 'month', 'teacher_name']
        constraints = [
            models.UniqueConstraint(fields=['teacher', 'year', 'month'], name='unique_social_teacher_month'),
            models.CheckConstraint(condition=models.Q(month__gte=1, month__lte=12), name='social_payment_valid_month'),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name='social_payment_nonnegative'),
        ]


class SocialCommitteeExpense(models.Model):
    year = models.PositiveSmallIntegerField('السنة')
    month = models.PositiveSmallIntegerField('الشهر')
    item = models.CharField('بند المشتريات', max_length=200)
    amount = models.DecimalField('القيمة', max_digits=10, decimal_places=2,
                                 validators=[MinValueValidator(Decimal('0.01'))])
    notes = models.CharField('ملاحظات', max_length=500, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                                   verbose_name='أدخل بواسطة')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'مشتريات اللجنة الاجتماعية'
        verbose_name_plural = 'مشتريات اللجنة الاجتماعية'
        ordering = ['year', 'month', 'id']
        constraints = [
            models.CheckConstraint(condition=models.Q(month__gte=1, month__lte=12), name='social_expense_valid_month'),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name='social_expense_positive'),
        ]


class TeacherNote(models.Model):
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name='notes', verbose_name='المعلم')
    content = models.TextField('محتوى الملاحظة')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='كتب بواسطة')
    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)

    class Meta:
        verbose_name = 'ملاحظة معلم'
        verbose_name_plural = 'ملاحظات المعلمين'

    def __str__(self):
        return f'{self.teacher.full_name} - {self.created_at.strftime("%Y-%m-%d")}'


class Student(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='student_profile')
    student_id = models.CharField('رقم الهوية', max_length=20, unique=True)
    display_order = models.PositiveIntegerField('ترتيب الطالب المعتمد', default=0, db_index=True, help_text='يحفظ ترتيب الطالب الوارد في ملف Excel المعتمد')
    full_name = models.CharField('الاسم الكامل', max_length=200)
    student_class = models.ForeignKey(Class, on_delete=models.SET_NULL, null=True, verbose_name='الصف', related_name='students')
    parent_phone = models.CharField('هاتف ولي الأمر', max_length=20, blank=True)
    parent_name = models.CharField('اسم ولي الأمر', max_length=200, blank=True)
    address = models.TextField('العنوان', blank=True)
    birth_date = models.DateField('تاريخ الميلاد', null=True, blank=True)
    birth_place = models.CharField('مكان الولادة', max_length=100, blank=True, default='')
    plain_password = models.CharField('كلمة المرور', max_length=100, blank=True, help_text='تظهر لمدير المدرسة فقط')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'طالب'
        verbose_name_plural = 'الطلاب'
        ordering = ['display_order', 'full_name', 'id']

    def __str__(self):
        return f'{self.full_name} - {self.student_class.name if self.student_class else "بدون صف"}'


class Note(models.Model):
    NOTE_TYPES = [
        ('تأخير', 'تأخير'),
        ('تأديبية', 'ملاحظة تأديبية'),
        ('سلوك', 'ملاحظة سلوك'),
        ('تحصيل', 'ملاحظة تحصيل'),
        ('أخرى', 'أخرى'),
    ]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='notes', verbose_name='الطالب')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='كتب بواسطة')
    note_type = models.CharField('نوع الملاحظة', max_length=50, choices=NOTE_TYPES, default='أخرى')
    content = models.TextField('محتوى الملاحظة')
    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)
    is_read = models.BooleanField('مقروءة', default=False)
    is_private = models.BooleanField('خاصة بالإدارة', default=False, help_text='إذا كانت خاصة، ستظهر فقط لمدير المدرسة')

    class Meta:
        verbose_name = 'ملاحظة طالب'
        verbose_name_plural = 'ملاحظات الطلاب'

    def __str__(self):
        return f'{self.student.full_name} - {self.note_type}'


class Announcement(models.Model):
    title = models.CharField('العنوان', max_length=200)
    content = models.TextField('المحتوى')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='الناشر')
    created_at = models.DateTimeField('تاريخ النشر', auto_now_add=True)
    is_active = models.BooleanField('نشط', default=True)

    class Meta:
        verbose_name = 'إعلان'
        verbose_name_plural = 'الإعلانات'
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class StudentWarning(models.Model):
    DELIVERY_CHOICES = [
        ('direct', 'تسليم مباشر للطالب'),
        ('guardian', 'تسليم لولي الأمر'),
    ]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='warnings', verbose_name='الطالب')
    incident_date = models.DateField('تاريخ الحادثة')
    incident_facts = models.TextField('وقائع الحادثة')
    delivery_method = models.CharField('طريقة تسليم الإنذار', max_length=20, choices=DELIVERY_CHOICES, default='direct')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='أصدر بواسطة')
    created_at = models.DateTimeField('تاريخ الإصدار', auto_now_add=True)

    class Meta:
        verbose_name = 'إنذار طالب'
        verbose_name_plural = 'إنذارات الطلاب'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.student.full_name} - {self.incident_date}'


class GuardianSummons(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='summons', verbose_name='الطالب')
    summons_date = models.DateField('تاريخ الاستدعاء')
    summons_text = models.TextField('نص الاستدعاء')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='أصدر بواسطة')
    created_at = models.DateTimeField('تاريخ الإصدار', auto_now_add=True)

    class Meta:
        verbose_name = 'استدعاء ولي أمر'
        verbose_name_plural = 'استدعاءات أولياء الأمور'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.student.full_name} - {self.summons_date}'


class Agenda(models.Model):
    title = models.CharField('العنوان', max_length=200)
    description = models.TextField('الوصف', blank=True)
    followup_actions = models.TextField('آلية المتابعة والإجراءات المتبعة', blank=True)
    completion_note = models.TextField('كيف تم الإنجاز؟', blank=True)
    due_date = models.DateField('تاريخ التنفيذ')
    is_completed = models.BooleanField('تم التنفيذ', default=False)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='المنشئ')
    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)

    class Meta:
        verbose_name = 'أجندة'
        verbose_name_plural = 'الأجندات'
        ordering = ['due_date', 'created_at']

    def __str__(self):
        return self.title


class StudentLeave(models.Model):
    STATUS_CHOICES = [
        ('pending', 'قيد الانتظار'),
        ('approved', 'تمت الموافقة'),
        ('rejected', 'مرفوض'),
    ]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='leaves', verbose_name='الطالب')
    leave_time = models.TimeField('وقت المغادرة')
    return_time = models.TimeField('وقت العودة', null=True, blank=True)
    reason = models.TextField('سبب المغادرة')
    status = models.CharField('الحالة', max_length=20, choices=STATUS_CHOICES, default='approved')
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='موافق بواسطة')
    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)
    leave_date = models.DateField('تاريخ المغادرة', auto_now_add=True)

    class Meta:
        verbose_name = 'إذن مغادرة'
        verbose_name_plural = 'أذونات المغادرة'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.student.full_name} - {self.leave_time}'


class StudentAbsence(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='absences', verbose_name='الطالب')
    absence_date = models.DateField('تاريخ الغياب')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='سجل بواسطة')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'غياب طالب'
        verbose_name_plural = 'غياب الطلاب'
        ordering = ['-absence_date', 'student__full_name']
        constraints = [
            models.UniqueConstraint(fields=['student', 'absence_date'], name='unique_student_absence_day'),
        ]

    def __str__(self):
        return f'{self.student.full_name} - {self.absence_date}'


class StudentLevel(models.Model):
    LEVEL_CHOICES = [
        ('excellent', 'ممتاز'),
        ('very_good', 'جيد جداً'),
        ('good', 'جيد'),
        ('acceptable', 'مقبول'),
        ('weak', 'ضعيف'),
    ]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='levels', verbose_name='الطالب')
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, verbose_name='المادة')
    assessment_month = models.DateField('شهر التقييم', default=current_month_start)
    level = models.CharField('المستوى', max_length=20, choices=LEVEL_CHOICES)
    notes = models.TextField('ملاحظات', blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='أضيف بواسطة')
    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)

    class Meta:
        verbose_name = 'مستوى طالب'
        verbose_name_plural = 'مستويات الطلاب'
        ordering = ['-assessment_month', '-created_at']

    def __str__(self):
        return f'{self.student.full_name} - {self.get_level_display()} - {self.assessment_month:%Y-%m}'


class ExamAnalysis(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, verbose_name='المادة')
    exam_name = models.CharField('اسم الامتحان', max_length=200)
    student_class = models.ForeignKey(Class, on_delete=models.SET_NULL, null=True, verbose_name='الصف')
    total_students = models.PositiveIntegerField('عدد الطلاب')
    passed_count = models.PositiveIntegerField('عدد الناجحين')
    failed_count = models.PositiveIntegerField('عدد الراسبين')
    pass_percentage = models.DecimalField('نسبة النجاح', max_digits=5, decimal_places=2, null=True, blank=True)
    fail_percentage = models.DecimalField('نسبة الرسوب', max_digits=5, decimal_places=2, null=True, blank=True)
    success_reasons = models.TextField('أسباب النجاح', blank=True)
    fail_reasons = models.TextField('أسباب الرسوب', blank=True)
    notes = models.TextField('ملاحظات إضافية', blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='أضيف بواسطة')
    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)

    class Meta:
        verbose_name = 'تحليل امتحان'
        verbose_name_plural = 'تحليلات الامتحانات'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.exam_name} - {self.subject.name if self.subject else "بدون مادة"}'


class Message(models.Model):
    sender = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='sent_messages', verbose_name='المرسل')
    recipient = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='received_messages', verbose_name='المستلم')
    subject = models.CharField('الموضوع', max_length=200)
    content = models.TextField('المحتوى')
    is_read = models.BooleanField('مقروء', default=False)

    created_at = models.DateTimeField('تاريخ الإرسال', auto_now_add=True)

    class Meta:
        verbose_name = 'رسالة'
        verbose_name_plural = 'الرسائل'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.subject} - {self.sender.username if self.sender else "مجهول"}'


class LessonLink(models.Model):
    title = models.CharField('العنوان', max_length=200)
    url = models.TextField('الرابط')
    lesson_datetime = models.DateTimeField('تاريخ ووقت الحصة', null=True, blank=True)
    is_active = models.BooleanField('نشط', default=True)
    created_at = models.DateTimeField('تاريخ الإضافة', auto_now_add=True)

    class Meta:
        verbose_name = 'رابط حصة'
        verbose_name_plural = 'روابط الحصص'
        ordering = ['lesson_datetime', 'created_at']

    def __str__(self):
        return self.title


class StudentLateness(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='lateness', verbose_name='الطالب')
    date = models.DateField('تاريخ التأخير', default=date.today)
    notes = models.TextField('ملاحظات', blank=True, help_text='سبب التأخير والإجراء المتبع')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='سجل بواسطة')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'تأخير طالب'
        verbose_name_plural = 'تأخيرات الطلاب'
        ordering = ['-date', '-created_at']
        constraints = [
            models.UniqueConstraint(fields=['student', 'date'], name='unique_lateness_per_day')
        ]

    def __str__(self):
        return f'{self.student.full_name} - {self.date}'


class SupportTeacherAttendance(models.Model):
    teacher = models.ForeignKey('Teacher', on_delete=models.CASCADE, related_name='support_attendance', verbose_name='المعلم المساند')
    attendance_date = models.DateField('التاريخ')
    check_in_time = models.TimeField('بداية الدوام', default='07:30')
    check_out_time = models.TimeField('نهاية الدوام', default='14:30')
    created_at = models.DateTimeField('وقت التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'بصمة دوام معلم مساند'
        verbose_name_plural = 'بصمات دوام المعلمين المساندين'
        ordering = ['-attendance_date']
        constraints = [
            models.UniqueConstraint(fields=['teacher', 'attendance_date'], name='unique_support_attendance_day')
        ]

    def __str__(self):
        return f'{self.teacher.full_name} - {self.attendance_date}'


class SchoolInfo(models.Model):
    name_ar = models.CharField('اسم المدرسة (عربي)', max_length=200)
    name_en = models.CharField('اسم المدرسة (إنجليزي)', max_length=200)
    principal_name = models.CharField('اسم المدير', max_length=200)
    national_number = models.CharField('رقم المدرسة الوطني', max_length=50)
    latitude = models.FloatField('خط العرض', blank=True, null=True)
    longitude = models.FloatField('خط الطول', blank=True, null=True)
    school_logo = models.URLField('رابط شعار المدرسة', max_length=500, blank=True, null=True, default='', help_text='رابط مباشر للصورة (مثال: من Google Drive أو ImgBB)')
    ministry_logo = models.URLField('رابط شعار الوزارة', max_length=500, blank=True, null=True, default='', help_text='رابط مباشر للصورة')

    class Meta:
        verbose_name = 'بيانات المدرسة'
        verbose_name_plural = 'بيانات المدرسة'

    def __str__(self):
        return self.name_ar


class Meeting(models.Model):
    MEETING_TYPES = [('الجميع', 'الجميع'), ('زمري', 'زمري')]
    PLACES = [('غرفة المعلمين', 'غرفة المعلمين'), ('غرفة الإدارة', 'غرفة الإدارة')]

    meeting_type = models.CharField('نوع الاجتماع', max_length=50, choices=MEETING_TYPES)
    date = models.DateField('التاريخ')
    day = models.CharField('اليوم', max_length=50)
    time = models.TimeField('الساعة')
    place = models.CharField('مكان الاجتماع', max_length=100, choices=PLACES)
    goals = models.TextField('أهداف الاجتماع')
    minutes = models.TextField('محضر الاجتماع')
    meeting_number = models.CharField('رقم الاجتماع', max_length=20, unique=True)
    attendees = models.ManyToManyField('Teacher', verbose_name='المعلمون الحاضرون', blank=True)
    all_teachers = models.BooleanField('جميع المعلمين', default=False)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'اجتماع'
        verbose_name_plural = 'الاجتماعات'
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f'اجتماع {self.meeting_type} - {self.date}'


class SupervisorVisit(models.Model):
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, verbose_name='المعلم', related_name='supervisor_visits')
    visit_number = models.CharField('رقم الزيارة', max_length=50, blank=True)
    visit_date = models.DateField('تاريخ الزيارة')
    subject_area = models.CharField('المبحث', max_length=200, blank=True)
    lesson_topic = models.CharField('موضوع الدرس', max_length=300, blank=True)
    class_name = models.CharField('الصف', max_length=100, blank=True)
    section = models.CharField('الشعبة', max_length=50, blank=True)
    supervisor_name = models.CharField('اسم المشرف', max_length=200, blank=True)
    recommendations = models.TextField('توصيات المشرف', blank=True)
    admin_followup = models.TextField('متابعة الإدارة', blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='أدخل بواسطة')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'زيارة مشرف'
        verbose_name_plural = 'زيارات المشرفين'
        ordering = ['-visit_date', '-created_at']

    def __str__(self):
        return f'زيارة {self.supervisor_name} - {self.teacher.full_name} - {self.visit_date}'


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications', verbose_name='المستخدم')
    title = models.CharField('العنوان', max_length=255)
    message = models.TextField('الرسالة', blank=True)
    link = models.CharField('الرابط', max_length=500, blank=True)
    is_read = models.BooleanField('مقروء', default=False)
    created_at = models.DateTimeField('تاريخ الإرسال', auto_now_add=True)

    class Meta:
        verbose_name = 'إشعار'
        verbose_name_plural = 'الإشعارات'
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class VisitProgram(models.Model):
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, verbose_name='المعلم', related_name='visit_program_entries')
    visit_date = models.DateField('تاريخ الحضور')
    lesson = models.CharField('الحصة', max_length=200, blank=True)
    notes = models.TextField('الملاحظات', blank=True, help_text='مثال: تم، لم يتم، أو أي ملاحظة أخرى')
    reminder_sent = models.BooleanField('تم إرسال التذكير', default=False)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='أدخل بواسطة')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'برنامج زيارة'
        verbose_name_plural = 'برنامج الزيارات'
        ordering = ['-visit_date', 'teacher__full_name']

    def __str__(self):
        return f'{self.teacher.full_name} - {self.visit_date}'

    @property
    def day_name(self):
        days = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']
        return days[self.visit_date.weekday()]

    @property
    def days_remaining(self):
        return (self.visit_date - date.today()).days

    @property
    def remaining_display(self):
        d = self.days_remaining
        if d > 0:
            return f'باقي {d} يوم'
        if d == 0:
            return 'اليوم'
        return f'مضى {-d} يوم'


class InspectionVisit(models.Model):
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, verbose_name='المعلم', related_name='inspection_visits')
    visit_date = models.DateField('تاريخ الزيارة')
    visit_number = models.CharField('رقم الزيارة', max_length=50, blank=True)
    subject_area = models.CharField('المبحث', max_length=200, blank=True)
    lesson_topic = models.CharField('موضوع الدرس', max_length=300, blank=True)
    class_name = models.CharField('الصف', max_length=100, blank=True)
    section = models.CharField('الشعبة', max_length=50, blank=True)

    content_teaching = models.TextField('المحتوى التعليمي', blank=True)
    teaching_strategies = models.TextField('استراتيجيات التدريس', blank=True)
    evaluation_strategies = models.TextField('استراتيجيات التقويم', blank=True)
    other_matters = models.TextField('أمور أخرى', blank=True)
    plans_followup = models.TextField('متابعة الخطط وتنفيذها', blank=True)
    attendance_followup = models.TextField('متابعة الدوام المدرسي', blank=True)
    committees_followup = models.TextField('متابعة تفعيل اللجان المدرسية', blank=True)
    violence_policy = models.TextField('الالتزام بسياسة الحد من العنف', blank=True)
    recommendations = models.TextField('التوصيات للمعلم', blank=True)

    principal_sign_date = models.DateField('تاريخ توقيع المدير', blank=True, null=True)
    teacher_receipt_date = models.DateField('تاريخ استلام المعلم', blank=True, null=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='أدخل بواسطة')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'زيارة إشرافية'
        verbose_name_plural = 'الزيارات الإشرافية'
        ordering = ['-visit_date', '-created_at']

    def __str__(self):
        return f'زيارة إشرافية - {self.teacher.full_name} - {self.visit_date}'


class ReciprocalVisit(models.Model):
    visitor = models.ForeignKey(Teacher, on_delete=models.CASCADE, verbose_name='المعلم الزائر', related_name='reciprocal_visits_as_visitor')
    host = models.ForeignKey(Teacher, on_delete=models.CASCADE, verbose_name='المعلم المزار', related_name='reciprocal_visits_as_host')
    visit_date = models.DateField('تاريخ الزيارة', default=date.today)
    student_class = models.ForeignKey(Class, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='الصف', related_name='reciprocal_visits')
    period = models.PositiveIntegerField('رقم الحصة', default=1)
    subject_topic = models.CharField('المادة أو موضوع الحصة', max_length=200, blank=True)

    positive_points = models.TextField('أبرز النقاط الإيجابية', blank=True)
    development_points = models.TextField('أبرز النقاط التي تحتاج إلى تطوير', blank=True)
    agreement = models.TextField('ما تم الاتفاق عليه مع المعلم المزار', blank=True)

    completed = models.BooleanField('اكتملت المتابعة', default=False)
    filled_by = models.ForeignKey(Teacher, on_delete=models.SET_NULL, null=True, blank=True, related_name='visits_filled_by_teacher', verbose_name='أُدخلت بواسطة')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='أدخل بواسطة')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'زيارة تبادلية'
        verbose_name_plural = 'الزيارات التبادلية'
        ordering = ['-visit_date', '-created_at']

    def __str__(self):
        return f'{self.visitor.full_name} ← {self.host.full_name}'


class ExternalSchoolVisit(models.Model):
    """زيارة يقوم بها معلم من المدرسة إلى معلم في مدرسة أخرى."""
    visitor = models.ForeignKey(Teacher, on_delete=models.CASCADE, verbose_name='المعلم الزائر', related_name='external_school_visits')
    school_name = models.CharField('اسم المدرسة المزارة', max_length=200)
    host_teacher_name = models.CharField('اسم المعلم المزار', max_length=200)
    visit_date = models.DateField('تاريخ الزيارة', default=date.today)
    period = models.PositiveIntegerField('رقم الحصة', default=1)
    subject_topic = models.CharField('المادة أو موضوع الحصة', max_length=200, blank=True)

    positive_points = models.TextField('أبرز النقاط الإيجابية', blank=True)
    development_points = models.TextField('أبرز النقاط التي تحتاج إلى تطوير', blank=True)
    agreement = models.TextField('ما تم الاتفاق عليه بين المعلم الزائر والمعلم المزار', blank=True)

    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='أدخل بواسطة')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'زيارة إلى مدرسة أخرى'
        verbose_name_plural = 'الزيارات إلى مدارس أخرى'
        ordering = ['-visit_date', '-created_at']

    @staticmethod
    def encode_periods(periods):
        """يحفظ عدة حصص (1-9) في الحقل الرقمي نفسه كأرقام مرتبة: [1, 2] ← 12، فلا حاجة لتعديل قاعدة البيانات."""
        digits = sorted({int(p) for p in periods if 1 <= int(p) <= 9})
        return int(''.join(str(d) for d in digits)) if digits else 0

    @property
    def periods_list(self):
        return [int(ch) for ch in str(self.period) if ch.isdigit() and ch != '0']

    @property
    def periods_label(self):
        items = self.periods_list
        if len(items) <= 1:
            return f'الحصة {items[0] if items else self.period}'
        return 'الحصص ' + '، '.join(str(i) for i in items)

    def __str__(self):
        return f'{self.visitor.full_name} ← {self.host_teacher_name} ({self.school_name})'


class NoObjection(models.Model):
    student_name = models.CharField('اسم الطالب', max_length=200)
    student_class = models.CharField('الصف', max_length=100)
    sending_school = models.CharField('اسم المدرسة الباعثة', max_length=200)
    number = models.CharField(max_length=50, blank=True, default='', verbose_name='الرقم (للصادر)')
    date = models.DateField('التاريخ', default=date.today)
    academic_year = models.CharField('العام الدراسي', max_length=50, blank=True, default='')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='أدخل بواسطة')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'لا مانع'
        verbose_name_plural = 'لا مانع'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.student_name} - {self.student_class}'


NOMINATION_CATEGORY_CHOICES = [
    ('excellence', 'تفوق دراسي'),
    ('behavior', 'سلوك مثالي'),
    ('attendance', 'مواظبة وانتظام'),
    ('creativity', 'تحسّن ونشاط وإبداع'),
]

TERM_CHOICES = [('1', 'الفصل الأول'), ('2', 'الفصل الثاني')]


def current_academic_year(today=None):
    from datetime import date as _date
    today = today or _date.today()
    y = today.year
    return f'{y}/{y + 1}' if today.month >= 8 else f'{y - 1}/{y}'


def current_term(today=None):
    from datetime import date as _date
    today = today or _date.today()
    return '1' if today.month >= 8 or today.month == 1 else '2'


def certificate_stage(grade_level):
    """junior = الصفوف 1-4 ، senior = الصف الخامس فما فوق (أو غير محدد)."""
    return 'junior' if grade_level is not None and grade_level <= 4 else 'senior'


class Nomination(models.Model):
    STATUS_CHOICES = [
        ('pending', 'بانتظار الاعتماد'),
        ('approved', 'معتمد'),
        ('rejected', 'مرفوض'),
    ]

    student = models.ForeignKey(Student, on_delete=models.CASCADE, verbose_name='الطالب', related_name='nominations')
    student_class = models.ForeignKey(Class, on_delete=models.CASCADE, verbose_name='الصف', related_name='nominations')
    nominated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='رشّحه')
    category = models.CharField('نوع التقدير', max_length=20, choices=NOMINATION_CATEGORY_CHOICES, default='excellence')
    reason = models.CharField('سبب الترشيح', max_length=300, blank=True, default='')
    academic_year = models.CharField('العام الدراسي', max_length=20, blank=True, default='')
    term = models.CharField('الفصل', max_length=1, choices=TERM_CHOICES, default='1')
    status = models.CharField('الحالة', max_length=10, choices=STATUS_CHOICES, default='pending')
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_nominations', verbose_name='اعتمده')
    reviewed_at = models.DateTimeField('تاريخ الاعتماد', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'ترشيح متفوق'
        verbose_name_plural = 'ترشيحات المتفوقين'
        ordering = ['student_class__name', 'student__full_name']
        constraints = [
            models.UniqueConstraint(fields=['student', 'category', 'academic_year', 'term'], name='unique_nomination_per_category_term'),
        ]

    def __str__(self):
        return f'{self.student.full_name} - {self.student_class.name} - {self.get_category_display()}'


class Certificate(models.Model):
    # SET_NULL: حذف الترشيح أو تعديله لا يحذف شهادة صدرت (أرشيف دائم)
    nomination = models.OneToOneField(Nomination, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='الترشيح', related_name='certificate')
    student_name = models.CharField('اسم الطالب', max_length=200, default='')
    class_name = models.CharField('الصف', max_length=100, default='')
    guardian_name = models.CharField('اسم مربي الصف', max_length=200, blank=True)
    principal_name = models.CharField('اسم مدير المدرسة', max_length=200, blank=True)
    cert_year = models.CharField('سنة التدريس', max_length=20, default='')
    category = models.CharField('نوع التقدير', max_length=20, choices=NOMINATION_CATEGORY_CHOICES, default='excellence')
    reason = models.CharField('سبب التكريم', max_length=300, blank=True, default='')
    term = models.CharField('الفصل', max_length=1, choices=TERM_CHOICES, default='1')
    grade_level = models.PositiveSmallIntegerField('المستوى', null=True, blank=True)
    issued_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='أصدرها')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'شهادة تقدير'
        verbose_name_plural = 'شهادات التقدير'
        ordering = ['-created_at']

    def __str__(self):
        return f'شهادة {self.student_name} - {self.class_name}'

    @property
    def stage(self):
        return certificate_stage(self.grade_level)

    @property
    def serial(self):
        start = (self.cert_year or '').split('/')[0] or str(self.created_at.year if self.created_at else '')
        return f'{start}-{self.pk:05d}' if self.pk else ''


class TeacherScheduleEntry(models.Model):
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name='schedule_entries', verbose_name='المعلم')
    day = models.CharField('اليوم', max_length=20)
    period = models.PositiveIntegerField('رقم الحصة')
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, blank=True, related_name='schedule_entries', verbose_name='المادة')
    student_class = models.ForeignKey(Class, on_delete=models.SET_NULL, null=True, blank=True, related_name='schedule_entries', verbose_name='الصف')
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='عدل بواسطة')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'حصة في الجدول'
        verbose_name_plural = 'الجدول اليومي للمعلمين'
        ordering = ['day', 'period']
        constraints = [
            models.UniqueConstraint(fields=['teacher', 'day', 'period'], name='unique_teacher_schedule_cell'),
        ]

    def __str__(self):
        return f'{self.teacher.full_name} - {self.day} ح{self.period}'


class LoginCounter(models.Model):
    count = models.PositiveIntegerField('عدد مرات الدخول', default=0)
    last_reset = models.DateTimeField('آخر تصفير', null=True, blank=True)

    class Meta:
        verbose_name = 'عداد دخول الطلاب'
        verbose_name_plural = 'عداد دخول الطلاب'

    @classmethod
    def get(cls):
        return cls.objects.first() or cls.objects.create()

    @classmethod
    def increment(cls):
        obj = cls.get()
        obj.count += 1
        obj.save(update_fields=['count'])
        return obj.count

    @classmethod
    def reset(cls):
        obj = cls.get()
        obj.count = 0
        obj.last_reset = timezone.now()
        obj.save()

    def __str__(self):
        return f'عدد مرات الدخول: {self.count}'


class LoginEvent(models.Model):
    ROLE_CHOICES = [
        ('teacher', 'معلم'),
        ('student', 'طالب'),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='login_events',
        verbose_name='الحساب',
    )
    role = models.CharField('نوع الحساب', max_length=20, choices=ROLE_CHOICES)
    logged_at = models.DateTimeField('وقت الدخول', default=timezone.now, db_index=True)

    class Meta:
        verbose_name = 'عملية دخول'
        verbose_name_plural = 'سجل عمليات الدخول'
        ordering = ['-logged_at']
        indexes = [
            models.Index(fields=['user', '-logged_at'], name='login_user_time_idx'),
            models.Index(fields=['role', '-logged_at'], name='login_role_time_idx'),
        ]

    def __str__(self):
        return f'{self.user.username} - {self.logged_at:%Y-%m-%d %H:%M}'


class StudentSurvey(models.Model):
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name='survey', verbose_name='الطالب')

    # ── المسح الصحي ──
    chronic_disease = models.BooleanField('مرض مزمن', default=False)
    chronic_disease_details = models.CharField('تفاصيل المرض المزمن', max_length=500, blank=True)
    regular_medication = models.BooleanField('أدوية منتظمة', default=False)
    medication_name = models.CharField('اسم الدواء', max_length=200, blank=True)
    has_allergy = models.BooleanField('حساسية', default=False)
    allergy_drugs = models.BooleanField('حساسية أدوية', default=False)
    allergy_food = models.BooleanField('حساسية أطعمة', default=False)
    allergy_dust = models.BooleanField('حساسية غبار', default=False)
    allergy_other = models.CharField('حساسية أخرى', max_length=300, blank=True)
    condition_asthma = models.BooleanField('الربو', default=False)
    condition_diabetes = models.BooleanField('السكري', default=False)
    condition_epilepsy = models.BooleanField('الصرع', default=False)
    condition_heart = models.BooleanField('مشاكل القلب', default=False)
    condition_hearing = models.BooleanField('ضعف السمع', default=False)
    condition_vision = models.BooleanField('ضعف البصر', default=False)
    condition_none = models.BooleanField('لا يوجد حالات صحية', default=False)
    needs_glasses = models.BooleanField('نظارات طبية', default=False)
    special_care = models.BooleanField('رعاية صحية خاصة', default=False)
    special_care_details = models.CharField('تفاصيل الرعاية الخاصة', max_length=500, blank=True)
    emergency_instructions = models.TextField('تعليمات خاصة للطبيب أو المدرسة', blank=True)

    # ── الصحة الرقمية ──
    # Nullable so existing surveys remain "not answered" instead of being
    # incorrectly interpreted as a "no" response after this section is added.
    owns_personal_phone = models.BooleanField('يمتلك جوالاً خاصاً به', null=True, blank=True)
    parent_monitors_content = models.BooleanField('يراقب ولي الأمر ما يشاهده باستمرار', null=True, blank=True)
    phone_deprivation_difficulty = models.BooleanField('صعوبة حرمان الطالب من الجوال', null=True, blank=True)
    unusual_behavior_when_phone_removed = models.BooleanField('تصرفات غريبة عند الحرمان من الجوال', null=True, blank=True)

    # ── المسح الاجتماعي ──
    lives_with = models.CharField('يعيش مع', max_length=50, choices=[
        ('parents', 'الأب والأم'), ('father', 'الأب فقط'), ('mother', 'الأم فقط'),
        ('relative', 'أحد الأقارب'), ('other', 'أخرى'),
    ], default='parents')
    lives_with_other = models.CharField('محدد أخرى', max_length=200, blank=True)
    family_members_count = models.PositiveIntegerField('عدد أفراد الأسرة', null=True, blank=True)
    siblings_in_school_count = models.PositiveIntegerField('عدد الإخوة في المدرسة', null=True, blank=True)
    study_difficulties = models.BooleanField('صعوبات تؤثر على الدراسة', default=False)
    study_difficulties_details = models.CharField('تفاصيل الصعوبات', max_length=500, blank=True)
    support_academic = models.BooleanField('دعم أكاديمي', default=False)
    support_psychological = models.BooleanField('دعم نفسي', default=False)
    support_social = models.BooleanField('دعم اجتماعي', default=False)
    support_none = models.BooleanField('لا يحتاج دعم', default=False)
    has_study_place = models.BooleanField('مكان مخصص للمذاكرة', default=False)
    has_smartphone = models.BooleanField('هاتف ذكي', default=False)
    has_computer = models.BooleanField('جهاز حاسوب', default=False)
    has_internet = models.BooleanField('اتصال بالإنترنت', default=False)
    has_no_device = models.BooleanField('لا يتوفر أي منها', default=False)
    participates_activities = models.BooleanField('أنشطة رياضية/ثقافية خارج المدرسة', default=False)
    family_special_conditions = models.BooleanField('ظروف خاصة للأسرة', default=False)
    family_special_conditions_details = models.CharField('تفاصيل الظروف الخاصة', max_length=500, blank=True)
    contact_counselor = models.BooleanField('التواصل مع المرشد التربوي', default=False)
    contact_method = models.CharField('أفضل وسيلة تواصل', max_length=20, choices=[('phone', 'اتصال هاتفي'), ('whatsapp', 'واتساب'), ('sms', 'رسالة نصية')], default='', blank=True)

    # ── أسئلة اختيارية ──
    strengths = models.TextField('أبرز نقاط القوة', blank=True)
    difficulties_notes = models.TextField('أبرز الصعوبات', blank=True)
    subjects_need_support = models.TextField('المواد التي يحتاج دعم', blank=True)
    suggestions = models.TextField('اقتراحات لخدمة الطالب', blank=True)

    submitted_at = models.DateTimeField('تاريخ التعبئة', auto_now_add=True)
    updated_at = models.DateTimeField('آخر تعديل', auto_now=True)

    class Meta:
        verbose_name = 'مسح صحي واجتماعي'
        verbose_name_plural = 'المسح الصحي والاجتماعي'
        ordering = ['student__full_name']

    def __str__(self):
        return f'مسح {self.student.full_name}'


class SurveyFieldFollowUp(models.Model):
    """ملاحظة «متابعة الميداني» لطالب ضمن فئة معينة من تقسيمات المسح."""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='survey_field_followups', verbose_name='الطالب')
    category = models.CharField('الفئة / الحالة', max_length=150)
    note = models.TextField('متابعة الميداني', blank=True, default='')
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='آخر تعديل بواسطة')
    updated_at = models.DateTimeField('آخر تعديل', auto_now=True)

    class Meta:
        verbose_name = 'متابعة ميدانية'
        verbose_name_plural = 'متابعة الميداني لتقسيمات المسح'
        constraints = [
            models.UniqueConstraint(fields=['student', 'category'], name='unique_survey_followup_student_category'),
        ]

    def __str__(self):
        return f'{self.student.full_name} - {self.category}'


class PushSubscription(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='push_subscriptions', verbose_name='المستخدم')
    endpoint = models.TextField('نقطة الاشتراك', unique=True)
    p256dh = models.TextField('مفتاح p256dh')
    auth = models.TextField('مفتاح auth')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'اشتراك إشعارات'
        verbose_name_plural = 'اشتراكات الإشعارات'

    def __str__(self):
        return f'اشتراك {self.user.username}'


class WhatsAppGroup(models.Model):
    student_class = models.ForeignKey(Class, on_delete=models.CASCADE, related_name='whatsapp_groups', verbose_name='الصف')
    link = models.TextField('رابط واتساب')
    created_at = models.DateTimeField('تاريخ الإضافة', auto_now_add=True)

    class Meta:
        verbose_name = 'رابط واتساب للصف'
        verbose_name_plural = 'روابط واتساب الصفوف'
        ordering = ['student_class__name', 'id']

    def __str__(self):
        return f'{self.student_class.name}'


class IncomingLetter(models.Model):
    academic_year = models.CharField('العام الدراسي', max_length=20, default='2026/2027')
    number = models.CharField('رقم الوارد', max_length=50)
    date = models.DateField('التاريخ', default=date.today)
    letter_type = models.CharField('النوع', max_length=100, blank=True)
    source_entity = models.CharField('الجهة الصادرة', max_length=200, blank=True)
    attachments = models.CharField('المرفقات', max_length=200, blank=True)
    subject = models.TextField('الموضوع', blank=True)
    file_number = models.CharField('رقم الملف', max_length=50, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='سجل بواسطة')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'وارد'
        verbose_name_plural = 'سجل الوارد'
        ordering = ['date', 'number']

    def __str__(self):
        return f'{self.number} - {self.academic_year}'


class OutgoingLetter(models.Model):
    book_number = models.CharField('رقم الكتاب', max_length=50)
    book_date = models.DateField('تاريخ الكتاب', default=date.today)
    department = models.CharField('اسم الدائرة الصادر اليها الكتاب', max_length=200, blank=True)
    subject = models.TextField('الموضوع', blank=True)
    issuing_entity = models.CharField('الجهة المحررة', max_length=200, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='سجل بواسطة')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'صادر'
        verbose_name_plural = 'سجل الصادر'
        ordering = ['book_date', 'book_number']

    def __str__(self):
        return self.book_number


class TeacherFollowup(models.Model):
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name='followups', verbose_name='المعلم')
    follow_date = models.DateField('تاريخ المتابعة', default=date.today)

    prep_done = models.BooleanField('التحضير متابَع', default=False)
    prep_notes = models.CharField('ملاحظات التحضير', max_length=500, blank=True)
    marks_done = models.BooleanField('العلامات متابَعة', default=False)
    marks_notes = models.CharField('ملاحظات العلامات', max_length=500, blank=True)
    follow_done = models.BooleanField('المتابعة متابَعة', default=False)
    follow_notes = models.CharField('ملاحظات المتابعة', max_length=500, blank=True)
    plans_done = models.BooleanField('الخطط متابَعة', default=False)
    plans_notes = models.CharField('ملاحظات الخطط', max_length=500, blank=True)
    absence_done = models.BooleanField('دفتر الغياب متابَع', default=False)
    absence_notes = models.CharField('ملاحظات دفتر الغياب', max_length=500, blank=True)

    general_notes = models.TextField('ملاحظات عامة', blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='أدخل بواسطة')
    created_at = models.DateTimeField('تاريخ الإدخال', auto_now_add=True)

    class Meta:
        verbose_name = 'متابعة معلم'
        verbose_name_plural = 'متابعة المعلمين'
        ordering = ['-follow_date', 'teacher__full_name']

    def __str__(self):
        return f'{self.teacher.full_name} - {self.follow_date}'


class AuditLog(models.Model):
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='المستخدم')
    user_role = models.CharField('الدور', max_length=20, blank=True)
    action = models.CharField('العملية', max_length=255)
    details = models.TextField('التفاصيل', blank=True)
    created_at = models.DateTimeField('التاريخ', auto_now_add=True)

    class Meta:
        verbose_name = 'سجل تعديل'
        verbose_name_plural = 'سجل التعديلات'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} - {self.created_at}'


class StudentAssistantSettings(models.Model):
    enabled = models.BooleanField('تشغيل مساعد الطلاب', default=True)
    educational_ai_enabled = models.BooleanField('تشغيل المساعدة التعليمية الذكية', default=True)
    daily_ai_limit = models.PositiveSmallIntegerField('الحد اليومي للأسئلة الذكية لكل طالب', default=10)
    welcome_message = models.CharField(
        'رسالة الترحيب',
        max_length=500,
        default='سعداء بوجودك معنا، وأنا هنا لمساعدتك في الوصول إلى مهامك ودروسك وكل ما تحتاجه داخل المدرسة.',
    )
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_at = models.DateTimeField('آخر تحديث', auto_now=True)

    class Meta:
        verbose_name = 'إعدادات مساعد الطلاب'
        verbose_name_plural = 'إعدادات مساعد الطلاب'

    def __str__(self):
        return 'إعدادات مساعد الطلاب'


class StudentAssistantKnowledge(models.Model):
    title = models.CharField('عنوان الإجابة', max_length=120)
    keywords = models.CharField(
        'الكلمات المفتاحية',
        max_length=300,
        help_text='افصل بين الكلمات أو العبارات بفاصلة، مثل: الدوام، الجرس، موعد الطابور',
    )
    answer = models.TextField('الإجابة المعتمدة', max_length=2000)
    action_label = models.CharField('عنوان الرابط', max_length=80, blank=True)
    action_url = models.CharField('الرابط الداخلي', max_length=300, blank=True, help_text='مثال: /open-learning/')
    is_active = models.BooleanField('مفعّلة', default=True)
    priority = models.PositiveSmallIntegerField('الأولوية', default=10)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField('تاريخ الإضافة', auto_now_add=True)
    updated_at = models.DateTimeField('آخر تحديث', auto_now=True)

    class Meta:
        verbose_name = 'إجابة معتمدة لمساعد الطلاب'
        verbose_name_plural = 'إجابات مساعد الطلاب المعتمدة'
        ordering = ['-priority', 'title']

    def __str__(self):
        return self.title


class StudentAssistantLog(models.Model):
    MODE_CHOICES = [
        ('guided', 'إجابة من النظام'),
        ('knowledge', 'إجابة مدرسية معتمدة'),
        ('ai', 'إجابة تعليمية ذكية'),
        ('cache', 'إجابة ذكية محفوظة'),
    ]
    student = models.ForeignKey(
        Student,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assistant_logs',
        verbose_name='الطالب',
    )
    question = models.CharField('السؤال', max_length=500)
    answer = models.TextField('الإجابة', max_length=2500, blank=True)
    mode = models.CharField('نوع الإجابة', max_length=20, choices=MODE_CHOICES, default='guided')
    success = models.BooleanField('نجحت', default=True)
    estimated_tokens = models.PositiveIntegerField('الرموز المقدّرة', null=True, blank=True)
    duration_ms = models.PositiveIntegerField('المدة بالمللي ثانية', null=True, blank=True)
    created_at = models.DateTimeField('التاريخ', auto_now_add=True)

    class Meta:
        verbose_name = 'سجل مساعد الطلاب'
        verbose_name_plural = 'سجل مساعد الطلاب'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['student', '-created_at'], name='student_ai_student_created_idx'),
            models.Index(fields=['mode', '-created_at'], name='student_ai_mode_created_idx'),
        ]

    def __str__(self):
        student_name = self.student.full_name if self.student else 'طالب محذوف'
        return f'{student_name} - {self.get_mode_display()}'


class CurriculumAssistantSettings(models.Model):
    enabled = models.BooleanField('تشغيل مساعد المنهاج', default=True)
    daily_question_limit = models.PositiveSmallIntegerField('الحد اليومي لكل طالب', default=15)
    source_only = models.BooleanField('الإجابة من المصادر المعتمدة فقط', default=True)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_at = models.DateTimeField('آخر تحديث', auto_now=True)

    class Meta:
        verbose_name = 'إعدادات مساعد المنهاج'
        verbose_name_plural = 'إعدادات مساعد المنهاج'

    def __str__(self):
        return 'إعدادات مساعد المنهاج'


class CurriculumSource(models.Model):
    SUBJECT_CHOICES = [
        ('arabic', 'اللغة العربية'),
        ('math', 'الرياضيات'),
        ('science', 'العلوم'),
        ('english', 'اللغة الإنجليزية'),
    ]
    STATUS_CHOICES = [
        ('draft', 'مسودة'),
        ('published', 'منشور'),
        ('archived', 'مؤرشف'),
    ]

    grade_level = models.PositiveSmallIntegerField('الصف')
    term = models.PositiveSmallIntegerField('الفصل', default=1)
    subject_code = models.CharField('رمز المادة', max_length=30, choices=SUBJECT_CHOICES)
    subject_name = models.CharField('اسم المادة', max_length=120)
    title = models.CharField('اسم المصدر', max_length=240)
    edition = models.CharField('الطبعة أو الإصدار', max_length=120, blank=True)
    original_filename = models.CharField('اسم الملف الأصلي', max_length=300)
    source_sha256 = models.CharField('بصمة الملف SHA-256', max_length=64, unique=True)
    page_count = models.PositiveSmallIntegerField('عدد صفحات PDF')
    status = models.CharField('الحالة', max_length=20, choices=STATUS_CHOICES, default='draft')
    google_drive_file_id = models.CharField('معرّف الملف في Google Drive', max_length=200, blank=True)
    google_drive_url = models.URLField('رابط الملف في Google Drive', max_length=600, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField('تاريخ الإضافة', auto_now_add=True)
    published_at = models.DateTimeField('تاريخ النشر', null=True, blank=True)

    class Meta:
        verbose_name = 'مصدر منهاج'
        verbose_name_plural = 'مصادر المنهاج'
        ordering = ['grade_level', 'term', 'subject_name', '-created_at']
        indexes = [
            models.Index(fields=['grade_level', 'term', 'status'], name='curr_src_grade_term_idx'),
        ]

    def __str__(self):
        return f'{self.subject_name} - الصف {self.grade_level} - الفصل {self.term}'


class CurriculumLesson(models.Model):
    source = models.ForeignKey(CurriculumSource, on_delete=models.CASCADE, related_name='lessons')
    unit_title = models.CharField('الوحدة', max_length=240, blank=True)
    unit_order = models.PositiveSmallIntegerField('ترتيب الوحدة', default=1)
    lesson_order = models.PositiveSmallIntegerField('ترتيب الدرس')
    title = models.CharField('عنوان الدرس', max_length=240)
    start_printed_page = models.PositiveSmallIntegerField('أول صفحة مطبوعة', null=True, blank=True)
    end_printed_page = models.PositiveSmallIntegerField('آخر صفحة مطبوعة', null=True, blank=True)
    start_pdf_page = models.PositiveSmallIntegerField('أول صفحة PDF')
    end_pdf_page = models.PositiveSmallIntegerField('آخر صفحة PDF')

    class Meta:
        verbose_name = 'درس منهاج'
        verbose_name_plural = 'دروس المنهاج'
        ordering = ['source', 'unit_order', 'lesson_order']
        constraints = [
            models.UniqueConstraint(fields=['source', 'lesson_order'], name='unique_curriculum_lesson_order'),
        ]

    def __str__(self):
        return f'{self.source.subject_name}: {self.title}'


class CurriculumLessonContent(models.Model):
    """شرح الدرس وتمارينه المعدّة خصيصًا (يُراجع قبل النشر)."""
    lesson = models.OneToOneField(CurriculumLesson, on_delete=models.CASCADE, related_name='content')
    explanation = models.TextField('الشرح', blank=True)
    key_points = models.JSONField('أهم الأفكار', default=list, blank=True)
    examples = models.JSONField('أمثلة محلولة', default=list, blank=True)
    practice_items = models.JSONField('بنود ورقة التدريب', default=list, blank=True)
    is_published = models.BooleanField('منشور للطلاب', default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'محتوى درس'
        verbose_name_plural = 'محتوى الدروس'

    def __str__(self):
        return f'محتوى: {self.lesson.title}'


class CurriculumQuizQuestion(models.Model):
    lesson = models.ForeignKey(CurriculumLesson, on_delete=models.CASCADE, related_name='quiz_questions')
    position = models.PositiveSmallIntegerField('الترتيب', default=1)
    text = models.CharField('السؤال', max_length=400)
    options = models.JSONField('الخيارات', default=list)
    correct_index = models.PositiveSmallIntegerField('رقم الإجابة الصحيحة (يبدأ من 0)')
    explanation = models.CharField('تفسير الإجابة', max_length=400, blank=True)

    class Meta:
        verbose_name = 'سؤال اختبار'
        verbose_name_plural = 'أسئلة الاختبار'
        ordering = ['lesson', 'position']
        constraints = [
            models.UniqueConstraint(fields=['lesson', 'position'], name='uniq_curr_quiz_position'),
        ]

    def __str__(self):
        return self.text[:60]


class CurriculumLessonVideo(models.Model):
    lesson = models.ForeignKey(CurriculumLesson, on_delete=models.CASCADE, related_name='videos')
    title = models.CharField('عنوان الفيديو', max_length=240)
    youtube_video_id = models.CharField('معرّف فيديو يوتيوب', max_length=20)
    position = models.PositiveSmallIntegerField('الترتيب', default=1)
    is_active = models.BooleanField('ظاهر للطلاب', default=True)
    added_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField('تاريخ الإضافة', auto_now_add=True)

    class Meta:
        verbose_name = 'فيديو درس منهاج'
        verbose_name_plural = 'فيديوهات دروس المنهاج'
        ordering = ['lesson', 'position', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['lesson', 'youtube_video_id'],
                name='uniq_curr_lesson_youtube_video',
            ),
        ]
        indexes = [
            models.Index(fields=['lesson', 'is_active', 'position'], name='curr_video_lesson_idx'),
        ]

    def __str__(self):
        return f'{self.lesson}: {self.title}'


class CurriculumPage(models.Model):
    source = models.ForeignKey(CurriculumSource, on_delete=models.CASCADE, related_name='pages')
    lesson = models.ForeignKey(
        CurriculumLesson, on_delete=models.SET_NULL, null=True, blank=True, related_name='pages',
    )
    pdf_page_number = models.PositiveSmallIntegerField('رقم صفحة PDF')
    printed_page_number = models.PositiveSmallIntegerField('رقم الصفحة المطبوع', null=True, blank=True)
    text = models.TextField('النص المستخرج', blank=True)
    normalized_text = models.TextField('النص المفهرس', blank=True)
    visual_summary = models.TextField('وصف المحتوى البصري', blank=True)
    needs_visual_review = models.BooleanField('تحتاج مراجعة بصرية', default=False)

    class Meta:
        verbose_name = 'صفحة منهاج'
        verbose_name_plural = 'صفحات المنهاج'
        ordering = ['source', 'pdf_page_number']
        constraints = [
            models.UniqueConstraint(fields=['source', 'pdf_page_number'], name='unique_curriculum_pdf_page'),
        ]
        indexes = [
            models.Index(fields=['source', 'lesson', 'pdf_page_number'], name='curr_page_lesson_idx'),
        ]

    def __str__(self):
        return f'{self.source.subject_name} - PDF {self.pdf_page_number}'


class CurriculumConversation(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='curriculum_conversations')
    source = models.ForeignKey(CurriculumSource, on_delete=models.PROTECT, related_name='conversations')
    lesson = models.ForeignKey(
        CurriculumLesson, on_delete=models.SET_NULL, null=True, blank=True, related_name='conversations',
    )
    title = models.CharField('عنوان المحادثة', max_length=160)
    created_at = models.DateTimeField('بدأت في', auto_now_add=True)
    updated_at = models.DateTimeField('آخر رسالة', auto_now=True)

    class Meta:
        verbose_name = 'محادثة منهاج'
        verbose_name_plural = 'محادثات المنهاج'
        ordering = ['-updated_at']

    def __str__(self):
        return self.title


class CurriculumMessage(models.Model):
    ROLE_CHOICES = [('user', 'الطالب'), ('assistant', 'المساعد')]

    conversation = models.ForeignKey(CurriculumConversation, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField('صاحب الرسالة', max_length=20, choices=ROLE_CHOICES)
    content = models.TextField('المحتوى')
    citations = models.JSONField('المراجع', default=list, blank=True)
    estimated_tokens = models.PositiveIntegerField('الرموز المقدّرة', null=True, blank=True)
    duration_ms = models.PositiveIntegerField('المدة بالمللي ثانية', null=True, blank=True)
    created_at = models.DateTimeField('التاريخ', auto_now_add=True)

    class Meta:
        verbose_name = 'رسالة مساعد المنهاج'
        verbose_name_plural = 'رسائل مساعد المنهاج'
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['conversation', 'created_at'], name='curr_msg_convo_idx'),
        ]


class CurriculumAnswerCache(models.Model):
    source = models.ForeignKey(CurriculumSource, on_delete=models.CASCADE, related_name='answer_cache')
    lesson = models.ForeignKey(
        CurriculumLesson, on_delete=models.CASCADE, null=True, blank=True, related_name='answer_cache',
    )
    normalized_question = models.CharField('السؤال الموحد', max_length=500)
    answer = models.TextField('الإجابة')
    citations = models.JSONField('المراجع', default=list, blank=True)
    suggestions = models.JSONField('الأسئلة المقترحة', default=list, blank=True)
    hits = models.PositiveIntegerField('مرات الاستخدام', default=0)
    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)
    updated_at = models.DateTimeField('آخر استخدام', auto_now=True)

    class Meta:
        verbose_name = 'إجابة منهاج محفوظة'
        verbose_name_plural = 'إجابات المنهاج المحفوظة'
        constraints = [
            models.UniqueConstraint(
                fields=['source', 'lesson', 'normalized_question'],
                condition=models.Q(lesson__isnull=False),
                name='uniq_curr_cache_lesson',
            ),
            models.UniqueConstraint(
                fields=['source', 'normalized_question'],
                condition=models.Q(lesson__isnull=True),
                name='uniq_curr_cache_book',
            ),
        ]


class CurriculumWorksheet(models.Model):
    """ورقة عمل يرفعها معلم المادة لدرس وشعبة محددين، ويحلها الطلاب من صفحة الدرس."""

    lesson = models.ForeignKey(CurriculumLesson, on_delete=models.CASCADE, related_name='worksheets')
    student_class = models.ForeignKey(Class, on_delete=models.CASCADE, related_name='curriculum_worksheets')
    title = models.CharField('عنوان الورقة', max_length=160)
    instructions = models.TextField('تعليمات للطلاب', blank=True)
    file_name = models.CharField('اسم الملف', max_length=200)
    content_type = models.CharField('نوع الملف', max_length=100)
    file_size = models.PositiveIntegerField('حجم الملف بالبايت', default=0)
    google_drive_file_id = models.CharField('معرّف الملف في Google Drive', max_length=200, blank=True)
    due_date = models.DateField('آخر موعد للتسليم', null=True, blank=True)
    max_score = models.PositiveSmallIntegerField('الدرجة العظمى', default=10)
    is_published = models.BooleanField('منشورة للطلاب', default=False)
    published_at = models.DateTimeField('تاريخ النشر', null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField('تاريخ الرفع', auto_now_add=True)

    class Meta:
        verbose_name = 'ورقة عمل منهاج'
        verbose_name_plural = 'أوراق عمل المنهاج'
        ordering = ['lesson', '-created_at']
        indexes = [
            models.Index(fields=['lesson', 'student_class', 'is_published'], name='curr_ws_lesson_cls_idx'),
        ]

    def __str__(self):
        return f'{self.title} — {self.lesson.title} — {self.student_class.name}'


class CurriculumWorksheetSubmission(models.Model):
    """حل طالب لورقة عمل، ويصححه المعلم بدرجة وملاحظة."""

    worksheet = models.ForeignKey(CurriculumWorksheet, on_delete=models.CASCADE, related_name='submissions')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='curriculum_submissions')
    file_name = models.CharField('اسم الملف', max_length=200)
    content_type = models.CharField('نوع الملف', max_length=100)
    file_size = models.PositiveIntegerField('حجم الملف بالبايت', default=0)
    google_drive_file_id = models.CharField('معرّف الحل في Google Drive', max_length=200, blank=True)
    student_note = models.TextField('ملاحظة الطالب', blank=True)
    submitted_at = models.DateTimeField('وقت التسليم', default=timezone.now)
    score = models.PositiveSmallIntegerField('الدرجة', null=True, blank=True)
    teacher_comment = models.TextField('ملاحظة المعلم', blank=True)
    graded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    graded_at = models.DateTimeField('وقت التصحيح', null=True, blank=True)

    class Meta:
        verbose_name = 'تسليم ورقة عمل'
        verbose_name_plural = 'تسليمات أوراق العمل'
        ordering = ['worksheet', 'student']
        constraints = [
            models.UniqueConstraint(fields=['worksheet', 'student'], name='uniq_curr_ws_submission'),
        ]
        indexes = [
            models.Index(fields=['worksheet', 'graded_at'], name='curr_sub_ws_graded_idx'),
        ]

    def __str__(self):
        return f'{self.student.full_name} — {self.worksheet.title}'


class Warden(models.Model):
    QUALIFICATION_CHOICES = [
        ('university', 'جامعي'),
        ('non_university', 'غير جامعي'),
    ]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='warden_profile')
    full_name = models.CharField('اسم الآذن', max_length=200)
    id_number = models.CharField('رقم الهوية', max_length=50, unique=True)
    specialization = models.CharField('التخصص', max_length=200, blank=True)
    qualification_type = models.CharField('نوع التخصص', max_length=20, choices=QUALIFICATION_CHOICES)
    phone = models.CharField('رقم الهاتف', max_length=20, blank=True)
    # البنود التي تعتمد عليها المدرسة في تقييم ومتابعة هذا الآذن
    criteria = models.JSONField('بنود المتابعة', default=list, blank=True)
    created_at = models.DateTimeField('تاريخ الإضافة', auto_now_add=True)

    class Meta:
        verbose_name = 'آذن'
        verbose_name_plural = 'الآذنة'
        ordering = ['full_name']

    def __str__(self):
        return self.full_name


class WardenFollowup(models.Model):
    STATUS_CHOICES = [
        ('excellent', 'ممتاز'),
        ('good', 'جيد'),
        ('needs_followup', 'بحاجة إلى متابعة'),
        ('not_done', 'لم ينفذ'),
    ]
    warden = models.ForeignKey(Warden, on_delete=models.CASCADE, related_name='followups', verbose_name='الآذن')
    followup_date = models.DateField('تاريخ المتابعة')
    classrooms_status = models.CharField('نظافة الغرف الصفية وإفراغ سلات المهملات', max_length=30, choices=STATUS_CHOICES, blank=True)
    classrooms_notes = models.TextField('ملاحظات الغرف الصفية', blank=True)
    yards_status = models.CharField('تنظيف الساحات والملاعب والحديقة والمظلات', max_length=30, choices=STATUS_CHOICES, blank=True)
    yards_notes = models.TextField('ملاحظات الساحات والملاعب', blank=True)
    staff_rooms_status = models.CharField('تنظيف غرفة المعلمين والإدارة وغرفة المعلمات', max_length=30, choices=STATUS_CHOICES, blank=True)
    staff_rooms_notes = models.TextField('ملاحظات الغرف الإدارية والمعلمين', blank=True)
    corridors_status = models.CharField('تنظيف الممرات والطوابق وبيت الدرج ومتابعة سطح البناء', max_length=30, choices=STATUS_CHOICES, blank=True)
    corridors_notes = models.TextField('ملاحظات الممرات والطوابق', blank=True)
    kindergarten_status = models.CharField('نظافة الروضة وباقي مرافق المدرسة', max_length=30, choices=STATUS_CHOICES, blank=True)
    kindergarten_notes = models.TextField('ملاحظات الروضة والمرافق', blank=True)
    sanitary_status = models.CharField('نظافة الوحدات الصحية والمشارب ومدخل المدرسة والساحات', max_length=30, choices=STATUS_CHOICES, blank=True)
    sanitary_notes = models.TextField('ملاحظات الوحدات الصحية والمدخل', blank=True)
    general_notes = models.TextField('ملاحظات عامة', blank=True)
    # نسخة البنود ونتائج تقييمها في يوم المتابعة، حتى تبقى السجلات التاريخية ثابتة
    evaluation_data = models.JSONField('نتائج البنود', default=list, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name='سجل بواسطة')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)
    updated_at = models.DateTimeField('آخر تحديث', auto_now=True)

    class Meta:
        verbose_name = 'متابعة آذن'
        verbose_name_plural = 'متابعات الآذنة'
        ordering = ['-followup_date', 'warden__full_name']
        constraints = [
            models.UniqueConstraint(fields=['warden', 'followup_date'], name='unique_warden_followup_date')
        ]

    def __str__(self):
        return f'{self.warden.full_name} - {self.followup_date}'


class HealthCommitteeRecord(models.Model):
    """Administrative log for school health committee work."""
    RECORD_TYPES = [
        ('meeting', 'اجتماعات اللجنة'),
        ('safety', 'فحص السلامة والبيئة المدرسية'),
        ('activity', 'الأنشطة الصحية والتثقيفية'),
        ('canteen', 'متابعة المقصف والتغذية'),
        ('reference', 'سجل مرجعي / ملاحظات عامة'),
    ]
    STATUS_CHOICES = [
        ('planned', 'مخطط له'),
        ('in_progress', 'قيد المتابعة'),
        ('completed', 'مكتمل'),
        ('deferred', 'مؤجل'),
    ]
    title = models.CharField('عنوان السجل', max_length=200)
    record_type = models.CharField('نوع السجل', max_length=30, choices=RECORD_TYPES, default='meeting')
    record_date = models.DateField('التاريخ')
    meeting_number = models.CharField('رقم الاجتماع', max_length=40, blank=True)
    agenda = models.TextField('جدول الأعمال', blank=True)
    decisions = models.TextField('القرارات والتكليفات', blank=True)
    inspection_findings = models.TextField('نتائج الفحص والملاحظات الصحية', blank=True)
    corrective_actions = models.TextField('الإجراءات التصحيحية المنفذة أو المطلوبة', blank=True)
    activity_target = models.CharField('الفئة المستهدفة بالنشاط', max_length=200, blank=True)
    activity_participants_count = models.PositiveIntegerField('عدد المشاركين بالنشاط', null=True, blank=True)
    status = models.CharField('حالة المتابعة', max_length=20, choices=STATUS_CHOICES, default='planned')
    location = models.CharField('المكان', max_length=200, blank=True)
    participants = models.TextField('الأعضاء / المشاركون', blank=True)
    details = models.TextField('التفاصيل', blank=True)
    recommendations = models.TextField('التوصيات والإجراءات المطلوبة', blank=True)
    responsible_person = models.CharField('المسؤول عن المتابعة', max_length=200, blank=True)
    due_date = models.DateField('موعد المتابعة', null=True, blank=True)
    outcome = models.TextField('نتيجة المتابعة', blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='health_committee_records_created', verbose_name='أُضيف بواسطة')
    updated_at = models.DateTimeField('آخر تحديث', auto_now=True)
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        verbose_name = 'سجل اللجنة الصحية'
        verbose_name_plural = 'سجلات اللجنة الصحية'
        ordering = ['-record_date', '-created_at']

    def __str__(self):
        return f'{self.get_record_type_display()} - {self.title}'


class HealthCommitteeOfficialForm(models.Model):
    """Structured entries transcribed from the school's official health committee file."""
    form_key = models.CharField('رمز النموذج', max_length=60, db_index=True)
    form_title = models.CharField('اسم النموذج', max_length=240)
    source_page = models.PositiveSmallIntegerField('صفحة المصدر', default=1)
    entry_date = models.DateField('التاريخ', null=True, blank=True)
    data = models.JSONField('بيانات النموذج', default=dict, blank=True)
    notes = models.TextField('ملاحظات', blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='health_committee_official_forms')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)
    updated_at = models.DateTimeField('آخر تحديث', auto_now=True)

    class Meta:
        verbose_name = 'نموذج اللجنة الصحية الرسمي'
        verbose_name_plural = 'نماذج اللجنة الصحية الرسمية'
        ordering = ['source_page', '-created_at']

    def __str__(self):
        return f'{self.form_title} - {self.entry_date or self.created_at.date()}'



class HealthCommitteeDriveFile(models.Model):
    """Google Drive files attached to a specific saved official health committee form."""
    form_entry = models.ForeignKey(HealthCommitteeOfficialForm, on_delete=models.CASCADE, related_name='drive_files', verbose_name='سجل اللجنة الصحية')
    file_name = models.CharField('اسم الملف', max_length=300)
    mime_type = models.CharField('نوع الملف', max_length=150, blank=True)
    file_size = models.PositiveBigIntegerField('حجم الملف', null=True, blank=True)
    google_drive_file_id = models.CharField('معرّف ملف Google Drive', max_length=200, unique=True)
    google_drive_url = models.URLField('رابط Google Drive', max_length=1000, blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='health_committee_drive_files')
    created_at = models.DateTimeField('تاريخ الرفع', auto_now_add=True)

    class Meta:
        verbose_name = 'ملف اللجنة الصحية'
        verbose_name_plural = 'ملفات اللجنة الصحية'
        ordering = ['-created_at']

    def __str__(self):
        return self.file_name


class HealthCommitteePlanFile(models.Model):
    """One standalone plan file for the health committee minutes section."""
    form_key = models.CharField('رمز النموذج', max_length=60, unique=True, default='committee-minutes')
    file_name = models.CharField('اسم الخطة', max_length=300)
    mime_type = models.CharField('نوع الملف', max_length=150, blank=True)
    file_size = models.PositiveBigIntegerField('حجم الملف', null=True, blank=True)
    google_drive_file_id = models.CharField('معرّف ملف Google Drive', max_length=200, unique=True)
    google_drive_url = models.URLField('رابط Google Drive', max_length=1000, blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='health_committee_plan_files')
    created_at = models.DateTimeField('تاريخ رفع الخطة', auto_now_add=True)

    class Meta:
        verbose_name = 'خطة اللجنة الصحية'
        verbose_name_plural = 'خطة اللجنة الصحية'

    def __str__(self):
        return self.file_name


class VisitProgramDriveFile(models.Model):
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, null=True, blank=True, related_name='visit_program_drive_files', verbose_name='المعلم المرتبط')
    file_name = models.CharField('اسم الملف', max_length=300)
    mime_type = models.CharField('نوع الملف', max_length=150, blank=True)
    file_size = models.PositiveBigIntegerField('حجم الملف', null=True, blank=True)
    google_drive_file_id = models.CharField('معرّف ملف Google Drive', max_length=200, unique=True)
    google_drive_url = models.URLField('رابط Google Drive', max_length=1000, blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='visit_program_drive_files')
    created_at = models.DateTimeField('تاريخ الرفع', auto_now_add=True)

    class Meta:
        verbose_name = 'ملف برنامج الزيارات'
        verbose_name_plural = 'ملفات برنامج الزيارات'
        ordering = ['-created_at']

    def __str__(self):
        return self.file_name

class TeacherFollowupRegisterSettings(models.Model):
    """Reusable follow-up criteria saved independently for each teacher."""
    teacher = models.OneToOneField(
        Teacher,
        on_delete=models.CASCADE,
        related_name='followup_register_settings',
        verbose_name='المعلم',
    )
    criteria = models.JSONField('بنود المتابعة وأوزانها', default=list, blank=True)
    updated_at = models.DateTimeField('آخر تحديث', auto_now=True)

    class Meta:
        verbose_name = 'إعدادات دفتر متابعة المعلم'
        verbose_name_plural = 'إعدادات دفاتر متابعة المعلمين'

    def __str__(self):
        return f'إعدادات دفتر المتابعة - {self.teacher.full_name}'



class LibraryLoan(models.Model):
    borrower_name = models.CharField("اسم مستعير الكتاب", max_length=200)
    book_title = models.CharField("اسم الكتاب", max_length=250)
    classification_number = models.CharField("رقم التصنيف", max_length=100, blank=True)
    loan_date = models.DateField("تاريخ الإعارة", default=timezone.localdate)
    due_date = models.DateField("موعد الإعادة المحدد", null=True, blank=True)
    returned_date = models.DateField("تاريخ إعادة الكتاب الفعلي", null=True, blank=True)
    notes = models.TextField("ملاحظات", blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="library_loans_created", verbose_name="أُضيف بواسطة")
    created_at = models.DateTimeField("تاريخ التسجيل", auto_now_add=True)
    updated_at = models.DateTimeField("آخر تعديل", auto_now=True)
    class Meta:
        verbose_name = "إعارة كتاب"
        verbose_name_plural = "إعارات الكتب"
        ordering = ["-loan_date", "borrower_name", "book_title"]
    @property
    def days_out(self):
        return max(0, ((self.returned_date or timezone.localdate()) - self.loan_date).days)
    @property
    def is_overdue(self):
        return self.returned_date is None and (timezone.localdate() - self.loan_date).days > 15
    def __str__(self):
        return f"{self.book_title} — {self.borrower_name}"

class LabRegisterEntry(models.Model):
    REGISTER_TYPES = [("science", "سجل مختبر العلوم"), ("computer", "سجل مختبر الحاسوب")]
    register_type = models.CharField("نوع السجل", max_length=20, choices=REGISTER_TYPES, db_index=True)
    entry_date = models.DateField("التاريخ", default=timezone.localdate)
    day = models.CharField("اليوم", max_length=30, blank=True)
    activity_number = models.CharField("رقم النشاط", max_length=50, blank=True)
    semester = models.CharField("الفصل الدراسي", max_length=50, blank=True)
    student_count = models.PositiveSmallIntegerField("عدد الطلبة", null=True, blank=True)
    grade = models.CharField("الصف", max_length=100, blank=True)
    section = models.CharField("الشعبة", max_length=50, blank=True)
    title = models.CharField("عنوان / موضوع", max_length=250)
    session_title = models.CharField("عنوان الحصة", max_length=250, blank=True)
    unit_lesson = models.TextField("الوحدة والدرس", blank=True)
    learning_outcomes = models.TextField("نتاجات التعلم والأهداف", blank=True)
    tools_materials = models.TextField("الأدوات والمواد المستخدمة", blank=True)
    safety_procedures = models.TextField("إجراءات السلامة", blank=True)
    implementation_steps = models.TextField("خطوات التنفيذ", blank=True)
    actual_observations = models.TextField("الملاحظات والبيانات الفعلية", blank=True)
    results_conclusion = models.TextField("النتائج والاستنتاج", blank=True)
    assessment = models.TextField("مدى تحقق الأهداف وتقويم الطلبة", blank=True)
    incidents_actions = models.TextField("الصعوبات أو الحوادث والإجراء المتخذ", blank=True)
    followup_activity = models.TextField("المتابعة والنشاط العلاجي أو الإثرائي", blank=True)
    programs_used = models.TextField("البرامج المستخدمة", blank=True)
    objectives_activities = models.TextField("الأهداف والأنشطة", blank=True)
    teacher_name = models.CharField("المعلم", max_length=200, blank=True)
    details = models.TextField("التفاصيل", blank=True)
    notes = models.TextField("ملاحظات", blank=True)
    lab_supervisor_notes = models.TextField("ملاحظات مشرف المختبر", blank=True)
    director_notes = models.TextField("ملاحظات المدير", blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="lab_register_entries", verbose_name="أُضيف بواسطة")
    created_at = models.DateTimeField("تاريخ التسجيل", auto_now_add=True)
    updated_at = models.DateTimeField("آخر تعديل", auto_now=True)
    class Meta:
        verbose_name = "بيان سجل مختبر"
        verbose_name_plural = "بيانات سجلات المختبرات"
        ordering = ["-entry_date", "-created_at"]
    def __str__(self):
        return f"{self.get_register_type_display()} — {self.title}"


class ExamPaper(models.Model):
    """Teacher-authored printable exam paper."""
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name="exam_papers", verbose_name="المعلم")
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_exam_papers", verbose_name="أنشئ بواسطة")
    exam_name = models.CharField("اسم الاختبار", max_length=200)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="exam_papers", verbose_name="المبحث")
    classes = models.ManyToManyField(Class, related_name="exam_papers", verbose_name="الصفوف والشعب")
    duration_minutes = models.PositiveSmallIntegerField("مدة الاختبار بالدقائق", default=40, validators=[MinValueValidator(1)])
    exam_type = models.CharField("نوع الاختبار", max_length=100, blank=True)
    exam_direction = models.CharField("اتجاه الاختبار", max_length=3, choices=(("rtl", "من اليمين لليسار"), ("ltr", "من اليسار لليمين")), default="rtl")
    questions = models.JSONField("الأسئلة", default=list, blank=True)
    font_name = models.CharField("نوع الخط", max_length=80, default="Traditional Arabic")
    font_size = models.PositiveSmallIntegerField("حجم الخط", default=16)
    header_font_size = models.FloatField("حجم خط الترويسة", default=9)
    header_font_weight = models.PositiveSmallIntegerField("سماكة خط الترويسة", default=400)
    header_font_family = models.CharField("خط الترويسة", max_length=80, default="Traditional Arabic")
    header_text_align = models.CharField("محاذاة الترويسة", max_length=10, default="center")
    header_line_height = models.FloatField("ارتفاع سطر الترويسة", default=1.3)
    header_letter_spacing = models.FloatField("تباعد حروف الترويسة", default=0)
    header_padding = models.FloatField("المسافة الداخلية للترويسة", default=0)
    header_left_offset = models.SmallIntegerField("إزاحة القسم الأيسر للترويسة", default=0)
    header_right_offset = models.SmallIntegerField("إزاحة القسم الأيمن للترويسة", default=0)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("آخر تعديل", auto_now=True)

    class Meta:
        verbose_name = "اختبار مكتوب"
        verbose_name_plural = "الاختبارات المكتوبة"
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.exam_name} - {self.teacher.full_name}"


class ExamFont(models.Model):
    """Reusable font uploaded for exam documents."""
    name = models.CharField("اسم الخط", max_length=100, unique=True)
    file = models.FileField("ملف الخط", upload_to="exam_fonts/")
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="uploaded_exam_fonts")
    created_at = models.DateTimeField("تاريخ الرفع", auto_now_add=True)

    class Meta:
        verbose_name = "خط الاختبارات"
        verbose_name_plural = "خطوط الاختبارات"
        ordering = ["name"]

    def __str__(self):
        return self.name


class KindergartenVisitReport(models.Model):
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name='kindergarten_visit_reports', verbose_name='المربية')
    visit_date = models.DateField('تاريخ الزيارة', default=timezone.localdate)
    school_name = models.CharField('اسم المدرسة', max_length=200, blank=True)
    qualifications = models.TextField('المؤهلات العلمية والمسلكية', blank=True)
    scientific_qualification = models.CharField('المؤهل العلمي', max_length=30, blank=True, choices=[('دبلوم', 'دبلوم'), ('بكالوريوس', 'بكالوريوس'), ('ماجستير', 'ماجستير'), ('دكتوراه', 'دكتوراه')])
    professional_qualification = models.CharField('المؤهل المسلكي', max_length=100, blank=True, choices=[('دبلوم تأهيل تربوي', 'دبلوم تأهيل تربوي'), ('تأهيل رياض أطفال', 'تأهيل رياض أطفال'), ('دورات تربوية', 'دورات تربوية'), ('أخرى', 'أخرى')])
    experience_years = models.TextField('سنوات الخبرة', blank=True)
    daily_preparation = models.TextField('التحضير اليومي', blank=True)
    activity = models.TextField('النشاط', blank=True)
    activity_start = models.CharField('بداية النشاط', max_length=30, blank=True)
    activity_end = models.CharField('نهاية النشاط', max_length=30, blank=True)
    preparation = models.TextField('التهيئة للنشاط', blank=True)
    objectives = models.TextField('وضوح الأهداف', blank=True)
    teaching_aids = models.TextField('الوسائل التعليمية المساندة', blank=True)
    aids_adequacy = models.TextField('كفاية الوسائل ومناسبتها', blank=True)
    method = models.TextField('الأسلوب المتبع', blank=True)
    teaching_style = models.CharField('نمط التعليم', max_length=30, blank=True)
    children_interaction = models.TextField('تفاعل الأطفال', blank=True)
    individual_differences = models.TextField('مراعاة الفروق الفردية', blank=True)
    group_work = models.TextField('العمل ضمن مجموعات', blank=True)
    whole_group_count = models.PositiveSmallIntegerField('عدد المجموعة الكلية', blank=True, null=True)
    small_group_count = models.PositiveSmallIntegerField('عدد المجموعة المصغرة', blank=True, null=True)
    goals_achieved = models.TextField('مدى تحقق الأهداف', blank=True)
    strengths = models.TextField('نقاط مميزة لدى المربية', blank=True)
    improvement_notes = models.TextField('ملاحظات لتطوير عمل المربية', blank=True)
    principal_signature = models.CharField('توقيع مدير المدرسة', max_length=200, blank=True)
    teacher_signature = models.CharField('توقيع المربية', max_length=200, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'تقرير زيارة مربية رياض الأطفال'
        verbose_name_plural = 'تقارير زيارات مربيات رياض الأطفال'
        ordering = ['-visit_date', '-created_at']


class KindergartenVisitAttachment(models.Model):
    report = models.ForeignKey(KindergartenVisitReport, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField('الملف المرفق', upload_to='kindergarten_visit_reports/%Y/%m/')
    original_name = models.CharField('اسم الملف', max_length=255, blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'مرفق تقرير زيارة تمهيدي'
        verbose_name_plural = 'مرفقات تقارير زيارات تمهيدي'


class SupportLessonAssignment(models.Model):
    class_obj = models.ForeignKey(Class, on_delete=models.PROTECT, related_name='support_assignments', verbose_name='الصف')
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, null=True, blank=True, related_name='support_assignments', verbose_name='المبحث')
    original_teacher = models.ForeignKey(Teacher, on_delete=models.PROTECT, related_name='support_assignments', verbose_name='المعلم الأصيل')
    assignment_date = models.DateField('تاريخ المتابعة', default=timezone.localdate, db_index=True)
    lesson_title = models.CharField('عنوان الدرس', max_length=250)
    page_number = models.CharField('رقم الصفحة', max_length=40, blank=True)
    required_work = models.TextField('المطلوب تنفيذه')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        ordering = ['-assignment_date', '-created_at', '-id']
        verbose_name = 'تكليف تعليم مساند'
        verbose_name_plural = 'تكليفات التعليم المساند'

    @property
    def is_support_entry(self):
        """متابعة أدخلها المعلم المساند مباشرة دون إدخال من المعلم الأصيل."""
        profile = getattr(self.original_teacher.user, 'profile', None)
        return getattr(profile, 'role', '') == 'support_teacher'


class SupportLessonExecution(models.Model):
    assignment = models.ForeignKey(SupportLessonAssignment, on_delete=models.PROTECT, related_name='executions', verbose_name='التكليف')
    support_teacher = models.ForeignKey(Teacher, on_delete=models.PROTECT, related_name='support_executions', verbose_name='المعلم المساند')
    execution_date = models.DateField('تاريخ المتابعة', default=timezone.localdate)
    lesson_period = models.PositiveSmallIntegerField('رقم الحصة', null=True, blank=True)
    notes = models.TextField('متابعة التنفيذ')
    created_at = models.DateTimeField('تاريخ التسجيل', auto_now_add=True)

    class Meta:
        ordering = ['-execution_date', '-created_at']
        verbose_name = 'متابعة تنفيذ التعليم المساند'
        verbose_name_plural = 'متابعات تنفيذ التعليم المساند'


class ParentMessage(models.Model):
    """رسالة تهنئة قصيرة من الأهل في يوم المعلم الفلسطيني."""
    sender_name = models.CharField('اسم المرسل', max_length=30)
    teacher_name = models.CharField('إلى المعلم', max_length=30, blank=True, default='')
    body = models.CharField('الرسالة', max_length=140)
    emoji = models.CharField('إيموجي', max_length=8, default='🌹')
    is_approved = models.BooleanField('معتمدة', default=False)
    is_test = models.BooleanField('تجريبية', default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class ParentMessageSettings(models.Model):
    """حالة نظام التهنئة (سطر واحد)، معطّل ما لم تفعّله الإدارة."""
    enabled = models.BooleanField('مفعّل', default=False)


class ResultsSheet(models.Model):
    """جدول النتائج المدرسية لشعبة في عام دراسي، محفوظ بعد التعديل للطباعة متى شاء المدير."""
    student_class = models.ForeignKey(Class, on_delete=models.CASCADE, related_name='results_sheets', verbose_name='الصف')
    school_year = models.CharField('السنة الدراسية', max_length=9)
    data = models.JSONField('بيانات الجدول', default=dict)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_at = models.DateTimeField('آخر تعديل', auto_now=True)

    class Meta:
        verbose_name = 'جدول نتائج مدرسية'
        verbose_name_plural = 'جداول النتائج المدرسية'
        constraints = [models.UniqueConstraint(fields=['student_class', 'school_year'], name='unique_results_sheet')]

    def __str__(self):
        return f'{self.student_class} - {self.school_year}'


class MarksSubject(models.Model):
    """مبحث معرّف لصف في فصل دراسي كما يظهر في دفتر العلامات بالإيسكول، مع أنواع امتحاناته."""
    school_year = models.CharField('السنة الدراسية', max_length=9)
    semester = models.PositiveSmallIntegerField('الفصل')
    student_class = models.ForeignKey(Class, on_delete=models.CASCADE, related_name='marks_subjects', verbose_name='الصف')
    subject = models.CharField('المبحث', max_length=120)
    exam_types = models.TextField('أنواع الامتحانات', blank=True, help_text='أنواع الامتحانات مفصولة بسطر جديد')
    synced_at = models.DateTimeField('آخر مزامنة', auto_now=True)

    class Meta:
        verbose_name = 'مبحث علامات'
        verbose_name_plural = 'مباحث العلامات'
        constraints = [models.UniqueConstraint(
            fields=['school_year', 'semester', 'student_class', 'subject'], name='unique_marks_subject')]
        ordering = ['school_year', 'semester', 'student_class__name', 'id']

    def exam_type_list(self):
        return [line for line in self.exam_types.splitlines() if line.strip()]

    def __str__(self):
        return f'{self.student_class} - {self.subject} - ف{self.semester}'


class StudentMark(models.Model):
    """علامة امتحان مدخلة للطالب في الإيسكول. الصفر المدخل يُحفظ، وغير المدخل لا سجل له."""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='marks', verbose_name='الطالب')
    school_year = models.CharField('السنة الدراسية', max_length=9)
    semester = models.PositiveSmallIntegerField('الفصل')
    subject = models.CharField('المبحث', max_length=120)
    exam_type = models.CharField('نوع الامتحان', max_length=120, blank=True)
    exam_name = models.CharField('اسم الامتحان', max_length=160, blank=True)
    mark = models.DecimalField('العلامة', max_digits=6, decimal_places=2, null=True, blank=True)
    grade_text = models.CharField('التقدير', max_length=40, blank=True)
    synced_at = models.DateTimeField('آخر مزامنة', auto_now=True)

    class Meta:
        verbose_name = 'علامة طالب'
        verbose_name_plural = 'علامات الطلاب'
        constraints = [models.UniqueConstraint(
            fields=['student', 'school_year', 'semester', 'subject', 'exam_type', 'exam_name'], name='unique_student_mark')]
        ordering = ['school_year', 'semester', 'subject', 'exam_type', 'exam_name', 'id']

    def __str__(self):
        return f'{self.student} - {self.subject} - {self.exam_type}: {self.mark}'


class MarkEdit(models.Model):
    """علامة عدّلها المدير على المنصة فقط: تبقى كما عدّلها ولا تكتب المزامنة فوقها، ومعها قيمة الإيسكول للرجوع إليها."""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='mark_edits', verbose_name='الطالب')
    school_year = models.CharField('السنة الدراسية', max_length=9)
    semester = models.PositiveSmallIntegerField('الفصل')
    subject = models.CharField('المبحث', max_length=120)
    exam_type = models.CharField('نوع الامتحان', max_length=120, blank=True)
    exam_name = models.CharField('اسم الامتحان', max_length=160, blank=True)
    eschool_value = models.CharField('القيمة في الإيسكول', max_length=40, blank=True)
    value = models.CharField('القيمة على المنصة', max_length=40, blank=True)
    edited_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    edited_at = models.DateTimeField('وقت التعديل', default=timezone.now)

    class Meta:
        verbose_name = 'علامة معدّلة على المنصة'
        verbose_name_plural = 'علامات معدّلة على المنصة'
        constraints = [models.UniqueConstraint(
            fields=['student', 'school_year', 'semester', 'subject', 'exam_type', 'exam_name'], name='unique_mark_edit')]

    def __str__(self):
        return f'{self.student} - {self.subject} - {self.exam_type}: {self.value}'
