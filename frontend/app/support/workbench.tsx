"use client";

import Link from "next/link";
import { request, RequestError } from "./request";
import type { DeliveryDiagnosis } from "./delivery-diagnosis";
import {
  DeliveryInspector,
  type DeliveryInspection,
} from "./delivery-inspector";
import { useEffect, useState, type FormEvent } from "react";

type CaseSummary = { id: string; title: string; created_at: string };
type TranscriptEntry = {
  role: "user" | "assistant";
  content: string;
  focused?: boolean;
  helpful: boolean | null;
  request_id: string | null;
  sources: {
    number: number;
    title: string;
    article_id: string;
    excerpt: string;
  }[];
};
type SupportCase = CaseSummary & {
  description: string | null;
  demo_delivery: { suggested_id: string | null } | null;
  transcript: TranscriptEntry[];
};
type Staff = { email: string };

function dateLabel(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

export function SupportWorkbench() {
  const [cases, setCases] = useState<CaseSummary[] | null>(null);
  const [selected, setSelected] = useState<SupportCase | null>(null);
  const [staff, setStaff] = useState<Staff | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    async function restore() {
      const identity = await request<Staff>("/session", {
        signal: controller.signal,
      });
      const list = await request<CaseSummary[]>("/cases", {
        signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setStaff(identity);
        setCases(list);
      }
    }
    restore()
      .catch((error: RequestError) => {
        if (!controller.signal.aborted && error.status !== 401)
          setError(error.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, []);

  function clearStaff() {
    setCases(null);
    setStaff(null);
    setSelected(null);
  }

  async function deliveryRequest<T>(path: string, init: RequestInit) {
    try {
      return await request<T>(path, init);
    } catch (error) {
      if (
        !init.signal?.aborted &&
        error instanceof RequestError &&
        error.status === 401
      ) {
        clearStaff();
        setError(error.message);
      }
      throw error;
    }
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (error) {
      if (error instanceof RequestError && error.status === 401) {
        clearStaff();
      }
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      const identity = await request<Staff>("/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), password }),
      });
      setPassword("");
      setCases(await request<CaseSummary[]>("/cases"));
      setStaff(identity);
    });
  }

  function signOut() {
    void run(async () => {
      await request("/session", { method: "DELETE" });
      clearStaff();
    });
  }

  function openCase(id: string) {
    void run(async () => {
      setSelected(null);
      setSelected(await request<SupportCase>(`/cases/${id}`));
    });
  }

  function refresh() {
    void run(async () => {
      const list = await request<CaseSummary[]>("/cases");
      setCases(list);
      if (!list.some((item) => item.id === selected?.id)) setSelected(null);
    });
  }

  return (
    <div className="support-shell">
      <header className="support-bar">
        <Link href="/" className="support-wordmark">
          Relay
        </Link>
        <Link href="/" className="support-docs">
          Documentation ↗
        </Link>
        {staff && (
          <>
            <Link href="/support/evaluations">Evaluation lab</Link>
            <span className="support-staff-email">{staff.email}</span>
            <button disabled={busy} onClick={signOut}>
              Sign out
            </button>
          </>
        )}
      </header>
      <main className="support-content">
        <h1>Support workbench</h1>
        {error && (
          <p role="alert" className="support-error">
            {error}
          </p>
        )}
        {!cases ? (
          <form className="support-login" onSubmit={signIn}>
            <h2>Staff sign-in</h2>
            <label htmlFor="staff-email">Email</label>
            <input
              id="staff-email"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
            <label htmlFor="staff-password">Password</label>
            <input
              id="staff-password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            <button className="support-primary" disabled={busy}>
              Sign in
            </button>
          </form>
        ) : (
          <div className="support-grid" aria-busy={busy}>
            <section className="support-inbox" aria-label="Case inbox">
              <div className="support-inbox-header">
                <h2>Inbox</h2>
                <button onClick={refresh} disabled={busy}>
                  Refresh
                </button>
              </div>
              {cases.length === 0 ? (
                <p className="support-muted">
                  No conversations have been shared with support yet.
                </p>
              ) : (
                <ul className="support-cases">
                  {cases.map((item) => (
                    <li key={item.id}>
                      <button
                        onClick={() => openCase(item.id)}
                        disabled={busy}
                        aria-pressed={selected?.id === item.id}
                      >
                        <strong>{item.title}</strong>
                        <span>{dateLabel(item.created_at)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
            <div
              className="support-case-layout"
              data-has-evidence={!!selected?.demo_delivery}
            >
              <section className="support-detail" aria-label="Case detail">
                {selected ? (
                  <>
                    <h2>{selected.title}</h2>
                    <p className="support-muted">
                      Case <code>{selected.id}</code>
                    </p>
                    <p className="support-muted">
                      Shared {dateLabel(selected.created_at)}
                    </p>
                    {selected.description && (
                      <section
                        className="support-customer-note"
                        aria-label="Customer’s issue"
                      >
                        <h3>Customer’s issue</h3>
                        <p className="support-message">
                          {selected.description}
                        </p>
                      </section>
                    )}
                    {selected.demo_delivery && (
                      <a className="delivery-jump" href="#delivery-heading">
                        View delivery evidence
                      </a>
                    )}
                    <ol className="support-transcript">
                      {selected.transcript.map((entry, index) => (
                        <li key={index} data-role={entry.role}>
                          <strong>
                            {entry.role === "user"
                              ? "Customer"
                              : entry.focused
                                ? "Relay · answer flagged for help"
                                : "Relay"}
                          </strong>
                          <p className="support-message">{entry.content}</p>
                          {entry.helpful !== null && (
                            <p className="support-muted">
                              Customer feedback:{" "}
                              {entry.helpful ? "Helpful" : "Not helpful"}
                            </p>
                          )}
                          {entry.sources.length > 0 && (
                            <details>
                              <summary>
                                Sources · {entry.sources.length}
                              </summary>
                              <ul className="support-sources">
                                {entry.sources.map((source) => (
                                  <li key={source.number}>
                                    <Link
                                      href={`/?article=${encodeURIComponent(source.article_id)}`}
                                    >
                                      [{source.number}] {source.title}
                                    </Link>
                                    <blockquote>{source.excerpt}</blockquote>
                                  </li>
                                ))}
                              </ul>
                            </details>
                          )}
                          {entry.request_id && (
                            <p className="support-muted">
                              Request <code>{entry.request_id}</code>
                            </p>
                          )}
                        </li>
                      ))}
                    </ol>
                  </>
                ) : (
                  <p className="support-muted" role="status">
                    {busy
                      ? "Loading…"
                      : "Select a case to read its shared conversation."}
                  </p>
                )}
              </section>
              {selected?.demo_delivery && (
                <DeliveryInspector
                  key={selected.id}
                  demo={selected.demo_delivery}
                  lookup={(deliveryId, signal) =>
                    deliveryRequest<DeliveryInspection>(
                      `/cases/${selected.id}/deliveries/${encodeURIComponent(deliveryId)}`,
                      { signal },
                    )
                  }
                  diagnose={(deliveryId, signal) =>
                    deliveryRequest<DeliveryDiagnosis>(
                      `/cases/${selected.id}/deliveries/${encodeURIComponent(deliveryId)}/diagnosis`,
                      { method: "POST", signal },
                    )
                  }
                />
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
