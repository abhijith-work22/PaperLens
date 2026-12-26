import { Figures } from "./Research";
import React, { lazy, Suspense, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  PanelLeft,
  PanelRight,
  Trash2,
  Pencil,
  Star,
} from "lucide-react";
import { Desk, useDesk } from "./Personal";
import Reading from "./Reading";
import Chat from "./Chat";
const Viewer = lazy(() => import("./Viewer"));

export default function Workspace({ api, papers, start, close, pick }) {
  const desk = useDesk(),
    [source, F] = useState(start.id),
    [tab, T] = useState(
      start.mode === "chat"
        ? "Chat"
        : start.mode === "knowledge"
          ? "Key knowledge"
          : "Summary",
    ),
    [page, P] = useState(
      start.cite?.page || papers.find((p) => p.id === start.id).page,
    ),
    [cite, C] = useState(start.cite || null),
    [split, W] = useState(52),
    [side, V] = useState("both"),
    [marks, A] = useState([]),
    [error, E] = useState(""),
    [draft, D] = useState(""),
    [edit, I] = useState(null),
    [query, Q] = useState(""),
    [mobile, B] = useState(start.cite ? "pdf" : "tools"),
    [chat, H] = useState(start.mode === "chat"),
    [saving, S] = useState(false);
  const wrap = useRef(),
    p = papers.find((x) => x.id === source),
    path = "documents/" + source + "/";
  useEffect(() => {
    let live = true;
    A([]);
    I(null);
    D("");
    api(path + "annotations")
      .then((a) => {
        if (live) A(a);
      })
      .catch((e) => E(e.message));
    return () => (live = false);
  }, [source]);
  useEffect(() => {
    desk.patch(source, { page });
  }, [source, page]);
  function go(n) {
    if (n !== page) {
      C(null);
      P(n);
    }
  }
  function reveal(h) {
    if (
      h.document_id !== source &&
      draft &&
      !confirm("Discard your unsaved note and open this paper?")
    )
      return;
    F(h.document_id);
    P(h.page);
    C({ ...h });
    V("both");
    B("pdf");
  }
  function pane(n) {
    T(n);
    B("tools");
    if (side === "pdf") V("both");
    if (n === "Chat") H(true);
  }
  async function mutate(fn) {
    S(true);
    E("");
    try {
      await fn();
      return true;
    } catch (e) {
      E(e.message);
      return false;
    } finally {
      S(false);
    }
  }
  const save = (data) =>
    mutate(async () => {
      const a = await api(path + "annotations", data);
      A((old) => [a, ...old]);
    });
  function resize(x) {
    W(Math.max(30, Math.min(70, (100 * x) / wrap.current.clientWidth)));
  }
  const summary =
    start.mode === "knowledge"
      ? desk.prefs.summary
      : start.mode || desk.prefs.summary;
  return (
    <Desk.Provider value={{ ...desk, reveal }}>
      <div className="studio" role="dialog" aria-label="Paper workspace">
        <div className="studioHead">
          <button
            aria-label="Back to library"
            autoFocus
            onClick={() => {
              if (!draft || confirm("Discard your unsaved note?")) close();
            }}
          >
            <ArrowLeft />
          </button>
          <strong className="truncate mr-auto">{p.title}</strong>
          <button
            className={p.favorite ? "accent" : ""}
            aria-label={p.favorite ? "Remove favorite" : "Add favorite"}
            onClick={() => desk.patch(p.id, { favorite: !p.favorite })}
          >
            <Star fill={p.favorite ? "currentColor" : "none"} />
          </button>
          <button
            className="desktopOnly"
            aria-label="Toggle PDF panel"
            onClick={() => V(side === "tools" ? "both" : "tools")}
          >
            <PanelLeft />
          </button>
          <button
            className="desktopOnly"
            aria-label="Toggle analysis panel"
            onClick={() => V(side === "pdf" ? "both" : "pdf")}
          >
            <PanelRight />
          </button>
          <button
            className="mobileOnly"
            onClick={() => B(mobile === "pdf" ? "tools" : "pdf")}
          >
            {mobile === "pdf" ? "Analysis" : "View PDF"}
          </button>
        </div>
        {(error || desk.error) && (
          <p className="px-4" role="alert">
            {error || desk.error}
          </p>
        )}
        <div
          ref={wrap}
          className={"panes " + side + " mobile-" + mobile}
          style={{ "--split": split + "%" }}
        >
          <div className="pdfSide">
            <Suspense fallback={<p>Opening PDF…</p>}>
              <Viewer
                key={source}
                {...{
                  api,
                  paper: p,
                  page,
                  go,
                  cite,
                  marks,
                  save,
                  clear: () => C(null),
                }}
              />
            </Suspense>
          </div>
          <div
            className="handle"
            tabIndex={0}
            role="separator"
            aria-label="Resize panels"
            aria-orientation="vertical"
            aria-valuenow={Math.round(split)}
            aria-valuemin={30}
            aria-valuemax={70}
            onPointerDown={(e) =>
              e.currentTarget.setPointerCapture(e.pointerId)
            }
            onPointerMove={(e) => {
              if (e.currentTarget.hasPointerCapture(e.pointerId))
                resize(e.clientX - wrap.current.getBoundingClientRect().left);
            }}
            onKeyDown={(e) => {
              if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
                e.preventDefault();
                W(
                  Math.max(
                    30,
                    Math.min(70, split + (e.key === "ArrowLeft" ? -3 : 3)),
                  ),
                );
              }
            }}
          />
          <div className="toolsSide">
            <nav>
              {["Summary", "Key knowledge", "Chat", "Figures", "Notes"].map(
                (n) => (
                  <button
                    key={n}
                    aria-pressed={tab === n}
                    onClick={() => pane(n)}
                  >
                    {n}
                    {n === "Notes" && marks.length
                      ? " (" + marks.length + ")"
                      : ""}
                  </button>
                ),
              )}
            </nav>
            {["Summary", "Key knowledge"].includes(tab) && (
              <div className="toolBody" key={source + tab}>
                <Reading
                  api={api}
                  path={path}
                  embedded={tab === "Summary" ? summary : "knowledge"}
                  ask={(q) => {
                    Q(q);
                    pane("Chat");
                  }}
                />
              </div>
            )}
            {chat && (
              <div className="toolBody" hidden={tab !== "Chat"}>
                <Chat
                  key={query}
                  api={api}
                  selected={source}
                  papers={papers}
                  initial={query}
                  pick={pick}
                />
              </div>
            )}
            {tab === "Figures" && (
              <div className="toolBody">
                <Figures
                  key={source}
                  api={api}
                  paper={p}
                  askFigure={(f) => {
                    C(null);
                    P(f.page);
                    Q(
                      "Explain figure " +
                        (f.caption?.match(
                          /^(?:fig(?:ure)?\.?|chart)\s*(\d+)/i,
                        )?.[1] || f.index + 1) +
                        " on page " +
                        f.page +
                        ".",
                    );
                    pane("Chat");
                  }}
                  open={(f) => {
                    C(null);
                    P(f.page);
                    V("both");
                    B("pdf");
                  }}
                />
              </div>
            )}
            {tab === "Notes" && (
              <div className="toolBody notes">
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    const ok = edit
                      ? await mutate(async () => {
                          const m = await api(
                            "annotations/" + edit.id,
                            { text: draft },
                            "PATCH",
                          );
                          A((old) => old.map((x) => (x.id === m.id ? m : x)));
                        })
                      : await save({ page, text: draft });
                    if (ok) {
                      I(null);
                      D("");
                    }
                  }}
                >
                  <label>
                    {edit ? "Edit note" : "New note"} · Page{" "}
                    {edit?.page || page}
                    <textarea
                      rows={4}
                      value={draft}
                      onChange={(e) => D(e.target.value)}
                      maxLength={5000}
                      placeholder="Write a note about this page…"
                    />
                  </label>
                  <div className="flex gap-2">
                    <button
                      className="primary"
                      disabled={saving || !draft.trim()}
                    >
                      Save note
                    </button>
                    {edit && (
                      <button
                        type="button"
                        onClick={() => {
                          I(null);
                          D("");
                        }}
                      >
                        Cancel
                      </button>
                    )}
                  </div>
                </form>
                {!marks.length && (
                  <p className="mt-6">
                    Select text in the PDF to save your first highlight.
                  </p>
                )}
                {marks.map((m) => (
                  <div className="note" key={m.id}>
                    <div className="flex">
                      <button
                        className="accent mr-auto"
                        onClick={() => {
                          C(m.quote ? { page: m.page, quote: m.quote } : null);
                          P(m.page);
                          V("both");
                          B("pdf");
                        }}
                      >
                        Page {m.page}
                      </button>
                      <button
                        aria-label="Edit note"
                        onClick={() => {
                          I(m);
                          D(m.text);
                          document.querySelector(".notes textarea").focus();
                        }}
                      >
                        <Pencil />
                      </button>
                      <button
                        aria-label="Delete annotation"
                        disabled={saving}
                        onClick={() => {
                          if (confirm("Remove this note or highlight?"))
                            mutate(async () => {
                              await api("annotations/" + m.id, {}, "DELETE");
                              A((old) => old.filter((x) => x.id !== m.id));
                              if (edit?.id === m.id) {
                                I(null);
                                D("");
                              }
                            });
                        }}
                      >
                        <Trash2 />
                      </button>
                    </div>
                    {m.quote && <blockquote>{m.quote}</blockquote>}
                    {m.text}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </Desk.Provider>
  );
}
