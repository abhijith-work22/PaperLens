import React, { useContext, useState } from "react";
import { Star, FolderPlus, Pencil, Trash2, ArrowRight, X } from "lucide-react";

export const Desk = React.createContext({});
export function useDesk() {
  return useContext(Desk);
}
export function Options({ prefs, step = 0 }) {
  const select = (name, label, options) => (
    <label>
      {label}
      <select name={name} defaultValue={prefs[name]}>
        {options.map((x) => (
          <option key={x[0]} value={x[0]}>
            {x[1]}
          </option>
        ))}
      </select>
    </label>
  );
  const list = (name, label, options) =>
    select(
      name,
      label,
      options.map((x) => [x, x]),
    );
  return (
    <>
      {(!step || step === 1) && (
        <>
          {step === 1 && (
            <label>
              Name
              <input
                name="name"
                required
                pattern=".*\S.*"
                defaultValue={prefs.name}
                maxLength={64}
              />
            </label>
          )}
          {list("academic_role", "Academic role", [
            "Student",
            "Researcher",
            "Faculty",
            "Other",
          ])}
        </>
      )}
      {(!step || step === 2) && (
        <label>
          Research interests
          <input
            name="interests"
            defaultValue={prefs.interests}
            maxLength={300}
            placeholder="Machine learning, education…"
          />
          <small>
            Separate topics with commas. Matching passages will be marked.
          </small>
        </label>
      )}
      {(!step || step === 3) &&
        list("level", "Explanation level", [
          "Beginner",
          "Intermediate",
          "Expert",
        ])}
      {!step && (
        <>
          {select("summary", "Default summary", [
            ["short", "Short"],
            ["simple", "Explain simply"],
            ["detailed", "Detailed"],
            ["section_wise", "By section"],
          ])}
          {list(
            "accent",
            document.documentElement.dataset.design === "classic"
              ? "Accent color"
              : "Classic accent color",
            ["Terracotta", "Forest", "Indigo", "Plum"],
          )}
          {list("size", "Text size", ["Small", "Standard", "Large"])}
        </>
      )}
    </>
  );
}

export function Setup({ prefs, save, error, busy }) {
  const [step, S] = useState(1),
    [data, D] = useState(prefs);
  return (
    <div className="intro">
      <form
        key={step}
        className="box grid gap-5 p-8"
        onSubmit={(e) => {
          e.preventDefault();
          const values = {
            ...data,
            ...Object.fromEntries(new FormData(e.target)),
          };
          D(values);
          if (step === 3)
            save({
              ...values,
              onboarded: true,
              summary:
                values.level === "Beginner"
                  ? "simple"
                  : values.level === "Expert"
                    ? "detailed"
                    : "short",
            });
          else S(step + 1);
        }}
      >
        <small>Welcome to PaperLens · Step {step} of 3</small>
        <h2>
          {
            [
              "",
              "Tell us about yourself",
              "What do you study?",
              "How do you like to read?",
            ][step]
          }
        </h2>
        <Options prefs={data} step={step} />
        {step === 3 && (
          <p>
            Beginner adds reading help. Expert keeps technical wording and shows
            source details.
          </p>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="flex gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => save({ ...prefs, onboarded: true })}
          >
            Skip setup
          </button>
          {step > 1 && (
            <button type="button" onClick={() => S(step - 1)}>
              Back
            </button>
          )}
          <button className="primary ml-auto" disabled={busy}>
            {step === 3 ? "Finish" : "Next"}
            <ArrowRight />
          </button>
        </div>
      </form>
    </div>
  );
}

export function Organizer({ paper: p }) {
  const { folders, patch } = useDesk();
  return (
    <div className="flex items-center px-2 mb-2">
      <button
        className={p.favorite ? "accent" : ""}
        aria-label={p.favorite ? "Remove favorite" : "Add favorite"}
        aria-pressed={p.favorite}
        onClick={() => patch(p.id, { favorite: !p.favorite })}
      >
        <Star fill={p.favorite ? "currentColor" : "none"} />
      </button>
      <select
        aria-label="Move to folder"
        className="folderSelect"
        value={p.folder || ""}
        onChange={(e) => patch(p.id, { folder: e.target.value || null })}
      >
        <option value="">Unfiled</option>
        {folders.map((f) => (
          <option key={f.id} value={f.id}>
            {f.name}
          </option>
        ))}
      </select>
    </div>
  );
}

export function Folders({ filter, set, save }) {
  const { folders } = useDesk(),
    [edit, E] = useState(null);
  const active = folders.find((f) => f.id === filter);
  return (
    <section className="my-5">
      <div className="flex gap-1 flex-wrap items-center">
        {[
          { id: "", name: "All papers" },
          { id: "stars", name: "Favorites" },
          { id: "none", name: "Unfiled" },
          ...folders,
        ].map((f) => (
          <button
            key={f.id}
            className={filter === f.id ? "active max-w-full" : "max-w-full"}
            onClick={() => {
              set(f.id);
              E(null);
            }}
          >
            <span className="truncate">{f.name}</span>
          </button>
        ))}
        <button onClick={() => E({ name: "" })}>
          <FolderPlus />
          New folder
        </button>
        {active && (
          <>
            <button aria-label="Rename folder" onClick={() => E(active)}>
              <Pencil />
            </button>
            <button
              aria-label="Delete folder"
              onClick={() => {
                if (
                  confirm(
                    "Delete this folder? Its papers will move to Unfiled.",
                  )
                ) {
                  E(null);
                  save(active.id, null, () => set(""));
                }
              }}
            >
              <Trash2 />
            </button>
          </>
        )}
      </div>
      {edit && (
        <form
          key={edit.id || "new"}
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            save(edit.id, e.target.elements.folder.value, (id) => {
              E(null);
              set(edit.id ? id : "");
            });
          }}
        >
          <input
            name="folder"
            aria-label="Folder name"
            placeholder="Folder name"
            maxLength={80}
            pattern=".*\S.*"
            required
            autoFocus
            defaultValue={edit.name}
          />
          <button>Save</button>
          <button type="button" aria-label="Cancel" onClick={() => E(null)}>
            <X />
          </button>
        </form>
      )}
    </section>
  );
}

export function PersonalText({ text, source }) {
  const { prefs } = useDesk();
  if (!prefs) return text;
  const topics = prefs.interests
    .split(",")
    .map((x) => x.trim())
    .filter(
      (x) =>
        x &&
        (
          " " +
          source.quote.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ") +
          " "
        ).includes(
          " " + x.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ") + " ",
        ),
    );
  const help = prefs.level === "Beginner";
  const readable = help
    ? text
        .replace(
          /\bLLMs?\b/g,
          (m) =>
            m + " (large language model" + (m.endsWith("s") ? "s" : "") + ")",
        )
        .replace(/\bRAG\b/g, "RAG (retrieval-augmented generation)")
        .replace(/\bAI\b/g, "AI (artificial intelligence)")
    : text;
  const emphasis = {
    Researcher: /method|result|dataset|limitation/i,
    Faculty: /example|introduction|objective/i,
    Student: /abstract|introduction|problem/i,
  }[prefs.academic_role];
  return (
    <>
      {topics.length > 0 && (
        <small className="focusTag">Your interests · {topics.join(", ")}</small>
      )}
      {prefs.level === "Expert" && (
        <small className="focusTag">
          {source.section} · p. {source.page}
        </small>
      )}
      {help && emphasis?.test(source.section) && (
        <small className="focusTag">
          {prefs.academic_role === "Faculty"
            ? "Teaching point"
            : prefs.academic_role === "Researcher"
              ? "Research evidence"
              : "Study point"}
        </small>
      )}
      {readable}
    </>
  );
}

export function About({ close }) {
  return (
    <div className="intro">
      <section className="box p-8 grid gap-4">
        <div className="flex justify-between">
          <h2>About PaperLens</h2>
          <button aria-label="Close about" onClick={close}>
            <X />
          </button>
        </div>
        <strong>
          AI-Powered Research Paper Summarization, Knowledge Extraction, and
          Question Answering System Using LLMs and RAG
        </strong>
        <strong>How it works</strong>
        <p>
          The React workspace sends papers to FastAPI for parsing. MiniLM and
          keyword search retrieve passages for the language model. SQLite stores
          your library and notes. ChromaDB indexes passages, and PDFs stay in
          local storage.
        </p>
        <small>
          SDG 4 · Quality Education
          <br />
          SDG 9 · Industry, Innovation and Infrastructure
        </small>
      </section>
    </div>
  );
}
