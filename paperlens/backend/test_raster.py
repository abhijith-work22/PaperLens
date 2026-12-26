"""Run against an isolated server on 8011 with the two arXiv originals."""
import json
from pathlib import Path
import re
import sys
import tempfile
import time

import pymupdf as pdf
from test_support import account
from app import indexing


def render(source, target, page, rect, quality=None):
    with pdf.open(source) as doc, pdf.open() as output:
        original = doc[page-1]
        area = pdf.Rect(rect or original.rect)
        pix = original.get_pixmap(matrix=pdf.Matrix(4, 4), clip=area)
        pg = output.new_page(width=area.width, height=area.height)
        pixels = pix.tobytes("jpg", jpg_quality=quality) if quality else pix.tobytes("png")
        pg.insert_image(pg.rect, stream=pixels)
        assert not pg.get_text().strip()
        if quality:
            data = {}
            indexing.scan(pg, data)
            return data
        output.save(target)


def check(c, path, cases):
    start = time.perf_counter()
    key = c.post("documents/upload", params={"title": path.name},
                 content=path.read_bytes()).raise_for_status().json()[0]["id"]
    while time.perf_counter() - start < 300:
        doc = next(d for d in c.get("documents").raise_for_status().json() if d["id"] == key)
        assert doc["state"] != "failed", doc
        if doc["state"] == "ready":
            break
        time.sleep(.15)
    else:
        raise TimeoutError(path.name)
    indexed = time.perf_counter() - start
    for question, page, terms in cases:
        chat = c.post("chats", json={"document_ids": [key]}).raise_for_status().json()["id"]
        started = time.perf_counter()
        parts, refs, times = [], [], []
        with c.stream("POST", f"chats/{chat}/messages", json={"question": question, "mode": "auto"}) as res:
            res.raise_for_status()
            for line in res.iter_lines():
                event = json.loads(line)
                assert "error" not in event, event
                if "delta" in event:
                    parts.append(event["delta"])
                    times.append(time.perf_counter() - started)
                if "citation" in event:
                    refs.append(event["citation"])
        elapsed = time.perf_counter() - started
        saved = c.get("chats/" + chat).raise_for_status().json()["messages"][-1]
        answer = "".join(parts)
        assert event["done"] and answer == saved["answer"] == event["answer"]
        assert saved["citations"] == refs and refs
        assert all(h["document_id"] == key and h["page"] == page and h["quote"] for h in refs)
        assert all(t.casefold() in answer.casefold() for t in terms), answer
        print(path.name, "index", round(indexed, 3), "first", round(times[0], 3),
              "complete", round(elapsed, 3), "page", page, flush=True)
        if "many words" in question:
            assert 690 <= int(re.search(r"(\d+) words", answer)[1]) <= 760


def main(public, tmp):
    bn = public / "1502.03167.pdf"
    gan = public / "1511.06434.pdf"
    c = account()
    plot = tmp / "plot.pdf"
    diagram = tmp / "diagram.pdf"
    scan = tmp / "scan.pdf"
    render(bn, plot, 7, (63, 20, 310, 175))
    render(gan, diagram, 4, (102, 50, 510, 257))
    render(bn, scan, 1, None)
    ticks = ["5M", "10M", "15M", "20M", "25M", "30M"]
    labels = [f"CONV {i}" for i in range(1, 5)]
    check(c, plot, [
        ("What is the trend of the solid blue curve in the graph?", 1, ["blue", "rises", "levels off"]),
        ("What are the x-axis tick labels in this graph?", 1, [", ".join(ticks)]),
        ("What is the exact value at 5M in the graph?", 1, ["can't verify"]),
        ("What are the y-axis tick labels in this graph?", 1, ["0.4", "0.8"]),
    ])
    check(c, diagram, [
        ("How many CONV layers are shown in the diagram?", 1, ["4 numbered", *labels]),
        ("List the labeled stages in this diagram.", 1, labels),
    ])
    check(c, scan, [
        ("What is the title of this paper?", 1, ["Batch Normalization", "Reducing Internal Covariate Shift"]),
        ("What is internal covariate shift according to the paper?", 1, ["distribution", "changes during training"]),
        ("How many words are there?", 1, ["approximate", "OCR"]),
        ("Transcribe page 1", 1, ["OCR transcription", "Batch Normalization", "distribution"]),
    ])
    for quality in (80, 50):
        graph = render(bn, None, 7, (63, 20, 310, 175), quality)
        assert graph["curves"]["blue"] == "rises and then levels off", graph
        assert graph["ticks"]["x"] == ticks, graph
        assert graph["ticks"]["y"] == ["0.4", "0.5", "0.6", "0.7", "0.8"], graph
        assert render(gan, None, 4, (102, 50, 510, 257), quality)["series"]["CONV"] == labels
    print("PASS raster and recompression")
    check(c, bn, [("What does Figure 2 show?", 7, ["validation accuracy", "Inception"])])
    check(c, gan, [("What does Figure 1 show?", 4, ["generator", "LSUN"])])
    print("PASS originals")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(Path(sys.argv[1]), Path(folder))
