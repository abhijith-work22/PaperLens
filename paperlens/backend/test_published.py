"""Run with a directory containing both original arXiv PDFs. No server needed."""

import sys
from pathlib import Path
from unittest.mock import patch
from app import indexing, scholarly

root = Path(sys.argv[1])
for name, counts, pages in [
    ("1512.03385.pdf", [14, 7, 2], [5, 1, 3]),
    ("1706.03762.pdf", [4, 5, 3], [8, 3, 4]),
]:
    path = root / name
    chunks, data = indexing.extract(path, lambda *_: None)
    doc = dict(id=name, title=name, chunks=chunks)

    def lookup(d, k, n, p):
        return scholarly.locate(root / d["id"], k, n, p)

    for kind, count, page, n in zip(
        ["table", "figure", "equation"], counts, pages, [2, 1, 1], strict=True
    ):
        labels = lookup(doc, kind, None, None)
        assert len(labels) == count, (name, kind, labels)
        assert lookup(doc, kind, n, None)[0] == page
        assert lookup(doc, kind, 999, None) == []
        assert lookup(doc, kind, n, page + 1) == []
    with patch.object(scholarly.figures, "model", return_value=""):
        answer, refs = scholarly.answer(
            doc,
            "compare the 34 layer error rates in table 2"
            if counts[0] == 14
            else "what are the bleu scores for transformer big in table 2",
            lookup,
        )
        expected = ["28.54", "25.03", "3.51"] if counts[0] == 14 else ["28.4", "41.8"]
        assert all(x in answer for x in expected), answer
        assert all(
            r["page"] == pages[0] and r["quote"] in chunks[r["index"]]["text"]
            for r in refs
        )
        result, citations = scholarly.answer(
            doc, "what is the exact value in figure 1", lookup
        )
        assert "can't verify" in result and citations[0]["page"] == pages[1]
    print(name, "PASS")
assert (
    scholarly.supported_graph_sentences(
        "The 56-layer model is higher. It reached 18%.", "56-layer model"
    )
    == "The 56-layer model is higher."
)
