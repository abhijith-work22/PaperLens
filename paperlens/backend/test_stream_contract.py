"""Offline checks for interrupted NDJSON, Unicode and caption grounding."""
from unittest.mock import patch
import json
import httpx

from app import llm, scholarly


def check():
    def replay(events):
        def respond(request):
            assert json.loads(request.content)["stream"]
            return httpx.Response(200, text="\n".join(json.dumps(x) for x in events))

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            with patch.object(llm, "local_client", client):
                return list(llm.tokens([], 40))

    start = {"message": {"content": "Δ"}}
    assert replay([start, {"message": {"content": " → 3"}, "done": True}]) == ["Δ", " → 3"]
    for end in ([], [{"error": "model error"}], [{"done": True, "done_reason": "length"}]):
        try:
            replay([start, *end])
        except ValueError:
            continue
        raise AssertionError("Truncated model output accepted")

    label = "8-layer and 12-layer models. The shallower model has lower training error."
    q = "which model has lower training error in figure 3?"
    assert "8-layer model" in scholarly.caption_answer(label, q).replace("network", "model")
    assert not scholarly.caption_answer(label, q.replace("training", "test"))
    assert not scholarly.caption_answer(label, q.replace("lower", "higher"))
    assert not scholarly.caption_answer(label + " Another 24-layer model.", q)
    assert not scholarly.caption_answer(label, q + " at epoch 30")
    print("PASS Unicode, interruption, truncation and ambiguous caption checks")


if __name__ == "__main__":
    check()
