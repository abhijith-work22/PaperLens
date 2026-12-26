import React, { useEffect, useState } from "react";
import {
  Download,
  Columns2,
  BookOpen,
  Upload,
  ArrowUpRight,
} from "lucide-react";
import { useDesk } from "./Personal";

export function Downloads({ api, kind, id, mode = "short" }) {
  const [busy, B] = useState(""),
    [error, E] = useState("");
  async function save(format) {
    B(format);
    E("");
    try {
      const result = await api("exports", { kind, key: id, format, mode });
      const r = await fetch("/api/v1/exports/" + result.id);
      if (!r.ok) throw Error("Unable to download the report. Try again.");
      const link = document.createElement("a");
      link.href = URL.createObjectURL(await r.blob());
      link.download =
        r.headers
          .get("content-disposition")
          ?.match(/filename="([^"]+)"/)?.[1] || "PaperLens." + format;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    } catch (e) {
      E(e.message);
    } finally {
      B("");
    }
  }
  return (
    <div className="downloads">
      <Download />
      <span>Export</span>
      {["pdf", "md"].map((f) => (
        <button key={f} disabled={!!busy} onClick={() => save(f)}>
          {busy === f ? "Preparing…" : f === "pdf" ? "PDF" : "Markdown"}
        </button>
      ))}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}

function Source({ h }) {
  const { reveal } = useDesk();
  return (
    <button className="sourceLine" title={h.quote} onClick={() => reveal(h)}>
      Page {h.page} · {h.section}
      <ArrowUpRight />
    </button>
  );
}

function Figure({ f, api, root, vision, paper, open, askFigure }) {
  const [description, D] = useState(""),
    [error, E] = useState(""),
    [busy, B] = useState(false);
  const url = root + "/" + f.index;
  async function describe() {
    B(true);
    E("");
    try {
      D((await api(url + "/describe", {})).description);
    } catch (e) {
      E(e.message);
    } finally {
      B(false);
    }
  }
  return (
    <figure className="figureCard">
      <img
        loading="lazy"
        alt={f.caption || f.heading || "Figure on page " + f.page}
        src={"/api/v1/" + url}
      />
      <figcaption>
        {f.heading && <p>Page heading · {f.heading.replace(/\s*:$/, "")}</p>}
        <strong>{f.caption || "No caption found"}</strong>
        <div className="flex flex-wrap gap-2">
          <button className="accent" onClick={() => open(f)}>
            <BookOpen />
            Page {f.page}
          </button>
          <button onClick={() => askFigure(f)}>Ask about this figure</button>
          <a
            href={"/api/v1/" + url}
            download={
              paper.title.replace(/\.pdf$/i, "") +
              "-p" +
              f.page +
              "-" +
              (f.index + 1) +
              ".png"
            }
          >
            <Download />
            PNG
          </a>
          {vision && (
            <button disabled={busy} onClick={describe}>
              {busy ? "Describing…" : "Describe figure"}
            </button>
          )}
        </div>
        {description && <p>AI description · {description}</p>}
        {error && <p role="alert">{error}</p>}
      </figcaption>
    </figure>
  );
}

export function Figures({ api, paper, open, askFigure }) {
  const root = "documents/" + paper.id + "/figures";
  const [data, D] = useState(null),
    [error, E] = useState("");
  useEffect(() => {
    let live = true;
    api(root)
      .then((r) => {
        if (live) D(r);
      })
      .catch((e) => {
        if (live) E(e.message);
      });
    return () => (live = false);
  }, [root]);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Looking for figures and captions…</p>;
  return (
    <div className="grid gap-4">
      <h2>Figures</h2>
      {!data.items.length ? (
        <p>No figures detected in this PDF.</p>
      ) : (
        !data.vision && (
          <p>
            Vision descriptions are unavailable. No vision model is configured.
          </p>
        )
      )}
      {data.items.map((f) => (
        <Figure
          key={f.index}
          {...{ api, paper, root, open, askFigure, f, vision: data.vision }}
        />
      ))}
    </div>
  );
}

export default function Compare({ api, papers, pick }) {
  const ready = papers.filter((p) => p.state === "ready");
  const [ids, I] = useState(ready.slice(0, 2).map((p) => p.id)),
    [result, R] = useState(null),
    [error, E] = useState(""),
    [busy, B] = useState(false),
    [past, H] = useState([]),
    [view, V] = useState("Overview");
  const history = () => api("comparisons").then(H);
  useEffect(() => {
    history().catch((e) => E(e.message));
  }, []);
  async function load(id) {
    B(true);
    E("");
    try {
      const r = await (id
        ? api("comparisons/" + id)
        : api("comparisons", { document_ids: ids }));
      I(r.papers.map((p) => p.id));
      R(r);
      V("Overview");
      await history();
    } catch (e) {
      E(e.message);
    } finally {
      B(false);
    }
  }
  const names = (indices) =>
    indices.map((i) => result.papers[i].title).join(", ");
  return (
    <main className="compare">
      <div className="flex gap-3 flex-wrap justify-between items-center">
        <h1>Compare papers</h1>
        <button onClick={pick}>
          <Upload />
          Upload paper
        </button>
      </div>
      <p className="mt-2">
        Choose two to six papers to compare their methods, evidence and
        findings.
      </p>
      <div className="choices">
        {ready.map((p) => (
          <label key={p.id} className="paperChoice">
            <input
              type="checkbox"
              disabled={busy || (!ids.includes(p.id) && ids.length === 6)}
              checked={ids.includes(p.id)}
              onChange={(e) => {
                R(null);
                I(
                  e.target.checked
                    ? [...ids, p.id]
                    : ids.filter((k) => k !== p.id),
                );
              }}
            />
            <span className="truncate">{p.title}</span>
          </label>
        ))}
      </div>
      {ready.length < 2 && (
        <p className="my-4">You need at least two processed papers.</p>
      )}
      <div className="flex gap-4 flex-wrap items-center">
        <button
          className="primary"
          onClick={() => load()}
          disabled={busy || ids.length < 2}
        >
          <Columns2 />
          Compare selected
        </button>
        {past.length > 0 && (
          <select
            className="savedReports"
            aria-label="Saved comparisons"
            value={result?.id || ""}
            disabled={busy}
            onChange={(e) => (e.target.value ? load(e.target.value) : R(null))}
          >
            <option value="">Saved comparisons</option>
            {past.map((x) => (
              <option key={x.id} value={x.id}>
                {new Date(x.created).toLocaleString()} ·{" "}
                {x.papers.map((p) => p.title).join(" + ")}
              </option>
            ))}
          </select>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {busy ? (
        <p role="status" className="mt-6">
          Reviewing each paper and matching passages…
        </p>
      ) : (
        result && (
          <>
            <div className="compareNav">
              {["Overview", "Connections", "Differences"].map((v) => (
                <button key={v} aria-pressed={view === v} onClick={() => V(v)}>
                  {v}
                </button>
              ))}
              <Downloads api={api} kind="comparison" id={result.id} />
            </div>
            {view === "Overview" && (
              <>
                <p className="mb-4">
                  Select a page reference to check the supporting passage.
                </p>
                <div tabIndex={0} className="matrix">
                  <table>
                    <thead>
                      <tr>
                        <th>Topic</th>
                        {result.papers.map((p) => (
                          <th key={p.id}>{p.title}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {result.rows.map((row) => (
                        <tr key={row.label}>
                          <th scope="row">{row.label}</th>
                          {row.cells.map((items, i) => (
                            <td key={i}>
                              {!items.length && (
                                <p>Not found in your documents</p>
                              )}
                              {items.map((item, j) => (
                                <div className="cellItem" key={j}>
                                  {item.term && <strong>{item.term} · </strong>}
                                  {item.text}
                                  <Source h={item.source} />
                                </div>
                              ))}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
            {view === "Connections" && (
              <>
                <p>
                  These passages discuss similar ideas. Compare their wording
                  and the evidence behind each claim.
                </p>
                {!result.links.length && <p>No close passage matches found.</p>}
                {result.links.map((link, i) => (
                  <section className="pair box" key={i}>
                    <h2>{link.label}</h2>
                    <div>
                      {link.sources.map((h) => (
                        <div key={h.document_id}>
                          <strong>{h.paper}</strong>
                          <blockquote>{h.quote}</blockquote>
                          <Source h={h} />
                        </div>
                      ))}
                    </div>
                  </section>
                ))}
              </>
            )}
            {view === "Differences" && (
              <>
                <p>
                  Coverage reflects the passages we found. A missing entry may
                  still appear elsewhere in the paper.
                </p>
                {!result.contrasts.length && (
                  <p>The same categories were detected in each paper.</p>
                )}
                {result.contrasts.map((c) => (
                  <section className="pair box" key={c.label}>
                    <h2>{c.label}</h2>
                    <p>
                      No supporting passage identified in {names(c.absent)}.
                    </p>
                    {c.sources.map((h) => (
                      <section key={h.document_id}>
                        <strong>{h.paper}</strong>
                        <blockquote>{h.quote}</blockquote>
                        <Source h={h} />
                      </section>
                    ))}
                  </section>
                ))}
              </>
            )}
          </>
        )
      )}
    </main>
  );
}
