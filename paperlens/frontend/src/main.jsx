import { Appearance, PaperArt, designs } from "./Appearance";
import Evaluation from "./Evaluation";
import { ChartColumn } from "lucide-react";
import Admin from "./Admin";
import { ShieldCheck } from "lucide-react";
import Compare from "./Research";
import { Desk, Options, Setup, Folders, About } from "./Personal";
import Workspace from "./Workspace";
import Chat from "./Chat";
import Paper from "./Paper";
import React, { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  PanelLeft,
  Sun,
  Moon,
  Home,
  Columns2,
  Info,
  MessageCircle,
  Library,
  Settings,
  LogOut,
  Paperclip,
  Upload,
  Bookmark,
  FileText,
  X,
  ArrowUpRight,
  BookOpen,
  Search,
  Check,
} from "lucide-react";
import "./theme.css";

import { api } from "./api.js";

function Emblem() {
  return (
    <svg
      className="accent mx-auto mb-5"
      width="104"
      height="82"
      viewBox="0 0 104 82"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      aria-hidden="true"
    >
      {Array.from({ length: 17 }, (_, i) => (
        <path
          key={i}
          transform={"rotate(" + (i * 10 - 80) + " 52 45)"}
          d={"M52 24V" + (i % 2 ? 14 : 6)}
        />
      ))}
      <path fill="currentColor" d="M36 45a16 16 0 0 1 32 0Z" />
      {[1, -1].map((n) => (
        <g
          key={n}
          transform={"translate(52 0) scale(" + n + " 1)"}
          fill="var(--bg)"
        >
          <path d="M0 74Q18 68 46 71L44 42Q18 41 0 57Z" />
          <path d="M0 74Q17 65 41 65L39 35Q17 35 0 53Z" />
          <path d="M0 74Q13 60 35 59L33 29Q12 32 0 50Z" />
          <path
            strokeWidth="1"
            d="M5 54Q14 43 28 40M5 60Q14 49 28 46M5 66Q14 55 28 52"
          />
        </g>
      ))}
    </svg>
  );
}

function App() {
  const [design, setDesign] = useState(() =>
    Object.hasOwn(designs, localStorage.paperlensStyle)
      ? localStorage.paperlensStyle
      : "midnight",
  );
  React.useLayoutEffect(() => {
    document.documentElement.dataset.design = design;
  }, [design]);
  const modern = design !== "classic";
  const [prefs, G] = useState(null),
    [folders, J] = useState([]),
    [filter, Y] = useState(""),
    [workspace, W] = useState(null),
    [about, A] = useState(false);
  const queue = useRef(Promise.resolve());
  useEffect(() => {
    document.documentElement.dataset.accent = prefs?.accent || "Terracotta";
    document.documentElement.dataset.size = prefs?.size || "Standard";
  }, [prefs]);
  useEffect(() => {
    document.body.style.overflow = workspace || about ? "hidden" : "";
  }, [workspace, about]);
  function patch(id, change) {
    queue.current = queue.current
      .then(async () => {
        const updated = await api("documents/" + id, change, "PATCH");
        P((old) => old.map((p) => (p.id === id ? updated : p)));
      })
      .catch((e) => E(e.message));
    return queue.current;
  }
  function saveFolder(id, name, done) {
    run(async () => {
      const f = await api(
        "folders" + (id ? "/" + id : ""),
        name === null ? {} : { name },
        name === null ? "DELETE" : id ? "PATCH" : "POST",
      );
      J(await api("folders"));
      await refresh();
      done(f.id);
    });
  }
  async function customize(data) {
    const pref = await api("users/preferences", data, "PATCH");
    G(pref);
    U((u) => ({ ...u, name: pref.name, theme: pref.theme }));
    D(pref.theme === "dark");
    M("");
  }
  function launch(p, mode, cite) {
    E("");
    W({ id: p.id, mode, cite });
  }
  const [compare, CompareMode] = useState(false);
  const [chat, C] = useState(false);
  const [user, U] = useState(null),
    [mode, M] = useState(""),
    [dark, D] = useState(localStorage.theme === "dark"),
    [open, O] = useState(innerWidth > 760),
    [library, L] = useState(false),
    [papers, P] = useState([]),
    [draft, Q] = useState(""),
    [error, E] = useState(""),
    [busy, B] = useState(true);
  useEffect(() => {
    const narrow = window.matchMedia("(max-width:760px)");
    const collapse = () => {
      if (narrow.matches) O(false);
    };
    narrow.addEventListener("change", collapse);
    return () => narrow.removeEventListener("change", collapse);
  }, []);
  const dialog = useRef(),
    file = useRef();
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);
  useEffect(() => {
    if (mode) dialog.current.showModal();
    else dialog.current.close();
  }, [mode]);
  async function run(fn) {
    B(true);
    E("");
    try {
      await fn();
    } catch (e) {
      E(e.message);
      if (e.status === 401 && user) {
        reset();
        M("Sign in");
      }
    } finally {
      B(false);
    }
  }
  function reset() {
    W(null);
    G(null);
    J([]);
    Y("");
    U(null);
    P([]);
    Q("");
    CompareMode(false);
    C(false);
    L(false);
  }
  async function session(u) {
    const [preferences, dirs] = await Promise.all([
      api("users/preferences"),
      api("folders"),
    ]);
    G(preferences);
    J(dirs);
    U(u);
    D(u.theme === "dark");
    Q(draft || u.draft);
    M("");
    P(await api("documents"));
  }
  useEffect(() => {
    run(async () => {
      try {
        await session(await api("auth/me"));
      } catch (e) {
        if (e.status !== 401) throw e;
      }
    });
  }, []);
  function show(m) {
    E("");
    M(m);
    if (innerWidth <= 760) O(false);
  }
  const theme = dark ? "dark" : "light",
    settings = mode === "Settings",
    signup = mode === "Create account";
  async function profile(data) {
    const u = await api("users/me", data, "PATCH");
    U(u);
    G((old) => ({ ...old, theme: u.theme }));
    D(u.theme === "dark");
    M("");
  }
  function submit(e) {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    run(async () =>
      settings
        ? customize({ ...prefs, ...data })
        : session(
            await api(signup ? "auth/register" : "auth/login", {
              ...data,
              theme,
            }),
          ),
    );
  }
  function pick() {
    if (user) file.current.click();
    else show("Create account");
  }
  const [drag, setDrag] = useState(false),
    [sending, setSending] = useState("");
  async function refresh() {
    P(await api("documents"));
  }
  useEffect(() => {
    if (!user || busy || !papers.some((p) => p.state === "processing")) return;
    let active = true;
    const timer = setInterval(async () => {
      try {
        const rows = await api("documents");
        if (active) P(rows);
      } catch (e) {
        if (active) {
          E(e.message);
          if (e.status === 401) reset();
        }
      }
    }, 1500);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [user, busy, papers]);
  function upload(list) {
    if (!user) return show("Sign in");
    if (busy) return;
    CompareMode(false);
    C(false);
    W(null);
    Y("");
    L(true);
    run(async () => {
      const errors = [];
      for (const f of list) {
        setSending("Uploading " + f.name);
        try {
          if (f.size > 25 * 1024 ** 2)
            throw new Error("Maximum size is 25 MB.");
          P(
            await api(
              "documents/upload?title=" + encodeURIComponent(f.name),
              f,
            ),
          );
        } catch (e) {
          errors.push(f.name + " — " + e.message);
        }
      }
      setSending("");
      E(errors.join(" · "));
    });
  }
  const filtered = papers.filter(
    (p) =>
      !filter ||
      (filter === "stars"
        ? p.favorite
        : filter === "none"
          ? !p.folder
          : p.folder === filter),
  );
  const recent = [...papers].sort(
    (a, b) => Math.max(b.added, b.opened) - Math.max(a.added, a.opened),
  );
  const last = [...papers]
    .filter((p) => p.opened && p.summary)
    .sort((a, b) => b.opened - a.opened)[0];
  const covered = !!(workspace || about || (prefs && !prefs.onboarded));
  const hour = new Date().getHours(),
    saved = user && draft.trim() === user.draft && draft.trim();
  return (
    <Desk.Provider
      value={{
        prefs,
        folders,
        patch,
        launch,
        error,
        reveal: (h) => launch({ id: h.document_id }, null, h),
      }}
    >
      <div className="flex min-h-dvh">
        {open && (
          <>
            <div className="veil" onClick={() => O(false)} />
            <aside inert={covered}>
              <div className="flex items-center px-2 mb-8">
                <span className="accent relative mr-3">
                  <BookOpen style={{ width: 28, height: 28 }} />
                  <Search className="absolute -bottom-1 -right-1 bg-[var(--rail)] rounded-full" />
                </span>
                <span className="brand">PaperLens</span>
                <button
                  className="ml-auto"
                  aria-label="Close sidebar"
                  onClick={() => O(false)}
                >
                  <PanelLeft />
                </button>
              </div>
              <button
                className={!compare && !chat && !library ? "active" : ""}
                onClick={() => {
                  CompareMode(false);
                  C(false);
                  L(false);
                  show("");
                }}
              >
                <Home />
                Home
              </button>
              <button
                className={!compare && !chat && library ? "active" : ""}
                onClick={() => {
                  CompareMode(false);
                  C(false);
                  L(true);
                  show("");
                }}
              >
                <Library />
                My papers
              </button>
              <button
                className={chat ? "active" : ""}
                onClick={() => {
                  if (user) {
                    CompareMode(false);
                    C(true);
                    show("");
                  } else show("Sign in");
                }}
              >
                <MessageCircle />
                Paper chat
              </button>
              <button
                className={compare === true ? "active" : ""}
                onClick={() => {
                  if (!user) return show("Sign in");
                  C(false);
                  CompareMode(true);
                  show("");
                }}
              >
                <Columns2 />
                Compare
              </button>
              {user?.role === "admin" && (
                <button
                  className={compare === "admin" ? "active" : ""}
                  onClick={() => {
                    C(false);
                    CompareMode("admin");
                    show("");
                  }}
                >
                  <ShieldCheck />
                  Admin panel
                </button>
              )}
              <div className="mt-auto" />
              <button
                className={compare === "evaluation" ? "active" : ""}
                onClick={() => {
                  C(false);
                  CompareMode("evaluation");
                  show("");
                }}
              >
                <ChartColumn />
                Evaluation
              </button>
              <button
                onClick={() => {
                  A(true);
                  show("");
                }}
              >
                <Info />
                About
              </button>
              <button onClick={() => show("Settings")}>
                <Settings />
                Settings
              </button>
              {user && (
                <button
                  onClick={() =>
                    run(async () => {
                      await api("auth/logout", {});
                      reset();
                    })
                  }
                >
                  <LogOut />
                  Sign out
                </button>
              )}
              <button
                className="border-t border-[var(--line)] rounded-none! mt-2"
                onClick={() => show(user ? "Settings" : "Sign in")}
              >
                <span className="rounded-full bg-[var(--card)] accent w-10 h-10 grid place-items-center shrink-0">
                  {user ? user.name[0].toUpperCase() : "G"}
                </span>
                <span className="truncate">{user?.name || "Guest"}</span>
              </button>
            </aside>
          </>
        )}
        <section inert={covered} className="min-w-0 flex-1">
          <header>
            {!open && (
              <button aria-label="Open sidebar" onClick={() => O(true)}>
                <PanelLeft />
              </button>
            )}
            <div className="ml-auto" />
            <Appearance
              design={design}
              choose={(v) => {
                localStorage.paperlensStyle = v;
                setDesign(v);
              }}
            />
            <button
              aria-label="Toggle theme"
              disabled={busy}
              onClick={() => {
                const next = dark ? "light" : "dark";
                if (user) run(() => profile({ name: user.name, theme: next }));
                else {
                  localStorage.theme = next;
                  D(!dark);
                }
              }}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
            {!user && (
              <>
                <button onClick={() => show("Sign in")}>Sign in</button>
                <button
                  className="primary"
                  onClick={() => show("Create account")}
                >
                  Create account
                </button>
              </>
            )}
          </header>
          {compare === "evaluation" ? (
            <Evaluation />
          ) : compare === "admin" && user?.role === "admin" ? (
            <Admin api={api} user={user} refresh={refresh} />
          ) : compare === true && user ? (
            <Compare api={api} papers={papers} pick={pick} />
          ) : chat && user ? (
            <Chat
              api={api}
              papers={papers}
              selected={chat.id}
              initial={chat.question || draft}
              pick={pick}
            />
          ) : (
            <main className={modern ? "dashboard" : ""}>
              {!library && (
                <>
                  <div className={modern ? "dashboardHero" : "text-center"}>
                    {modern ? (
                      <>
                        <PaperArt design={design} />
                        <div className="heroLabel">
                          <BookOpen />
                          Research workspace
                        </div>
                      </>
                    ) : (
                      <Emblem />
                    )}
                    <h1>
                      {user
                        ? "Good " +
                          (hour < 12
                            ? "morning"
                            : hour < 18
                              ? "afternoon"
                              : "evening") +
                          ", " +
                          user.name.split(" ")[0]
                        : "Welcome to PaperLens"}
                    </h1>
                    <p className="mt-4 mb-9 text-lg">
                      {modern
                        ? "Ask a question, explore evidence or start a new paper."
                        : "What are you researching today?"}
                    </p>
                  </div>
                  <div className="box p-5 questionCard">
                    <textarea
                      rows={3}
                      maxLength={4000}
                      placeholder="Write a research question…"
                      aria-label="Question draft"
                      value={draft}
                      onChange={(e) => Q(e.target.value)}
                    />
                    <div className="flex items-center justify-between flex-wrap">
                      <button className="muted" onClick={pick} disabled={busy}>
                        <Paperclip />
                        Attach PDF
                      </button>
                      <button
                        disabled={busy || !draft.trim() || !!saved}
                        onClick={() =>
                          user
                            ? run(async () =>
                                U(await api("users/draft", { draft }, "PATCH")),
                              )
                            : show("Sign in")
                        }
                      >
                        {saved ? <Check /> : <Bookmark />}
                        {saved
                          ? "Saved"
                          : user
                            ? "Save draft"
                            : "Sign in to save"}
                      </button>
                      {user && (
                        <button className="primary" onClick={() => C(true)}>
                          <MessageCircle />
                          Ask papers
                        </button>
                      )}
                    </div>
                  </div>
                </>
              )}
              {!library && last && (
                <button className="box resume" onClick={() => launch(last)}>
                  <BookOpen />
                  <span className="truncate">
                    <small>
                      Continue where you left off · Page {last.page}
                    </small>
                    <br />
                    {last.title}
                  </span>
                  <ArrowUpRight className="ml-auto" />
                </button>
              )}
              <div className="libraryTitle flex items-center justify-between mt-14 mb-5">
                <h2>{library ? "My papers" : "Recent papers"}</h2>
                <button className="primary" disabled={busy} onClick={pick}>
                  <Upload />
                  Upload paper
                </button>
              </div>
              {user && (
                <button
                  className={"drop " + (drag ? "over" : "")}
                  disabled={busy}
                  onClick={pick}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDrag(true);
                  }}
                  onDragLeave={() => setDrag(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDrag(false);
                    upload([...e.dataTransfer.files]);
                  }}
                >
                  <Paperclip />
                  Drop PDFs here or choose files · 25 MB each
                </button>
              )}
              <div role="status">
                {busy ? sending || "Loading…" : !mode && error}
              </div>
              {!busy && !papers.length && (
                <div className="flex gap-5 items-center py-7 px-5 border border-dashed border-[var(--line)] rounded-2xl">
                  <span className="p-4 rounded-xl bg-[var(--rail)] accent">
                    <FileText />
                  </span>
                  <div>
                    <strong className="font-medium">
                      {user ? "No papers yet" : "Your research library"}
                    </strong>
                    <p className="mt-1">
                      {user
                        ? "Upload your first PDF to read it here."
                        : "Sign in to keep your papers and question draft in one place."}
                    </p>
                  </div>
                </div>
              )}
              {library && user && (
                <Folders filter={filter} set={Y} save={saveFolder} />
              )}
              {library && papers.length > 0 && !filtered.length && (
                <p>No papers in this view yet.</p>
              )}
              {(library ? filtered : recent.slice(0, 4)).map((p) => (
                <Paper
                  key={p.id}
                  paper={p}
                  api={api}
                  refresh={refresh}
                  ask={(q) => {
                    C({ id: p.id, question: q });
                    window.scrollTo(0, 0);
                  }}
                />
              ))}
            </main>
          )}
        </section>
        <input
          hidden
          ref={file}
          type="file"
          accept=".pdf"
          multiple
          onChange={(e) => {
            upload([...e.target.files]);
            e.target.value = "";
          }}
        />
        <dialog ref={dialog} onCancel={() => show("")} aria-label={mode}>
          <form
            key={mode}
            onSubmit={(e) => {
              if (settings && !user) {
                e.preventDefault();
                localStorage.theme = e.target.elements.theme.value;
                D(localStorage.theme === "dark");
                show("");
              } else submit(e);
            }}
            className="grid gap-5"
          >
            <div className="flex justify-between items-center">
              <h2>{mode}</h2>
              <button type="button" aria-label="Close" onClick={() => show("")}>
                <X />
              </button>
            </div>
            {(signup || (settings && user)) && (
              <label>
                Name
                <input
                  required
                  pattern=".*\S.*"
                  maxLength={64}
                  name="name"
                  defaultValue={user?.name}
                />
              </label>
            )}
            {settings ? (
              <label>
                Theme
                <select name="theme" defaultValue={theme}>
                  <option value="light">Light</option>
                  <option value="dark">Dark</option>
                </select>
              </label>
            ) : (
              <>
                <label>
                  Email
                  <input
                    type="email"
                    required
                    name="email"
                    autoComplete="email"
                  />
                </label>
                <label>
                  Password
                  <input
                    type="password"
                    required
                    name="password"
                    autoComplete={signup ? "new-password" : "current-password"}
                    minLength={8}
                    maxLength={256}
                    placeholder="At least 8 characters"
                  />
                </label>
              </>
            )}
            {settings && prefs && <Options prefs={prefs} />}
            {error && <p role="alert">{error}</p>}
            <button disabled={busy} className="primary">
              {busy ? "Please wait…" : settings ? "Save changes" : mode}
            </button>
            {!settings && (
              <button
                type="button"
                onClick={() => show(signup ? "Sign in" : "Create account")}
              >
                {signup
                  ? "Already registered? Sign in"
                  : "New here? Create account"}
              </button>
            )}
          </form>
        </dialog>
        {prefs && !prefs.onboarded && (
          <Setup
            prefs={prefs}
            save={(data) => run(() => customize(data))}
            busy={busy}
            error={error}
          />
        )}
        {about && <About close={() => A(false)} />}
        {workspace && (
          <Workspace
            api={api}
            start={workspace}
            papers={papers}
            close={() => W(null)}
            pick={pick}
          />
        )}
      </div>
    </Desk.Provider>
  );
}
createRoot(document.getElementById("root")).render(<App />);
