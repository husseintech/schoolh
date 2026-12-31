"""نظام شهادات التقدير: ترشيح المعلم ← قائمة اعتماد المدير ← إصدار وطباعة حسب المرحلة.

- المعلم (مربي الصف) يرشّح طلاب صفه لنوع تقدير أو أكثر في الفصل الحالي مع سبب اختياري.
- تظهر الترشيحات «بانتظار الاعتماد» في صفحة شهادات التقدير عند المدير، فيعتمدها أو يرفضها.
- لا تُطبع إلا الشهادات المعتمدة، ويُختار تصميمها تلقائياً: الصفوف 1-4 (تصميم الصغار) و5-6 (التصميم الرسمي).
- الشهادة الصادرة أرشيف دائم: لا تُحذف عند تعديل الترشيحات أو حذفها.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import DatabaseError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin

from .arabic_sort import arabic_sort_key
from .models import (
    GRADE_LEVEL_CHOICES, NOMINATION_CATEGORY_CHOICES, TERM_CHOICES, Certificate, Class, Nomination, Notification,
    SchoolInfo, Student, certificate_stage, current_academic_year, current_term, has_perm,
)

CATEGORY_LABELS = dict(NOMINATION_CATEGORY_CHOICES)
CATEGORY_KEYS = [k for k, _ in NOMINATION_CATEGORY_CHOICES]
TERM_LABELS = dict(TERM_CHOICES)

# عبارات التكريم الافتراضية لكل نوع ومرحلة (تظهر إن لم يكتب المعلم سبباً)
DEFAULT_REASONS = {
    'junior': {
        'excellence': 'لأنك نجمٌ لامعٌ في دروسك، تجتهد وتتفوّق كل يوم.',
        'behavior': 'لأخلاقك الجميلة وسلوكك المثالي مع زملائك ومعلميك.',
        'attendance': 'لحرصك على الحضور في موعدك كل يوم دون غياب.',
        'creativity': 'لنشاطك وإبداعك وتقدّمك الرائع في التعلّم.',
    },
    'senior': {
        'excellence': 'تقديراً لتفوّقه الدراسي وتميّزه في التحصيل العلمي، متمنين له دوام التوفيق والنجاح.',
        'behavior': 'تقديراً لسلوكه المثالي وأخلاقه الحميدة والتزامه بالنظام المدرسي، متمنين له دوام التميّز.',
        'attendance': 'تقديراً لمواظبته وانتظامه في الدوام المدرسي وحرصه على الوقت، متمنين له دوام التوفيق.',
        'creativity': 'تقديراً لتحسّنه الملحوظ ونشاطه وإبداعه في الأنشطة المدرسية، متمنين له مزيداً من التقدّم.',
    },
}

# عناوين الشهادة حسب النوع والمرحلة
TITLES = {
    'junior': {
        'excellence': 'نجم التفوّق',
        'behavior': 'نجم الأخلاق',
        'attendance': 'نجم المواظبة',
        'creativity': 'نجم الإبداع',
    },
    'senior': {
        'excellence': 'شهادة تفوّق',
        'behavior': 'شهادة سلوك مثالي',
        'attendance': 'شهادة مواظبة وانتظام',
        'creativity': 'شهادة تميّز وإبداع',
    },
}

# تصاميم الشهادات لكل مرحلة: (المفتاح، الاسم، صورة الخلفية، صنف التنسيق CSS).
# تصاميم Canva: ضع صورة PNG (A4 أفقي 3508×2480) في المسار المذكور لتظهر تلقائياً كخيار إضافي.
FRAMES = '/static/school/img/certificate-frames/'
CERTIFICATE_THEMES = {
    'junior': [
        ('rainbow', 'قوس قزح والنجوم', FRAMES + 'frame_junior_stars.svg', 'jt-rainbow'),
        ('space', 'رحلة الفضاء', FRAMES + 'frame_junior_space.svg', 'jt-space'),
        ('garden', 'حديقة التميّز', FRAMES + 'frame_junior_garden.svg', 'jt-garden'),
        ('champion', 'منصة الأبطال', FRAMES + 'frame_junior_champion.svg', 'jt-champion'),
        ('canva_junior', 'تصميم Canva للصغار', FRAMES + 'canva_junior.png', 'jt-rainbow'),
    ],
    'senior': [
        ('heritage', 'تراثي أخضر وذهبي', FRAMES + 'frame_heritage_green_gold.svg', 'st-heritage'),
        ('navy', 'ملكي كحلي بنجمة ثمانية', FRAMES + 'frame_royal_navy_khatam.svg', 'st-navy'),
        ('modern', 'عصري بشريط زخرفي', FRAMES + 'frame_modern_teal.svg', 'st-modern'),
        ('maroon', 'عنابي فاخر', FRAMES + 'frame_maroon_gold.svg', 'st-maroon'),
        ('canva_senior', 'تصميم Canva الرسمي', FRAMES + 'canva_senior.png', 'st-heritage'),
    ],
}


def _available_backgrounds():
    """يستبعد خيارات Canva إن لم تُرفع صورها بعد إلى static."""
    from django.contrib.staticfiles import finders
    result = {}
    for stage, items in CERTIFICATE_THEMES.items():
        result[stage] = []
        for key, label, url, css in items:
            if key.startswith('canva_') and not finders.find(url.replace('/static/', '', 1)):
                continue
            result[stage].append({'key': key, 'label': label, 'url': url, 'css': css})
    return result


def _is_admin(user):
    return user.profile.role == 'admin'


def _notify_admins(title, message, link):
    for user in User.objects.filter(profile__role='admin', is_active=True):
        Notification.objects.create(user=user, title=title, message=message, link=link)


# ─── ترشيح المعلم (مربي الصف) ────────────────────────────────────────────────

@login_required
def guardian_students(request):
    from .views import sort_students
    is_admin = _is_admin(request.user)
    if not is_admin and request.user.profile.role not in ('teacher', 'vice_principal', 'secretary'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    teacher = getattr(request.user, 'teacher_profile', None)
    if is_admin:
        classes = Class.objects.all().order_by('name')
        class_id = request.POST.get('class_id') or request.GET.get('class_id', '')
        guardian_class = Class.objects.filter(id=class_id).first() if class_id else classes.first()
        if not guardian_class:
            messages.error(request, 'لا توجد صفوف دراسية بعد')
            return redirect('dashboard')
    else:
        classes = []
        guardian_class = getattr(teacher, 'guardian_class', None) if teacher else None
        if not guardian_class:
            messages.error(request, 'لم يتم تخصيص صف لك كمربي صف بعد')
            return redirect('dashboard')

    year = current_academic_year()
    term = request.POST.get('term') or request.GET.get('term') or current_term()
    if term not in TERM_LABELS:
        term = current_term()

    students = sort_students(Student.objects.filter(student_class=guardian_class))
    existing = list(Nomination.objects.filter(student_class=guardian_class, academic_year=year, term=term)
                    .select_related('certificate'))
    can_nominate = has_perm(request.user, 'nominations', 'add') or is_admin

    if request.method == 'POST':
        if not can_nominate:
            messages.error(request, 'ليس لديك صلاحية الترشيح')
        else:
            created, removed, kept_locked = _save_class_nominations(
                request, guardian_class, students, existing, year, term, is_admin)
            parts = []
            if created:
                parts.append(f'أُضيف {created} ترشيح')
            if removed:
                parts.append(f'أُلغي {removed} ترشيح')
            messages.success(request, ('تم الحفظ: ' + '، '.join(parts)) if parts else 'تم حفظ الترشيحات')
            if kept_locked:
                messages.info(request, f'{kept_locked} ترشيح سبق اعتماده أو إصدار شهادته فلم يُلغَ (يمكن للإدارة فقط تعديله).')
            if created and not is_admin:
                guardian_name = teacher.full_name if teacher else request.user.get_full_name() or request.user.username
                _notify_admins(
                    'ترشيحات جديدة لشهادات التقدير',
                    f'رشّح {guardian_name} عدد {created} من طلاب الصف {guardian_class.name} — بانتظار اعتمادك.',
                    reverse('certificates_manage') + '?status=pending',
                )
        url = reverse('guardian_students') + f'?term={term}'
        if is_admin:
            url += f'&class_id={guardian_class.id}'
        return redirect(url)

    by_student = {}
    for n in existing:
        by_student.setdefault(n.student_id, {})[n.category] = n
    rows = []
    for s in students:
        noms = by_student.get(s.id, {})
        reason = next((n.reason for n in noms.values() if n.reason), '')
        rows.append({
            'student': s,
            'reason': reason,
            'cells': [{
                'key': key,
                'label': CATEGORY_LABELS[key],
                'nomination': noms.get(key),
                'locked': bool(noms.get(key) and (noms[key].status != 'pending' or _has_certificate(noms[key]))),
            } for key in CATEGORY_KEYS],
        })
    return render(request, 'school/guardian_students.html', {
        'rows': rows,
        'students': students,
        'guardian_class': guardian_class,
        'classes': classes,
        'is_admin': is_admin,
        'can_nominate': can_nominate,
        'categories': NOMINATION_CATEGORY_CHOICES,
        'terms': TERM_CHOICES,
        'term': term,
        'year': year,
        'counts': {
            'pending': sum(1 for n in existing if n.status == 'pending'),
            'approved': sum(1 for n in existing if n.status == 'approved'),
            'rejected': sum(1 for n in existing if n.status == 'rejected'),
        },
    })


def _has_certificate(nomination):
    try:
        return nomination.certificate is not None
    except Certificate.DoesNotExist:
        return False


@transaction.atomic
def _save_class_nominations(request, guardian_class, students, existing, year, term, is_admin):
    """يحفظ اختيارات المعلم دون حذف أي ترشيح معتمد أو شهادة صادرة (إصلاح الحذف المتسلسل القديم)."""
    valid_ids = {s.id for s in students}
    wanted = {}
    for sid in valid_ids:
        cats = [c for c in request.POST.getlist(f'nom_{sid}') if c in CATEGORY_LABELS]
        if cats:
            wanted[sid] = (set(cats), request.POST.get(f'reason_{sid}', '').strip()[:300])
    current = {(n.student_id, n.category): n for n in existing}
    created = removed = kept_locked = 0
    now = timezone.now()

    for (sid, cat), n in current.items():
        still_wanted = sid in wanted and cat in wanted[sid][0]
        locked = n.status != 'pending' or _has_certificate(n)
        if not still_wanted:
            if locked and not is_admin:
                kept_locked += 1
            elif locked and is_admin and _has_certificate(n):
                kept_locked += 1  # الشهادة الصادرة لا تُلغى من هنا
            else:
                n.delete()
                removed += 1
        elif not locked:
            reason = wanted[sid][1]
            if n.reason != reason:
                n.reason = reason
                n.save(update_fields=['reason'])

    for sid, (cats, reason) in wanted.items():
        for cat in cats:
            if (sid, cat) in current:
                continue
            Nomination.objects.create(
                student_id=sid, student_class=guardian_class, nominated_by=request.user,
                category=cat, reason=reason, academic_year=year, term=term,
                status='approved' if is_admin else 'pending',
                reviewed_by=request.user if is_admin else None,
                reviewed_at=now if is_admin else None,
            )
            created += 1
    return created, removed, kept_locked


# ─── قائمة المدير: اعتماد وإصدار ─────────────────────────────────────────────

def _filters(request, source=None):
    source = source or request.GET
    f = {
        'year': source.get('year') or current_academic_year(),
        'term': source.get('term', current_term()),
        'class_id': source.get('class_id', ''),
        'category': source.get('category', ''),
        'status': source.get('status', ''),
        'stage': source.get('stage', ''),
    }
    if f['term'] not in ('', '1', '2'):
        f['term'] = current_term()
    return f


def _filtered_nominations(f):
    qs = Nomination.objects.select_related('student', 'student_class__guardian', 'nominated_by', 'reviewed_by')
    if f['year']:
        qs = qs.filter(academic_year=f['year'])
    if f['term']:
        qs = qs.filter(term=f['term'])
    if f['class_id']:
        qs = qs.filter(student_class_id=f['class_id'])
    if f['category'] in CATEGORY_LABELS:
        qs = qs.filter(category=f['category'])
    if f['status'] in ('pending', 'approved', 'rejected'):
        qs = qs.filter(status=f['status'])
    items = list(qs)
    if f['stage'] in ('junior', 'senior'):
        items = [n for n in items if certificate_stage(n.student_class.effective_grade_level) == f['stage']]
    items.sort(key=lambda n: (arabic_sort_key(n.student_class.name), arabic_sort_key(n.student.full_name), n.category))
    return items


def _filter_querystring(f, **extra):
    from urllib.parse import urlencode
    data = {k: v for k, v in f.items() if v}
    data.update({k: v for k, v in extra.items() if v})
    return urlencode(data)


def issue_certificates(nominations, user):
    """يصدر شهادات للترشيحات المعتمدة فقط (لا يكرر شهادة صادرة)."""
    info = SchoolInfo.objects.first()
    count = 0
    for n in nominations:
        if n.status != 'approved' or Certificate.objects.filter(nomination=n).exists():
            continue
        level = n.student_class.effective_grade_level
        Certificate.objects.create(
            nomination=n,
            student_name=n.student.full_name,
            class_name=n.student_class.name,
            guardian_name=n.student_class.guardian.full_name if n.student_class.guardian else '',
            principal_name=info.principal_name if info else '',
            cert_year=n.academic_year or current_academic_year(),
            category=n.category,
            reason=n.reason,
            term=n.term,
            grade_level=level,
            issued_by=user,
        )
        count += 1
    return count


@login_required
def certificates_manage(request):
    if not has_perm(request.user, 'certificates', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    can_review = has_perm(request.user, 'certificates', 'add')
    can_delete = has_perm(request.user, 'certificates', 'delete')

    if request.method == 'POST':
        f = _filters(request, request.POST)
        action = request.POST.get('action', '')
        ids = [i for i in request.POST.getlist('nomination_ids') if i.isdigit()]
        now = timezone.now()
        if action in ('approve', 'reject') and can_review:
            target = Nomination.objects.filter(id__in=ids)
            if request.POST.get('scope') == 'all_pending':
                target = Nomination.objects.filter(id__in=[n.id for n in _filtered_nominations(f) if n.status == 'pending'])
            # لا يُرفض ترشيح صدرت شهادته
            if action == 'reject':
                target = target.filter(certificate__isnull=True)
            count = target.update(status='approved' if action == 'approve' else 'rejected', reviewed_by=request.user, reviewed_at=now)
            messages.success(request, f'تم {"اعتماد" if action == "approve" else "رفض"} {count} ترشيح')
        elif action == 'reset' and can_review:
            count = Nomination.objects.filter(id__in=ids, certificate__isnull=True).update(status='pending', reviewed_by=None, reviewed_at=None)
            messages.success(request, f'أُعيد {count} ترشيح إلى قائمة الانتظار')
        elif action == 'add' and can_review:
            student = Student.objects.filter(id=request.POST.get('student_id') or 0).select_related('student_class').first()
            category = request.POST.get('category', 'excellence')
            term = request.POST.get('term') or current_term()
            if not student or not student.student_class:
                messages.error(request, 'الرجاء اختيار طالب له صف')
            elif category not in CATEGORY_LABELS:
                messages.error(request, 'نوع التقدير غير صحيح')
            else:
                _, created = Nomination.objects.get_or_create(
                    student=student, category=category, academic_year=current_academic_year(), term=term,
                    defaults={
                        'student_class': student.student_class, 'nominated_by': request.user,
                        'reason': request.POST.get('reason', '').strip()[:300],
                        'status': 'approved', 'reviewed_by': request.user, 'reviewed_at': now,
                    })
                messages.success(request, 'تمت إضافة الطالب واعتماده') if created else messages.error(request, 'هذا الطالب مرشح مسبقاً لنفس النوع في هذا الفصل')
        elif action == 'set_grades' and can_review:
            changed = 0
            for cls in Class.objects.all():
                raw = request.POST.get(f'grade_{cls.id}')
                if raw is None:
                    continue
                value = int(raw) if raw.isdigit() and 1 <= int(raw) <= 10 else None
                if cls.grade_level != value:
                    cls.grade_level = value
                    cls.save(update_fields=['grade_level'])
                    changed += 1
            messages.success(request, f'تم تحديث مستوى {changed} صف')
        elif action == 'delete' and can_delete:
            Nomination.objects.filter(id__in=ids).delete()  # الشهادة الصادرة تبقى في الأرشيف (SET_NULL)
            messages.success(request, 'تم حذف الترشيح (الشهادات الصادرة محفوظة في الأرشيف)')
        elif action == 'delete_all' and can_delete:
            # حذف جميع الترشيحات المعروضة ضمن التصفية الحالية (الشهادات الصادرة تبقى في الأرشيف)
            ids_all = [n.id for n in _filtered_nominations(f)]
            Nomination.objects.filter(id__in=ids_all).delete()
            messages.success(request, f'تم حذف {len(ids_all)} ترشيح (الشهادات الصادرة محفوظة في الأرشيف)')
        elif action == 'issue' and can_review:
            count = issue_certificates([n for n in _filtered_nominations(f) if n.status == 'approved'], request.user)
            messages.success(request, f'تم إصدار {count} شهادة')
        else:
            messages.error(request, 'ليس لديك صلاحية لهذا الإجراء')
        return redirect(reverse('certificates_manage') + '?' + _filter_querystring(f))

    f = _filters(request)
    nominations = _filtered_nominations(f)
    issued_ids = set(Certificate.objects.filter(nomination__in=[n.id for n in nominations]).values_list('nomination_id', flat=True))
    for n in nominations:
        n.has_cert = n.id in issued_ids
        n.stage = certificate_stage(n.student_class.effective_grade_level)

    year_filter = {'academic_year': f['year']}
    if f['term']:
        year_filter['term'] = f['term']
    nominated_class_ids = set(Nomination.objects.filter(**year_filter).values_list('student_class_id', flat=True))
    classes = list(Class.objects.select_related('guardian').order_by('name'))
    years = sorted(set(Nomination.objects.values_list('academic_year', flat=True)) | {current_academic_year()}, reverse=True)
    from .views import sort_students_class_first
    return render(request, 'school/certificates_manage.html', {
        'nominations': nominations,
        'pending': [n for n in nominations if n.status == 'pending'],
        'stats': {
            'pending': sum(1 for n in nominations if n.status == 'pending'),
            'approved': sum(1 for n in nominations if n.status == 'approved'),
            'issued': len(issued_ids),
            'rejected': sum(1 for n in nominations if n.status == 'rejected'),
            'junior': sum(1 for n in nominations if n.stage == 'junior' and n.status == 'approved'),
            'senior': sum(1 for n in nominations if n.stage == 'senior' and n.status == 'approved'),
        },
        'classes': classes,
        'classes_without': [c for c in classes if c.id not in nominated_class_ids],
        'grade_choices': GRADE_LEVEL_CHOICES,
        'students': sort_students_class_first(Student.objects.all().select_related('student_class')),
        'categories': NOMINATION_CATEGORY_CHOICES,
        'terms': TERM_CHOICES,
        'years': years,
        'f': f,
        'qs': _filter_querystring(f),
        'can_review': can_review,
        'can_delete': can_delete,
        'current_term': current_term(),
    })


# ─── شهادة الطالب في حسابه ───────────────────────────────────────────────────

# كلمة التهنئة التي يقرؤها الطالب فوق شهادته
CONGRATS = {
    'excellence': 'تفوّقك ثمرة تعبك واجتهادك، ونحن نفخر بك اليوم كما يفخر بك أهلك. واصل التقدّم، فأمامك نجاحات أكبر.',
    'behavior': 'أخلاقك الطيبة زيّنت مدرستنا قبل أن تزيّن شهادتك. ابقَ كما أنت، قدوةً حسنة لزملائك.',
    'attendance': 'حضورك المنتظم يدل على جدّك واحترامك للوقت، وهذه أولى خطوات النجاح. استمر على هذا الالتزام.',
    'creativity': 'نشاطك وإبداعك أسعدا معلميك ولفتا أنظارهم. استمر، فأفكارك تستحق أن تراها المدرسة كلها.',
}

AWARDS = {
    'excellence': 'التفوّق الدراسي', 'behavior': 'السلوك المثالي',
    'attendance': 'المواظبة والانتظام', 'creativity': 'التحسّن والنشاط والإبداع',
}


def _student_certificates(student):
    """الشهادات الصادرة للطالب نفسه في العام الحالي عن ترشيح معتمد، الأحدث أولاً."""
    return Certificate.objects.filter(
        nomination__student=student, nomination__status='approved', cert_year=current_academic_year(),
    ).order_by('-created_at', '-pk')


def student_popup(student):
    """بيانات نافذة التهنئة في لوحة الطالب، أو None. لا يجوز أن يعطّل أي خطأ هنا فتح الصفحة."""
    try:
        with transaction.atomic():
            certs = list(_student_certificates(student))
    except DatabaseError:
        return None
    if not certs:
        return None
    return {
        'first_name': (student.full_name.split() or [''])[0],
        # يتغير المفتاح مع كل شهادة جديدة فتظهر النافذة من جديد
        'key': f'{student.pk}:{max(c.pk for c in certs)}',
        'principal': certs[0].principal_name,
        'items': [{**_cert_context(c), 'award': AWARDS.get(c.category, CATEGORY_LABELS.get(c.category, '')),
                   'congrats': CONGRATS.get(c.category, CONGRATS['excellence'])} for c in certs],
    }


@login_required
@xframe_options_sameorigin
def my_certificate(request, certificate_id):
    """شهادة الطالب نفسه بتصميمها الأصلي، تُعرض داخل نافذة التهنئة."""
    student = getattr(request.user, 'student_profile', None)
    cert = get_object_or_404(_student_certificates(student) if student else Certificate.objects.none(), pk=certificate_id)
    return render(request, 'school/my_certificate.html', {
        'it': _cert_context(cert), 'info': SchoolInfo.objects.first(), 'backgrounds': _available_backgrounds(),
    })


# ─── الطباعة ──────────────────────────────────────────────────────────────────

def _cert_context(cert):
    stage = cert.stage
    return {
        'cert': cert,
        'stage': stage,
        'title': TITLES[stage].get(cert.category, 'شهادة تقدير'),
        'category_label': CATEGORY_LABELS.get(cert.category, ''),
        'term_label': TERM_LABELS.get(cert.term, ''),
        'reason': cert.reason or DEFAULT_REASONS[stage].get(cert.category, ''),
    }


def _render_certificates(request, certs, back_url):
    info = SchoolInfo.objects.first()
    items = [_cert_context(c) for c in certs]
    return render(request, 'school/certificates_render.html', {
        'items': items,
        'info': info,
        'backgrounds': _available_backgrounds(),
        'stages_present': sorted({i['stage'] for i in items}),
        'back_url': back_url,
    })


@login_required
def certificate_print(request, nomination_id):
    if not has_perm(request.user, 'certificates', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    nomination = get_object_or_404(Nomination.objects.select_related('student', 'student_class__guardian'), id=nomination_id)
    if nomination.status != 'approved':
        messages.error(request, 'لا يمكن طباعة شهادة قبل اعتماد الترشيح')
        return redirect('certificates_manage')
    issue_certificates([nomination], request.user)
    cert = Certificate.objects.get(nomination=nomination)
    return _render_certificates(request, [cert], reverse('certificates_manage'))


@login_required
def certificates_print_all(request):
    if not has_perm(request.user, 'certificates', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    f = _filters(request)
    f['status'] = 'approved'
    nominations = _filtered_nominations(f)
    if has_perm(request.user, 'certificates', 'add'):
        issue_certificates(nominations, request.user)
    certs = list(Certificate.objects.filter(nomination__in=[n.id for n in nominations]).select_related('nomination'))
    order = {n.id: i for i, n in enumerate(nominations)}
    certs.sort(key=lambda c: order.get(c.nomination_id, 0))
    if not certs:
        messages.error(request, 'لا توجد شهادات معتمدة للطباعة ضمن هذا التصفية')
        return redirect(reverse('certificates_manage') + '?' + _filter_querystring(f))
    return _render_certificates(request, certs, reverse('certificates_manage') + '?' + _filter_querystring(f))


@login_required
def certificates_export(request):
    if not has_perm(request.user, 'certificates', 'view'):
        messages.error(request, 'ليس لديك صلاحية')
        return redirect('dashboard')
    import openpyxl
    f = _filters(request)
    info = SchoolInfo.objects.first()
    principal = info.principal_name if info else ''
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'المتفوقون'
    ws.sheet_view.rightToLeft = True
    headers = ['اسم الطالب', 'الصف', 'نوع التقدير', 'السبب', 'الفصل', 'العام الدراسي', 'الحالة',
               'اسم مدير المدرسة', 'اسم مربي الصف']
    ws.append(headers)
    for col in range(1, len(headers) + 1):
        ws.cell(row=1, column=col).font = openpyxl.styles.Font(bold=True)
    for n in _filtered_nominations(f):
        ws.append([
            n.student.full_name, n.student_class.name, n.get_category_display(), n.reason,
            n.get_term_display(), n.academic_year, n.get_status_display(), principal,
            n.student_class.guardian.full_name if n.student_class.guardian else '',
        ])
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename=certificates.xlsx'
    wb.save(response)
    return response
