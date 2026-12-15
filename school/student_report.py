"""تقرير طباعة شامل لبيانات الطلاب (للمدير، وللمعلم صفوفه فقط). لا يغير شيئاً."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import redirect, render
from django.utils import timezone

from .models import Class, SchoolInfo, Student, Teacher


@login_required
def student_report(request):
    role = request.user.profile.role
    if role not in ('admin', 'teacher'):
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    from .views import sort_students
    students = Student.objects.select_related('student_class', 'user').annotate(
        absence_days=Count('absences', distinct=True), notes_count=Count('notes', distinct=True),
        warnings_count=Count('warnings', distinct=True), lateness_count=Count('lateness', distinct=True),
    )
    if role == 'teacher':
        try:
            students = students.filter(student_class__in=request.user.teacher_profile.classes.all())
        except Teacher.DoesNotExist:
            students = students.none()
    class_id = request.GET.get('class', '')
    if class_id.isdigit():
        students = students.filter(student_class_id=int(class_id))
    show_passwords = role == 'admin' and request.GET.get('passwords') == '1'
    groups = {}
    for student in sort_students(students):
        groups.setdefault(student.student_class, []).append(student)
    ordered = sorted(groups.items(), key=lambda item: (item[0] is None, item[0].name if item[0] else ''))
    sections = [{'class': cls, 'students': rows} for cls, rows in ordered]
    return render(request, 'school/student_report.html', {
        'info': SchoolInfo.objects.first(), 'sections': sections, 'total': sum(len(s['students']) for s in sections),
        'show_passwords': show_passwords, 'is_admin': role == 'admin', 'today': timezone.localdate(),
        'classes': Class.objects.all().order_by('name') if role == 'admin' else Class.objects.none(),
        'selected_class': class_id,
    })
