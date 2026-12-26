"""Compare supported statements, retaining each document's original attribution."""

import itertools
from . import indexing, rag


def compare(papers):
    names = list(
        dict.fromkeys(g["label"] for p in papers for g in p["reading"]["knowledge"])
    )
    rows = []
    pools = []
    for p in papers:
        read = p["reading"]
        fields = {g["label"]: g["items"] for g in read["knowledge"]}
        fields["Key terms"] = read["terms"]
        p["fields"] = fields
        evidence = {}
        for category, items in fields.items():
            for item in items:
                h = item["source"]
                evidence.setdefault(h["quote"], (category, h))
        for g in read["summaries"]["section_wise"]:
            for item in g["items"]:
                h = item["source"]
                if h["kind"] == "text" and len(h["quote"]) >= 45:
                    evidence.setdefault(h["quote"], (g["label"], h))
        pool = list(evidence.values())[:120]
        pools.append(
            (pool, indexing.encode([h["quote"] for _, h in pool]) if pool else None)
        )
    for name in names + ["Key terms"]:
        rows.append(
            {"label": name, "cells": [p["fields"].get(name, []) for p in papers]}
        )
    links = []
    for (a, av), (b, bv) in itertools.combinations(pools, 2):
        if not a or not b:
            continue
        scores = av @ bv.T
        used = set()
        for pos in scores.argsort(axis=None)[::-1]:
            i, j = divmod(int(pos), len(b))
            if scores[i, j] < 0.50:
                break
            x, y = a[i], b[j]
            if x[0] in used or y[0] in used:
                continue
            overlap = set(rag.tokens(x[1]["quote"])) & set(rag.tokens(y[1]["quote"]))
            if not overlap:
                continue
            label = x[0] if x[0] == y[0] else x[0] + " / " + y[0]
            links.append(dict(label=label, sources=[x[1], y[1]]))
            used.update((x[0], y[0]))
            if len(used) >= 5:
                break
    contrasts = []
    for row in rows:
        present = [i for i, items in enumerate(row["cells"]) if items]
        absent = [i for i, items in enumerate(row["cells"]) if not items]
        if present and absent:
            contrasts.append(
                dict(
                    label=row["label"],
                    present=present,
                    absent=absent,
                    sources=[row["cells"][i][0]["source"] for i in present],
                )
            )
    return dict(
        papers=[dict(id=p["id"], title=p["title"]) for p in papers],
        rows=rows,
        links=links,
        contrasts=contrasts,
    )


def contrast_text(result, c):
    def titles(indexes):
        return ", ".join(result["papers"][i]["title"] for i in indexes)

    return f"{c['label']} — evidence found in {titles(c['present'])}. No supporting passage identified in {titles(c['absent'])}."
