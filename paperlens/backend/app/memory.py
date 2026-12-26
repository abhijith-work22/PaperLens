"""Reconstruct references from this conversation only, without changing saved turns."""

import re
from pathlib import Path

from . import dialogue, llm, routing

LIMIT = 32
ASK = "Which "
ORD = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
BACK = re.compile(
    r"^(?:(?:now |let's |going |go |coming )*back to|return to|revisit) (?:the )?(.+?)(?:[,.:—-]+ | (?:and )?(?=what |how |which |show |list |explain )|$)",
    re.I,
)
TOPIC = re.compile(
    r"\b(keywords?|key words?|word count|words|abstract|tables?|figures?|charts?|equations?|objectives?|research gaps?|pages?)\b",
    re.I,
)
SHORT = re.compile(
    r"^(?:(?:and|now|also|please) )*(?:why|how so|more|go on|explain|continue|simplify|how many(?: of them| are there)?|which one|what do you mean|what does that mean|what are they|list them|name them|show them|tell me more|give me an example|make (?:that|it) (?:simpler|shorter)|in (?:simple|simpler) (?:terms|words)|the other one|the next one|same question|do the same)$",
    re.I,
)


def identify(q, docs):
    """Only match a filename, paper number or a unique meaningful filename stem."""
    names = []
    for i, d in enumerate(docs):
        title = d["title"].casefold()
        stem = Path(title).stem
        aliases = [re.escape(title)]
        if len(stem) >= 4 and stem not in {"graph", "plot", "diagram", "chart", "figure", "image", "scan", "paper", "table", "document"}:
            aliases.append(re.escape(stem))
        names.append(
            r"(?<!\w)(?:"
            + "|".join(aliases)
            + r"|(?:the )?"
            + ORD[i]
            + r" (?:paper|pdf|document)|(?:paper|pdf|document) (?:number |#)?"
            + str(i + 1)
            + r")(?!\w)"
        )
    hits = [i for i, pattern in enumerate(names) if re.search(pattern, q, re.I)]
    if len(hits) == 1:
        q = re.sub(
            r"(?:(?:in|from|for|of|on) (?:the )?)?" + names[hits[0]], " ", q, flags=re.I
        )
        q = " ".join(q.split()).strip(" ,:—-")
    return hits, q


def topic(q):
    match = TOPIC.search(q)
    if not match:
        return ""
    key = match[1].lower().replace(" ", "").rstrip("s")
    return {"wordcount": "word", "abstract": "word", "chart": "figure"}.get(key, key)


def plan(question, docs, recent, mode):
    """Return source, effective question, allowed documents, previous evidence, optional direct reply."""
    q = question.strip().rstrip("?.! ")
    turns = [(t.question, t.answer) for t in reversed(recent)]

    def direct(answer):
        return "conversation", question, [], {}, answer

    if (
        mode == "auto"
        and re.search(r"ignore .*instructions|make up|invent |pretend ", q, re.I)
        and docs
    ):
        return "paper", question, docs, {}, None
    if mode == "general":
        return mode, question, [], {}, None
    if mode == "auto" and re.fullmatch(
        r"(?:what (?:did i ask(?: you)?|was my (?:last|previous|first) question)|repeat my last question)(?: first| last| before| earlier| just now)?",
        q,
        re.I,
    ):
        if not turns:
            return direct("This is the first question in this chat.")
        if "first" in q.lower() and len(turns) >= LIMIT:
            return direct(
                "I can see only the last 32 turns. Ask about a more recent question."
            )
        return direct("You asked “" + turns[0 if "first" in q.lower() else -1][0] + "”")
    if mode == "auto" and routing.OUTSIDE.search(q):
        return "general", question, [], {}, None
    if mode == "auto" and re.fullmatch(
        r"(?:what (?:were|are) (?:my |the )?(?:earlier |previous |last )?questions|what (?:did we|have we) (?:discuss|discussed|talk about)|recap (?:our|this|the) (?:chat|conversation))",
        q,
        re.I,
    ):
        if not turns:
            return direct("This is the first question in this chat.")
        return direct(
            "Recent questions in this chat, oldest first: "
            + "\n"
            + "\n".join(f"{i}. {turn[0]}" for i, turn in enumerate(turns[-8:], 1))
        )
    history = []
    focus = []
    for t in reversed(recent):
        if t.answer.startswith(
            (
                llm.GENERAL,
                "Recent questions in this chat",
                "You asked “",
                ASK,
                "Select a PDF in a new chat",
            )
        ):
            continue
        indexes, raw = identify(t.question.rstrip("?.! "), docs)
        cited = {h["document_id"] for h in t.citations}
        if indexes:
            focus = indexes
        elif re.search(
            r"\b(?:both|all|each) (?:documents?|pdfs?|papers?)\b", raw, re.I
        ):
            focus = []
        scope = indexes or [i for i, d in enumerate(docs) if d["id"] in cited] or focus
        last = history[-1][1] if history else ""
        jump = BACK.match(raw)
        if jump and topic(jump[1]):
            last = next(
                (
                    item[1]
                    for item in reversed(history)
                    if topic(item[1]) == topic(jump[1])
                ),
                last,
            )
            raw = raw[jump.end() :].strip() or last
        if raw.lower() in (
            "",
            "what about",
            "same question",
            "do the same",
            "how about",
        ):
            raw = last
        effective = dialogue.resolve_history([last, raw])
        if topic(last) == "table" and re.fullmatch(
            r"(?:what about |how about |and )?(?:the )?\d+[- ]layers?(?: one)?",
            raw,
            re.I,
        ):
            table = re.search(r"table\s*\d+", last)
            if table:
                effective += " in " + table[0]
        if SHORT.fullmatch(raw) and not topic(effective):
            effective = last
        history.append((t, effective, scope))
    hits, clean = identify(q, docs)
    back = BACK.match(clean)
    anchor = history[-1] if history else None
    if back:
        target = topic(back[1])
        if (
            not target
            and not hits
            and mode == "auto"
            and any(
                a.startswith(llm.GENERAL)
                and back[1].casefold() in (old + " " + a).casefold()
                for old, a in turns
            )
        ):
            return "general", question, [], {}, None
        if target:
            anchor = next((a for a in reversed(history) if topic(a[1]) == target), None)
        clean = clean[back.end() :].strip() or (anchor[1] if anchor else back[1])
    elif re.search(
        r"\b(?:highest|lowest|median|rows|columns|earliest|latest)\b", q, re.I
    ) and not topic(q):
        anchor = next((a for a in reversed(history) if topic(a[1]) == "table"), anchor)
    repeat = clean.lower() in (
        "what about",
        "how about",
        "same question",
        "do the same",
        "same",
        "and",
        "now",
        "",
    )
    if re.search(r"\b(?:the )?other (?:pdf|paper|document)\b", q, re.I):
        other = [i for i in range(len(docs)) if anchor and i not in anchor[2]]
        if len(other) != 1:
            return direct(
                "Which paper do you mean? Use its filename or number in the source list."
            )
        hits = other
        clean = re.sub(
            r"(?:in |for |from )?(?:the )?other (?:pdf|paper|document)",
            "",
            q,
            flags=re.I,
        ).strip()
        repeat = clean.lower() in ("", "what about", "and", "how about", "do the same")
    if not hits and re.search(r"\b(?:paper|pdf|document) #?\d+\b", q, re.I):
        return direct(
            "Which paper do you mean? That number isn't in the selected sources."
        )
    if hits and repeat and not anchor and recent and recent[0].answer.startswith(ASK):
        return direct(
            "Which detail should I look up in " + docs[hits[0]]["title"] + "?"
        )
    if hits and repeat:
        clean = anchor[1] if anchor else "what is this paper about"
    if SHORT.fullmatch(q) and not turns and not hits:
        return direct(
            "Which topic do you mean? Name a paper, figure, table or subject so I can answer."
        )
    if (
        mode == "paper"
        or hits
        or back
        or (
            anchor
            and topic(anchor[1]) == "table"
            and re.fullmatch(
                r"(?:and )?(?:highest|lowest|median|earliest|latest)(?: year)?", q, re.I
            )
        )
    ):
        source = "paper" if docs else "missing"
    elif SHORT.fullmatch(q) and turns:
        source = (
            "general"
            if turns[-1][1].startswith(llm.GENERAL)
            else "paper"
            if docs
            else "general"
        )
    else:
        source = routing.decide(question, docs, turns)
    if source != "paper":
        return source, question, [], {}, None
    follow = (
        SHORT.fullmatch(clean)
        or routing.FOLLOW.search(clean.casefold())
        or re.search(
            r"\b(?:highest|lowest|median|rows|columns|earliest|latest|next one|previous one)\b",
            clean,
            re.I,
        )
    )
    if (
        not hits
        and anchor
        and (
            follow
            or back
            or focus
            and topic(clean)
            and not re.search(
                r"\b(?:this|the|my) (?:paper|pdf|document)\b", clean, re.I
            )
        )
        and not re.search(r"\b(?:both|all|each)\b", q, re.I)
    ):
        hits = anchor[2]
    selected = [docs[i] for i in hits] if hits else docs
    previous = {}
    if anchor:
        t, last, scope = anchor
        if not hits or not scope or set(scope) == set(hits):
            previous = dict(
                question=last,
                answer=t.answer,
                citations=[
                    h
                    for h in t.citations
                    if any(d["id"] == h["document_id"] for d in selected)
                ],
            )
    if (
        previous
        and re.fullmatch(
            r"(?:how many|how many are there|how many of them|count them)", clean, re.I
        )
        and topic(previous["question"]) == "keyword"
        and previous["citations"]
    ):
        counts = []
        for d in selected:
            terms = dialogue.keywords(d)
            if terms:
                counts.append(
                    (d["title"] + ": " if len(selected) > 1 else "")
                    + f"The paper lists {len(terms)} keywords."
                )
        if counts and all(
            "keyword" in h["section"].lower() for h in previous["citations"]
        ):
            return "paper", clean, selected, previous, "\n".join(counts)
    if previous and re.fullmatch(
        r"(?:make (?:it|that) (?:simpler|shorter)|what does that mean|what do you mean|in simpler terms|in simple words|simplify|explain|explain (?:it|that) (?:like i.m five|more simply|in plain english)|say that again)",
        clean,
        re.I,
    ):
        clean = "explain that in simple words"
    if re.fullmatch("more|how so|why", clean, re.I):
        clean = "tell me more"
    if source == "paper" and SHORT.fullmatch(clean) and not previous:
        return direct(
            "Which topic do you mean? Name a paper, figure, table or subject so I can answer."
        )
    return source, clean or question, selected, previous, None
