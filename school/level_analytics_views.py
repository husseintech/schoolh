"""تحليلات مستويات الطلاب: نسب وأعداد المستويات لكل صف ومادة وشهر، مع تحليل اختياري بالذكاء الاصطناعي.

القراءة فقط — لا تعدّل هذه الصفحة أي بيانات.
- المدير يرى كل الصفوف والمواد.
- المعلم يرى صفوفه وموادّه فقط.
- لا تُرسل أسماء الطلاب إلى مزود الذكاء الاصطناعي؛ تُرسل الإحصاءات المجمعة فقط.
"""
import hashlib
import json
import logging
from collections import defaultdict

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Class, SchoolInfo, Student, StudentLevel, Subject, Teacher
from .arabic_sort import arabic_sort_key

logger = logging.getLogger(__name__)

LEVEL_KEYS = [key for key, _ in StudentLevel.LEVEL_CHOICES]
LEVEL_LABELS = dict(StudentLevel.LEVEL_CHOICES)
LEVEL_SCORES = {'excellent': 5, 'very_good': 4, 'good': 3, 'acceptable': 2, 'weak': 1}
LEVEL_COLORS = {
    'excellent': '#198754',
    'very_good': '#0dcaf0',
    'good': '#0d6efd',
    'acceptable': '#ffc107',
    'weak': '#dc3545',
}


def _parse_month(value):
    from .views import _parse_assessment_month
    return _parse_assessment_month(value)


def _scope(request):
    """Return (classes, subjects, base_queryset) for the signed-in user, or None if not allowed."""
    role = getattr(getattr(request.user, 'profile', None), 'role', None)
    if role == 'admin':
        classes = Class.objects.all()
        subjects = Subject.objects.all()
        qs = StudentLevel.objects.all()
    elif role == 'teacher':
        try:
            teacher = request.user.teacher_profile
        except Teacher.DoesNotExist:
            return None
        classes = teacher.classes.all()
        subjects = teacher.subjects.all()
        qs = StudentLevel.objects.filter(
            student__student_class__in=classes, subject__in=subjects
        )
    else:
        return None
    classes = sorted(classes, key=lambda c: arabic_sort_key(c.name))
    subjects = sorted(subjects, key=lambda s: arabic_sort_key(s.name))
    return classes, subjects, qs


def _filters(request, classes, subjects):
    source = request.POST if request.method == 'POST' else request.GET
    class_ids = {c.id for c in classes}
    subject_ids = {s.id for s in subjects}
    class_id = source.get('class_id', '').strip()
    subject_id = source.get('subject_id', '').strip()
    month_value = source.get('month', '').strip()
    class_id = int(class_id) if class_id.isdigit() and int(class_id) in class_ids else None
    subject_id = int(subject_id) if subject_id.isdigit() and int(subject_id) in subject_ids else None
    month = _parse_month(month_value) if month_value else None
    return class_id, subject_id, month, (month.strftime('%Y-%m') if month else '')


def _latest_records(qs):
    """One record per (student, subject, month): the most recent entry wins, like the entry screen."""
    rows = qs.select_related('student', 'student__student_class', 'subject').order_by(
        'student_id', 'subject_id', 'assessment_month', '-created_at', '-id'
    )
    seen = set()
    result = []
    for row in rows:
        key = (row.student_id, row.subject_id, row.assessment_month)
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def _empty_counts():
    return {key: 0 for key in LEVEL_KEYS}


def _summarize(counts):
    total = sum(counts.values())
    pct = {k: (round(v * 100 / total, 1) if total else 0) for k, v in counts.items()}
    score = sum(LEVEL_SCORES[k] * v for k, v in counts.items())
    index = round(((score / total) - 1) * 25, 1) if total else 0  # 0..100
    return {
        'counts': counts,
        'pct': pct,
        'total': total,
        'strong_pct': round(pct['excellent'] + pct['very_good'], 1),
        'weak_pct': round(pct['weak'], 1),
        'low_pct': round(pct['weak'] + pct['acceptable'], 1),
        'index': index,
    }


def _build_analytics(records, trend_records):
    overall = _empty_counts()
    by_class = defaultdict(_empty_counts)
    by_subject = defaultdict(_empty_counts)
    matrix = defaultdict(_empty_counts)
    student_rows = {}

    for r in records:
        class_name = r.student.student_class.name if r.student.student_class else 'بدون صف'
        subject_name = r.subject.name if r.subject else 'بدون مادة'
        overall[r.level] += 1
        by_class[class_name][r.level] += 1
        by_subject[subject_name][r.level] += 1
        matrix[(class_name, subject_name)][r.level] += 1
        if r.level in ('weak', 'acceptable'):
            entry = student_rows.setdefault(r.student_id, {
                'name': r.student.full_name,
                'class_name': class_name,
                'weak': set(),
                'acceptable': set(),
            })
            entry[r.level].add(subject_name)

    class_names = sorted(by_class, key=arabic_sort_key)
    subject_names = sorted(by_subject, key=arabic_sort_key)
    class_stats = [{'name': n, **_summarize(by_class[n])} for n in class_names]
    subject_stats = [{'name': n, **_summarize(by_subject[n])} for n in subject_names]

    heatmap = []
    for cname in class_names:
        cells = []
        for sname in subject_names:
            counts = matrix.get((cname, sname))
            cells.append(_summarize(counts) if counts else None)
        heatmap.append({'name': cname, 'cells': cells})

    monthly = defaultdict(_empty_counts)
    for r in trend_records:
        monthly[r.assessment_month.strftime('%Y-%m')][r.level] += 1
    trend = [{'month': m, **_summarize(monthly[m])} for m in sorted(monthly)]

    followup = []
    for entry in student_rows.values():
        if not entry['weak'] and len(entry['acceptable']) < 2:
            continue  # one "acceptable" alone is not a follow-up case
        followup.append({
            'name': entry['name'],
            'class_name': entry['class_name'],
            'weak': sorted(entry['weak'], key=arabic_sort_key),
            'acceptable': sorted(entry['acceptable'], key=arabic_sort_key),
            'weight': len(entry['weak']) * 2 + len(entry['acceptable']),
        })
    followup.sort(key=lambda x: (-x['weight'], arabic_sort_key(x['class_name']), arabic_sort_key(x['name'])))

    return {
        'overall': _summarize(overall),
        'classes': class_stats,
        'subjects': subject_stats,
        'subject_names': subject_names,
        'heatmap': heatmap,
        'trend': trend,
        'followup': followup,
    }


def _auto_insights(data):
    """ملاحظات تلقائية محسوبة بقواعد ثابتة (بدون ذكاء اصطناعي)."""
    notes = []
    overall = data['overall']
    if not overall['total']:
        return notes
    notes.append(('info', f"نسبة المتميزين (ممتاز + جيد جداً) على مستوى الاختيار: {overall['strong_pct']}%، "
                          f"ونسبة الضعيف: {overall['weak_pct']}%."))
    classes = [c for c in data['classes'] if c['total'] >= 3]
    if len(classes) >= 2:
        best = max(classes, key=lambda c: c['index'])
        worst = min(classes, key=lambda c: c['index'])
        notes.append(('success', f"أعلى صف في مؤشر الأداء: {best['name']} ({best['index']} من 100)."))
        if worst['name'] != best['name']:
            notes.append(('warning', f"أدنى صف في مؤشر الأداء: {worst['name']} ({worst['index']} من 100)، "
                                     f"والفارق عن الأعلى {round(best['index'] - worst['index'], 1)} نقطة."))
    for c in classes:
        if c['weak_pct'] >= 25:
            notes.append(('danger', f"الصف {c['name']}: نسبة الضعيف مرتفعة ({c['weak_pct']}%) وتحتاج خطة علاجية."))
    subjects = [s for s in data['subjects'] if s['total'] >= 3]
    if len(subjects) >= 2:
        hardest = min(subjects, key=lambda s: s['index'])
        notes.append(('warning', f"المادة الأقل أداءً: {hardest['name']} (مؤشر {hardest['index']})."))
    trend = data['trend']
    if len(trend) >= 2:
        diff = round(trend[-1]['index'] - trend[-2]['index'], 1)
        if diff > 0:
            notes.append(('success', f"تحسّن مؤشر الأداء {diff} نقطة بين {trend[-2]['month']} و{trend[-1]['month']}."))
        elif diff < 0:
            notes.append(('danger', f"تراجع مؤشر الأداء {abs(diff)} نقطة بين {trend[-2]['month']} و{trend[-1]['month']}."))
    if data['followup']:
        notes.append(('info', f"عدد الطلاب المقترحين للمتابعة: {len(data['followup'])} طالب."))
    return notes


def _collect(request):
    scope = _scope(request)
    if scope is None:
        return None
    classes, subjects, qs = scope
    class_id, subject_id, month, month_value = _filters(request, classes, subjects)
    if class_id:
        qs = qs.filter(student__student_class_id=class_id)
    if subject_id:
        qs = qs.filter(subject_id=subject_id)
    trend_records = _latest_records(qs)
    records = [r for r in trend_records if r.assessment_month == month] if month else trend_records
    data = _build_analytics(records, trend_records)
    return {
        'classes': classes,
        'subjects': subjects,
        'class_id': class_id,
        'subject_id': subject_id,
        'month': month,
        'month_value': month_value,
        'data': data,
    }


@login_required
def student_levels_analytics(request):
    ctx = _collect(request)
    if ctx is None:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    data = ctx['data']
    chart_payload = {
        'levels': [{'key': k, 'label': LEVEL_LABELS[k], 'color': LEVEL_COLORS[k]} for k in LEVEL_KEYS],
        'overall': data['overall'],
        'classes': data['classes'],
        'subjects': data['subjects'],
        'trend': data['trend'],
    }
    selected_class = next((c for c in ctx['classes'] if c.id == ctx['class_id']), None)
    selected_subject = next((s for s in ctx['subjects'] if s.id == ctx['subject_id']), None)
    return render(request, 'school/student_levels_analytics.html', {
        **ctx,
        'selected_class': selected_class,
        'selected_subject': selected_subject,
        'levels_meta': chart_payload['levels'],
        'chart_payload': chart_payload,
        'insights': _auto_insights(data),
        'followup_total': len(data['followup']),
        'followup': data['followup'][:60],
    })


REPORT_SECTIONS = {
    'pct': 'تقرير نسب المستويات لكل صف',
    'counts': 'تقرير أعداد المستويات لكل صف',
    'compare': 'تقرير مقارنة الصفوف وترتيبها',
    'subjects': 'تقرير تحليل المواد',
    'heat': 'تقرير خريطة الأداء: الصف × المادة',
    'trend': 'تقرير التطور الشهري',
    'followup': 'تقرير الطلاب المقترحين للمتابعة',
    'insights': 'تقرير الملاحظات التحليلية والتوصيات',
    'all': 'التقرير الشامل لتحليل مستويات الطلاب',
}


def _followup_groups(followup):
    """Follow-up cases grouped by class, keeping the priority order inside each class."""
    groups = defaultdict(list)
    for entry in followup:
        groups[entry['class_name']].append(entry)
    return [{'name': n, 'students': groups[n]} for n in sorted(groups, key=arabic_sort_key)]


@login_required
def student_levels_analytics_report(request):
    """تقرير رسمي قابل للطباعة لقسم واحد من التحليلات (أو لجميع الأقسام). قراءة فقط."""
    ctx = _collect(request)
    if ctx is None:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    section = request.GET.get('section', 'all')
    if section not in REPORT_SECTIONS:
        section = 'all'
    data = ctx['data']
    show = {key: section in (key, 'all') for key in REPORT_SECTIONS if key != 'all'}
    by_class_pages = request.GET.get('group') == 'class'
    teacher = None
    if getattr(request.user.profile, 'role', None) == 'teacher':
        teacher = request.user.teacher_profile
    return render(request, 'school/student_levels_analytics_report.html', {
        **ctx,
        'section': section,
        'title': REPORT_SECTIONS[section],
        'show': show,
        'selected_class': next((c for c in ctx['classes'] if c.id == ctx['class_id']), None),
        'selected_subject': next((s for s in ctx['subjects'] if s.id == ctx['subject_id']), None),
        'levels_meta': [{'key': k, 'label': LEVEL_LABELS[k], 'color': LEVEL_COLORS[k]} for k in LEVEL_KEYS],
        'ranked': sorted(data['classes'], key=lambda c: -c['index']),
        'by_class_pages': by_class_pages,
        'followup_groups': _followup_groups(data['followup']) if by_class_pages else [],
        'insights': _auto_insights(data),
        'landscape': section == 'heat',
        'info': SchoolInfo.objects.first(),
        'teacher': teacher,
        'today': timezone.localdate(),
    })


def _all_levels(records, with_students=False):
    """كل شهر على حدة ولكل صف: أعداد المستويات، ومعها اختيارياً مستوى كل طالب في كل مادة."""
    months = defaultdict(lambda: defaultdict(list))
    for r in records:
        class_name = r.student.student_class.name if r.student.student_class else 'بدون صف'
        months[r.assessment_month][class_name].append(r)

    def summarize(rows):
        counts = _empty_counts()
        for r in rows:
            counts[r.level] += 1
        return _summarize(counts)

    result = []
    for month in sorted(months):
        classes = []
        for class_name in sorted(months[month], key=arabic_sort_key):
            rows = months[month][class_name]
            entry = {'name': class_name, **summarize(rows)}
            if with_students:
                subjects, students = set(), {}
                for r in rows:
                    subject_name = r.subject.name if r.subject else 'بدون مادة'
                    subjects.add(subject_name)
                    student = students.setdefault(r.student_id, {'name': r.student.full_name, 'levels': {}})
                    student['levels'][subject_name] = (r.level, LEVEL_LABELS[r.level])
                entry['subjects'] = sorted(subjects, key=arabic_sort_key)
                entry['students'] = [
                    {'name': s['name'], 'cells': [s['levels'].get(n) for n in entry['subjects']]}
                    for s in sorted(students.values(), key=lambda s: arabic_sort_key(s['name']))
                ]
            classes.append(entry)
        result.append({
            'month': month,
            'classes': classes,
            'overall': summarize([r for rows in months[month].values() for r in rows]),
        })
    return result


@login_required
def student_levels_print_all(request):
    """طباعة جميع المستويات لجميع الصفوف وجميع الأشهر، بصرف النظر عن فلاتر الشاشة. قراءة فقط."""
    scope = _scope(request)
    if scope is None:
        messages.error(request, 'ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect('dashboard')
    _classes, _subjects, qs = scope
    records = _latest_records(qs)
    with_students = request.GET.get('detail') == 'students'
    teacher = None
    if request.user.profile.role == 'teacher':
        teacher = request.user.teacher_profile
    return render(request, 'school/student_levels_print_all.html', {
        'months': _all_levels(records, with_students),
        'overall': _build_analytics(records, records),
        'with_students': with_students,
        'levels_meta': [{'key': k, 'label': LEVEL_LABELS[k], 'color': LEVEL_COLORS[k]} for k in LEVEL_KEYS],
        'info': SchoolInfo.objects.first(),
        'teacher': teacher,
        'today': timezone.localdate(),
    })


def _ai_prompt(ctx):
    data = ctx['data']
    def compact(rows):
        return [{
            'name': r['name'], 'total': r['total'], 'index': r['index'],
            'pct': {LEVEL_LABELS[k]: v for k, v in r['pct'].items()},
        } for r in rows]
    scope = {
        'class': next((c.name for c in ctx['classes'] if c.id == ctx['class_id']), 'كل الصفوف'),
        'subject': next((s.name for s in ctx['subjects'] if s.id == ctx['subject_id']), 'كل المواد'),
        'month': ctx['month_value'] or 'كل الأشهر',
    }
    payload = {
        'scope': scope,
        'index_note': 'مؤشر الأداء من 0 إلى 100 (ضعيف=0، مقبول=25، جيد=50، جيد جداً=75، ممتاز=100)',
        'overall': {'total': data['overall']['total'], 'index': data['overall']['index'],
                    'pct': {LEVEL_LABELS[k]: v for k, v in data['overall']['pct'].items()}},
        'by_class': compact(data['classes'])[:40],
        'by_subject': compact(data['subjects'])[:25],
        'monthly_trend': [{'month': t['month'], 'index': t['index'], 'strong_pct': t['strong_pct'],
                           'weak_pct': t['weak_pct'], 'total': t['total']} for t in data['trend']][-12:],
        'students_needing_followup_count': len(data['followup']),
    }
    return (
        'أنت خبير تربوي ومشرف أكاديمي في مدرسة أساسية فلسطينية. حلّل إحصاءات مستويات الطلاب المرفقة '
        'تحليلاً مهنياً دقيقاً بالعربية الفصحى الواضحة، اعتماداً على الأرقام المرفقة فقط ومن دون اختراع أرقام. '
        'قارن بين الصفوف والمواد، وفسّر النسب، وبيّن الاتجاه عبر الأشهر إن وُجد، وقدّم توصيات عملية قابلة '
        'للتنفيذ لإدارة المدرسة والمعلمين (خطط علاجية، إثرائية، متابعة أولياء الأمور). '
        'إذا كان عدد السجلات قليلاً فنبّه إلى أن النتائج أولية. لا تستخدم Markdown. '
        'أجب JSON فقط بالشكل: {"summary":"فقرة ملخص من 3 إلى 5 جمل",'
        '"strengths":["نقطة قوة"],"concerns":["نقطة تحتاج اهتماماً"],'
        '"recommendations":["توصية عملية"],"priority_classes":["اسم صف مع سبب قصير"]}. '
        'كل قائمة من 2 إلى 6 عناصر قصيرة. '
        + json.dumps(payload, ensure_ascii=False)
    ), payload


def _clean_list(value, limit=6):
    if not isinstance(value, list):
        return []
    return [str(item).strip()[:400] for item in value if str(item).strip()][:limit]


@login_required
@require_POST
def student_levels_ai_analysis(request):
    ctx = _collect(request)
    if ctx is None:
        return JsonResponse({'ok': False, 'error': 'ليس لديك صلاحية لهذا الإجراء'}, status=403)
    if not ctx['data']['overall']['total']:
        return JsonResponse({'ok': False, 'error': 'لا توجد مستويات مسجلة ضمن الاختيار الحالي لتحليلها.'})

    from open_learning.services.ai_service import AIServiceUnavailable, get_provider
    provider = get_provider()
    if not provider or not hasattr(provider, '_call'):
        return JsonResponse({'ok': False, 'error': 'خدمة الذكاء الاصطناعي غير مفعّلة حالياً. يحتاج مدير النظام إلى ضبط مفتاح AI_API_KEY.'})

    prompt, payload = _ai_prompt(ctx)
    cache_key = 'levels-ai:' + hashlib.sha256(
        (str(request.user.id) + json.dumps(payload, sort_keys=True, ensure_ascii=False)).encode('utf-8')
    ).hexdigest()
    cached = cache.get(cache_key)
    if cached:
        return JsonResponse({'ok': True, 'cached': True, **cached})

    try:
        data, _tokens, _duration = provider._call(prompt, max_tokens=4000, timeout=(5, 60))
    except AIServiceUnavailable as exc:
        return JsonResponse({'ok': False, 'error': str(exc)})
    except Exception:
        logger.exception('levels AI analysis failed')
        return JsonResponse({'ok': False, 'error': 'تعذر إكمال التحليل الآن. حاول مرة أخرى بعد قليل.'})

    if not isinstance(data, dict) or not str(data.get('summary', '')).strip():
        return JsonResponse({'ok': False, 'error': 'وصلت استجابة غير مكتملة من الذكاء الاصطناعي. أعد المحاولة.'})
    result = {
        'summary': str(data.get('summary')).strip()[:2000],
        'strengths': _clean_list(data.get('strengths')),
        'concerns': _clean_list(data.get('concerns')),
        'recommendations': _clean_list(data.get('recommendations'), 8),
        'priority_classes': _clean_list(data.get('priority_classes')),
    }
    cache.set(cache_key, result, 60 * 60)
    try:
        from .views import log_action
        log_action(request.user, 'تحليل ذكاء اصطناعي للمستويات',
                   f"{payload['scope']['class']} - {payload['scope']['subject']} - {payload['scope']['month']}")
    except Exception:
        pass
    return JsonResponse({'ok': True, 'cached': False, **result})
