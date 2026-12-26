"""Controlled location test for hierarchical coverage. These are fictional inputs."""

from test_support import account
import time
import pymupdf


def check():
    c = account()
    with pymupdf.open() as d:
        for i in range(1, 26):
            p = d.new_page()
            title = {1: "Introduction", 13: "Results", 25: "Future work"}.get(
                i, "Method"
            )
            p.insert_text((60, 70), title)
            for j in range(8):
                text = f"We used a calibration procedure for sensor {i} in trial {j}."
                if i == 13 and j == 3:
                    text = "The results showed that the measured error decreased by 17 percent."
                if i == 25 and j == 0:
                    text = "Future work will examine additional sensor types."
                p.insert_text((60, 120 + j * 45), text)
        key = (
            c.post(
                "documents/upload",
                params=dict(title="Synthetic coverage check.pdf"),
                content=d.tobytes(),
            )
            .raise_for_status()
            .json()[0]["id"]
        )
    base = "documents/" + key + "/"
    for _ in range(180):
        info = c.get(base + "status").json()
        if info["state"] == "ready":
            break
        assert info["state"] != "failed", info
        time.sleep(1)
    result = c.get(base + "summaries").raise_for_status().json()["modes"]
    for mode in ("short", "detailed", "section_wise"):
        items = [item for group in result[mode] for item in group["items"]]
        assert any(
            i["source"]["page"] == 13 and "17 percent" in i["text"] for i in items
        ), mode
        print(mode, "retained the page 13 result")
    print("25-page synthetic coverage check passed")


if __name__ == "__main__":
    check()
