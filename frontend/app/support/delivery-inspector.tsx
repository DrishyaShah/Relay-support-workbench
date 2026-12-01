"use client";

import { useEffect, useRef, useState } from "react";
import {
  DeliveryDiagnosisPanel,
  type DeliveryDiagnosis,
} from "./delivery-diagnosis";

const statusLabels = {
  pending: "Pending",
  scheduled: "Scheduled",
  queued: "Queued",
  in_flight: "In flight",
  needs_attention: "Needs attention",
  failed: "Failed",
  delivered: "Delivered",
};

export type DeliveryInspection = {
  delivery_id: string;
  resource_version: number;
  observed_at: string;
  event_id: string;
  event_type: string;
  endpoint_name: string;
  status: keyof typeof statusLabels;
  failure_code: string | null;
  next_attempt_at: string | null;
  attempts: {
    number: number;
    mode: "automatic" | "manual";
    started_at: string;
    duration_ms: number;
    http_status: number | null;
    failure_code: string | null;
  }[];
};

const utc = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "medium",
  timeZone: "UTC",
});

function Timestamp({ value }: { value: string }) {
  return <time dateTime={value}>{utc.format(new Date(value))} UTC</time>;
}

export function DeliveryInspector({
  demo,
  lookup,
  diagnose,
}: {
  demo: { suggested_id: string | null };
  lookup: (
    deliveryId: string,
    signal: AbortSignal,
  ) => Promise<DeliveryInspection>;
  diagnose: (
    deliveryId: string,
    signal: AbortSignal,
  ) => Promise<DeliveryDiagnosis>;
}) {
  const [id, setId] = useState("");
  const [result, setResult] = useState<DeliveryInspection | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);

  useEffect(() => () => active.current?.abort(), []);

  async function open(deliveryId: string) {
    if (!deliveryId || active.current) return;

    const controller = new AbortController();
    active.current = controller;
    setId(deliveryId);
    setBusy(true);
    setResult(null);
    setError("");
    try {
      const inspection = await lookup(deliveryId, controller.signal);
      if (!controller.signal.aborted) setResult(inspection);
    } catch (error) {
      if (!controller.signal.aborted) setError((error as Error).message);
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <section className="delivery-inspector" aria-labelledby="delivery-heading">
      <header className="delivery-header">
        <h2 id="delivery-heading">Delivery evidence</h2>
        <span className="delivery-demo-label">Demo data</span>
      </header>
      <form
        className="delivery-lookup"
        onSubmit={(event) => {
          event.preventDefault();
          void open(id.trim());
        }}
      >
        <label htmlFor="delivery-id">Delivery ID</label>
        <div>
          <input
            id="delivery-id"
            placeholder="del_…"
            autoComplete="off"
            spellCheck={false}
            maxLength={128}
            value={id}
            onChange={(event) => setId(event.target.value)}
          />
          <button className="support-primary" disabled={busy || !id.trim()}>
            Search
          </button>
        </div>
      </form>
      {demo.suggested_id && (
        <button
          className="delivery-suggestion"
          disabled={busy}
          onClick={() => void open(demo.suggested_id!)}
        >
          Open <code>{demo.suggested_id}</code>
        </button>
      )}
      {busy && (
        <p className="support-muted" role="status">
          Looking up delivery…
        </p>
      )}
      {error && (
        <p className="support-error" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div
          id="delivery-record"
          className="delivery-result"
          aria-live="polite"
        >
          <div className="delivery-status-line">
            <strong>{result.delivery_id}</strong>
            <span className="delivery-state" data-state={result.status}>
              {statusLabels[result.status]}
            </span>
          </div>
          <p className="support-muted delivery-snapshot">
            Snapshot <Timestamp value={result.observed_at} />
          </p>
          <dl className="delivery-facts">
            <div>
              <dt>Destination</dt>
              <dd>{result.endpoint_name}</dd>
            </div>
            <div>
              <dt>Event</dt>
              <dd>
                {result.event_type}
                <br />
                <code>{result.event_id}</code>
              </dd>
            </div>
            <div>
              <dt>Next automatic attempt</dt>
              <dd>
                {result.next_attempt_at ? (
                  <Timestamp value={result.next_attempt_at} />
                ) : (
                  "None scheduled"
                )}
              </dd>
            </div>
            {result.failure_code && (
              <div>
                <dt>Recorded failure</dt>
                <dd>
                  <code>{result.failure_code}</code>
                </dd>
              </div>
            )}
          </dl>
          <h3>Attempt history</h3>
          {result.attempts.length === 0 ? (
            <p className="support-muted">
              No attempts recorded in this snapshot.
            </p>
          ) : (
            <ol className="delivery-attempts">
              {result.attempts.map((attempt) => (
                <li key={attempt.number}>
                  <strong>Attempt {attempt.number}</strong>
                  <span>
                    {attempt.http_status !== null
                      ? `HTTP ${attempt.http_status}`
                      : attempt.failure_code === "RECEIVER_TIMEOUT"
                        ? "Receiver timeout"
                        : "Transport failure"}
                  </span>
                  <p className="support-muted">
                    <Timestamp value={attempt.started_at} /> · {attempt.mode} ·{" "}
                    {attempt.duration_ms} ms
                  </p>
                </li>
              ))}
            </ol>
          )}
          {result.failure_code === "RECEIVER_TIMEOUT" && (
            <p className="delivery-note">
              The receiver’s processing outcome is unknown after a timeout.
            </p>
          )}
          {result.failure_code && result.attempts.length > 0 && (
            <DeliveryDiagnosisPanel
              key={result.delivery_id}
              diagnose={(signal) => diagnose(result.delivery_id, signal)}
            />
          )}
        </div>
      )}
    </section>
  );
}
