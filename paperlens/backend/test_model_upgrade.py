"""Offline regression tests for short answers, exact evidence and extra model calls."""

from unittest.mock import patch

from app import dialogue, llm, rag


def check():
    text = (
        "The signal loses ﬁdelity because the sensor saturates at 5 m². "
        "To counteract this effect, the authors scale it by 1 √n."
    )
    chunk = dict(text=text, kind="text", page=1, section="Method")
    doc = dict(id="sample", title="example.pdf", chunks=[chunk], data=dict(tables=[], pages=1, figures=[]))
    assert text in list(rag.sentences([chunk], 0))
    assert rag.tokens("ﬁdelity") == rag.tokens("fidelity")
    hit = dict(quote=text, page=1, index=0, document_id="sample")
    question = "Why do the authors scale the signal?"
    with patch.object(rag, "candidates", return_value=[hit]), patch.object(
        llm, "choose", return_value=[0]
    ) as choose, patch.object(dialogue, "compose") as compose:
        answer, citations = dialogue.respond(None, [doc], question, {}, None, None, None)
        assert answer == "The signal loses fidelity because the sensor saturates at 5 m².", answer
        assert citations[0]["quote"] == text
        compose.assert_not_called()
        choose.reset_mock()
        choose.return_value = []
        assert not any("citation" in e for e in rag.answer(None, [doc], question))
        choose.assert_called_once()
    print("PASS causality, units, citation fidelity and duplicate selection")


if __name__ == "__main__":
    check()
