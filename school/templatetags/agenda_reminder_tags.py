from django import template

from school.agenda_reminder import popup_for

register = template.Library()


@register.inclusion_tag('school/_agenda_reminder_popup.html', takes_context=True)
def agenda_reminder_popup(context):
    request = context.get('request')
    return {'reminder': popup_for(request) if request else None}
