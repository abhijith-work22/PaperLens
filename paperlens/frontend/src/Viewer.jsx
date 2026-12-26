import React, { useEffect, useRef, useState } from "react";
import { getDocument, GlobalWorkerOptions, TextLayer } from "pdfjs-dist";
import worker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import {
  ChevronLeft,
  ChevronRight,
  ZoomIn,
  ZoomOut,
  Highlighter,
} from "lucide-react";

GlobalWorkerOptions.workerSrc = worker;

function rects(range, layer) {
  const b = layer.getBoundingClientRect();
  const bounded = (x) => Math.max(0, Math.min(1, x));
  return Array.from(range.getClientRects())
    .filter((r) => r.width > 1 && r.height > 1)
    .map((r) => [
      bounded((r.left - b.left) / b.width),
      bounded((r.top - b.top) / b.height),
      bounded((r.right - b.left) / b.width),
      bounded((r.bottom - b.top) / b.height),
    ])
    .filter(([x, y, r, b]) => r > x && b > y)
    .sort((a, b) => (Math.abs(a[1] - b[1]) < 0.003 ? a[0] - b[0] : a[1] - b[1]))
    .reduce((lines, rect) => {
      const prev = lines.at(-1);
      if (
        prev &&
        Math.abs(prev[1] - rect[1]) < 0.003 &&
        Math.abs(prev[3] - rect[3]) < 0.003 &&
        rect[0] >= prev[0] &&
        rect[0] - prev[2] < 0.012
      ) {
        prev[2] = Math.max(prev[2], rect[2]);
      } else lines.push(rect);
      return lines;
    }, []);
}
// Keep a map back to the original text nodes when ignoring line breaks and ligatures.
function match(layer, quote) {
  const clean = (s) =>
    s
      .normalize("NFKC")
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]/gu, "");
  const target = clean(quote);
  if (!target) return [];
  const offsets = [];
  let text = "";
  for (const span of layer.querySelectorAll("span")) {
    const node = span.firstChild;
    if (!node || node.nodeType !== 3) continue;
    for (let j = 0; j < node.length; j++) {
      const s = clean(node.data[j]);
      text += s;
      for (let k = 0; k < s.length; k++) offsets.push([node, j]);
    }
  }
  const pos = text.indexOf(target);
  if (pos < 0) return [];
  const [a, i] = offsets[pos],
    [b, j] = offsets[pos + target.length - 1];
  const range = document.createRange();
  range.setStart(a, i);
  range.setEnd(b, j + 1);
  return rects(range, layer);
}

function Paint({ boxes, kind }) {
  return boxes.map(([x, y, r, b], i) => (
    <i
      key={i}
      className={"paint " + kind}
      style={{
        left: x * 100 + "%",
        top: y * 100 + "%",
        width: (r - x) * 100 + "%",
        height: (b - y) * 100 + "%",
      }}
    />
  ));
}

export default function Viewer({
  api,
  paper,
  page,
  go,
  cite,
  marks,
  save,
  clear,
}) {
  const [doc, D] = useState(null),
    [zoom, Z] = useState(1),
    [ready, R] = useState(null),
    [boxes, H] = useState([]),
    [selected, S] = useState(null),
    [error, E] = useState(""),
    [notice, N] = useState("");
  const view = useRef(),
    host = useRef(),
    layer = useRef();
  const path = "documents/" + paper.id + "/";
  useEffect(() => {
    let live = true;
    const task = getDocument({
      url: "/api/v1/" + path + "file",
      isEvalSupported: false,
    });
    task.promise
      .then((d) => {
        if (live) D(d);
      })
      .catch(() => {
        if (live) E("Unable to open this PDF.");
      });
    return () => {
      live = false;
      task.destroy();
    };
  }, [path]);
  useEffect(() => {
    if (!doc) return;
    let live = true,
      render,
      t;
    H([]);
    S(null);
    E("");
    N("");
    R(null);
    view.current.scrollTo(0, 0);
    async function draw() {
      const p = await doc.getPage(page);
      if (!live) return;
      const base = p.getViewport({ scale: 1 });
      const scale = Math.min(
        2.6,
        Math.max(
          1.35,
          Math.min(2300, Math.max(1300, view.current.clientWidth * 2)) /
            base.width,
        ),
        Math.sqrt(12000000 / (base.width * base.height)),
      );
      const viewport = p.getViewport({ scale });
      const canvas = document.createElement("canvas");
      canvas.width = Math.ceil(viewport.width);
      canvas.height = Math.ceil(viewport.height);
      const text = document.createElement("div");
      text.className = "textLayer";
      const inner = document.createElement("div");
      inner.className = "surface";
      inner.style.width = viewport.width + "px";
      inner.style.height = viewport.height + "px";
      inner.style.setProperty("--total-scale-factor", scale);
      inner.append(canvas, text);
      host.current.replaceChildren(inner);
      host.current.style.aspectRatio = base.width + "/" + base.height;
      layer.current = text;
      render = p.render({ canvasContext: canvas.getContext("2d"), viewport });
      t = new TextLayer({
        textContentSource: p.streamTextContent(),
        container: text,
        viewport,
      });
      await Promise.all([render.promise, t.render()]);
      if (live) R({ page, inner, viewport });
    }
    draw().catch((e) => {
      if (live) {
        console.error(e);
        E("Could not render this page.");
      }
    });
    return () => {
      live = false;
      render?.cancel();
      t?.cancel();
    };
  }, [doc, page]);
  useEffect(() => {
    if (!ready || ready.page !== page) return;
    const holder = host.current;
    const resize = () => {
      ready.inner.style.transform =
        "scale(" + holder.clientWidth / ready.viewport.width + ")";
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(holder);
    return () => observer.disconnect();
  }, [ready, page]);
  useEffect(() => {
    let live = true;
    H([]);
    N("");
    if (ready?.page !== page || !cite || cite.page !== page) return;
    async function find() {
      // Mobile switches from the analysis tab to the PDF before measuring glyphs.
      await new Promise((resolve) => requestAnimationFrame(resolve));
      if (!live) return;
      const holder = host.current;
      ready.inner.style.transform =
        "scale(" + holder.clientWidth / ready.viewport.width + ")";

      let found = match(layer.current, cite.quote);
      let approximate = false;
      if (!found.length) {
        found = await api(path + "locate", {
          page,
          quote: cite.quote.slice(0, 1800),
        });
        approximate = true;
      }
      if (!live) return;
      H(found);
      N(
        found.length
          ? approximate
            ? "Source region · check the original"
            : "Source highlighted"
          : "Page opened · exact text could not be located",
      );
      if (found.length) {
        const [x, y] = found[0],
          v = view.current,
          h = host.current;
        v.scrollTo({
          top: h.offsetTop + y * h.clientHeight - v.clientHeight * 0.32,
          left: h.offsetLeft + x * h.clientWidth - v.clientWidth * 0.15,
          behavior: "smooth",
        });
      }
    }
    find().catch(() => {
      if (live) N("Page opened · source location unavailable");
    });
    return () => {
      live = false;
    };
  }, [ready, cite, page]);
  useEffect(() => {
    function selection() {
      const s = window.getSelection();
      if (
        !s?.rangeCount ||
        s.isCollapsed ||
        !layer.current?.contains(s.anchorNode) ||
        !layer.current.contains(s.focusNode)
      )
        return;
      const selected = rects(s.getRangeAt(0), layer.current);
      if (selected.length) S({ quote: s.toString().trim(), rects: selected });
    }
    document.addEventListener("selectionchange", selection);
    return () => document.removeEventListener("selectionchange", selection);
  }, []);
  return (
    <div className="pdfPane">
      <div className="pdfbar">
        <button
          aria-label="Previous page"
          disabled={page <= 1}
          onClick={() => go(page - 1)}
        >
          <ChevronLeft />
        </button>
        <form
          key={page}
          onSubmit={(e) => {
            e.preventDefault();
            go(Number(e.target.elements.num.value));
          }}
        >
          <input
            aria-label="Page number"
            name="num"
            type="number"
            required
            min={1}
            max={paper.summary.pages}
            defaultValue={page}
            onBlur={(e) => {
              if (e.target.validity.valid) go(+e.target.value);
              else e.target.value = page;
            }}
          />
        </form>
        <span>/ {paper.summary.pages}</span>
        <button
          aria-label="Next page"
          disabled={page >= paper.summary.pages}
          onClick={() => go(page + 1)}
        >
          <ChevronRight />
        </button>
        <button
          aria-label="Zoom out"
          disabled={zoom <= 0.75}
          onClick={() => Z(zoom - 0.25)}
        >
          <ZoomOut />
        </button>
        <button title="Fit width" onClick={() => Z(1)}>
          {Math.round(zoom * 100)}%
        </button>
        <button
          aria-label="Zoom in"
          disabled={zoom >= 3}
          onClick={() => Z(zoom + 0.25)}
        >
          <ZoomIn />
        </button>
      </div>
      <div className="pdfScroll" ref={view}>
        {error ? (
          <p role="alert">{error}</p>
        ) : (
          !ready && <p role="status">Opening page…</p>
        )}
        <div className="sheet" style={{ width: zoom * 100 + "%" }}>
          <div ref={host} />
          {marks
            .filter((m) => m.page === page)
            .map((m) => (
              <Paint key={m.id} boxes={m.rects} kind="personal" />
            ))}
          <Paint boxes={boxes} kind="citation" />
          {selected && <Paint boxes={selected.rects} kind="pending" />}
        </div>
      </div>
      <div className="pdfbar">
        {selected ? (
          <>
            <button
              className="primary"
              onClick={async () => {
                if (await save({ ...selected, page, text: "" })) {
                  S(null);
                  window.getSelection().removeAllRanges();
                }
              }}
            >
              <Highlighter />
              Save highlight
            </button>
            <button
              onClick={() => {
                S(null);
                window.getSelection().removeAllRanges();
              }}
            >
              Cancel
            </button>
          </>
        ) : (
          <>
            <small role="status">
              {notice || "Select text to save a highlight"}
            </small>
            {cite && boxes.length > 0 && (
              <button
                aria-label="Keep citation highlight"
                title="Keep citation highlight"
                disabled={marks.some(
                  (m) => m.page === page && m.quote === cite.quote,
                )}
                onClick={async () => {
                  if (
                    await save({
                      page,
                      quote: cite.quote,
                      rects: boxes,
                      text: "",
                    })
                  )
                    clear();
                }}
              >
                <Highlighter />
                Keep
              </button>
            )}
            {cite && <button onClick={clear}>Clear</button>}
          </>
        )}
      </div>
    </div>
  );
}
