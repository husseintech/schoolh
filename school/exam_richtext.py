"""Sanitising and plain-text helpers for exam question rich text."""
import re
from html import escape, unescape

import nh3

TAGS = {
    "p", "br", "div", "span", "strong", "b", "em", "i", "u", "s", "sup", "sub",
    "ul", "ol", "li", "table", "thead", "tbody", "tfoot", "tr", "td", "th",
    "colgroup", "col", "caption", "h1", "h2", "h3", "h4", "blockquote", "hr", "img", "a",
}
_COMMON = {"style", "dir", "class"}
ATTRIBUTES = {tag: set(_COMMON) for tag in TAGS}
ATTRIBUTES["span"] |= {"data-math", "data-mdir", "data-digits", "contenteditable"}
ATTRIBUTES["img"] |= {"src", "alt", "width", "height"}
ATTRIBUTES["td"] |= {"colspan", "rowspan"}
ATTRIBUTES["th"] |= {"colspan", "rowspan"}
ATTRIBUTES["ol"] |= {"start", "type"}
ATTRIBUTES["col"] |= {"span"}
ATTRIBUTES["table"] |= {"border"}
ATTRIBUTES["a"] |= {"href"}

STYLES = {
    "text-align", "text-decoration", "font-family", "font-size", "font-weight", "font-style",
    "color", "background-color", "line-height", "direction", "list-style-type", "vertical-align",
    "width", "height", "float", "margin", "margin-left", "margin-right", "padding",
    "padding-left", "padding-right", "border", "border-width", "border-style", "border-color",
    "border-collapse", "page-break-before", "page-break-after", "display",
}
_SAFE_IMAGE = re.compile(r"^data:image/(png|jpe?g|gif|webp);base64,", re.I)
MAX_HTML = 3_000_000


def _attribute_filter(tag, attr, value):
    if tag == "img" and attr == "src":
        return value if _SAFE_IMAGE.match(value) else None
    if attr == "style":
        lowered = value.lower()
        if "url(" in lowered or "expression(" in lowered or "\\" in lowered:
            return None
    return value


def sanitize_html(value):
    return nh3.clean(
        str(value or ""),
        tags=TAGS,
        attributes=ATTRIBUTES,
        attribute_filter=_attribute_filter,
        filter_style_properties=STYLES,
        url_schemes={"http", "https", "mailto", "data"},
        link_rel="noopener noreferrer",
    )


def plain_text(html):
    value = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-4])>", "\n", html or "")
    value = re.sub(r"<[^>]+>", "", value)
    return re.sub(r"\n{3,}", "\n\n", unescape(value)).strip()


def text_to_html(text):
    if not text:
        return ""
    return "<p>%s</p>" % escape(str(text)).replace("\r\n", "\n").replace("\n", "<br>")
