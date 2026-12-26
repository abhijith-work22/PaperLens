"""Local, isolated, end-to-end pipeline benchmark. Run from backend."""

import argparse, json, re, tempfile, time, hashlib
from collections import Counter
from pathlib import Path
from statistics import mean
from unittest.mock import patch
from app import analysis, indexing, rag, llm, dialogue, figures


def words(s):
    return re.findall(r"\w+", s.casefold())


def f1(n, a, b):
    return 2 * n / (a + b) if a + b else 0


def rouge(text, reference):
    a, b = words(text), words(reference)
    row = [0] * (len(b) + 1)
    for w in a:
        prev = row
        row = [0]
        for j, v in enumerate(b):
            row.append(prev[j] + 1 if w == v else max(prev[j + 1], row[-1]))
    return [
        f1(sum((Counter(a) & Counter(b)).values()), len(a), len(b)),
        f1(row[-1], len(a), len(b)),
    ]


def direct(prompt):
    shape = {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    }
    raw = llm.completion([{"role": "user", "content": prompt}], shape)
    result = json.loads(raw)["text"].strip()
    if not result:
        raise ValueError("Empty model response")
    return result


def run(root, spec, output):
    if llm.provider != "ollama":
        raise ValueError("Use local Ollama for this benchmark")
    cfg = json.loads(spec.read_text(encoding="utf8"))
    output.mkdir(parents=True, exist_ok=True)
    docs = {}
    summaries = []
    rows = []
    quiet = lambda *args: None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        store = indexing.ChromaStore(Path(tmp))
        for i, (name, ref) in enumerate(cfg["papers"].items()):
            if Path(name).name != name or not ref.strip():
                raise ValueError(name)
            units, data = indexing.extract(root / name, quiet)
            chunks = data["chunks"] = indexing.segments(units)
            data["sections"] = list(dict.fromkeys(c["section"] for c in chunks))
            key = str(i)
            store.replace(key, chunks, quiet)
            docs[name] = dict(id=key, title=name, chunks=chunks, data=data)
            summary = analysis.build(data, key, name)["summaries"]["short"]
            apptext = " ".join(
                item["text"] for group in summary for item in group["items"]
            )
            source = " ".join(c["text"] for c in chunks)
            plain = direct(
                "Summarize the following paper in three short sentences. Use only the text. Return JSON with field text.\n"
                + source[:7000]
            )
            summaries.append(
                dict(
                    paper=name,
                    sha256=hashlib.sha256((root / name).read_bytes()).hexdigest(),
                    characters=len(source),
                    plain=plain,
                    rag=apptext,
                    plain_scores=rouge(plain, ref),
                    rag_scores=rouge(apptext, ref),
                )
            )
            print("Summarized", name, flush=True)
        original = rag.candidates
        for i, case in enumerate(cfg["cases"]):
            q = case["question"]
            selected = [docs[k] for k in case.get("scope", docs)]
            gold = set(map(tuple, case["pages"]))
            if (
                not selected
                or bool(gold) != bool(case["reference"].strip())
                or any(
                    n not in [d["title"] for d in selected] or p < 1 for n, p in gold
                )
            ):
                raise ValueError(case)
            retrieved = set()

            def trace(*args):
                hits = original(*args)
                retrieved.update((h["paper"], h["page"]) for h in hits)
                return hits

            row = dict(question=q, answerable=bool(gold))
            for mode in ["rag", "plain"] if i % 2 else ["plain", "rag"]:
                start = time.perf_counter()
                if mode == "plain":
                    answer = direct(
                        "Answer in one sentence using your existing knowledge. If uncertain reply exactly '"
                        + rag.MISSING
                        + "'. Return JSON with field text.\n"
                        + q
                    )
                    parts = [answer]
                else:
                    with patch.object(rag, "candidates", trace):

                        def inspect(d):
                            return figures.inspect(
                                root / d["title"],
                                {t["page"] for t in d["data"]["tables"]},
                            )

                        answer, hits = dialogue.respond(
                            store,
                            selected,
                            q,
                            {},
                            lambda d: dialogue.native(root / d["title"]),
                            inspect,
                            lambda d, i: figures.render(
                                root / d["title"], inspect(d)[i]
                            ),
                        )
                    parts = [answer]
                    row["citations"] = hits
                seconds = time.perf_counter() - start
                refused = words(answer) == words(rag.MISSING)
                sources = [
                    " "
                    + " ".join(
                        words(
                            " ".join(
                                c["text"] for c in d["chunks"] if c["page"] == page
                            )
                        )
                    )
                    + " "
                    for d in selected
                    for page in {c["page"] for c in d["chunks"]}
                ]
                parts = [s for part in parts for s in re.split(r"(?<=[.!?])\s+", part)]
                supported = [
                    any(" " + " ".join(words(s)) + " " in src for src in sources)
                    for s in parts
                    if words(s)
                ]
                row[mode] = dict(
                    answer=answer,
                    seconds=seconds,
                    refused=refused,
                    faithfulness=mean(supported) if supported and not refused else None,
                    relevance=(0 if refused else rouge(answer, case["reference"])[0])
                    if gold
                    else None,
                )
            row.update(
                retrieved=sorted(retrieved),
                precision=len(gold & retrieved) / max(1, len(retrieved))
                if gold
                else None,
                recall=len(gold & retrieved) / len(gold) if gold else None,
            )
            rows.append(row)
            print(i + 1, q, row["rag"]["answer"][:65], flush=True)

    def avg(items):
        values = [v for v in items if v is not None]
        return round(mean(values), 5) if values else None

    stats = {}
    for m in ["plain", "rag"]:
        stats[m] = {
            k: avg(r[m][k] for r in rows)
            for k in ["seconds", "faithfulness", "relevance"]
        }
        stats[m].update(
            refusal=avg(r[m]["refused"] for r in rows if not r["answerable"]),
            coverage=avg(not r[m]["refused"] for r in rows if r["answerable"]),
            answered=sum(not r[m]["refused"] for r in rows),
            rouge1=avg(s[m + "_scores"][0] for s in summaries),
            rougeL=avg(s[m + "_scores"][1] for s in summaries),
        )
    stats["rag"].update({k: avg(r[k] for r in rows) for k in ["precision", "recall"]})
    report = dict(
        model=llm.model,
        questions=len(rows),
        positive=sum(r["answerable"] for r in rows),
        papers=len(docs),
        stats=stats,
    )
    for name, obj in [
        ("results", report),
        ("details", dict(questions=rows, summaries=summaries)),
    ]:
        (output / (name + ".json")).write_text(
            json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf8"
        )
    print(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("pdf_directory", "cases", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    run(args.pdf_directory, args.cases, args.output)
