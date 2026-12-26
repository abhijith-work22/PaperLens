import React from "react";
import { useEffect, useState, useRef } from "react";
import {
  RefreshCw,
  Users,
  Files,
  BookOpen,
  HardDrive,
  ShieldCheck,
} from "lucide-react";
import "./admin.css";
const size = (n) =>
  n < 1048576 ? Math.ceil(n / 1024) + " KB" : (n / 1048576).toFixed(1) + " MB";
const actions = {
  promote: "Make admin",
  demote: "Remove admin",
  revoke: "Sign out everywhere",
  suspend: "Suspend",
  restore: "Restore",
  archive: "Archive",
  retry: "Retry",
  delete: "Delete permanently",
};
const dates = (n) => new Date(n).toLocaleString();
export default function Admin({ api, user, refresh }) {
  const [data, set] = useState(null),
    [tab, T] = useState("Analytics"),
    [busy, B] = useState(false),
    [error, E] = useState(""),
    [q, Q] = useState(""),
    [filter, F] = useState("All"),
    [pending, P] = useState(null),
    [notice, N] = useState("");
  const modal = useRef(null);
  async function load(change) {
    B(true);
    E("");
    N("");
    try {
      if (change) {
        await api("admin/" + change.path, { action: change.action }, "PATCH");
        N("Changes saved.");
        await refresh();
      }
      set(await api("admin"));
    } catch (e) {
      set(null);
      E(e.message);
    } finally {
      B(false);
    }
  }
  useEffect(() => {
    load();
  }, []);
  useEffect(() => {
    if (pending) modal.current.showModal();
  }, [pending]);
  const people = data?.users || [],
    docs = data?.documents || [],
    events = data?.events || [];
  const users = tab === "Users",
    documents = tab === "Documents";
  const status = (d) => (d.archived ? "archived" : d.state);
  const filters = users
    ? ["All", "admin", "user", "suspended", "active"]
    : ["All", "ready", "processing", "failed", "archived"];
  const match = (...s) =>
    s.join(" ").toLowerCase().includes(q.toLowerCase().trim());
  const rows = (users ? people : documents ? docs : events).filter((x) =>
    users
      ? match(x.name, x.email) &&
        ["All", x.role, x.suspended ? "suspended" : "active"].includes(filter)
      : documents
        ? match(x.title, x.owner) && ["All", status(x)].includes(filter)
        : match(x.actor, x.target, x.action),
  );
  const cards = [
    [Users, "Users", people.length],
    [Files, "Documents", docs.length],
    [BookOpen, "Indexed pages", docs.reduce((a, x) => a + x.pages, 0)],
    [HardDrive, "PDF storage", size(docs.reduce((a, x) => a + x.bytes, 0))],
  ];
  function button(x, action) {
    return (
      <button
        disabled={busy}
        className={["suspend", "delete"].includes(action) ? "danger" : ""}
        onClick={() =>
          P({
            path: tab.toLowerCase() + "/" + x.id,
            action,
            name: users ? x.email : x.title + " · " + x.owner,
          })
        }
      >
        {actions[action]}
      </button>
    );
  }
  return (
    <main className="adminPage">
      <div className="flex justify-between items-center flex-wrap gap-3">
        <h1>Admin panel</h1>
        <button disabled={busy} onClick={() => load()}>
          <RefreshCw />
          Refresh
        </button>
      </div>
      <nav>
        {["Analytics", "Users", "Documents", "Activity"].map((t) => (
          <button
            key={t}
            aria-pressed={tab === t}
            onClick={() => {
              T(t);
              Q("");
              F("All");
              N("");
            }}
          >
            {t}
          </button>
        ))}
      </nav>
      {error && <p role="alert">{error}</p>}
      <div role="status">{busy ? "Updating…" : notice}</div>
      {data &&
        (tab === "Analytics" ? (
          <>
            <div className="adminCards">
              {cards.map(([Icon, name, num]) => (
                <section key={name} className="box">
                  <Icon />
                  <strong>{num}</strong>
                  {name}
                </section>
              ))}
            </div>
            <div className="adminPanels">
              <section className="box">
                <h2>Document status</h2>
                {["ready", "processing", "failed", "archived"].map((s) => {
                  const count = docs.filter((x) => status(x) === s).length;
                  return (
                    <div className="adminBar" key={s}>
                      <span>{s}</span>
                      <div>
                        <i
                          style={{
                            width: (100 * count) / (docs.length || 1) + "%",
                          }}
                        />
                      </div>
                      {count}
                    </div>
                  );
                })}
              </section>
              <section className="box">
                <h2>Research activity</h2>
                {Object.entries(data.metrics).map(([k, v]) => (
                  <div key={k} className="flex justify-between py-2">
                    {k}
                    <b>{v}</b>
                  </div>
                ))}
              </section>
            </div>
            <p>
              Totals include archived papers. Activity counts reflect saved
              records.
            </p>
            <div className="flex items-center gap-3 mt-5">
              <ShieldCheck />
              {
                people.filter((x) => !x.suspended && x.role === "admin").length
              }{" "}
              active administrators · {people.filter((x) => x.suspended).length}{" "}
              suspended accounts
            </div>
          </>
        ) : (
          <>
            <div className="adminSearch">
              <input
                type="search"
                aria-label="Search records"
                placeholder={
                  users
                    ? "Search name or email"
                    : documents
                      ? "Search title or owner"
                      : "Search the last 100 actions"
                }
                value={q}
                onChange={(e) => Q(e.target.value)}
              />
              {(users || documents) && (
                <select
                  aria-label="Filter records"
                  value={filter}
                  onChange={(e) => F(e.target.value)}
                >
                  {filters.map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              )}
            </div>
            <p>
              {rows.length} {rows.length === 1 ? "record" : "records"}
            </p>
            {!rows.length && (
              <p className="box p-6 mt-4">No matching records.</p>
            )}
            {rows.map((x, i) => (
              <article className="box adminRow" key={x.id || i}>
                {users ? (
                  <>
                    <div>
                      <strong>
                        {x.name} {user.id === x.id && "· You"}
                      </strong>
                      <p>{x.email}</p>
                      <small>
                        {x.role} · {x.suspended ? "Suspended" : "Active"} ·{" "}
                        {x.papers} documents
                      </small>
                    </div>
                    {user.id !== x.id && (
                      <div className="adminActions">
                        {x.suspended ? (
                          <>
                            {button(x, "restore")}
                            {!x.papers && button(x, "delete")}
                          </>
                        ) : (
                          <>
                            {button(
                              x,
                              x.role === "admin" ? "demote" : "promote",
                            )}
                            {button(x, "revoke")}
                            {button(x, "suspend")}
                          </>
                        )}
                      </div>
                    )}
                  </>
                ) : documents ? (
                  <>
                    <div>
                      <strong>{x.title}</strong>
                      <p>{x.owner}</p>
                      <small>
                        {status(x)} · {x.pages} pages · {size(x.bytes)} ·{" "}
                        {dates(x.added)}
                      </small>
                      {x.state === "failed" && <p>{x.stage}</p>}
                    </div>
                    <div className="adminActions">
                      {x.archived ? (
                        <>
                          {button(x, "restore")}
                          {x.state !== "processing" && button(x, "delete")}
                        </>
                      ) : (
                        <>
                          {x.state === "failed" && button(x, "retry")}
                          {button(x, "archive")}
                        </>
                      )}
                    </div>
                  </>
                ) : (
                  <div>
                    <strong className="capitalize">{x.action}</strong>
                    <p>{x.target}</p>
                    <small>
                      {x.actor} · {dates(x.created)}
                    </small>
                  </div>
                )}
              </article>
            ))}
          </>
        ))}
      <dialog ref={modal} onClose={() => P(null)}>
        {pending && (
          <>
            <h2>{actions[pending.action]}?</h2>
            <p className="my-4">{pending.name}</p>
            <p>
              {pending.action === "delete"
                ? users
                  ? "Permanently remove the account, settings and folders."
                  : "Permanently remove this PDF, its notes, index and all associated chats, comparisons and export records, including shared analyses of multiple papers."
                : users
                  ? pending.action === "promote"
                    ? "Grants access to all account and document management controls. Existing sessions will end."
                    : "Existing sessions will end. Suspended users cannot sign in."
                  : pending.action === "archive"
                    ? "Hide the paper and related analyses from its owner until restored."
                    : "Update this paper for its owner."}
            </p>
            <div className="flex justify-end mt-5">
              <button onClick={() => modal.current.close()}>Cancel</button>
              <button
                className="primary"
                onClick={() => {
                  modal.current.close();
                  load(pending);
                }}
              >
                Confirm
              </button>
            </div>
          </>
        )}
      </dialog>
    </main>
  );
}
