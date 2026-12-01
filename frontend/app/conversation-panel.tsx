"use client";
import { useCallback, useEffect, useRef, useState } from "react";

import { SupportHandoff } from "./support-handoff";

export type Source = {
  number: number;
  article_id: string;
  title: string;
  excerpt: string;
  revision: number;
  chunk_id: string;
};
type Answer = {
  outcome: string;
  answer: string;
  sources: Source[];
  review: string;
  reason?: string;
  request_id: string;
};
export type Message = {
  id: string;
  client_request_id?: string;
  role: "user" | "assistant";
  content: string;
  status: "complete" | "pending" | "failed";
  helpful: boolean | null;
  run: null | {
    id: string;
    result: Answer | null;
    provider: string;
    model: string;
    error_code?: string;
  };
};
type Conversation = {
  id: string;
  title: string;
  messages: Message[];
  active_run_id: string | null;
  support_case_id?: string | null;
  support_preview_version?: string;
};
type Listed = { id: string; title: string; updated_at: string };
type Turn = {
  question: string;
  client_request_id: string;
  parent_message_id: string | null;
};
const suggestions = [
  "How long does signing-secret overlap last?",
  "What happens when an endpoint returns 429?",
  "Does retrying create a new event?",
];
const SELECTED = "relay.selectedConversation";

async function api(path: string, init?: RequestInit) {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (response.status === 204) return null;
  const body = await response.json().catch(() => null);
  if (!response.ok)
    throw Object.assign(
      new Error(
        body?.detail?.message ||
          "The request could not be completed. Please try again.",
      ),
      { code: body?.detail?.code, status: response.status },
    );
  return body;
}
function savedSelection(id?: string) {
  try {
    if (id !== undefined) sessionStorage.setItem(SELECTED, id);
    return sessionStorage.getItem(SELECTED);
  } catch {
    return null;
  }
}

function ChatIcon({
  name,
}: {
  name: "history" | "new" | "more" | "close" | "search" | "spark" | "send";
}) {
  const paths = {
    history: "M4 6h16M4 12h16M4 18h10",
    new: "M12 5v14M5 12h14",
    more: "M5 12h.01M12 12h.01M19 12h.01",
    close: "m6 6 12 12M18 6 6 18",
    search: "m16 16 4 4M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0",
    spark: "m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z",
    send: "M12 19V5m-6 6 6-6 6 6",
  };
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={name === "more" ? 3 : 1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  );
}

function activityLabel(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Recent conversation"
    : new Intl.DateTimeFormat(undefined, {
        month: "short",
        day: "numeric",
      }).format(date);
}

export function ConversationPanel({
  enabled,
  fullscreen = false,
  articleCount,
  openSource,
}: {
  enabled: boolean;
  fullscreen?: boolean;
  articleCount: number;
  openSource: (source: Source) => void;
}) {
  const [list, setList] = useState<Listed[]>([]);
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [question, setQuestion] = useState("");
  const [error, setError] = useState("");
  const [booted, setBooted] = useState(false);
  const [working, setWorking] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [handoff, setHandoff] = useState<{
    view: Conversation;
    focusId: string;
  } | null>(null);
  const [handoffError, setHandoffError] = useState("");
  const [sharing, setSharing] = useState(false);
  const [optimistic, setOptimistic] = useState("");
  const [reload, setReload] = useState(0);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historySearch, setHistorySearch] = useState("");
  const [optionsOpen, setOptionsOpen] = useState(false);
  const [opening, setOpening] = useState(false);
  const [awayFromBottom, setAwayFromBottom] = useState(false);
  const nearBottom = useRef(true);
  const composerInput = useRef<HTMLTextAreaElement>(null);
  const options = useRef<HTMLDivElement>(null);
  const historyPanel = useRef<HTMLElement>(null);
  const historyToggle = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!historyOpen) return;
    const frame = requestAnimationFrame(() =>
      historyPanel.current?.querySelector("input")?.focus(),
    );
    return () => cancelAnimationFrame(frame);
  }, [historyOpen]);
  function closeHistory() {
    setHistoryOpen(false);
    requestAnimationFrame(() => historyToggle.current?.focus());
  }
  useEffect(() => {
    if (!optionsOpen) return;
    function outside(event: PointerEvent) {
      if (!options.current?.contains(event.target as Node))
        setOptionsOpen(false);
    }
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [optionsOpen]);
  useEffect(() => {
    const field = composerInput.current;
    if (field) {
      field.style.height = "auto";
      field.style.height = `${Math.min(field.scrollHeight, 180)}px`;
    }
  }, [question]);
  const active = useRef<string | null>(null);
  const busy = useRef(false);
  const mounted = useRef(false);
  const pendingSend = useRef<{ conversation: string; body: Turn } | null>(null);
  const stream = useRef<HTMLDivElement>(null);
  const handoffScroll = useRef<number | null>(null);
  useEffect(() => {
    if (!handoff && handoffScroll.current !== null && stream.current) {
      stream.current.scrollTop = handoffScroll.current;
      handoffScroll.current = null;
    }
  }, [handoff]);
  const controller = useRef<AbortController | null>(null);
  const refreshList = useCallback(async () => {
    const rows = await api("/conversations");
    if (mounted.current) setList(rows);
    return rows as Listed[];
  }, []);
  const apply = useCallback((view: Conversation) => {
    if (mounted.current && active.current === view.id)
      setConversation((previous) => {
        // A slow poll must not replace a completed answer with an older pending snapshot.
        const oldLast = previous?.messages.at(-1);
        const nextLast = view.messages.at(-1);
        if (
          oldLast?.status === "complete" &&
          nextLast?.status === "pending" &&
          oldLast.run?.id === nextLast.run?.id
        )
          return previous;
        return view;
      });
  }, []);
  const load = useCallback(
    async (id: string) => {
      const view = await api(`/conversations/${id}`);
      apply(view);
      return view as Conversation;
    },
    [apply],
  );
  useEffect(() => {
    mounted.current = true;
    let cancelled = false;
    async function start() {
      setError("");
      setBooted(false);
      try {
        // Serialize initial cookie issuance across tabs when Web Locks is available.
        const begin = () => api("/session", { method: "POST" });
        if (navigator.locks)
          await navigator.locks.request("relay-visitor-session", begin);
        else await begin();
        if (cancelled) return;
        const rows = await refreshList();
        if (cancelled) return;
        const saved = savedSelection();
        if (saved && rows.some((row) => row.id === saved)) {
          active.current = saved;
          await load(saved);
        }
        if (!cancelled) setBooted(true);
      } catch (e) {
        if (!cancelled)
          setError(
            e instanceof Error
              ? e.message
              : "Conversation storage is unavailable.",
          );
      }
    }
    start();
    return () => {
      cancelled = true;
      mounted.current = false;
    };
  }, [load, refreshList, reload]);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    if (!conversation?.active_run_id) return;
    const id = conversation.id;
    const timer = setInterval(() => {
      load(id).catch((e) => {
        if (mounted.current && active.current === id) setError(e.message);
      });
    }, 2000);
    return () => clearInterval(timer);
  }, [conversation?.id, conversation?.active_run_id, load]);
  useEffect(() => {
    if (!nearBottom.current) return;
    stream.current?.scrollTo({
      top: stream.current.scrollHeight,
      behavior: "smooth",
    });
  }, [conversation?.messages.length, conversation?.active_run_id, optimistic]);
  async function choose(id: string) {
    nearBottom.current = true;
    setAwayFromBottom(false);
    setHistoryOpen(false);
    setOptionsOpen(false);
    setOpening(!!id);
    active.current = id || null;
    savedSelection(id);
    setConversation(null);
    setQuestion("");
    setError("");
    setDeleting(false);
    handoffScroll.current = null;
    setHandoff(null);
    setOptimistic("");
    pendingSend.current = null;
    if (id) {
      try {
        await load(id);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        if (active.current === id) setOpening(false);
      }
    }
  }
  async function newChat() {
    await choose("");
    requestAnimationFrame(() => composerInput.current?.focus());
  }
  async function send(value = question, resend = false) {
    if (busy.current || !booted || !enabled || (!value.trim() && !resend))
      return;
    busy.current = true;
    nearBottom.current = true;
    setAwayFromBottom(false);
    setWorking(true);
    setError("");
    setQuestion("");
    setOptimistic(value.trim());
    let id = active.current;
    try {
      if (resend && pendingSend.current) id = pendingSend.current.conversation;
      if (!id) {
        const view = await api("/conversations", { method: "POST" });
        id = view.id;
        active.current = id;
        savedSelection(id!);
        apply(view);
      }
      const body =
        resend && pendingSend.current
          ? pendingSend.current.body
          : {
              question: value.trim(),
              client_request_id: crypto.randomUUID(),
              parent_message_id:
                conversation?.id === id
                  ? (conversation.messages.at(-1)?.id ?? null)
                  : null,
            };
      pendingSend.current = { conversation: id!, body };
      const abort = new AbortController();
      controller.current = abort;
      const timer = setTimeout(() => abort.abort(), 510000);
      try {
        const view = await api(`/conversations/${id}/messages`, {
          method: "POST",
          body: JSON.stringify(body),
          signal: abort.signal,
        });
        apply(view);
        pendingSend.current = null;
      } finally {
        clearTimeout(timer);
      }
      await refreshList();
    } catch (e) {
      const failure = e as Error & { code?: string };
      if (mounted.current)
        setError(
          failure.message ||
            "Message submission failed. You can check its status or retry safely.",
        );
      if (
        failure.code === "conversation_changed" ||
        failure.code === "conversation_busy" ||
        !id
      ) {
        // The server rejected this submission before appending it. Keep it editable against fresh history.
        setQuestion(pendingSend.current?.body.question || value);
        pendingSend.current = null;
      }
      if (id) await load(id).catch(() => {});
    } finally {
      busy.current = false;
      if (mounted.current) {
        setWorking(false);
        setOptimistic("");
      }
    }
  }
  async function retry(message: Message) {
    if (busy.current || !conversation) return;
    busy.current = true;
    setWorking(true);
    setError("");
    try {
      apply(
        await api(
          `/conversations/${conversation.id}/messages/${message.id}/retry`,
          {
            method: "POST",
            body: JSON.stringify({ client_request_id: crypto.randomUUID() }),
          },
        ),
      );
      await refreshList();
    } catch (e) {
      setError((e as Error).message);
      await load(conversation.id).catch(() => {});
    } finally {
      busy.current = false;
      setWorking(false);
    }
  }
  async function vote(message: Message, helpful: boolean) {
    if (!conversation) return;
    try {
      await api(
        `/conversations/${conversation.id}/messages/${message.id}/feedback`,
        { method: "PUT", body: JSON.stringify({ helpful }) },
      );
      await load(conversation.id);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function remove() {
    if (!conversation || busy.current) return;
    try {
      await api(`/conversations/${conversation.id}`, { method: "DELETE" });
      await choose("");
      await refreshList();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function share(answerIds: string[], description: string) {
    if (!handoff || sharing || pending) return;
    const { view, focusId } = handoff;
    const id = view.id;
    setSharing(true);
    setHandoffError("");
    try {
      const { case_id } = await api(`/conversations/${id}/share`, {
        method: "POST",
        body: JSON.stringify({
          preview_version: view.support_preview_version,
          focus_message_id: focusId,
          answer_ids: answerIds,
          description,
        }),
      });
      setConversation((current) =>
        current?.id === id ? { ...current, support_case_id: case_id } : current,
      );
      setHandoff((current) => (current?.view.id === id ? null : current));
    } catch (e) {
      if (active.current === id) {
        setHandoffError((e as Error).message);
        if ((e as { code?: string }).code === "conversation_changed") {
          try {
            const latest = await load(id);
            setHandoff((current) =>
              current?.view.id === id ? { ...current, view: latest } : current,
            );
          } catch {
            setHandoffError(
              "The chat could not be refreshed. Try again or reopen the chat.",
            );
          }
        }
      }
    } finally {
      setSharing(false);
    }
  }
  const pending = working || !!conversation?.active_run_id;
  const tail = conversation?.messages.at(-1);
  const visibleChats = list.filter((row) =>
    row.title.toLowerCase().includes(historySearch.toLowerCase()),
  );
  return (
    <div
      className="chat-workspace"
      data-fullscreen={fullscreen || undefined}
      onKeyDownCapture={(event) => {
        if (event.key === "Escape" && (historyOpen || optionsOpen)) {
          event.preventDefault();
          event.stopPropagation();
          if (historyOpen) closeHistory();
          setOptionsOpen(false);
        }
      }}
    >
      {historyOpen && (
        <button
          className="chat-history-scrim"
          aria-label="Close conversation history"
          onClick={closeHistory}
        />
      )}
      <aside
        ref={historyPanel}
        id="conversation-history"
        className={`chat-history ${historyOpen ? "is-open" : ""}`}
        aria-label="Conversation history"
      >
        <div className="history-heading">
          <h3>Conversations</h3>
          <button
            className="icon-button history-close"
            aria-label="Close history"
            onClick={closeHistory}
          >
            <ChatIcon name="close" />
          </button>
        </div>
        <button
          className="new-conversation-button"
          disabled={!booted || working}
          onClick={newChat}
        >
          <ChatIcon name="new" />
          New chat
        </button>
        <label className="history-search">
          <ChatIcon name="search" />
          <input
            aria-label="Search conversations"
            placeholder="Search chats"
            value={historySearch}
            onChange={(event) => setHistorySearch(event.target.value)}
          />
        </label>
        <div className="history-list">
          <span className="history-list-label">RECENT</span>
          {visibleChats.length ? (
            visibleChats.map((row) => (
              <button
                key={row.id}
                className={`history-item ${conversation?.id === row.id ? "is-active" : ""}`}
                aria-current={conversation?.id === row.id ? "true" : undefined}
                disabled={working}
                onClick={() =>
                  row.id === conversation?.id ? closeHistory() : choose(row.id)
                }
              >
                <span>{row.title}</span>
                <small>{activityLabel(row.updated_at)}</small>
              </button>
            ))
          ) : (
            <p className="history-empty">
              {historySearch
                ? "No chats match your search."
                : "Your conversations will appear here."}
            </p>
          )}
        </div>
        <p className="history-privacy">
          Only you can access these chats.
          <br />
          They expire after 30 days of inactivity.
        </p>
      </aside>
      <div className="chat-main">
        <div className="chat-toolbar">
          <button
            className="icon-button history-toggle"
            ref={historyToggle}
            aria-label="Show conversation history"
            aria-expanded={historyOpen}
            aria-controls="conversation-history"
            onClick={() => setHistoryOpen((value) => !value)}
          >
            <ChatIcon name="history" />
          </button>
          <div className="chat-current-title" title={conversation?.title}>
            {conversation?.title || "New conversation"}
          </div>
          <button
            className="toolbar-new-chat"
            onClick={newChat}
            disabled={!booted || working}
          >
            <ChatIcon name="new" />
            <span>New chat</span>
          </button>
          {conversation && (
            <div className="chat-options" ref={options}>
              <button
                className="icon-button"
                aria-label="Conversation options"
                aria-expanded={optionsOpen}
                onClick={() => setOptionsOpen((value) => !value)}
              >
                <ChatIcon name="more" />
              </button>
              {optionsOpen && (
                <div className="chat-options-popover">
                  <button
                    onClick={() => {
                      setHandoff(null);
                      setDeleting(true);
                      setOptionsOpen(false);
                    }}
                    disabled={working || sharing}
                  >
                    Delete
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
        {conversation?.support_case_id && (
          <div className="chat-case-reference" role="status">
            <strong>Shared with support</strong>
            <span>
              Case <code>{conversation.support_case_id}</code>
            </span>
          </div>
        )}
        {deleting && (
          <div className="delete-chat-confirm" role="alert">
            {conversation?.support_case_id
              ? "Permanently delete this conversation, its feedback, and the shared support case?"
              : "Permanently delete this conversation and its feedback?"}
            <div>
              <button onClick={remove}>Delete conversation</button>
              <button onClick={() => setDeleting(false)}>Cancel</button>
            </div>
          </div>
        )}
        {handoff ? (
          <SupportHandoff
            messages={handoff.view.messages}
            focusId={handoff.focusId}
            submitting={sharing || pending}
            error={handoffError}
            onCancel={() => setHandoff(null)}
            onSubmit={share}
          />
        ) : (
          <>
            <div
              className="assistant-scroll"
              ref={stream}
              onScroll={() => {
                const element = stream.current;
                if (element) {
                  nearBottom.current =
                    element.scrollHeight -
                      element.scrollTop -
                      element.clientHeight <
                    96;
                  setAwayFromBottom(!nearBottom.current);
                }
              }}
              aria-live="polite"
              aria-busy={pending}
            >
              {!booted && !error && (
                <p className="chat-storage-status">
                  Opening your conversations…
                </p>
              )}
              {error && (
                <div className="error-box" role="alert">
                  {error}
                  <div className="chat-error-actions">
                    {!booted ? (
                      <button
                        className="text-button"
                        onClick={() => setReload((n) => n + 1)}
                      >
                        Retry connection
                      </button>
                    ) : (
                      <>
                        {pendingSend.current && (
                          <button
                            className="text-button"
                            disabled={working}
                            onClick={() => send("", true)}
                          >
                            Retry submission
                          </button>
                        )}
                        {conversation && (
                          <button
                            className="text-button"
                            onClick={() =>
                              load(conversation.id).catch((e) =>
                                setError(e.message),
                              )
                            }
                          >
                            Check latest status
                          </button>
                        )}
                      </>
                    )}
                  </div>
                </div>
              )}
              {opening && (
                <p className="chat-storage-status">Opening conversation…</p>
              )}
              {!opening && !conversation?.messages.length && !optimistic ? (
                <div className="welcome">
                  <span className="welcome-icon">
                    <ChatIcon name="spark" />
                  </span>
                  <h3>
                    What can we
                    <br />
                    clear up today?
                  </h3>
                  <p>
                    Understand your webhook deliveries, troubleshoot an issue,
                    or explore how Relay works.
                  </p>
                  <div className="suggestions">
                    <span>START WITH A QUESTION</span>
                    {suggestions.map((q) => (
                      <button
                        key={q}
                        onClick={() => send(q)}
                        disabled={!enabled || !booted}
                      >
                        {q}
                        <span aria-hidden="true">›</span>
                      </button>
                    ))}
                  </div>
                  <div className="grounding-note">
                    ✓ Grounded in {articleCount} approved articles
                  </div>
                </div>
              ) : (
                <div className="conversation-timeline">
                  {conversation?.messages.map((message) => (
                    <section
                      className={`conversation-turn ${message.role}`}
                      key={message.id}
                      aria-label={
                        message.role === "user"
                          ? "Your message"
                          : "Relay answer"
                      }
                    >
                      <div
                        className={
                          message.role === "user"
                            ? "question-label"
                            : "response-label"
                        }
                      >
                        {message.role === "user" ? (
                          "You"
                        ) : (
                          <>
                            <span className="reply-avatar">
                              <ChatIcon name="spark" />
                            </span>
                            Relay
                          </>
                        )}
                      </div>
                      {message.role === "user" ? (
                        <p className="asked">{message.content}</p>
                      ) : message.status === "pending" ? (
                        <div className="answer-loading">
                          <i />
                          <i />
                          <i />
                          <span>
                            Reading context, retrieving documentation, and
                            reviewing evidence…
                          </span>
                        </div>
                      ) : message.status === "failed" ? (
                        <div className="error-box">
                          {message.content}
                          {message.id === tail?.id && (
                            <button
                              className="text-button"
                              disabled={pending}
                              onClick={() => retry(message)}
                            >
                              Retry this answer
                            </button>
                          )}
                        </div>
                      ) : (
                        message.run?.result && (
                          <>
                            <div className="answer-text">
                              {message.content
                                .split("\n\n")
                                .map((paragraph, i) => (
                                  <p key={i}>
                                    {paragraph
                                      .split(/(\[\d+\])/g)
                                      .map((part, n) => {
                                        const number = /^\[(\d+)\]$/.exec(part);
                                        const source =
                                          number &&
                                          message.run!.result!.sources.find(
                                            (s) =>
                                              s.number === Number(number[1]),
                                          );
                                        return source ? (
                                          <button
                                            key={n}
                                            className="citation"
                                            aria-label={`Open source ${source.number}`}
                                            onClick={() => openSource(source)}
                                          >
                                            {source.number}
                                          </button>
                                        ) : (
                                          part
                                        );
                                      })}
                                  </p>
                                ))}
                            </div>
                            {message.run.result.outcome === "answered" ? (
                              <>
                                <details className="turn-sources">
                                  <summary>
                                    Sources ·{" "}
                                    {message.run.result.sources.length}
                                  </summary>
                                  <div className="sources">
                                    {message.run.result.sources.map(
                                      (source) => (
                                        <button
                                          key={source.number}
                                          onClick={() => openSource(source)}
                                        >
                                          <span className="source-number">
                                            {source.number}
                                          </span>
                                          <span>
                                            {source.title}
                                            <small>
                                              Relay docs · revision{" "}
                                              {source.revision}
                                            </small>
                                          </span>
                                          <span aria-hidden="true">›</span>
                                        </button>
                                      ),
                                    )}
                                  </div>
                                </details>
                              </>
                            ) : message.run.result.outcome !==
                              "conversational" ? (
                              <div className="abstention-note">
                                {message.run.result.reason ||
                                  "More information is needed before answering."}
                              </div>
                            ) : null}
                            {message.run.result.outcome !==
                              "conversational" && (
                              <div
                                className="message-feedback"
                                aria-label="Was this answer helpful?"
                              >
                                <span>Helpful?</span>
                                <button
                                  aria-pressed={message.helpful === true}
                                  onClick={() => vote(message, true)}
                                >
                                  Yes
                                </button>
                                <button
                                  aria-pressed={message.helpful === false}
                                  onClick={() => vote(message, false)}
                                >
                                  No
                                </button>
                              </div>
                            )}
                            {conversation &&
                              !conversation.support_case_id &&
                              message.run.result.outcome !==
                                "conversational" && (
                                <button
                                  className="text-button handoff-trigger"
                                  disabled={pending || sharing}
                                  onClick={() => {
                                    setDeleting(false);
                                    handoffScroll.current =
                                      stream.current?.scrollTop ?? null;
                                    setHandoffError("");
                                    setHandoff({
                                      view: conversation,
                                      focusId: message.id,
                                    });
                                  }}
                                >
                                  Get help from support
                                </button>
                              )}
                            {message.run.result.outcome !==
                              "conversational" && (
                              <details className="run-details">
                                <summary>Run details</summary>
                                <p>Request: {message.run.id}</p>
                                <p>
                                  {message.run.provider} · {message.run.model}
                                </p>
                              </details>
                            )}
                          </>
                        )
                      )}
                    </section>
                  ))}
                  {optimistic &&
                    !conversation?.messages.some(
                      (m) =>
                        m.client_request_id ===
                        pendingSend.current?.body.client_request_id,
                    ) && <p className="asked">{optimistic}</p>}
                  {working && !conversation?.active_run_id && (
                    <div className="answer-loading">
                      <i />
                      <i />
                      <i />
                      <span>Preparing your answer…</span>
                    </div>
                  )}
                </div>
              )}
            </div>
            <div className="composer-area">
              {awayFromBottom && (
                <button
                  className="jump-to-latest"
                  onClick={() => {
                    nearBottom.current = true;
                    setAwayFromBottom(false);
                    stream.current?.scrollTo({
                      top: stream.current.scrollHeight,
                      behavior: "smooth",
                    });
                  }}
                >
                  ↓ Jump to latest
                </button>
              )}
              <form
                className="composer"
                onSubmit={(event) => {
                  event.preventDefault();
                  send();
                }}
              >
                <label className="sr-only" htmlFor="question">
                  Ask about Relay
                </label>
                <textarea
                  id="question"
                  ref={composerInput}
                  value={question}
                  placeholder={
                    conversation?.messages.length
                      ? "Ask a follow-up…"
                      : "Ask about Relay…"
                  }
                  maxLength={2000}
                  rows={2}
                  disabled={pending}
                  onChange={(event) => setQuestion(event.target.value)}
                  onKeyDown={(event) => {
                    if (
                      event.key === "Enter" &&
                      !event.shiftKey &&
                      !event.nativeEvent.isComposing
                    ) {
                      event.preventDefault();
                      send();
                    }
                  }}
                />
                <div className="composer-bottom">
                  <span className="composer-hint">
                    Enter to send <span aria-hidden="true">·</span> Shift +
                    Enter for a new line
                  </span>
                  <button
                    className="send"
                    type="submit"
                    aria-label="Send question"
                    disabled={
                      !enabled || !booted || pending || !question.trim()
                    }
                  >
                    <ChatIcon name="send" />
                  </button>
                </div>
              </form>
              <p className="composer-caption">
                Answers include sources you can inspect. You choose which
                messages to send to support.
              </p>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
