import { MessageSquareText } from "lucide-react";
import { Downloads } from "./Research";
import { useDesk, PersonalText } from "./Personal";
import React, { useState } from "react";
import {
  BookOpen,
  Lightbulb,
  ListChecks,
  X,
  ExternalLink,
  MessageCircle,
} from "lucide-react";

const labels = {
  short: "Short",
  detailed: "Detailed",
  simple: "Explain simply",
  section_wise: "By section",
  knowledge: "Key knowledge",
};

function Evidence({ item, number }) {
  const { reveal } = useDesk();
  const { source: h, text, term } = item;
  const link = "/api/v1/documents/" + h.document_id + "/file#page=" + h.page;
  return (
    <div className="point">
      {term && <strong>{term}</strong>}
      <div className="answer">
        <PersonalText source={h} text={text} />{" "}
        <a
          className="chip"
          target="_blank"
          rel="noopener"
          onClick={(e) => {
            e.preventDefault();
            reveal(h);
          }}
          href={link}
          aria-label={"Source " + number + ", page " + h.page}
        >
          {number}
        </a>
      </div>
      <details>
        <summary>
          Page {h.page} · {h.section}
        </summary>
        <blockquote>{h.cells ? h.cells.join(" · ") : h.quote}</blockquote>
        <a
          className="source"
          onClick={(e) => {
            e.preventDefault();
            reveal(h);
          }}
          target="_blank"
          rel="noopener"
          href={link}
        >
          <span>
            {h.paper} · Page {h.page}
          </span>
          <ExternalLink />
        </a>
      </details>
    </div>
  );
}

export function Explanation({ api, path, kind, index }) {
  const [data, D] = useState(null),
    [error, E] = useState(""),
    [busy, B] = useState(false);
  async function explain() {
    if (data) return D(null);
    B(true);
    E("");
    try {
      D(await api(path + "explain", { kind, index }));
    } catch (e) {
      E(e.message);
    } finally {
      B(false);
    }
  }
  return (
    <div>
      <button className="accent" disabled={busy} onClick={explain}>
        <Lightbulb />
        {data
          ? "Hide explanation"
          : kind === "table"
            ? "Explain table"
            : "Explain formula"}
      </button>
      {error && <p role="alert">{error}</p>}
      {data && (
        <div>
          <strong>{data.label}</strong>
          {data.items.map((item, i) => (
            <Evidence item={item} number={i + 1} key={i} />
          ))}
        </div>
      )}
    </div>
  );
}

export default function Reading({ api, path, ask, paper, embedded }) {
  const { prefs, launch } = useDesk();
  React.useEffect(() => {
    if (embedded) load(embedded);
  }, [embedded]);
  const [mode, M] = useState(""),
    [result, R] = useState(null),
    [busy, B] = useState(false),
    [error, E] = useState("");
  async function load(next) {
    B(true);
    M(next);
    E("");
    R(null);
    try {
      R(
        await (next === "knowledge"
          ? api(path + "knowledge")
          : api(path + "summaries", { mode: next })),
      );
    } catch (e) {
      E(e.message);
    } finally {
      B(false);
    }
  }
  let n = 0;
  return (
    <div className="reading">
      {!embedded && (
        <div className="actions">
          <button className="accent" onClick={() => launch(paper, "chat")}>
            <MessageSquareText />
            Ask this paper
          </button>
          <button onClick={() => launch(paper, prefs.summary)} disabled={busy}>
            <BookOpen />
            Summarize
          </button>
          <button onClick={() => launch(paper, "simple")} disabled={busy}>
            <Lightbulb />
            Explain simply
          </button>
          <button onClick={() => launch(paper, "knowledge")} disabled={busy}>
            <ListChecks />
            Key findings
          </button>
        </div>
      )}
      {mode && (
        <div className="box mt-3 p-5">
          {!embedded && (
            <div className="flex items-center justify-between">
              <h2>{mode === "knowledge" ? "Key knowledge" : "Summary"}</h2>
              <button aria-label="Close analysis" onClick={() => M("")}>
                <X />
              </button>
            </div>
          )}
          {embedded !== "knowledge" && (
            <div className="actions modes">
              {Object.entries(labels)
                .filter(([k]) => k !== "knowledge")
                .map(([k, v]) => (
                  <button
                    key={k}
                    aria-pressed={mode === k}
                    disabled={busy}
                    onClick={() => load(k)}
                  >
                    {v}
                  </button>
                ))}
            </div>
          )}
          {busy && (
            <p role="status">
              Reading sections and checking sources… The first analysis can take
              a minute.
            </p>
          )}
          {error && (
            <div role="alert">
              {error}
              <button onClick={() => load(mode)}>Retry</button>
            </div>
          )}
          {result && (
            <>
              <small>
                {result.cached ? "Saved analysis" : "Analysis complete"} ·
                Expand a page reference to see the original text.
              </small>
              <Downloads
                api={api}
                kind={mode === "knowledge" ? "knowledge" : "summary"}
                id={path.split("/")[1]}
                mode={mode === "knowledge" ? "short" : mode}
              />
              {result.groups.map((g, j) => (
                <section key={j} className="topic">
                  <h3>{g.label}</h3>
                  {g.items.length === 0 && <p>Not found in your documents</p>}
                  {g.items.map((item, i) => (
                    <Evidence key={i} item={item} number={++n} />
                  ))}
                </section>
              ))}
              {result.terms && (
                <section className="topic">
                  <h3>Key terms in context</h3>
                  {!result.terms.length && (
                    <p>No supported definitions found.</p>
                  )}
                  {result.terms.map((item, i) => (
                    <Evidence key={i} item={item} number={++n} />
                  ))}
                </section>
              )}
              {result.questions.length > 0 && (
                <section className="topic">
                  <h3>Ask this paper</h3>
                  {result.questions.map((q) => (
                    <button
                      key={q}
                      className="accent text-left"
                      onClick={() => ask(q)}
                    >
                      <MessageCircle />
                      {q}
                    </button>
                  ))}
                </section>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
