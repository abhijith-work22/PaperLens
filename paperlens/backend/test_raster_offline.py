"""Guard against ambiguous traces, OCR gaps and unsupported numeric answers."""
from PIL import Image, ImageDraw
from app import raster
from unittest.mock import patch


def check():
    image = Image.new("RGB", (600, 400), "white")
    draw = ImageDraw.Draw(image)
    assert not raster.axes(image)
    draw.line([(60, 20), (60, 350), (580, 350)], "black", 3)
    origin = raster.axes(image)
    assert origin
    draw.line([(66, 170), (530, 310)], "blue", 4)
    assert raster.curves(image, origin) == {"blue": "falls"}
    draw.line([(66, 80), (530, 40)], "blue", 4)
    assert not raster.curves(image, origin)
    data = dict(text=["10", "20", "40"], conf=[95]*3, width=[10]*3, height=[10]*3,
                left=[40, 100, 160], top=[10]*3)
    with patch("pytesseract.image_to_data", return_value=data):
        assert not raster.tick_labels(image, origin)
        data["text"][-1] = "30"
        data["left"][-1] = 280
        assert not raster.tick_labels(image, origin)
    assert not raster.sequence([("CONV 1", 91, 20, 5), ("CONV 3", 92, 70, 5)])
    assert not raster.sequence([("CONV 1", 91, 20, 5), ("CONV 2", 24, 70, 5)])
    info = {"curves": {"blue": "falls"}, "ticks": {"x": ["10", "20", "30"]}}
    for q in ("red curve trend", "dashed blue curve", "y-axis ticks", "compare blue and red curves"):
        assert not raster.visual_answer(info, q)
    assert "can't verify" in raster.visual_answer(info, "blue curve at 17")
    print("PASS raster safeguards")


if __name__ == "__main__":
    check()
