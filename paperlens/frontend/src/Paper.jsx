import { Organizer, useDesk } from "./Personal";
import Reading, { Explanation } from "./Reading";
import React, { useState } from "react";
import { FileText, ArrowUpRight, ChevronDown, Search } from "lucide-react";

export default function Paper({ paper: p, api, refresh, ask }) {
  const { launch } = useDesk();
  const [expanded, show] = useState(false),
    [items, set] = useState([]),
    [query, Q] = useState(""),
    [tab, T] = useState("passages"),
    [loading, B] = useState(false),
    [error, E] = useState(""),
    [searched, S] = useState(false);
  const path = "documents/" + p.id + "/",
    pdf = "/api/v1/" + path + "file";
  async function load(type = "passages", q = "", offset = 0) {
    B(true);
    E("");
    T(type);
    S(!!q);
    try {
      const rows = await api(
        path + type + "?q=" + encodeURIComponent(q) + "&offset=" + offset,
      );
      set(offset ? [...items, ...rows] : rows);
    } catch (e) {
      E(e.message);
    } finally {
      B(false);
    }
  }
  return (
    <article className="paper">
      <div className="flex gap-2 items-center flex-wrap">
        <a
          className="min-w-0 flex-1 justify-start!"
          onClick={
            p.summary
              ? (e) => {
                  e.preventDefault();
                  launch(p);
                }
              : undefined
          }
          href={pdf}
          target="_blank"
          rel="noopener"
        >
          <FileText className="accent" />
          <span className="truncate">{p.title}</span>
          <ArrowUpRight />
        </a>
        {p.summary && (
          <button
            disabled={loading}
            aria-expanded={expanded}
            onClick={() => {
              if (!expanded) {
                Q("");
                load();
              }
              show(!expanded);
            }}
          >
            {expanded ? "Close" : "Explore"}
            <ChevronDown />
          </button>
        )}
        {p.state === "failed" && (
          <button
            onClick={async () => {
              try {
                await api(path + "retry", {});
                await refresh();
              } catch (e) {
                E(e.message);
              }
            }}
          >
            Retry
          </button>
        )}
      </div>
      <p className="px-4 text-sm" role="status">
        {p.stage}
        {p.summary
          ? " · " +
            p.summary.pages +
            (p.summary.pages === 1 ? " page · " : " pages · ") +
            p.summary.passages +
            " passages · " +
            p.summary.tables +
            " tables" +
            (p.summary.ocr.length
              ? " · OCR on pages " + p.summary.ocr.join(", ")
              : "")
          : p.state === "processing"
            ? " · " + p.progress + "%"
            : ""}
      </p>
      {p.state === "processing" && (
        <progress className="w-full" max="100" value={p.progress} />
      )}
      {p.summary?.warnings.map((w) => (
        <p className="px-4" key={w}>
          {w}
        </p>
      ))}
      {error && <p role="alert">{error}</p>}
      <Organizer paper={p} />
      {p.summary && <Reading paper={p} path={path} api={api} ask={ask} />}
      {expanded && (
        <div className="box mt-4 p-5">
          <div className="flex flex-wrap mb-4">
            {["passages", "sections", "tables", "formulas"].map((k) => (
              <button
                key={k}
                disabled={loading}
                className={tab === k ? "active capitalize" : "capitalize"}
                onClick={() => {
                  Q("");
                  load(k);
                }}
              >
                {k}
              </button>
            ))}
          </div>
          {tab === "passages" && (
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                load("passages", query.trim());
              }}
            >
              <input
                disabled={loading}
                aria-label="Search passages"
                placeholder="Find related passages…"
                maxLength={400}
                value={query}
                onChange={(e) => Q(e.target.value)}
              />
              <button disabled={loading} aria-label="Search">
                <Search />
              </button>
            </form>
          )}
          {loading ? (
            <p>Loading…</p>
          ) : (
            !error && (
              <>
                {searched && <p className="mt-4">Closest matches by meaning</p>}
                {!items.length && <p>No {tab} detected.</p>}
                {items.map((v, i) =>
                  typeof v === "string" ? (
                    <p key={i} className="my-3">
                      {v}
                    </p>
                  ) : (
                    <section className="my-4" key={i}>
                      <a
                        className="accent justify-start! px-0! text-sm"
                        onClick={(e) => {
                          e.preventDefault();
                          launch(p, null, {
                            document_id: p.id,
                            page: v.page,
                            quote: v.text || v.rows?.[0]?.[0] || "",
                          });
                        }}
                        href={pdf + "#page=" + v.page}
                        target="_blank"
                        rel="noopener"
                      >
                        Page {v.page} · {v.section}
                        <ArrowUpRight />
                      </a>
                      {v.rows ? (
                        <div className="overflow-auto">
                          <table>
                            <tbody>
                              {v.rows.map((row, r) => (
                                <tr key={r}>
                                  {row.map((cell, c) => (
                                    <td key={c}>{cell}</td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      ) : (
                        <div className="leading-7 wrap-anywhere">{v.text}</div>
                      )}
                      {(tab === "tables" || tab === "formulas") && (
                        <Explanation
                          api={api}
                          path={path}
                          kind={tab.slice(0, -1)}
                          index={i}
                        />
                      )}
                    </section>
                  ),
                )}
                {tab === "passages" &&
                  !searched &&
                  items.length < p.summary.passages && (
                    <button onClick={() => load(tab, "", items.length)}>
                      Load more
                    </button>
                  )}
              </>
            )
          )}
        </div>
      )}
    </article>
  );
}
