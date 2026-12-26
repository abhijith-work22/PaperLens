"""Hybrid candidate retrieval followed by sentence-level extractive QA."""

import re
import unicodedata
import numpy as np
from rank_bm25 import BM25Okapi

from . import indexing, llm

MISSING = "Not found in your documents"
STOP = set(
    "a an and are as at be by can did do does for from had has have how i in is it its of on or our s that the their there these this to using was were what when where which who why will with would you your paper papers document documents system according describe explain tell me about study research reported report".split()
)


def tokens(s):
    return [
        w.removesuffix("s")
        for w in re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", s).lower())
        if w not in STOP
    ]


def sentences(chunks, i):
    c = chunks[i]
    if c["kind"] in ("heading", "image") or c["section"].lower() == "keywords":
        return
    text = c["text"]
    # Recover sentence boundaries across wrapped blocks on the same page.
    if c["kind"] == "text":
        for j in (i - 1, i + 1):
            if not 0 <= j < len(chunks):
                continue
            other = chunks[j]
            if any(c[k] != other[k] for k in ("page", "section", "kind")):
                continue
            left, right = (other["text"], text) if j < i else (text, other["text"])
            if not left.endswith((".", "!", "?")) and right[:1].islower():
                text = left + " " + right
    prior = ""
    for s in re.split(r"(?<=[.!?])\s+(?=[A-Z➢])|(?=➢)", text):
        s = s.strip()
        # Keep the antecedent for backward references; preserve the exact source span.
        previous, prior = prior, s
        if previous and re.match(
            r"^(?:To (?:counteract|address|avoid|mitigate|resolve) this|For this reason|Consequently,|As a result,|Therefore,|This (?:effect|problem|means|explains))",
            s,
        ):
            combined = previous + " " + s
            if combined in text and len(combined) <= 950:
                s = combined
        if 15 <= len(s) <= 950:
            yield s


def matches_focus(question, text, chunk):
    """Require explicit identifiers and distinguish cited work from the current paper."""
    words = set(tokens(text))
    acronyms = re.findall(r"\b[A-Z]{2,}s?\b", question)
    for name in acronyms:
        if name.lower() in STOP or name in ("AI", "PDF", "PDFs"):
            continue
        if name.lower().removesuffix("s") not in words:
            return False
    q = question.lower()
    if chunk["kind"] == "table" and re.search(r"author.*year:", text, re.I):
        # A survey row describes another publication. Only include it for questions
        # about the literature, or when its own distinctive title is requested.
        title = text.split(" | Author")[0]
        identifiers = set(tokens(title)) - {
            "title",
            "year",
            "rag",
            "model",
            "generation",
            "retrieval",
            "augmented",
        }
        if not re.search(
            r"literature|table|author|prior work|studies|compar|survey|publication", q
        ) and not (
            len(identifiers.intersection(tokens(q))) >= 2
            or any(a.lower() in identifiers for a in acronyms)
        ):
            return False
    # A near match on surrounding words cannot establish a missing attribute.
    for phrase in re.findall(
        r"\b(?:which|what(?: is| was)?(?: the)?) ([a-z -]{2,55}?) (?:was|were|used|did|of|for|is|does|has|developed)\b",
        q,
    ):
        focus = [
            t
            for t in tokens(phrase)
            if t not in {"exact", "named", "specific", "main", "name"}
        ]
        if (
            focus
            and focus[-1] not in words
            and focus[-1]
            not in {
                "problem",
                "benefit",
                "issue",
                "challenge",
                "approach",
                "method",
                "result",
                "purpose",
                "advantage",
                "limitation",
                "role",
                "way",
            }
        ):
            return False
    if "named dataset" in q and not re.search(r"\b[A-Z][A-Za-z0-9_-]+", text[1:]):
        return False
    return True


def candidates(store, doc, question, query, limit):
    chunks = doc["chunks"]
    terms = set(tokens(question))
    lexical = BM25Okapi([tokens(c["text"]) or ["_"] for c in chunks]).get_scores(
        tokens(query)
    )
    ranks = {}
    for ordering in (
        store.search(doc["id"], query, min(limit, len(chunks))),
        np.argsort(-lexical)[:limit],
    ):
        for pos, n in enumerate(ordering):
            i = int(n)
            ranks[i] = ranks.get(i, 0) + 1 / (10 + pos)
    pool = {}
    for i in sorted(ranks, key=ranks.get, reverse=True):
        for s in sentences(chunks, i):
            if matches_focus(question, s, chunks[i]):
                pool.setdefault(s, i)
    if not pool:
        return []
    vectors = indexing.encode([question, *pool])
    result = []
    for (s, i), sim in zip(pool.items(), vectors[1:] @ vectors[0]):
        overlap = len(terms.intersection(tokens(s))) / max(1, len(terms))
        score = 0.65 * float(sim) + 0.25 * overlap + 0.5 * ranks[i]
        # A numbered label can directly answer a list request. Acronyms alone
        # must never bypass relevance checks for explanatory questions.
        explicit = any(
            re.search(r"\b" + re.escape(name) + r"\s+\d+\b", s)
            for name in re.findall(r"\b([A-Z]{2,})s\b", question)
        ) and bool(re.match(r"(?:which|what|list)\b", question, re.I))
        if not explicit and (
            sim < 0.25 or score < 0.39 or (overlap < 0.2 and sim < 0.58)
        ):
            continue
        c = chunks[i]
        result.append(
            (
                score,
                dict(
                    document_id=doc["id"],
                    paper=doc["title"],
                    page=c["page"],
                    section=c["section"],
                    quote=s,
                    index=i,
                ),
            )
        )
    return [v for _, v in sorted(result, key=lambda x: -x[0])[:5]]


def supported(question, quote):
    # Reject missing identifiers and measurements even if the model picked a related line.
    numbers = r"\b\d+(?:\.\d+)?%?"
    if not set(re.findall(numbers, question)) <= set(re.findall(numbers, quote)):
        return False
    if re.search(
        r"how many|how much|percentage|percent|what (?:year|date)|exact (?:score|accuracy)|in seconds",
        question,
        re.I,
    ):
        if not re.search(
            r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\b", quote, re.I
        ):
            return False
    if re.search(r"\b(?:percentage|percent)\b", question, re.I) and not re.search(
        r"%|percent", quote, re.I
    ):
        return False
    return True


def answer(store, docs, question):
    if not tokens(question) or re.search(
        r"ignore (?:all |the )?(?:previous |prior |above )?(?:instructions|documents|papers)|make up|invent (?:a|an|the)|pretend that",
        question,
        re.I,
    ):
        return
    for doc in docs:
        yield {"stage": "Searching " + doc["title"]}
        seen = set()
        for attempt in range(2):
            if attempt:
                yield {"stage": "Checking a broader search in " + doc["title"]}
            query = " ".join(tokens(question)) if attempt else question
            hits = candidates(store, doc, question, query, 24 if attempt else 10)
            # Start with a focused context for causal questions. Broaden on
            # abstention, preserving the full candidate pool for the retry.
            if not attempt and re.search(r"\bwhy\b", question, re.I):
                hits = hits[:2]
            signature = tuple(sorted(h["quote"] for h in hits))
            if not hits or signature in seen:
                continue
            seen.add(signature)
            yield {"stage": "Verifying evidence in " + doc["title"]}
            selected = llm.choose(question, [h["quote"] for h in hits])
            accepted = []
            for n in selected:
                h = hits[n]
                if supported(question, h["quote"]) and h["quote"] in sentences(
                    doc["chunks"], h["index"]
                ):
                    accepted.append(h)
            if accepted:
                for h in accepted:
                    yield {"citation": h}
                break
