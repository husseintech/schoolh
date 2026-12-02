"""Builds a real .docx (OOXML) exam paper using only the standard library."""
import base64
import io
import re
import zipfile
from html.parser import HTMLParser
from xml.sax.saxutils import escape

LETTERS = ["أ", "ب", "ج", "د", "هـ", "و"]
NO_NUMBER = ("عنوان قسم", "تعليمات")
TEXT_WIDTH_EMU = 5_900_000  # usable width of the question column

ALIAS = {"كسر": "frac", "جذر": "sqrt", "نها": "lim", "تكامل": "int", "مجموع": "sum", "مصفوفة": "matrix",
         "محددة": "det", "مطلق": "abs", "متجه": "vec", "قطعة": "overline", "جا": "sin", "جتا": "cos",
         "ظا": "tan", "لو": "log", "قوس": "paren"}
SYMBOLS = dict(times="×", div="÷", pm="±", le="≤", ge="≥", ne="≠", approx="≈", equiv="≡", pi="π", infty="∞",
               theta="θ", alpha="α", beta="β", Delta="Δ", angle="∠", triangle="△", degree="°", perp="⊥",
               parallel="∥", notin="∉", subset="⊂", cup="∪", cap="∩", empty="∅", therefore="∴", cdot="·",
               to="→", implies="⇒", iff="⇔")
SYMBOLS["in"] = "∈"
FUNCS = {"sin": ("جا", "sin"), "cos": ("جتا", "cos"), "tan": ("ظا", "tan"), "cot": ("ظتا", "cot"),
         "sec": ("قا", "sec"), "csc": ("قتا", "csc"), "log": ("لو", "log"), "ln": ("لوهـ", "ln"), "lim": ("نهـــا", "lim")}


def xml_text(value):
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value)))


# ---------------------------------------------------------------- formulas -> OMML
def math_to_omml(source, direction="rtl", digits="ar"):
    src, pos = str(source)[:2000], [0]
    rtl = direction == "rtl"

    def run(text):
        rpr = "<w:rPr><w:rtl/></w:rPr>" if rtl else ""
        return '<m:r><m:rPr><m:sty m:val="p"/></m:rPr>%s<m:t xml:space="preserve">%s</m:t></m:r>' % (rpr, xml_text(text))

    def peek():
        return src[pos[0]] if pos[0] < len(src) else ""

    def group(depth):
        while peek() == " ":
            pos[0] += 1
        if peek() == "{":
            pos[0] += 1
            out = row("}", depth + 1)
            pos[0] += 1
            return out
        return atom(depth + 1)

    def row(end, depth):
        items = []
        while pos[0] < len(src) and not (end and peek() == end):
            if peek() in "^_":
                items.append(script(items.pop() if items else "", depth))
                continue
            items.append(atom(depth))
        return "".join(items)

    def script(base, depth):
        parts = {}
        while peek() and peek() in "^_" and peek() not in parts:
            key = peek()
            pos[0] += 1
            parts[key] = group(depth)
        if "^" in parts and "_" in parts:
            return "<m:sSubSup><m:e>%s</m:e><m:sub>%s</m:sub><m:sup>%s</m:sup></m:sSubSup>" % (base, parts["_"], parts["^"])
        if "^" in parts:
            return "<m:sSup><m:e>%s</m:e><m:sup>%s</m:sup></m:sSup>" % (base, parts["^"])
        if "func-lim" in base:
            pass
        return "<m:sSub><m:e>%s</m:e><m:sub>%s</m:sub></m:sSub>" % (base, parts.get("_", ""))

    def matrix(depth):
        while peek() == " ":
            pos[0] += 1
        rows = [[""]]
        if peek() != "{":
            return rows
        pos[0] += 1
        while pos[0] < len(src) and peek() != "}":
            if peek() == "&":
                rows[-1].append("")
                pos[0] += 1
            elif src.startswith("\\\\", pos[0]):
                rows.append([""])
                pos[0] += 2
            elif peek() in "^_":
                rows[-1][-1] = script(rows[-1][-1], depth)
            else:
                rows[-1][-1] += atom(depth)
        pos[0] += 1
        return rows

    def fence(left, right, body):
        return '<m:d><m:dPr><m:begChr m:val="%s"/><m:endChr m:val="%s"/></m:dPr><m:e>%s</m:e></m:d>' % (left, right, body)

    def atom(depth):
        c = peek()
        if not c:
            return ""
        if depth > 25:
            pos[0] = len(src)
            return ""
        if c.isspace():
            pos[0] += 1
            return ""
        if c == "{":
            return group(depth)
        if c == "}":
            pos[0] += 1
            return ""
        if c == "\\":
            pos[0] += 1
            m = re.compile(r"[A-Za-z]+|[\u0621-\u0652]+").match(src, pos[0])
            if not m:
                ch = peek()
                pos[0] += 1
                return run(ch)
            pos[0] = m.end()
            name = ALIAS.get(m.group(), m.group())
            if name == "frac":
                num = group(depth)
                den = group(depth)
                return "<m:f><m:num>%s</m:num><m:den>%s</m:den></m:f>" % (num, den)
            if name == "sqrt":
                index = ""
                if peek() == "[":
                    pos[0] += 1
                    index = row("]", depth + 1)
                    pos[0] += 1
                hide = "" if index else '<m:radPr><m:degHide m:val="1"/></m:radPr>'
                return "<m:rad>%s<m:deg>%s</m:deg><m:e>%s</m:e></m:rad>" % (hide, index, group(depth))
            if name in ("abs", "paren"):
                return fence("|", "|", group(depth)) if name == "abs" else fence("(", ")", group(depth))
            if name in ("vec", "overline"):
                chr_ = ("\u20d6" if rtl else "\u20d7") if name == "vec" else "\u0305"
                return '<m:acc><m:accPr><m:chr m:val="%s"/></m:accPr><m:e>%s</m:e></m:acc>' % (chr_, group(depth))
            if name in ("matrix", "det"):
                rows = matrix(depth)
                width = max(len(r) for r in rows)
                body = "<m:m>%s</m:m>" % "".join(
                    "<m:mr>%s</m:mr>" % "".join("<m:e>%s</m:e>" % (r[k] if k < len(r) else "") for k in range(width)) for r in rows)
                return fence("|", "|", body) if name == "det" else fence("(", ")", body)
            if name in ("int", "sum"):
                return run("∫" if name == "int" else "∑")
            if name in FUNCS:
                return run(FUNCS[name][0 if rtl else 1])
            return run(SYMBOLS.get(name, m.group()))
        m = re.compile(r"[0-9\u0660-\u0669]+([.,\u066b][0-9\u0660-\u0669]+)?").match(src, pos[0])
        if m:
            pos[0] = m.end()
            value = m.group()
            if digits == "ar":
                value = value.translate(str.maketrans("0123456789.", "٠١٢٣٤٥٦٧٨٩٫"))
            return run(value)
        m = re.compile(r"[\u0621-\u0652\u0640]+|[A-Za-z]").match(src, pos[0])
        if m:
            pos[0] = m.end()
            return run(m.group())
        pos[0] += 1
        return run("−" if c == "-" else ("،" if c == "," and rtl else c))

    return "<m:oMath>%s</m:oMath>" % row(None, 0)


class Document:
    def __init__(self, font, size, rtl_body=True):
        self.font, self.size, self.rtl = font, size, rtl_body
        self.media = []

    def run(self, text, bold=False, italic=False, underline=False, size=None, color=None, vert=None):
        rtl = bool(re.search(r"[\u0590-\u08ff]", text)) or (self.rtl and not re.search(r"[A-Za-z]", text))
        props = ""
        if bold:
            props += "<w:b/><w:bCs/>"
        if italic:
            props += "<w:i/><w:iCs/>"
        if color:
            props += '<w:color w:val="%s"/>' % color
        if size:
            props += '<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (size * 2, size * 2)
        if underline:
            props += '<w:u w:val="single"/>'
        if vert:
            props += '<w:vertAlign w:val="%s"/>' % vert
        if rtl:
            props += "<w:rtl/>"
        return '<w:r><w:rPr>%s</w:rPr><w:t xml:space="preserve">%s</w:t></w:r>' % (props, xml_text(text))

    def paragraph(self, content="", align=None, rtl=None, page_break=False, border=False, after=40):
        rtl = self.rtl if rtl is None else rtl
        props = "<w:pageBreakBefore/>" if page_break else ""
        if border:
            props += '<w:pBdr><w:bottom w:val="dotted" w:sz="6" w:space="1" w:color="888888"/></w:pBdr>'
        if rtl:
            props += "<w:bidi/>"
        props += '<w:spacing w:after="%d"/>' % after
        if align:
            # In bidi paragraphs "start" is the right edge.
            value = {"center": "center", "right": "start" if rtl else "end", "left": "end" if rtl else "start", "justify": "both"}.get(align)
            if value:
                props += '<w:jc w:val="%s"/>' % value
        return "<w:p><w:pPr>%s</w:pPr>%s</w:p>" % (props, content)

    def image(self, src, percent):
        m = re.match(r"data:image/(png|jpe?g|gif);base64,(.+)", src or "", re.S | re.I)
        if not m:
            return ""
        try:
            data = base64.b64decode(m.group(2))
            from PIL import Image
            width, height = Image.open(io.BytesIO(data)).size
        except Exception:
            return ""
        ext = "jpeg" if m.group(1).lower().startswith("jp") else m.group(1).lower()
        self.media.append((ext, data))
        n = len(self.media)
        cx = int(TEXT_WIDTH_EMU * max(5, min(100, percent)) / 100)
        cy = int(cx * height / max(width, 1))
        if cy > 7_000_000:
            cx, cy = int(cx * 7_000_000 / cy), 7_000_000
        return (
            '<w:r><w:drawing><wp:inline><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n}" name="image{n}"/>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
            '<pic:nvPicPr><pic:cNvPr id="{n}" name="image{n}"/><pic:cNvPicPr/></pic:nvPicPr>'
            '<pic:blipFill><a:blip r:embed="rImg{n}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"/></pic:spPr>'
            "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
        ).format(cx=cx, cy=cy, n=n)

    def table(self, rows, borders=True, widths=None):
        """rows: list of lists of cell XML (paragraphs)."""
        if not rows:
            return ""
        columns = max(len(r) for r in rows) or 1
        widths = widths or [9900 // columns] * columns
        line = '<w:{0} w:val="{1}" w:sz="4" w:color="555555"/>'
        sides = "".join(line.format(s, "single" if borders else "nil") for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
        xml = '<w:tbl><w:tblPr>%s<w:tblW w:w="%d" w:type="dxa"/><w:tblBorders>%s</w:tblBorders></w:tblPr><w:tblGrid>%s</w:tblGrid>' % (
            "<w:bidiVisual/>" if self.rtl else "", sum(widths), sides, "".join('<w:gridCol w:w="%d"/>' % w for w in widths))
        for r in rows:
            xml += "<w:tr><w:trPr><w:cantSplit/></w:trPr>"
            for k in range(columns):
                content = (r[k] if k < len(r) else "") or self.paragraph()
                if not content.endswith("</w:p>"):
                    content += self.paragraph()
                cell = "<w:tcBorders>%s</w:tcBorders>" % "".join(line.format(s, "single") for s in ("top", "left", "bottom", "right")) if borders else ""
                xml += '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr>%s</w:tc>' % (widths[k], cell, content)
            xml += "</w:tr>"
        return xml + "</w:tbl>"

    def rich_inline(self, text):
        """Plain field that may contain $formulas$."""
        out = ""
        for part in re.split(r"(\$[^$]+\$)", str(text)):
            if re.fullmatch(r"\$[^$]+\$", part):
                src = part[1:-1]
                latin = bool(re.search(r"[A-Za-z]", re.sub(r"\\[A-Za-z]+", "", src)))
                out += math_to_omml(src, "ltr" if latin else "rtl", "en" if latin else "ar")
            elif part:
                out += self.run(part)
        return out

    def html(self, html, prefix="", **paragraph):
        parser = _HtmlBlocks(self, prefix, paragraph)
        parser.feed(html or "")
        parser.close()
        return parser.finish()

    def package(self, body):
        namespaces = (
            'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
        section = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="680" w:right="850" w:bottom="680" '
                   'w:left="850" w:header="340" w:footer="340" w:gutter="0"/>%s</w:sectPr>') % ("<w:bidi/>" if self.rtl else "")
        document = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document %s><w:body>%s%s</w:body></w:document>' % (namespaces, body, section)
        font = xml_text(self.font).replace('"', "")
        styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                  '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{f}" w:hAnsi="{f}" w:cs="{f}"/><w:sz w:val="{s}"/><w:szCs w:val="{s}"/>'
                  '<w:lang w:val="en-US" w:bidi="ar-SA"/></w:rPr></w:rPrDefault></w:docDefaults></w:styles>').format(f=font, s=int(self.size) * 2)
        types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                 '<Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/><Default Extension="gif" ContentType="image/gif"/>'
                 '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                 '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
        rel = '<Relationship Id="%s" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/%s" Target="%s"/>'
        rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>'
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", types)
            z.writestr("_rels/.rels", rels % (rel % ("rId1", "officeDocument", "word/document.xml")))
            z.writestr("word/document.xml", document)
            z.writestr("word/styles.xml", styles)
            z.writestr("word/_rels/document.xml.rels", rels % (rel % ("rStyles", "styles", "styles.xml") + "".join(
                rel % ("rImg%d" % i, "image", "media/image%d.%s" % (i, ext)) for i, (ext, _) in enumerate(self.media, 1))))
            for i, (ext, data) in enumerate(self.media, 1):
                z.writestr("word/media/image%d.%s" % (i, ext), data)
        return output.getvalue()


class _HtmlBlocks(HTMLParser):
    """Converts sanitised editor HTML into paragraphs and tables."""
    VOID = {"br", "img", "hr", "col"}

    def __init__(self, doc, prefix, paragraph):
        super().__init__(convert_charrefs=True)
        self.doc, self.base = doc, paragraph
        self.blocks, self.runs = [], doc.run(prefix, bold=True) if prefix else ""
        self.prefix_only = bool(prefix)
        self.stack, self.tables, self.lists = [], [], []
        self.align, self.skip = None, 0

    def flush(self):
        if self.runs and not self.prefix_only:
            options = dict(self.base)
            if self.align:
                options["align"] = self.align
            self.blocks.append(self.doc.paragraph(self.runs, **options))
            self.base.pop("page_break", None)
            self.runs = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.skip:
            if tag not in self.VOID:
                self.skip += 1
            return
        if "data-math" in attrs:
            self.runs += math_to_omml(attrs["data-math"] or "", attrs.get("data-mdir") or "rtl", attrs.get("data-digits") or "ar")
            self.prefix_only, self.skip = False, 1
            return
        style = attrs.get("style") or ""
        if tag == "br":
            self.runs += "<w:r><w:br/></w:r>"
        elif tag == "img":
            width = re.search(r"\d+", attrs.get("width") or "")
            percent = min(100, int(width.group()) / 6.5) if width else 50
            self.runs += self.doc.image(attrs.get("src"), percent)
            self.prefix_only = False
        elif tag == "table":
            self.flush()
            self.tables.append({"rows": [], "outer": self.blocks, "borders": attrs.get("border") != "0"})
        elif tag == "tr" and self.tables:
            self.tables[-1]["rows"].append([])
        elif tag in ("td", "th") and self.tables:
            self.flush()
            self.blocks = []
        elif tag in ("ul", "ol"):
            self.flush()
            self.lists.append([tag, 0])
        elif tag in ("p", "div", "li", "h1", "h2", "h3", "h4", "blockquote"):
            self.flush()
            m = re.search(r"text-align:\s*(left|right|center|justify)", style)
            self.align = m.group(1) if m else None
            if tag == "li" and self.lists:
                self.lists[-1][1] += 1
                kind, count = self.lists[-1]
                self.runs += self.doc.run("%d. " % count if kind == "ol" else "• ")
        if tag not in self.VOID:
            self.stack.append((tag, style))

    def handle_endtag(self, tag):
        if self.skip:
            self.skip -= 1
            return
        if tag in ("td", "th") and self.tables:
            self.flush()
            cell = "".join(self.blocks)
            table = self.tables[-1]
            if not table["rows"]:
                table["rows"].append([])
            table["rows"][-1].append(cell)
        elif tag == "table" and self.tables:
            table = self.tables.pop()
            self.blocks = table["outer"]
            self.blocks.append(self.doc.table(table["rows"], table["borders"]))
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        elif tag in ("p", "div", "li", "h1", "h2", "h3", "h4", "blockquote"):
            self.flush()
            self.align = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.skip or not data.strip("\n\r\t "):
            if not self.skip and data == " " and self.runs:
                self.runs += self.doc.run(" ")
            return
        tags = {t for t, _ in self.stack}
        styles = ";".join(s for _, s in self.stack)
        color = re.findall(r"(?<![-\w])color:\s*#([0-9a-fA-F]{6})", styles)
        self.runs += self.doc.run(
            re.sub(r"[\r\n\t]+", " ", data),
            bold=bool(tags & {"strong", "b", "th", "h1", "h2", "h3", "h4"}) or "font-weight: bold" in styles,
            italic=bool(tags & {"em", "i"}),
            underline="u" in tags or "underline" in styles,
            color=color[-1] if color else None,
            vert="superscript" if "sup" in tags else ("subscript" if "sub" in tags else None),
        )
        self.prefix_only = False

    def finish(self):
        while self.tables:
            self.handle_endtag("table")
        self.prefix_only = False
        self.flush()
        return "".join(self.blocks)


def build_exam_docx(data):
    """data: the same dictionary the browser renderer receives."""
    ltr = data.get("direction") == "ltr"
    doc = Document(data.get("font") or "Traditional Arabic", data.get("fontSize") or 16, True)
    header = data["header"]
    size = max(7, int(round(header.get("size") or 9)))

    def lines(values):
        return "".join(doc.paragraph(doc.run(v, size=size), align="center", rtl=True, after=0) for v in values)

    right = lines(["المبحث: " + data["subject"], "المدة: %s دقيقة" % data["duration"], "اسم الاختبار: " + data["title"], "الصف: " + data["classes"]])
    left = lines(["دولة فلسطين", "وزارة التربية والتعليم العالي", "مديرية التربية والتعليم - يطا", data["school"]])
    # With bidiVisual the first cell is the rightmost one.
    body = doc.table([[left, right]], borders=False, widths=[5100, 5100])
    body += doc.paragraph(doc.run("الاسم: ....................................................", size=11), border=True)
    doc.rtl = not ltr
    for q in data.get("questions") or []:
        kind = q.get("type")
        html = q.get("html") or ""
        page_break = bool(q.get("page_break"))
        if page_break:
            body += doc.paragraph(page_break=True, after=0)
        if kind in NO_NUMBER:
            body += doc.html(html, align="center" if kind == "عنوان قسم" else None)
            continue
        marks = q.get("marks") or 0
        marks = int(marks) if float(marks).is_integer() else marks
        body += doc.html(html or "<p>........................</p>", prefix="%s. " % q.get("number", ""))
        body += doc.paragraph(doc.run("(%s علامات)" % marks, bold=True, size=11), align="right" if ltr else "left")
        for image in q.get("images") or []:
            picture = doc.image(image.get("src"), image.get("width", 40))
            if picture:
                body += doc.paragraph(picture)
        if q.get("table"):
            body += doc.table([[doc.paragraph(doc.rich_inline(c)) for c in r] for r in q["table"]])
        if kind == "اختيار من متعدد":
            choices = list(q.get("choices") or [])[:6]
            while len(choices) > 4 and not str(choices[-1]).strip():
                choices.pop()
            choices = choices or [""] * 4
            cells = [doc.paragraph(doc.run(LETTERS[i] + ") ", bold=True) + doc.rich_inline(c if str(c).strip() else "..............")) for i, c in enumerate(choices)]
            body += doc.table([cells[i:i + 2] for i in range(0, len(cells), 2)], borders=False)
        elif kind == "صح وخطأ":
            for i, line in enumerate(x for x in str(q.get("left", "")).split("\n") if x.strip()):
                body += doc.paragraph(doc.run("%d) " % (i + 1)) + doc.rich_inline(line) + doc.run("   (        )"))
        elif kind == "توصيل":
            a, b = str(q.get("left", "")).split("\n"), str(q.get("right", "")).split("\n")
            rows = [[doc.paragraph(doc.rich_inline(a[i] if i < len(a) else "")), doc.paragraph(doc.rich_inline(b[i] if i < len(b) else ""))] for i in range(max(len(a), len(b)))]
            body += doc.table(rows, borders=False)
        elif kind == "مقالي":
            body += "".join(doc.paragraph(border=True, after=160) + doc.paragraph(after=0) for _ in range(int(q.get("lines") or 3)))
        else:
            body += doc.paragraph()
    doc.rtl = True
    body += doc.paragraph(doc.run("كل التوفيق لكم", bold=True), align="center")
    body += doc.paragraph(doc.run("معلم المادة"), align="left")
    body += doc.paragraph(doc.run(data["teacher"], bold=True), align="left")
    return doc.package(body)
