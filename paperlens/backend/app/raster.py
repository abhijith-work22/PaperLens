"""Local measurements on raster pages. No PDF text or captions are inputs."""
import re
from collections import defaultdict

import numpy as np


def axes(image):
    """Find a dark left and bottom axis with a common origin."""
    gray = np.asarray(image.convert("L"))
    h, w = gray.shape
    dark = gray < 175
    x = int(dark.sum(0).argmax())
    y = int(dark.sum(1).argmax())
    if not (.015*w < x < .32*w and .62*h < y < .99*h):
        return
    if dark[:y, x].sum() < .48*h or dark[y, x:].sum() < .52*w:
        return
    if not dark[y-3:y+2, x-1:x+4].any():
        return
    return x, y


def tick_labels(image, origin):
    """Validate both value and position spacing before reporting printed ticks."""
    import pytesseract as ocr
    x, y = origin
    w, h = image.size
    result = {}
    for axis, crop in (("x", (x, y+6, w, h)), ("y", (0, 0, x-4, h))):
        if min(crop[2]-crop[0], crop[3]-crop[1]) < 12:
            continue
        data = ocr.image_to_data(image.crop(crop).convert("L"), config="--psm 6",
                                 output_type=ocr.Output.DICT, timeout=10)
        ticks = []
        for i, word in enumerate(data["text"]):
            m = re.fullmatch(r"([−-]?\d+(?:\.\d+)?)([%kKMG]?)", word)
            if not m or float(data["conf"][i]) < 55:
                continue
            pos = (data["left"][i]+data["width"][i]/2 if axis == "x"
                   else -(data["top"][i]+data["height"][i]/2))
            ticks.append((pos, float(m[1].replace("−", "-")), m[2], word))
        ticks.sort()
        if len(ticks) < 3 or len({t[2] for t in ticks}) != 1:
            continue
        dist, values = (np.diff([t[i] for t in ticks]) for i in (0, 1))
        if (np.all(dist > 3) and np.all(values > 0) and np.allclose(values, values[0], rtol=.005)
                and np.allclose(dist, np.median(dist), rtol=.16, atol=3)):
            result[axis] = [t[3] for t in ticks]
    return result


def curves(image, origin):
    """Measure only continuous colored traces. Omit ambiguous or crossing series."""
    from scipy import ndimage
    x, y = origin
    rgb = np.asarray(image.convert("RGB"))[:y, x+2:].astype(np.int16)
    h, w = rgb.shape[:2]
    out = {}
    for channel, color in enumerate(("red", "green", "blue")):
        mask = rgb[:, :, channel] - np.maximum(
            rgb[:, :, (channel+1)%3], rgb[:, :, (channel+2)%3]) > 65
        labels, count = ndimage.label(mask, structure=np.ones((3, 3)))
        if not count or count > 8000:
            continue
        objects = ndimage.find_objects(labels)
        lines = [(i, sy, sx) for i, (sy, sx) in enumerate(objects, 1)
                 if sx.stop - sx.start >= .13*w]
        if len(lines) != 1:
            continue
        i, sy, sx = lines[0]
        trace = labels[sy, sx] == i
        top = trace.argmax(0)
        bottom = trace.shape[0] - 1 - trace[::-1].argmax(0)
        if (np.percentile(bottom - top, 85) > .055*h
                or np.mean(bottom - top + 1 - trace.sum(0) > 2) > .16):
            continue
        # Use image coordinates only. Never interpolate a numeric y-value.
        levels = [-float(np.median(a)) for a in np.array_split((top + bottom)/2, 8)]
        change = levels[-1] - levels[0]
        if abs(change) < .055*h:
            continue
        if min(np.diff(levels) * np.sign(change)) < -.03*h:
            continue
        movement = "rises" if change > 0 else "falls"
        if abs(levels[-1] - levels[-3]) < abs(change)*.12:
            movement += " and then levels off"
        out[color] = movement
    return out


def describe(image):
    origin = axes(image)
    if not origin:
        return {}
    result = {"curves": curves(image, origin)}
    try:
        result["ticks"] = tick_labels(image, origin)
    except (RuntimeError, OSError):
        result["ticks"] = {}
    return result


def sequence(rows):
    groups = defaultdict(list)
    for text, confidence, x, y in rows:
        m = re.fullmatch(r"([A-Za-z]{2,16})[ _-]?(\d{1,2})", text)
        if m and confidence >= 70:
            groups[m[1].upper()].append((int(m[2]), x, y, text))
    result = {}
    for key, items in groups.items():
        items.sort()
        if len(items) < 2 or [r[0] for r in items] != list(range(1, len(items)+1)):
            continue
        if any(np.all(np.diff([r[k] for r in items]) > 0) for k in (1, 2)):
            result[key] = [r[3] for r in items]
    return result


def visual_answer(info, q):
    if re.search(r"\b(?:at|when|above|below|between)\s+(?:x\s*=\s*)?[-+]?\d", q) or re.search(
        r"\b(?:exact|precise|estimated?|interpolat\w*)\b.*\b(?:value|coordinate|percent|point|reading)s?\b", q
    ):
        return "I can't verify an exact plotted value from a scan. Tick labels alone do not identify a data point."
    if re.search(r"\b(exact|estimate|interpolate|why|compare|versus|difference|at \d|before|after)\b", q):
        return
    ticks = info.get("ticks", {})
    if re.fullmatch(r"(?:explain|describe|analy[sz]e|what does|show)(?: this| the)? (?:figure|chart|graph|plot)(?: \d+)?(?: show| in simple terms)?", q):
        lines = [f"The {color} trace {trend} from left to right."
                 for color, trend in info.get("curves", {}).items()]
        if lines:
            lines.extend(f"Visible {a}-axis ticks (OCR) — " + ", ".join(values) + "."
                         for a, values in ticks.items())
            return " ".join(lines)
    if re.search(r"\b(ticks?|labels?|scales?|marks?|numbers?)\b", q):
        axis = re.findall(r"\b([xy])[- ]?axis\b", q)
        if len(axis) == 1 and axis[0] in ticks:
            a = axis[0]
            return f"The visible {a}-axis ticks read " + ", ".join(ticks[a]) + " (OCR)."
    if re.search(r"\b(trend|curve|increases?|decreases?|rises?|falls?|change|direction|slope)\b", q):
        colors = re.findall(r"\b(blue|red|green|black|orange|pink|yellow|purple|gray)\b", q)
        if len(colors) == 1 and colors[0] in info.get("curves", {}) and not re.search(r"dashed|dotted|points?|markers?", q):
            color = colors[0]
            return f"From left to right, the continuous {color} curve {info['curves'][color]}. This is a visual trend from the plotted pixels."
    if re.search(r"\b(how many|count|list|which|what are|name)\b", q):
        for name, labels in info.get("series", {}).items():
            if re.search(r"\b(?:before|following|between|after|only|except|without|excluding|hidden|activated)\b", q):
                continue
            if re.search(r"\b"+re.escape(name)+r"\b", q, re.I) or (
                len(info["series"]) == 1 and re.search(r"\blabel(?:l)?ed (?:stages|steps)\b", q)
            ):
                return f"I can read {len(labels)} numbered {name} labels (OCR) — " + ", ".join(labels) + "."


def from_image(pixels, q):
    """Read a standalone image crop when page-level OCR was unnecessary."""
    from io import BytesIO
    from PIL import Image
    import pytesseract as ocr

    try:
        with Image.open(BytesIO(pixels)) as im:
            info = describe(im)
            if re.search(r"\b(?:layers?|stages|steps)\b", q):
                data = ocr.image_to_data(im, config="--psm 11", output_type=ocr.Output.DICT, timeout=10)
                groups = defaultdict(list)
                for i, text in enumerate(data["text"]):
                    if text.strip():
                        groups[tuple(data[k][i] for k in ("block_num", "par_num", "line_num"))].append(i)
                info["series"] = sequence([
                    (" ".join(data["text"][i] for i in ids), min(float(data["conf"][i]) for i in ids),
                     data["left"][ids[0]], data["top"][ids[0]])
                    for ids in groups.values()
                ])
            return visual_answer(info, q)
    except (OSError, RuntimeError, ValueError):
        return None
