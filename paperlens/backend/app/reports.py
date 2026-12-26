"""One source registry for both standalone reports. No client-authored citations."""

from io import BytesIO
from xml.sax.saxutils import escape
import re
from threading import Lock

MISSING = "Not found in your documents"
pdf_lock = Lock()


class Report:
    def __init__(self, title, subtitle):
        self.title = title
        self.subtitle = subtitle
        self.groups = []
        self.refs = []
        self.keys = {}
        self.rows = []

    def group(self, name):
        self.groups.append((name, []))

    def line(self, text, sources=(), label=""):
        ids = []
        for h in sources:
            k = tuple(h[x] for x in ("document_id", "page", "section", "quote"))
            if k not in self.keys:
                self.refs.append(h)
                self.keys[k] = len(self.refs)
            ids.append(self.keys[k])
        self.groups[-1][1].append((label, text or MISSING, ids))

    def items(self, items, label=""):
        if not items:
            self.line(MISSING, label=label)
        for item in items:
            term = item.get("term")
            self.line(
                (term + " — " if term else "") + item["text"], [item["source"]], label
            )
            label = ""

    def matrix(self, clean, link):
        yield ["Topic", *map(clean, self.titles)]
        for row in self.rows:
            cells = [clean(row["label"])]
            for items in row["cells"]:
                if items:
                    h = items[0]["source"]
                    cells.append(f"p. {h['page']} " + link(self.refs.index(h) + 1))
                else:
                    cells.append("—")
            yield cells

    def markdown(self):
        def md(s):
            return re.sub(r"([\\`*_{}\[\]<>|#])", r"\\\1", " ".join(s.split()))

        out = ["# " + md(self.title), "", md(self.subtitle), ""]
        if self.rows:
            table = list(self.matrix(md, lambda i: f"[^{i}]"))
            table.insert(1, ["---"] * len(table[0]))
            out += [
                "## Evidence by topic",
                "",
                "First supporting passage per paper. A dash means no passage was identified.",
                "",
                *["| " + " | ".join(r) + " |" for r in table],
                "",
            ]
        for name, lines in self.groups:
            out += ["## " + md(name), ""]
            for label, text, ids in lines:
                if label:
                    out += ["### " + md(label), ""]
                out += ["- " + md(text) + "".join(f" [^{i}]" for i in ids), ""]
        if self.refs:
            out += ["## Sources", ""]
        for i, h in enumerate(self.refs, 1):
            out += [
                f"[^{i}]: **{md(h['paper'])}** · Page {h['page']} · {md(h['section'])} — “{md(h['quote'])}”",
                "",
            ]
        return "\n".join(out).encode()

    def pdf(self):
        with pdf_lock:
            return self._pdf()

    def _pdf(self):
        import reportlab
        from pathlib import Path
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.colors import HexColor
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import (
            SimpleDocTemplate,
            Paragraph,
            CondPageBreak,
            PageBreak,
        )

        fonts = Path(reportlab.__file__).parent / "fonts"
        for name, file in [("BodyPL", "Vera.ttf"), ("BoldPL", "VeraBd.ttf")]:
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, str(fonts / file)))
        buf = BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=48,
            rightMargin=48,
            topMargin=64,
            bottomMargin=54,
            title=self.title,
            author="PaperLens",
        )
        rust = "#A6472A"

        def style(size, leading, bold=False, color="#242421", **kw):
            return ParagraphStyle(
                "PL",
                fontName="BoldPL" if bold else "BodyPL",
                fontSize=size,
                leading=leading,
                textColor=HexColor(color),
                spaceAfter=7,
                **kw,
            )

        title = style(22, 28, True)
        h2 = style(14, 19, True, rust, spaceBefore=12, keepWithNext=True)
        labelstyle = style(10, 14, True, spaceBefore=6, keepWithNext=True)
        body = style(10, 15)
        muted = style(9, 14, False, "#585650")

        def safe(s):
            return escape(" ".join(s.split()).replace("➢", "•"))

        def footer(canvas, doc):
            canvas.saveState()
            canvas.setFont("BoldPL", 10)
            canvas.setFillColor(HexColor(rust))
            canvas.drawString(48, 805, "PaperLens")
            canvas.setStrokeColor(HexColor("#DAD5CC"))
            canvas.line(48, 794, 547, 794)
            canvas.setFont("BodyPL", 9)
            canvas.setFillColor(HexColor("#66635D"))
            canvas.drawRightString(547, 805, "Research workspace")
            canvas.drawString(48, 30, self.title[:60])
            canvas.drawRightString(547, 30, str(doc.page))
            canvas.restoreState()

        flow = [
            Paragraph(safe(self.title), title),
            Paragraph(safe(self.subtitle), muted),
        ]
        if self.rows:
            from reportlab.platypus import Table

            flow.extend(
                [
                    Paragraph("Evidence by topic", h2),
                    Paragraph(
                        "First supporting passage per paper. A dash means no passage was identified.",
                        muted,
                    ),
                ]
            )
            table = list(
                self.matrix(
                    safe, lambda i: f'<link href="#src{i}" color="{rust}">[{i}]</link>'
                )
            )
            for start in range(1, len(table[0]), 3):
                data = [
                    [
                        Paragraph(x, style(9, 12, i == 0 or j == 0))
                        for j, x in enumerate([row[0], *row[start : start + 3]])
                    ]
                    for i, row in enumerate(table)
                ]
                n = len(data[0]) - 1
                flow.append(
                    Table(
                        data,
                        colWidths=[124] + [360 / n] * n,
                        repeatRows=1,
                        style=[
                            (
                                "ROWBACKGROUNDS",
                                (0, 0),
                                (-1, -1),
                                [HexColor("#F5F2EC"), HexColor("#FFFFFF")],
                            ),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ],
                    )
                )
        for name, lines in self.groups:
            flow.extend([CondPageBreak(85), Paragraph(safe(name), h2)])
            for label, text, ids in lines:
                if label:
                    flow.append(Paragraph(safe(label), labelstyle))
                links = " ".join(
                    f'<link href="#src{i}" color="{rust}">[{i}]</link>' for i in ids
                )
                flow.append(Paragraph(safe(text) + " " + links, body if ids else muted))
        if self.refs:
            flow.extend([PageBreak(), Paragraph("Sources", title)])
        for i, h in enumerate(self.refs, 1):
            header = f"[{i}] {h['paper']} · Page {h['page']} · {h['section']}"
            flow.extend(
                [
                    CondPageBreak(70),
                    Paragraph(f'<a name="src{i}"/>' + safe(header), labelstyle),
                    Paragraph("“" + safe(h["quote"]) + "”", muted),
                ]
            )
        doc.build(flow, onFirstPage=footer, onLaterPages=footer)
        return buf.getvalue()
