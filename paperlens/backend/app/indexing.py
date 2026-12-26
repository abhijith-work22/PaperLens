"""Page-aware extraction. All PyMuPDF work runs on a single worker."""
import os
import re
from functools import lru_cache
from pathlib import Path
from threading import Lock

model_lock = Lock()

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REV = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
HEADING = re.compile(r"^(?:[\d.]+\s+)?(?:abstract|keywords?|introduction|background|related work|methods?|materials and methods|methodology|results|discussion|conclusions?|limitations|future work|references|acknowledgements?|experiments?)$", re.I)
MATH = re.compile(r"[∑∏∫√≈≤≥≠∇∞]|[\w)}]\s*=\s*[-+(\w]")


def clean(text):
    return " ".join(text.split())


def scan(page, details=None):
    import pymupdf
    import pytesseract as ocr
    from PIL import Image
    from . import raster

    if os.getenv("TESSERACT_CMD"):
        ocr.pytesseract.tesseract_cmd = os.environ["TESSERACT_CMD"]
    longest = max(page.rect.width, page.rect.height)
    scale = min(3, 3200 / longest)
    full = not page.get_text().strip() and any(
        pymupdf.Rect(i["bbox"]).get_area() >= .88 * page.rect.get_area()
        for i in page.get_image_info()
    )
    if full and longest < 500:
        scale = min(5, 1800 / longest)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale),
                          colorspace=pymupdf.csRGB if full else pymupdf.csGRAY)
    image = Image.frombytes("RGB" if full else "L", (pix.width, pix.height), pix.samples)
    gray = image.convert("L")

    def recognize(config):
        data = ocr.image_to_data(gray, config=config, output_type=ocr.Output.DICT, timeout=90)
        lines = {}
        for i, word in enumerate(data["text"]):
            if not word.strip():
                continue
            key = tuple(data[k][i] for k in ("block_num", "par_num", "line_num"))
            x, y, w, h = (data[k][i]/scale for k in ("left", "top", "width", "height"))
            rect = pymupdf.Rect(x, y, x+w, y+h) * page.derotation_matrix
            box, words, conf = lines.setdefault(key, (rect, [], []))
            box.include_rect(rect)
            words.append(word)
            conf.append(float(data["conf"][i]))
        return [(list(box), clean(" ".join(words)), min(conf)) for box, words, conf in lines.values()]

    rows = recognize("")
    if full:
        info = details if details is not None else {}
        info["full"] = True
        count = sum(len(t.split()) for _, t, _ in rows)
        if count < 85:
            info["visual"] = True
            info["box"] = list(page.rect * page.derotation_matrix)
            info.update(raster.describe(image))
            sparse = recognize("--psm 11")
            info["series"] = raster.sequence([(t, c, b[0], b[1]) for b, t, c in sparse])
            # Add missing labels, never double-count overlapping OCR passes.
            for b, text, conf in sparse:
                if conf < 65 or not re.search(r"\w", text):
                    continue
                if not any(pymupdf.Rect(b).intersects(pymupdf.Rect(old)) for old, _, _ in rows):
                    rows.append((b, text, conf))
        elif page.number == 0:
            # Titles generally have larger type and sit above the author block.
            import statistics
            heights = [b[3]-b[1] for b,t,c in rows if len(t) >= 20 and b[2]-b[0] > b[3]-b[1]]
            body = statistics.median(heights) if heights else 0
            title = []
            for b,t,c in rows:
                if (body and b[1] < page.rect.height*.26 and b[3]-b[1] > body*1.24
                        and b[2]-b[0] > (b[3]-b[1])*6 and len(t.split()) >= 3
                        and c >= 45 and (not title or 0 <= b[1]-title[-1][0][3] <= body*1.5)):
                    title.append((b,t))
            if title and len(title) <= 4:
                info["title"] = [t for b,t in title]
        info["text"] = "\n".join(t for _,t,_ in rows)
    return [(b,t) for b,t,_ in rows]


def extract(path, report):
    from . import captions
    printed_figures = {}
    scans = {}
    import pymupdf as pdf
    units, tables, formulas, scanned, warnings = [], [], [], [], []
    with pdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("Upload an unlocked copy of this PDF.")
        if not doc.is_pdf or not len(doc):
            raise ValueError("Choose a readable PDF.")
        section = "Opening"
        for number, page in enumerate(doc, 1):
            pct = 5 + int(42*(number-1)/len(doc))
            report(f"Reading page {number} of {len(doc)}", pct)
            raw_blocks = page.get_text("blocks", sort=True)
            captions.collect(printed_figures, number, raw_blocks)
            blocks = [(list(b[:4]), clean(b[4])) for b in raw_blocks
                      if b[6] == 0 and clean(b[4])]
            native = clean(" ".join(t for _, t in blocks))
            if len(native) < 45 and (page.get_images() or not native):
                report(f"Recognizing text on page {number}", pct)
                try:
                    scan_info = {}
                    extra = scan(page, scan_info)
                    if scan_info:
                        scans[str(number)] = scan_info
                    scanned.append(number)
                    blocks.extend((box,t) for box,t in extra if t.lower() not in native.lower()
                                  and not any(pdf.Rect(box).intersects(pdf.Rect(b)) for b,_ in blocks))
                except Exception:
                    warnings.append(f"Page {number}: OCR failed. Check Tesseract and English language data.")
            if not blocks and scans.get(str(number), {}).get("visual"):
                units.append(dict(page=number, section=f"Page {number}", kind="image",
                                  box=list(page.rect), text=f"Scanned image on page {number} (no readable text)"))
            if not blocks:
                warnings.append(f"Page {number}: no readable text.")
                continue
            try:
                found = page.find_tables().tables
            except Exception:
                warnings.append(f"Page {number}: table layout unavailable.")
                found = []
            if not native:
                section = f"Page {number}"
            elif native.lower() == "thank you":
                section = native
            regions = []
            for table in found:
                if min(table.row_count, table.col_count) < 2:
                    continue
                rows = [[clean(c or "") for c in row] for row in table.extract()]
                regions.append(pdf.Rect(table.bbox))
                tables.append(dict(page=number, box=list(table.bbox), rows=rows))
            for i, (box, text) in enumerate(blocks):
                if any((pdf.Rect(box) & region).get_area() > .8*pdf.Rect(box).get_area() for region in regions):
                    continue
                kind = "text"
                if len(text)<100 and (HEADING.fullmatch(text) or (text.endswith(":") and text[0].isalnum())
                                      or re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z]",text) and len(text.split())<9):
                    section = text.rstrip(": ").strip() or section
                    kind = "heading"
                elif i == 0 and len(text)>40 and (text.isupper() or (number<=2 and section=="Opening" and len(blocks)>1 and blocks[1][1]=="By")):
                    section, kind = "Title", "heading"
                elif MATH.search(text):
                    kind = "formula"
                    formulas.append(dict(page=number, box=box, text=text))
                units.append(dict(page=number, section=section, kind=kind, box=box, text=text))
            for table in tables:
                if table["page"] == number:
                    table["section"] = section
                    header, *rows = table["rows"]
                    for row in rows:
                        text = " | ".join(f"{k}: {v}" for k,v in zip(header,row) if v)
                        if text:
                            units.append(dict(page=number, section=section, kind="table",
                                              box=table["box"], text=text))
        if not units:
            raise ValueError("No readable text. Check Tesseract installation and scan quality.")
        return units, dict(pages=len(doc), tables=tables, formulas=formulas, ocr=scanned, warnings=warnings, printed_figures=printed_figures, scans=scans)


@lru_cache(maxsize=1)
def encoder():
    import torch
    from sentence_transformers import SentenceTransformer
    torch.set_num_threads(2)
    cache = Path.home()/".cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots"/REV
    return SentenceTransformer(MODEL, revision=REV, device="cpu",
                               local_files_only=(cache/"model.safetensors").is_file())


def encode(texts):
    # Fast tokenizers change padding state during inference. Do not overlap with sizing.
    with model_lock:
        return encoder().encode(texts, batch_size=12, normalize_embeddings=True, show_progress_bar=False)


def segments(units):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    from llama_index.core.schema import TextNode
    model = encoder()
    def size(t):
        with model_lock:
            return len(model.tokenizer.encode(t, add_special_tokens=False, verbose=False))
    splitter = RecursiveCharacterTextSplitter(chunk_size=195, chunk_overlap=20, length_function=size,
                                            separators=[". ", "; ", " ", ""])
    # Rejoin wrapped lines before applying the semantic boundary test.
    groups = []
    for u in units:
        prev = groups[-1] if groups else None
        if (prev and prev["page"] == u["page"] and prev["section"] == u["section"]
                and prev["kind"] == u["kind"] == "text"
                and not u["text"].startswith(("➢","•","-","·"))
                and not prev["text"].endswith((".", "?", "!", ":"))
                and 0 <= u["box"][1]-prev["boxes"][-1][3] < 18
                and size(prev["text"])<170):
            prev["text"] += " "+u["text"]
            prev["boxes"].append(u["box"])
        else:
            groups.append(dict(**u,boxes=[u["box"]]))
    parts = [(u,t) for u in groups for t in splitter.split_text(u["text"])]
    vectors = encode([t for _,t in parts])
    nodes, boxes = [], []
    for i, (u,text) in enumerate(parts):
        meta = {k:u[k] for k in ("page","section","kind")}
        if (nodes and meta["kind"] == "text" and meta == nodes[-1].metadata
                and vectors[i] @ vectors[i-1] >= .35 and size(nodes[-1].text+" "+text)<=220):
            nodes[-1].text += " "+text
            boxes[-1].extend(u["boxes"])
        else:
            nodes.append(TextNode(text=text, metadata=meta))
            boxes.append(u["boxes"].copy())
    return [dict(**n.metadata, text=n.text, boxes=b) for n,b in zip(nodes,boxes)]


class ChromaStore:
    def __init__(self, path):
        import chromadb
        self.client = chromadb.PersistentClient(path=str(path))
        self.collection = self.client.get_or_create_collection(
            "paperlens_minilm_v1", embedding_function=None, metadata={"hnsw:space":"cosine"})

    def replace(self, key, chunks, report):
        self.collection.delete(where={"paper":key})
        for start in range(0,len(chunks),48):
            report("Building search index", 70+int(29*start/len(chunks)))
            batch = chunks[start:start+48]
            texts = [c["text"] for c in batch]
            self.collection.upsert(ids=[f"{key}:{start+i}" for i in range(len(batch))],
                embeddings=encode(texts).tolist(), documents=texts,
                metadatas=[dict(paper=key, page=c["page"], section=c["section"], kind=c["kind"]) for c in batch])

    def search(self, key, query, limit):
        results = self.collection.query(query_embeddings=encode([query]).tolist(),
                                        where={"paper":key}, n_results=limit)
        return [int(x.split(":")[-1]) for x in results["ids"][0]]
