"""Word export for health committee forms.

Builds a Word-compatible document (MHTML saved as .doc) from the same official
layouts used for printing. Images (logo, signatures, stamp) are embedded inside
the file so the document is complete when opened offline in Word.
"""
import base64
import re
from email.utils import formatdate

from django.contrib.staticfiles import finders
from django.http import HttpResponse
from django.template.loader import render_to_string

BOUNDARY = '----=_NextPart_SchoolHH_Health'
DATA_URL_RE = re.compile(r'src="data:(image/[a-z+]+);base64,([A-Za-z0-9+/=]+)"')


def _logo_bytes():
    path = finders.find('images/palestine_logo.png')
    if not path:
        return b''
    with open(path, 'rb') as handle:
        return handle.read()


def _chunk(text, size=76):
    return '\r\n'.join(text[i:i + size] for i in range(0, len(text), size))


def build_mhtml(html):
    parts = []
    counter = {'n': 0}

    def replace(match):
        counter['n'] += 1
        name = f'image{counter["n"]:03d}.png'
        parts.append((name, match.group(1), match.group(2)))
        return f'src="file:///C:/schoolhh/{name}"'

    html = DATA_URL_RE.sub(replace, html)
    logo = _logo_bytes()
    if logo:
        html = html.replace('src="cid:logo"', 'src="file:///C:/schoolhh/logo.png"')
        parts.append(('logo.png', 'image/png', base64.b64encode(logo).decode('ascii')))
    pieces = [
        'MIME-Version: 1.0',
        f'Date: {formatdate()}',
        f'Content-Type: multipart/related; boundary="{BOUNDARY}"; type="text/html"',
        '',
        f'--{BOUNDARY}',
        'Content-Type: text/html; charset="utf-8"',
        'Content-Transfer-Encoding: base64',
        'Content-Location: file:///C:/schoolhh/document.htm',
        '',
        _chunk(base64.b64encode(html.encode('utf-8')).decode('ascii')),
    ]
    for name, mime, data in parts:
        pieces += ['', f'--{BOUNDARY}', f'Content-Type: {mime}', 'Content-Transfer-Encoding: base64',
                   f'Content-Location: file:///C:/schoolhh/{name}', '', _chunk(data)]
    pieces += ['', f'--{BOUNDARY}--', '']
    return '\r\n'.join(pieces)


def _word_page_breaks(html):
    """Word ignores CSS breaks on <section>; insert explicit breaks between pages."""
    seen = {'first': True}

    def section(match):
        if seen['first']:
            seen['first'] = False
            return '<div class="ofp-page' + match.group(1)
        return '<br clear="all" style="page-break-before:always;mso-break-type:section-break"><div class="ofp-page' + match.group(1)

    html = re.sub(r'<section class="ofp-page([^"]*")', section, html)
    return html.replace('</section>', '</div>')


def word_document_response(request, context):
    context = dict(context, word_mode=True)
    html = render_to_string('school/health_official/word_document.html', context, request=request)
    html = _word_page_breaks(html)
    body = build_mhtml(html)
    slug = context['form_item']['key']
    response = HttpResponse(body.encode('utf-8'), content_type='application/msword')
    response['Content-Disposition'] = f'attachment; filename="health-{slug}.doc"'
    return response
