"""Classify each turn independently. Missing document facts stay missing."""

import json
import re

import httpx

from . import llm, rag

DOCUMENT = re.compile(
    r"\b(?:pdfs?|papers?|documents?|authors?|abstract|sections?|appendix|citations?|"
    r"keywords?|key words?|word count|how many words|pages?|references|bibliography|"
    r"scanned pdf|[xy][- ]axis|tick labels|plotted|curves?|legend|figures?|fig\.|tables?|diagrams?|charts?|graphs?|plots?|equations?|formulas?|"
    r"methodology|dataset|experiments?|findings|limitations|objectives?|research gaps?|"
    r"future (?:work|scope)|expected outcomes|the (?:data|results|system|project|study|model)|"
    r"was used|were used|according to|in this study|summari[sz]e|summary|"
    r"how often|how many times|ignore .*instructions|invent a|make up)\b"
)
FOLLOW = re.compile(
    r"\b(?:it|its|them|they|their|those|these|that|there|he|she|his|her)\b|"
    r"^(?:and |what about |how about |why$|how so|tell me more|explain more|"
    r"continue|simplify|go on|in simple|how many$|the (?:first|next|second))"
)
OUTSIDE = re.compile(
    r"^(?:in general|unrelated question|outside (?:of )?the (?:paper|pdf)|"
    r"using (?:your )?general knowledge|without (?:using )?(?:the |my )?(?:paper|pdf)|"
    r"write (?:me )?(?:a|an) (?:poem|story|email|program)|tell me a joke)\b"
)


def decide(question, docs, turns):
    q = " ".join(question.casefold().split()).strip(" ?.!")
    explicit = re.search(
        r"\b(?:this|the|my|uploaded|attached|our|these|selected) (?:pdfs?|papers?|documents?|studies|study|authors?|dataset|experiment|project|results|report)\b|\b(?:table|fig(?:ure)?\.?|equation|chart|page|section)\s*\(?\d+",
        q,
    )
    if (
        re.fullmatch(
            r"(?:what(?: is|'s) this about|give me an overview|overview|summari[sz]e this|what does this (?:mean|say))",
            q,
        )
        and not turns
    ):
        return "paper" if docs else "missing"
    if explicit and not re.search(r"^(?:outside|without)", q):
        return "paper" if docs else "missing"
    if OUTSIDE.search(q):
        return "general"
    if not docs:
        return (
            "missing"
            if re.search(r"\b(?:uploaded|attached|pdfs?|word count|keywords?)\b", q)
            else "general"
        )
    if re.search(
        r"^(?:what (?:is|are)|define|explain) (?:a |an )?(?:bar charts?|graphs?|pie charts?|quadratic equations?|tables?|pdfs?|datasets?|research papers?)$",
        q,
    ):
        return "general"
    if DOCUMENT.search(q):
        return "paper"
    if re.fullmatch(r"[\d\s+*/().^%-]+", q):
        return "general"
    if re.search(r"\b(?:capital of|currency of|weather in)\b", q) and not re.search(
        r"\b(?:its|their|this|that)\b", q
    ):
        return "general"
    if re.match(
        r"^(?:and |now )?(?:how do i|how to|write (?:a|an)|tell me a joke|what is the capital of) ",
        q,
    ) and not re.search(r"\b(?:it|them|this|that)\b", q):
        return "general"
    if turns and (
        FOLLOW.search(q)
        or re.search(
            r"\b(?:highest|lowest|mean|median|average|rows|columns|earliest|latest)\b",
            q,
        )
    ):
        return "general" if turns[-1][1].startswith(llm.GENERAL) else "paper"
    terms = set(rag.tokens(q)) - {
        "please",
        "give",
        "main",
        "example",
        "simple",
        "mean",
        "define",
    }
    if terms:
        # Topic overlap keeps short requests like "RAG?" grounded.
        for doc in docs:
            for chunk in doc["chunks"]:
                shared = terms.intersection(rag.tokens(chunk["text"]))
                if shared and (
                    shared == terms
                    or len(shared) >= 2
                    and len(shared) * 2 >= len(terms)
                ):
                    return "paper"

    if re.match(
        r"^(?:what is|what are|define|explain|who is|who won|how to|how do i) ", q
    ) and not re.search(
        r"\b(?:accuracy|training|used|achieved|proposed|reported|method|algorithm|their|they|main|score|version|model|data|system|project|result|improvements?)\b",
        q,
    ):
        return "general"
    # Share only source labels with the classifier, never document contents.
    try:
        raw = llm.completion(
            [
                {
                    "role": "system",
                    "content": "Classify the current question, do not answer it. For a brief continuation prefer the latest source. For a new topic ignore earlier sources. Choose general for independent knowledge, tutoring, writing, everyday questions or coding. Choose paper for any question requiring evidence about a specific study, its claims, measurements or what was done. If unsure choose paper.",
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "recent_sources": [
                                "general" if a.startswith(llm.GENERAL) else "paper"
                                for _, a in turns[-4:]
                            ],
                            "question": question,
                        }
                    ),
                },
            ],
            {
                "type": "object",
                "properties": {
                    "source": {"type": "string", "enum": ["paper", "general"]}
                },
                "required": ["source"],
            },
            32,
        )
        if json.loads(raw)["source"] == "general":
            return "general"
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        pass
    return "paper"
