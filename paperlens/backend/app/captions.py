"""Printed figures extracted on the existing text pass, before line wrapping."""
import re

LABEL = re.compile(r"^(Figure|Fig\.?|Table|Chart|Diagram|Graph)\s*(\d{1,5})\s*[.:]", re.I)
PANEL = re.compile(r"^\s*\([a-z]\)\s*[^\n]{0,80}\n\s*", re.I)


def collect(found, number, blocks):
    for block in blocks:
        if block[6]:
            continue
        # Some publishers put a panel key and the caption in one block.
        text = " ".join(PANEL.sub("", block[4], count=1).split())
        match = LABEL.match(text)
        if match and match[1].lower() != "table":
            found.setdefault(str(int(match[2])), (number, list(block[:4]), text))


def from_index(found, number, page, render):
    if not found:
        return None
    if number is None:
        return [
            (int(key), pn, label)
            for key, (pn, _, label) in sorted(found.items(), key=lambda pair: int(pair[0]))
            if not page or page == pn
        ]
    item = found.get(str(number))
    if not item or (page and item[0] != page):
        return []
    pn, box, label = item
    return pn, label, [], lambda: render(pn, box, label)


# Preserve the original label and source offsets for citations. Repair only
# typographic ligatures and broken suffixes in the displayed prose.
def readable(text):
    text = text.translate(str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}))
    return re.sub(r"(?<=[a-z])- (tion|tions|ture|tures|ment|ments|ing|ed|ly|ward)\b", r"\1", text)


def stated(label, question):
    """Answer descriptive questions only where the caption states the relation."""
    body = readable(LABEL.sub("", label, count=1).strip())
    if not body or len(body) > 800:
        return
    q = re.sub(r"\b(?:figure|fig\.?|graph|diagram|chart)\s*#?\s*\d+\b", "", question.lower())
    q = " ".join(q.strip(" ?.!,").split())
    if re.search(r"\b(why|exact|precise|estimate|how many|how much|highest|lowest|greater|smaller|difference|before|after|except|not)\b", q):
        return
    # A stated attribute with an explicit value is distinct from an
    # estimate read off an axis. Require the whole attribute phrase.
    attribute = re.fullmatch(
        r"(?:what|which) (?:is|was) (?:the )?([a-z][a-z -]{2,50}?)(?: in| on| shown in)?", q
    )
    if attribute:
        field = attribute[1].removesuffix(" shown")
        if not re.search(r"\b(?:value|point|result|number|score)\b", field):
            pattern = re.compile(
                r"\b" + re.escape(field) + r"\b" +
                r"\s*(?:(?:is|of|was|equals)\s+)?(?:[a-z]\s*)?(?:=|:)?\s*[+-]?\d",
                re.I,
            )
            facts = [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", body) if pattern.search(s)]
            if len(facts) == 1:
                return facts[0]
    if re.fullmatch(r"(?:what does show|what is shown in|describe|explain|summarize|what is about|show)(?: in simple (?:words|terms))?", q):
        if len(body) >= 80 and re.search(
            r"\b(?:denotes?|represents?|indicates?|consists?|shows?|corresponds?|uses?|is|are|precede|follows?|referred to|takes?|encodes?|left|right)\b", body, re.I
        ):
            return body
        return
    # Require coverage of all named series, axes or components. This prevents
    # matching a legend question about a color or metric absent from the label.
    if not re.match(r"^(what|which|explain|describe|identify|list|how are|how is)\b", q):
        return
    def words(s):
        return {w.removesuffix("s") if len(w) > 3 else w for w in re.findall(r"[a-z]+|\d+", s.lower())}
    core = words(q) - words(
        "what which who does do is are how the a an of and in on for by from to this that "
        "mean represent denote indicate show stand describe explain identify list"
    )
    matches = []
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", body):
        terms = words(sentence)
        if re.search(r"\b(?:sum|added|adding|combination|concatenation)\b", sentence, re.I):
            targets = core - words("added together summed combined form make up plus")
            if targets and targets <= terms and re.search(r"\b(?:added|together|summed|combined|sum|make up|form)\b", q):
                if "concatenation" in terms and re.search(r"added|sum", q):
                    continue
                matches.append((targets, sentence))
        elif re.search(r"\b(?:denotes?|represents?|indicates?|corresponds?|axis|legend|stands? for|measures?|encodes?|referred to as|labeled|labelled|depicts?)\b", sentence, re.I):
            if core & terms:
                matches.append((core, sentence))
    if matches:
        needed = set.union(*(target for target, _ in matches))
        selected = " ".join(dict.fromkeys(s for _, s in matches))
        if needed and needed <= words(selected) and len(selected) <= 600:
            return selected
