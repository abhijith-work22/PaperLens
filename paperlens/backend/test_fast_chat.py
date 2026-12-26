"""Offline cache isolation, lazy rendering and verified streaming regressions."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import json
import tempfile
from pathlib import Path

import pymupdf
from app import dialogue, figures, llm, scholarly


def check():
    def read(data=b"a", prompt="what?", doc="one"):
        return "".join(figures.read_image(data, prompt, doc))

    with patch.object(figures, "model", return_value="vision") as model, patch.object(
        figures, "_infer", side_effect=lambda *args: iter(["x", " → y"])
    ) as infer, patch.object(figures, "monotonic", return_value=0) as clock:
        figures._readings.clear()
        assert read() == read() == "x → y" and infer.call_count == 1
        read(b"b")
        read(prompt="why?")
        read(doc="two")
        model.return_value = "other"
        read()
        assert infer.call_count == 5
        clock.return_value = 905
        read()
        assert infer.call_count == 6
        partial = figures.read_image(b"partial", "what?", "one")
        assert next(partial) == "x"
        partial.close()
        read(b"partial")
        assert infer.call_count == 8
        for n in range(70):
            read(str(n).encode())
        assert len(figures._readings) == 64
        figures._readings.clear()

    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(1) as worker:
        pdf = Path(folder) / "figure.pdf"
        label = "Figure 1. (left) Wind speed. (right) Temperature."
        with pymupdf.open() as file:
            file.new_page().insert_text((30, 300), label)
            file.save(pdf)
        doc = dict(id="sample", title="Figure", chunks=[
            dict(kind="text", section="Results", page=1, text=label)
        ])

        def lookup(d, kind, n, page):
            return worker.submit(scholarly.locate, pdf, kind, n, page, worker).result()

        with patch.object(scholarly, "render_region", side_effect=AssertionError):
            answer, refs = scholarly.answer(doc, "what does figure 1 show?", lookup)
            assert "Wind speed" in answer and refs[0]["quote"] == label
            answer, _ = scholarly.answer(doc, "what is the exact value in figure 1?", lookup)
            assert "can't verify" in answer
        with patch.object(figures, "model", return_value="vision"), patch.object(
            figures, "read_image", return_value=iter(["Wind speed increases. ", "It is 99", "%. ", "The line falls."])
        ):
            stream = scholarly.answer_stream(doc, "describe the curve in figure 1", lookup)
            prefix = ""
            while True:
                try:
                    prefix += next(stream).get("delta", "")
                except StopIteration as end:
                    answer, refs = end.value
                    break
            assert "Wind speed increases" in prefix and answer.startswith(prefix)
            assert "99" not in prefix + answer and "line falls" in answer

    first = "The system retrieves passages from the selected document."
    source = [{"quote": first}]
    raw = json.dumps({"answer": first + " It achieved 99% accuracy."})
    with patch.object(llm, "provider", "ollama"), patch.object(
        llm, "tokens", return_value=iter([raw[:-12], raw[-12:]])
    ), patch.object(llm, "completion", return_value='{"supported":true}'):
        stream = dialogue.compose_stream("Explain retrieval", source)
        assert next(stream) == {"delta": first}
        result = llm.finish(stream)
        assert result.startswith(first) and "99%" not in result
    print("PASS cache isolation, expiration, cancellation, caption routing and checked claims")


if __name__ == "__main__":
    check()
