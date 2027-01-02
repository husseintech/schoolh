"""جداول الامتحانات الإلكترونية: الامتحان، أسئلته، ومحاولة كل طالب."""
from datetime import timedelta
from secrets import token_hex

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class OnlineExam(models.Model):
    title = models.CharField('اسم الامتحان', max_length=200)
    subject = models.ForeignKey('school.Subject', on_delete=models.PROTECT, related_name='online_exams', verbose_name='المادة')
    teacher = models.ForeignKey('school.Teacher', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='online_exams', verbose_name='المعلم')
    classes = models.ManyToManyField('school.Class', related_name='online_exams', verbose_name='الصفوف والشعب')
    instructions = models.TextField('تعليمات للطلاب', blank=True)
    opens_at = models.DateTimeField('يبدأ الدخول', db_index=True)
    closes_at = models.DateTimeField('آخر موعد للدخول')
    is_published = models.BooleanField('منشور للطلاب', default=False)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'امتحان إلكتروني'
        verbose_name_plural = 'الامتحانات الإلكترونية'
        ordering = ['-opens_at', '-id']

    def __str__(self):
        return self.title

    @property
    def state(self):
        now = timezone.now()
        if not self.is_published:
            return 'draft'
        if now < self.opens_at:
            return 'soon'
        return 'open' if now <= self.closes_at else 'closed'


class OnlineExamQuestion(models.Model):
    TYPES = [('choice', 'ضع دائرة'), ('truefalse', 'صح أو خطأ'), ('match', 'توصيل'), ('term', 'اختيار المصطلح')]
    exam = models.ForeignKey(OnlineExam, on_delete=models.CASCADE, related_name='questions')
    order = models.PositiveSmallIntegerField('الترتيب')
    kind = models.CharField('النوع', max_length=12, choices=TYPES)
    text = models.TextField('نص السؤال', blank=True)
    # choice / term: قائمة نصوص. match: قائمة أزواج [يمين، يسار] والزوج نفسه هو الإجابة الصحيحة.
    options = models.JSONField('الخيارات', default=list, blank=True)
    correct = models.PositiveSmallIntegerField('رقم الإجابة الصحيحة', null=True, blank=True)
    points = models.DecimalField('العلامة', max_digits=6, decimal_places=2, default=1)
    seconds = models.PositiveIntegerField('وقت السؤال بالثواني', default=60)

    class Meta:
        verbose_name = 'سؤال امتحان إلكتروني'
        verbose_name_plural = 'أسئلة الامتحانات الإلكترونية'
        ordering = ['order', 'id']

    def __str__(self):
        return f'{self.exam} - س{self.order}'


class OnlineExamAttempt(models.Model):
    exam = models.ForeignKey(OnlineExam, on_delete=models.CASCADE, related_name='attempts')
    student = models.ForeignKey('school.Student', on_delete=models.CASCADE, related_name='online_exam_attempts')
    seed = models.CharField(max_length=32, default=token_hex, editable=False)   # لخلط عمود التوصيل؛ لا يُرسل للطالب
    position = models.PositiveSmallIntegerField('السؤال الحالي', default=0)
    question_started_at = models.DateTimeField(null=True, blank=True)
    # {رقم السؤال: {"v": الإجابة، "p": العلامة، "s": answered|timeout|skipped}}؛ الحالة تغيب ما دام السؤال مفتوحاً
    answers = models.JSONField('الإجابات', default=dict, blank=True)
    score = models.DecimalField('العلامة', max_digits=7, decimal_places=2, default=0)
    started_at = models.DateTimeField('بدأ', default=timezone.now)
    finished_at = models.DateTimeField('أنهى', null=True, blank=True)

    class Meta:
        verbose_name = 'محاولة امتحان إلكتروني'
        verbose_name_plural = 'محاولات الامتحانات الإلكترونية'
        constraints = [models.UniqueConstraint(fields=['exam', 'student'], name='unique_online_exam_attempt')]

    def __str__(self):
        return f'{self.student} - {self.exam}'


def final_deadline(exam, questions):
    """بعد هذا الوقت تُغلق أي محاولة لم تكتمل، وتُحسب الأسئلة الباقية صفراً."""
    return exam.closes_at + timedelta(seconds=sum(q.seconds for q in questions) + 300)
