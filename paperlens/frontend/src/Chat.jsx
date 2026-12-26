import { Downloads } from "./Research";
import { useDesk } from "./Personal";
import React, { useState, useEffect, useRef } from "react";
import {
  Square,
  ArrowUp,
  BookOpen,
  Plus,
  Trash2,
  History,
  ExternalLink,
  Paperclip,
} from "lucide-react";

function Answer({ message: m, retry, busy }) {
  const { reveal } = useDesk();
  return (
    <article className="turn">
      <div className="question">{m.question}</div>
      {m.streaming && !m.answer && m.citations.length > 0 && (
        <button className="livePassage" onClick={() => reveal(m.citations[0])}>
          <span>
            <BookOpen size={15} /> {m.citations[0].paper} · Page{" "}
            {m.citations[0].page}
          </span>
          <span>{m.citations[0].quote}</span>
        </button>
      )}
      {m.answer && (
        <div className="answer chatReply" aria-busy={!!m.streaming}>
          {m.answer}
        </div>
      )}
      {m.answer === "Not found in your documents" && (
        <button
          className="accent mt-2"
          disabled={busy}
          onClick={(e) => retry(e, m.question)}
        >
          Ask again
        </button>
      )}
      {m.answer === "Not found in your documents" && (
        <button
          className="accent mt-2 ml-3"
          disabled={busy}
          onClick={(e) => retry(e, m.question, "general")}
        >
          Ask without PDF sources
        </button>
      )}
      {m.citations.length > 0 && (
        <>
          <div className="chatSources">
            {m.citations.map((h, i) => (
              <a
                key={i}
                className="chip"
                title={h.paper + " · Page " + h.page + " · " + h.quote}
                aria-label={
                  "Citation " + (i + 1) + ", " + h.paper + ", page " + h.page
                }
                href={
                  "/api/v1/documents/" + h.document_id + "/file#page=" + h.page
                }
                onClick={(e) => {
                  e.preventDefault();
                  reveal(h);
                }}
              >
                {i + 1}
              </a>
            ))}
            <span>Open source</span>
          </div>
          <details className="chatQuotes">
            <summary>View evidence</summary>
            {m.citations.map((h, i) => (
              <div key={i}>
                <button onClick={() => reveal(h)}>
                  <BookOpen />
                  {i + 1}. {h.paper} · Page {h.page} · {h.section}
                  <ExternalLink />
                </button>
                <blockquote>{h.quote}</blockquote>
              </div>
            ))}
          </details>
        </>
      )}
    </article>
  );
}

export default function Chat({ api, papers, initial, pick, selected }) {
  const ready = papers.filter((p) => p.state === "ready");
  const [ids, I] = useState(
      selected ? [selected] : ready.slice(0, 1).map((p) => p.id),
    ),
    [mode, setMode] = useState("auto"),
    [list, H] = useState([]),
    [messages, M] = useState([]),
    [key, K] = useState(""),
    [question, Q] = useState(initial),
    [status, S] = useState(""),
    [error, E] = useState(""),
    [model, F] = useState(null),
    [busy, B] = useState(false);
  const end = useRef(null);
  const active = useRef(null);
  const follow = useRef(true);
  useEffect(() => {
    const wheel = (e) => {
      if (e.deltaY < 0) follow.current = false;
      else if (
        end.current?.getBoundingClientRect().bottom < window.innerHeight
      ) {
        follow.current = true;
      }
    };
    const pause = () => {
      follow.current = false;
    };
    window.addEventListener("wheel", wheel, { passive: true });
    window.addEventListener("touchmove", pause, { passive: true });
    return () => {
      window.removeEventListener("wheel", wheel);
      window.removeEventListener("touchmove", pause);
    };
  }, []);
  useEffect(() => () => active.current?.abort(), []);
  const history = () => api("chats").then(H);
  useEffect(() => {
    history().catch((e) => E(e.message));
    api("health/models")
      .then(F)
      .catch((e) => E(e.message));
  }, []);
  useEffect(() => {
    if (messages.length && follow.current)
      end.current?.scrollIntoView({ block: "nearest" });
  }, [messages]);
  function reset() {
    K("");
    setMode("auto");
    if (!ids.length && ready.length) I([selected || ready[0].id]);
    M([]);
    Q("");
    E("");
  }
  async function open(id) {
    if (!id) return reset();
    B(true);
    try {
      const chat = await api("chats/" + id);
      reset();
      K(id);
      I(chat.document_ids);
      M(chat.messages);
    } catch (e) {
      E(e.message);
    } finally {
      B(false);
    }
  }
  async function remove() {
    if (!confirm("Delete this conversation and its citations?")) return;
    try {
      await api("chats/" + key, {}, "DELETE");
      reset();
      await history();
    } catch (e) {
      E(e.message);
    }
  }
  async function send(e, suggestion, source = mode) {
    e.preventDefault();
    const q = (suggestion || question).trim();
    if ((!ids.length && source === "paper") || !q || busy) return;
    B(true);
    E("");

    S(
      source === "auto"
        ? "Choosing a source…"
        : source === "paper"
          ? "Finding evidence…"
          : "Thinking…",
    );
    let id = key,
      done = false;
    const controller = new AbortController();
    follow.current = true;
    active.current = controller;
    const current = { question: q, citations: [], answer: "", streaming: true };
    const reduced = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    // Keep reading the network while the browser paints. Don't slow down
    // long tables or hold the stream open for a typing effect.
    let frame = 0;
    const publish = () => {
      frame = 0;
      if (!controller.signal.aborted) M([...messages, { ...current }]);
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(publish);
    };
    try {
      if (!id) {
        id = (await api("chats", { document_ids: ids })).id;
        K(id);
      }
      Q("");
      publish();
      const response = await fetch("/api/v1/chats/" + id + "/messages", {
        signal: controller.signal,
        method: "POST",
        headers: { "Content-Type": "application/json", "X-PaperLens": "1" },
        body: JSON.stringify({ question: q, mode: source }),
      });
      if (!response.ok)
        throw Error(
          response.status === 401
            ? "Sign in again to continue."
            : "Could not submit the question.",
        );
      const reader = response.body
        .pipeThrough(new TextDecoderStream())
        .getReader();
      let buffer = "";
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        buffer += part.value;
        const lines = buffer.split("\n");
        buffer = lines.pop();
        for (const line of lines) {
          const event = JSON.parse(line);
          if (controller.signal.aborted) throw new Error("Stopped");
          if (event.error) throw Error(event.error);
          if (event.stage) S(event.stage);
          if (event.delta) {
            S("");
            current.answer += event.delta;
          }
          if (event.citation)
            current.citations = [...current.citations, event.citation];
          if (event.done) {
            F((prev) => (prev ? { ...prev, ready: true } : prev));
            done = true;
            current.answer = event.answer;
            current.streaming = false;
          }
          if (event.done || reduced) {
            cancelAnimationFrame(frame);
            publish();
          } else schedule();
        }
      }
      if (!done)
        throw Error(
          "Connection interrupted. Reopen the chat to check its history.",
        );
      active.current = null;
      await history();
    } catch (e) {
      if (!done) {
        M(messages);
        Q(q);
      }
      if (!controller.signal.aborted) E(e.message);
    } finally {
      cancelAnimationFrame(frame);
      active.current = null;
      B(false);
      S("");
    }
  }
  return (
    <main className="chat">
      <div className="flex flex-wrap gap-2 items-center">
        <h2 className="mr-auto">Paper chat</h2>
        <label className="flex items-center gap-2">
          <History />
          <select
            aria-label="Chat history"
            disabled={busy}
            className="mt-0! max-w-44"
            value={key}
            onChange={(e) => open(e.target.value)}
          >
            <option value="">History</option>
            {key && !list.some((c) => c.id === key) && (
              <option value={key}>New chat</option>
            )}
            {list.map((c) => (
              <option key={c.id} value={c.id}>
                {c.title}
              </option>
            ))}
          </select>
        </label>
        <button disabled={busy} onClick={reset}>
          <Plus />
          New chat
        </button>
        {key && (
          <button
            aria-label="Delete conversation"
            disabled={busy}
            onClick={remove}
          >
            <Trash2 />
          </button>
        )}
      </div>
      {mode !== "general" && ready.length > 0 && (
        <div className="my-5">
          <p>
            {key ? "Sources for this conversation" : "Choose up to 12 papers"}
          </p>
          <div className="flex flex-wrap gap-2 mt-3">
            {ready
              .filter((p) => !key || ids.includes(p.id))
              .map((p) => (
                <label key={p.id} className="paperChoice">
                  <input
                    type="checkbox"
                    disabled={
                      busy || !!key || (!ids.includes(p.id) && ids.length >= 12)
                    }
                    checked={ids.includes(p.id)}
                    onChange={(e) =>
                      I(
                        e.target.checked
                          ? [...ids, p.id]
                          : ids.filter((i) => i !== p.id),
                      )
                    }
                  />
                  {ids.length > 1 && ids.includes(p.id) && (
                    <small>#{ids.indexOf(p.id) + 1}</small>
                  )}
                  <span className="truncate">{p.title}</span>
                </label>
              ))}
            {!ready.length && (
              <p>Upload a PDF and wait for it to finish processing.</p>
            )}
          </div>
          {model && (
            <small>
              {model.provider === "api"
                ? "External API receives selected evidence"
                : "Local model"}{" "}
              · {model.model}
              {!model.ready ? " · Check model setup" : ""}
            </small>
          )}
        </div>
      )}
      {key && messages.length > 0 && !busy && (
        <Downloads api={api} kind="chat" id={key} />
      )}
      <div className="flex-1">
        {!messages.length && (mode === "general" || !ids.length) && (
          <div className="text-center my-14">
            <h2>Ask anything</h2>
            <p>
              General answers use model knowledge and may be outdated. Select a
              PDF in a new chat for cited answers.
            </p>
          </div>
        )}
        {!messages.length && mode !== "general" && ids.length > 0 && (
          <div className="text-center my-14">
            <BookOpen
              className="accent mx-auto mb-4"
              style={{ width: 38, height: 38 }}
            />
            <h2>Ask your papers</h2>
            <p className="mt-3">
              Ask a question in your own words, then follow up. Select a source
              number to check the PDF.
            </p>
            {ids.length > 0 && (
              <div className="quickQuestions">
                {[
                  "What is this paper about?",
                  "How many keywords are there?",
                  "How many words are there?",
                  "What data was used?",
                  "Explain the figures",
                  "How many tables are there?",
                ].map((text) => (
                  <button
                    key={text}
                    disabled={busy}
                    onClick={(e) => send(e, text)}
                  >
                    {text}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        {messages.map((m, i) => (
          <Answer message={m} key={i} retry={send} busy={busy} />
        ))}
        <div ref={end} className="pb-6" role="status">
          {status}
        </div>
      </div>
      <form className="composer" onSubmit={send}>
        {error && (
          <p role="alert" className="mb-3">
            {error}
          </p>
        )}
        <div className="box p-4">
          <div className="flex items-center flex-wrap gap-2 mb-2">
            <select
              aria-label="Answer source"
              disabled={busy}
              value={mode}
              onChange={(e) => setMode(e.target.value)}
              style={{ width: "auto", margin: 0 }}
            >
              <option value="auto">Auto</option>
              <option value="paper" disabled={!!key && !ids.length}>
                Papers
              </option>
              <option value="general">General</option>
            </select>
            <small>
              {mode === "auto"
                ? ids.length
                  ? "PDF citations or general knowledge"
                  : "General knowledge · No PDF selected"
                : mode === "paper"
                  ? "Cited answers from selected PDFs"
                  : model?.provider === "api"
                    ? "External model · PDFs excluded"
                    : "Model knowledge · PDFs excluded"}
            </small>
          </div>
          <textarea
            aria-label="Question"
            maxLength={600}
            rows={2}
            value={question}
            placeholder={
              mode !== "paper"
                ? "Ask anything…"
                : messages.length
                  ? "Ask a follow-up…"
                  : "Ask a question about your papers…"
            }
            disabled={busy}
            onChange={(e) => Q(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                e.target.form.requestSubmit();
              }
            }}
          />
          <div className="flex justify-between items-center">
            {mode !== "general" ? (
              <button type="button" disabled={busy} onClick={pick}>
                <Paperclip />
                Attach PDF
              </button>
            ) : (
              <small>
                {key && !ids.length
                  ? "Start a new chat to select papers"
                  : "No PDF citations"}
              </small>
            )}
            {busy && active.current ? (
              <button
                type="button"
                className="primary"
                onClick={() => active.current?.abort()}
              >
                <Square size={15} fill="currentColor" /> Stop
              </button>
            ) : (
              <button
                key="submit"
                type="submit"
                className="primary"
                disabled={
                  busy || !question.trim() || (!ids.length && mode === "paper")
                }
              >
                <ArrowUp />
                Ask
              </button>
            )}
          </div>
        </div>
      </form>
    </main>
  );
}
