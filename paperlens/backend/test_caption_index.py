"""Offline tests for indexed and legacy figures, exact evidence and model warm-up."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json

import pymupdf

from app import captions, dialogue, llm, scholarly


def check():
    label = "Figure 3: Solid lines denote speed, dashed lines denote altitude."
    records = {}
    captions.collect(records, 9, [(1, 2, 3, 4, "(b) panel title\n" + label, 0, 0)])
    records = json.loads(json.dumps(records))

    def forbidden(*args):
        raise AssertionError("Caption route rendered a page")

    assert captions.from_index(records, None, None, forbidden) == [(3, 9, label)]
    assert captions.from_index(records, 3, 4, forbidden) == []
    assert captions.from_index(records, 99, None, forbidden) == []
    assert captions.from_index({}, 1, None, forbidden) is None
    doc = dict(id="sample", title="Plot", chunks=[
        dict(kind="text", section="Results", text=label, page=9)
    ])

    def lookup(d, kind, n, page):
        return captions.from_index(records, n, page, forbidden)

    answer, refs = scholarly.answer(doc, "what do the solid and dashed lines represent in figure 3?", lookup)
    assert "speed" in answer and "altitude" in answer and refs[0]["quote"] == label
    assert "can't verify" in scholarly.answer(doc, "what is the exact value in figure 3", lookup)[0]
    for q in ["what do red lines denote", "which line is highest", "why does speed rise",
              "what is the exact speed", "what do solid lines and triangles mean"]:
        assert not captions.stated(label, q)
    assert not captions.stated("Figure 1: The inputs are concatenated.", "which inputs are added together?")
    assert not captions.stated("Figure 1: The learning rate is 3. Learning rate is 6.", "what is the learning rate?")
    assert captions.stated("Figure 1: A chart of test error. The axes are shared.", "what is the error?") is None
    with TemporaryDirectory() as temp:
        path = Path(temp) / "test.pdf"
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((30, 300), label)
            pdf.save(path)
        entry = scholarly.locate(path, "figure", 3, None)
        assert entry[:2] == (1, label)
        pn, box, text = scholarly._labels(path, "figure", "synthetic")[3]
        assert scholarly.render_known(path, 3, pn, box, text) == entry[3]

    doc["data"] = {}
    doc["chunks"][0]["text"] = "The model has two key inputs: elevation and speed."
    assert dialogue.explicit_list(doc, "list the two key inputs of the model")
    assert not dialogue.explicit_list(doc, "list the three key inputs of the model")
    doc["chunks"].append(dict(doc["chunks"][0], text="The model has two key inputs: time and speed."))
    assert not dialogue.explicit_list(doc, "list the two key inputs of the model")

    with patch.object(llm, "local_client") as client, patch.object(llm, "provider", "ollama"), patch.dict(
        "os.environ", {"OLLAMA_PRELOAD": "true"}
    ):
        with patch.object(llm, "url", "https://example.com"):
            llm.prepare_local()
            client.get.assert_not_called()
        with patch.object(llm, "url", "http://127.0.0.1:11434"):
            data = client.get.return_value.raise_for_status.return_value.json
            data.return_value = {"models": [{"name": "other"}]}
            llm.prepare_local()
            client.post.assert_not_called()
            data.return_value = {"models": []}
            llm.prepare_local()
            assert set(client.post.call_args.kwargs["json"]) == {"model", "stream", "keep_alive", "options"}
    print("PASS printed captions, unsupported requests, legacy crops, list ambiguity and local preload")


if __name__ == "__main__":
    check()
