"""Look up the authors' printed numbers independently of detector order."""

import re
from functools import lru_cache
from pathlib import Path
from decimal import Decimal
import httpx
from . import captions, figures, llm

LABEL = re.compile(r"^(Figure|Fig\.?|Table|Chart)\s*(\d+)\s*[.:]", re.I)
REQUEST = re.compile(r"\b(figure|table|equation|formula|eq\.?)\s*#?\s*\(?(\d+)\b")


@lru_cache(maxsize=48)
def _labels(path, kind, version):
    """Only immutable PDF metadata crosses calls on the PDF worker."""
    import pymupdf as pdf

    found = {}
    with pdf.open(path) as doc:
        for p in doc:
            blocks = p.get_text("blocks", sort=True)
            if kind == "figure":
                captions.collect(found, p.number + 1, blocks)
                continue
            for b in blocks:
                if b[6]:
                    continue
                text = " ".join(b[4].split())
                match = LABEL.match(text)
                if match and kind != "equation":
                    if (match[1].lower() == "table") != (kind == "table"):
                        continue
                    n = int(match[2])
                elif (
                    kind == "equation"
                    and (eq := re.search(r"\((\d{1,3})\)$", text))
                    and ("=" in text or re.search(r"(?:^|\n)\(\d+\)\s*$", b[4]))
                ):
                    n = int(eq[1])
                else:
                    continue
                if n in found:
                    continue
                found[n] = (p.number + 1, b[:4], text)
    return {int(n): row for n, row in found.items()}


def render_region(path, pn, box):
    import pymupdf as pdf
    with pdf.open(path) as doc:
        rect = pdf.Rect(box)
        scale = min(4, 1800 / max(rect.width, rect.height))
        return doc[pn - 1].get_pixmap(
            matrix=pdf.Matrix(scale, scale), clip=rect, alpha=False
        ).tobytes("png")


def render_known(path, number, pn, box, label):
    return locate(path, "figure", number, pn, known={number: (pn, box, label)})[3]


def locate(path, kind, number, page, worker=None, known=None):
    import pymupdf as pdf
    stat = Path(path).stat()
    found = known or _labels(path, kind, (stat.st_ino, stat.st_size, stat.st_mtime_ns))
    with pdf.open(path) as doc:
        if not found:
            return None
        if number is None:
            return [
                (n, v[0], v[2])
                for n, v in sorted(found.items())
                if not page or page == v[0]
            ]
        if number not in found or page and page != found[number][0]:
            return []
        pn, box, label = found[number]
        p = doc[pn - 1]
        x, y, r, b = box
        w = p.rect.width
        left, right = (0, w)
        if r < w * 0.49:
            left, right = 0, w / 2
        if x > w * 0.5:
            left, right = w / 2, w
        if kind == "equation":
            left = 0 if r < w * 0.5 else max(0, r - w * 0.76)
            right = min(w, r + 12)
            top, bottom = y - 20, b + 15
        elif kind == "figure":
            stops = [
                a[3]
                for a in p.get_text("blocks")
                if a[6] == 0
                and a[3] < y
                and a[0] < right
                and a[2] > left
                and len(a[4]) > 85
                and a[3] < y - 38
            ]
            top, bottom = max(stops + [max(0, y - 510)]), b + 3
        else:
            rules = [
                a["rect"]
                for a in p.get_drawings()
                if a["rect"].height < 2
                and a["rect"].width > 65
                and left <= a["rect"].x0
                and a["rect"].x1 <= right + 4
            ]
            if not rules:
                return (pn, label, [], None)
            near = min(rules, key=lambda a: min(abs(a.y0 - b), abs(a.y0 - y)))
            below = near.y0 >= b - 2
            ys = sorted(
                a.y0
                for a in rules
                if abs(a.x0 - near.x0) < 5
                and abs(a.x1 - near.x1) < 5
                and (a.y0 >= b - 2 if below else a.y0 <= y + 2)
            )
            if len(ys) < 2 or min(abs(near.y0 - b), abs(near.y0 - y)) > 40:
                return (pn, label, [], None)
            top, bottom = ys[0] - 2, ys[-1] + 2
            left, right = near.x0 - 5, near.x1 + 5
        rect = pdf.Rect(left, top, right, bottom) & p.rect
        if rect.is_empty:
            return (pn, label, [], None)
        lines = []
        if kind == "table":
            for word in sorted(p.get_text("words", clip=rect), key=lambda a: a[3]):
                if not lines or abs(word[3] - lines[-1][0][3]) > 3:
                    lines.append([])
                lines[-1].append(word)
        rows = []
        for line in lines:
            cells = []
            for a in sorted(line):
                value = a[4]
                # Some PDF fonts flatten the superscript exponent into the base.
                if cells and cells[-1] == "·" and re.fullmatch(r"10\d{2}", value):
                    value = "[check exponent in PDF]"
                cells.append(value)
            rows.append(" ".join(cells))
        box = tuple(rect)
        if worker is not None:
            # Defer rasterization until caption and row checks have failed.
            def load():
                return worker.submit(render_region, path, pn, box).result()
            return pn, label, rows, load
        return pn, label, rows, render_region(path, pn, box)


def source(d, page, label):
    from .dialogue import cite

    options = [(i, c) for i, c in enumerate(d["chunks"]) if c["page"] == page]
    if not options:
        return []

    def score(item):
        t = item[1]["text"]
        return (label in t, label[:24] in t, len(set(label.split()) & set(t.split())))

    i, c = max(options, key=score)
    return [cite(d, i, label[:600] if label in c["text"] else c["text"][:600])]


def supported_graph_sentences(text, caption):
    """Axis ticks are not evidence for a point estimate."""
    allowed = set(re.findall(r"\d+(?:\.\d+)?(?:\s*%|\s+percent)?", caption.lower()))
    keep = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        values = set(re.findall(r"\d+(?:\.\d+)?(?:\s*%|\s+percent)?", sentence.lower()))
        if values <= allowed and not re.search(
            r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|hundred) percent",
            sentence,
            re.I,
        ):
            keep.append(sentence)
    return " ".join(keep).strip()


def explanation(d, page, number, label, q):
    """Match explicit author references for broad figure explanation requests."""
    from .dialogue import cite

    if not re.fullmatch(
        r"(?:please )?(?:explain|describe|summarize|what does|what is shown in) "
        r"(?:the )?figure \d+(?: show| illustrate| depict)?"
        r"(?: in (?:simple terms|simple words|detail))?[?.! ]*", q
    ):
        return []
    mention = re.compile(rf"\bfig(?:ure|\.)?\s*{number}\b(?![.:]\s+[A-Z])", re.I)
    hits = []
    for i, chunk in enumerate(d["chunks"]):
        if chunk["page"] != page or chunk["kind"] != "text":
            continue
        text = chunk["text"].split(label, 1)[-1]
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text):
            sentence = sentence.strip(" \n")
            if not 55 <= len(sentence) <= 430 or not mention.search(sentence):
                continue
            if len(re.findall(r"\bfig(?:ure|\.)?\s*\d+", sentence, re.I)) != 1:
                continue
            if re.search(r"\b(?:shows?|shown|depicts?|illustrates?|mapping|consists?|connections?|outputs?|represents?|contains?|describes?|corresponds?)\b", sentence, re.I):
                hits.append(cite(d, i, sentence))
    return hits[:2]


def caption_answer(label, q):
    """Use stated comparisons or explicit panel descriptions before vision."""
    if re.search(r"\b(?:how much|why|exact|precise|estimate|colors?|values?)\b", q):
        return
    panels = re.search(r"\(left\)\s*(.+?)\s*\(right\)\s*(.+)", label, re.I)
    if panels and re.fullmatch(
        r"(?:what does|what is shown in|describe|show) (?:the )?figure \d+(?: show)?[?.! ]*", q
    ):
        return "Left panel — " + panels[1] + "\nRight panel — " + panels[2]
    # Resolve a relative depth only for two unambiguous, distinct layer counts.
    depths = set(map(int, re.findall(r"\b(\d+)[- ]layers?\b", label, re.I)))
    match = re.search(
        r"\bthe (deeper|shallower) (?:network|model) has (higher|lower) "
        r"((?:training|test|validation) error(?:,? and (?:thus )?(?:test|validation) error)?)",
        label, re.I,
    )
    request = re.search(r"\b(higher|lower) (test|training|validation) error\b", q)
    if (len(depths) == 2 and match and request
            and request[1] == match[2].lower() and request[2] in match[3].lower()
            and re.match(r"which (?:network|model) (?:has|shows) ", q)
            and not re.search(r"\b(?:at|after|before|epoch|iteration)\b", q)):
        depth = (max if match[1].lower() == "deeper" else min)(depths)
        return f"The {depth}-layer network has {request[0]}, according to the caption."


def paired_rows(rows, label, q):
    """Only calculate a gap for unambiguous paired decimal measurements."""
    if len(rows) < 2 or len(rows[0].split()) != 2:
        return
    cols = rows[0].split()
    parsed = [
        re.fullmatch(r"(.+?)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)", row) for row in rows[1:]
    ]
    if not all(parsed):
        return
    if not re.search(
        r"compar|difference|gap|error|lower|higher|improvement|show|read", q
    ):
        return
    ids = set(re.findall(r"\b\d+\b", REQUEST.sub("", q)))
    out = []
    for row in parsed:
        if ids and not ids.intersection(re.findall(r"\d+", row[1])):
            continue
        a, b = Decimal(row[2]), Decimal(row[3])
        pct = "%" if "%" in label else ""
        units = " percentage points" if pct else ""
        out.append(
            f"{row[1]}: {cols[0]} {a}{pct}, {cols[1]} {b}{pct}. Absolute difference: {abs(a - b)}{units}."
            + (f" {cols[0] if a < b else cols[1]} has the lower value." if a != b else " Both values are equal.")
        )
    return "\n".join(out)


def answer(d, q, lookup):
    return llm.finish(answer_stream(d, q, lookup))


def answer_stream(d, q, lookup):
    m = REQUEST.search(q)
    listing = re.search(
        r"\b(?:how many|count|list|number of|show all) (?:the )?(figures|tables|equations|charts|graphs|diagrams)\b",
        q,
    )
    if not (m or listing):
        return
    kind = m[1] if m else listing[1][:-1]
    kind = (
        "equation"
        if kind.startswith(("eq", "formula"))
        else "table"
        if kind == "table"
        else "figure"
    )
    page = re.search(r"\bpage (\d+)", q)
    n = int(m[2]) if m else None
    if n == 0:
        return "Numbering starts at 1.", []
    data = lookup(d, kind, n, int(page[1]) if page else None)
    if data is None:
        if kind == "equation":
            return "I couldn't identify a numbered equation in the embedded text.", []
        return
    if not data:
        return f"I couldn't locate that printed {kind} in the selection.", []
    if n is None:
        refs = []
        for _, pn, t in data[:30]:
            refs.extend(source(d, pn, t))
        return f"I found {len(data)} numbered {kind}s.\n" + "\n".join(
            f"{kind.title()} {j} · Page {pn}" for j, pn, t in data[:30]
        ), refs
    pn, label, rows, img = data
    refs = source(d, pn, label)
    if not refs:
        return "No citable passage found on this page.", []
    head = f"{kind.title()} {n} · Page {pn}\n"
    if kind == "equation" and "=" not in label and refs[0]["index"] > 0:
        idx = refs[0]["index"] - 1
        prev = d["chunks"][idx]
        if prev["page"] == pn and "=" in prev["text"] and len(prev["text"]) < 180:
            from .dialogue import cite

            refs.insert(0, cite(d, idx))
    if kind != "equation":
        head += label[:600] + "\n"
    elif "=" in label:
        head += "PDF text (formatting may differ): " + label[:400] + "\n"
        # Parse a visible function plus a direct input term without guessing
        # which side of the function boundary performs the addition.
        addition = re.fullmatch(
            r"([a-zA-Z])\s*=\s*([a-zA-Z])\(([^()]+)\)\s*\+\s*([a-zA-Z])\.?\s*\(\d+\)",
            label,
        )
        if addition and re.search(r"explain|describe|what does|how does|show|read", q):
            output, fn, args, term = addition.groups()
            return (
                head
                + f"First evaluate {fn}({args}). Add {term} to that result to obtain {output}. The addition happens outside {fn}.",
                refs,
            )
    if rows:
        for i, c in enumerate(d["chunks"]):
            if c["page"] != pn:
                continue
            for row in rows:
                prefix = row.split(" · ")[0]
                if (
                    len(prefix) > 10
                    and prefix in c["text"]
                    and re.search(r"\d\.\d", prefix)
                ):
                    from .dialogue import cite

                    refs.append(cite(d, i, prefix))
        paired = paired_rows(rows, label, q)
        if paired:
            return head + paired, refs
        terms = set(re.findall(r"[a-z]{3,}", q)) - {
            "table",
            "the",
            "are",
            "and",
            "which",
            "what",
            "for",
            "does",
            "compare",
            "data",
            "show",
            "from",
            "with",
            "how",
        }
        scores = [
            len(terms & set(re.findall(r"[a-z]{3,}", r.lower())))
            if re.search(r"\d\.\d", r)
            else 0
            for r in rows
        ]
        if max(scores, default=0) > 0 and not re.search(
            r"compare|highest|lowest|minimum|maximum|average|difference|all rows", q
        ):
            selected = [
                r for r, score in zip(rows, scores, strict=True) if score == max(scores)
            ]
            if len(selected) <= 3:
                rows = [r for r in rows[:3] if not re.search(r"\d\.\d", r)] + selected
                refs = refs[:1] + [
                    h for h in refs[1:] if any(h["quote"] in r for r in selected)
                ]
        head += (
            "Extracted rows in reading order (spacing and superscripts may be lost)\n"
            + "\n".join(rows[:35])[:2300]
            + "\n"
        )
    if kind == "figure" and not re.search(r"\b(?:exact|precise|exactly)\b", q):
        direct = caption_answer(label, q)
        if direct:
            return f"Figure {n} · Page {pn}\n" + direct, refs
        passages = explanation(d, pn, n, label, q)
        if passages:
            text = "\n".join(captions.readable(h["quote"]) for h in passages)
            return head + "The authors explain this figure on the same page\n" + text, refs + passages
        # Use only caption content present in the cited text.
        stated = captions.stated(label, q)
        if stated and stated in captions.readable(refs[0]["quote"]):
            return f"Figure {n} · Page {pn}\n" + stated, refs
        discussion = []
        from .dialogue import cite

        for i, c in enumerate(d["chunks"]):
            if c["page"] != pn or c["kind"] != "text":
                continue
            for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", c["text"]):
                if len(sentence) > 420 or sentence in label:
                    continue
                if not re.search(
                    r"higher|lower|greater|better|worse|increases?|decreases?",
                    sentence,
                    re.I,
                ):
                    continue
                terms = set(re.findall(r"[a-z]{4,}|\d+", label.lower()))
                shared = terms.intersection(
                    re.findall(r"[a-z]{4,}|\d+", sentence.lower())
                )
                if (
                    len(shared) >= 3
                    and any(t.isdigit() and len(t) > 1 for t in shared)
                    and re.search(r"error|accuracy|loss|performance", sentence, re.I)
                ):
                    discussion.append(sentence)
                    refs.append(cite(d, i, sentence))
        if discussion and re.search(
            r"trend|train|validation|performance|error|curves?|compar|difference|explain|show",
            q,
        ):
            return head + "The authors report on this page:\n" + "\n".join(
                discussion[:4]
            ), refs
    if kind == "figure" and re.search(r"\b(?:exact|precise|exactly)\b", q):
        return (
            head
            + "I can't verify exact plotted values from the caption. Check a supporting table or the original data.",
            refs,
        )
    if img and figures.model():
        # Show the printed caption while the image is being processed.
        yield {"delta": head, "sources": refs[:]}
        yield {"stage": "Checking the image…"}
        accepted = []
        try:
            prompt = (
                f"Answer this question about {kind} {n}: {q}. Read only that item. For a graph describe trends, never infer exact unlabeled values. For tables preserve column names, units and row labels. For equations explain the operations. Use the original image to check the reading order. Source context: "
                + head[:2000]
            )
            pixels = img() if callable(img) else img
            parts = figures.read_image(pixels, prompt, d["id"])
            if kind == "figure":
                # A complete sentence must pass the same caption guard before
                # appearing. Keep the unfinished tail private across tokens.
                tail = ""
                for part in parts:
                    tail += part
                    sentences = re.split(r"(?<=[.!?])\s+|\n+", tail)
                    tail = sentences.pop()
                    for sentence in sentences:
                        safe = supported_graph_sentences(sentence, label)
                        if safe:
                            prefix = " " if accepted else "Visual interpretation (check against the image)\n"
                            yield {"delta": prefix + safe}
                            accepted.append(safe)
                safe = supported_graph_sentences(tail, label)
                result = " ".join(accepted + ([safe] if safe else []))
                if not result:
                    return head + "No additional visual claims could be verified against the caption.", refs
            else:
                result = "".join(parts).strip()
            if result:
                if kind == "equation":
                    result = re.sub(
                        r"<(sup|sub)>(.*?)</\1>",
                        lambda m: ("^" if m[1] == "sup" else "_") + m[2],
                        result,
                    )
                    result = " ".join(
                        re.split(r"(?<=[.!?])\s+", result)[: 3 if "\n" in result else 2]
                    )
                if rows and not set(re.findall(r"\d+\.\d+", result)) <= set(
                    re.findall(r"\d+\.\d+", head)
                ):
                    return (
                        head
                        + "I couldn't verify the model's decimal values against the extracted rows.",
                        refs,
                    )
                return (
                    head + "Visual interpretation (check against the image)\n" + result,
                    refs,
                )
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            if kind == "figure" and accepted:
                raise
    return head + "No reliable visual reading available. Check the cited page.", refs
