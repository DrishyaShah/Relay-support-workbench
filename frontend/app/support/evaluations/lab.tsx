"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { request, RequestError } from "../request";
import styles from "./lab.module.css";
import {
  RunResults,
  modes,
  splits,
  type Mode,
  type Split,
  type RunSummary,
  type Run,
} from "./run-results";

type Options = {
  dataset: string;
  provider: string;
  baseline_model: string;
  models: string[];
  configured: boolean;
  splits: { id: Split; cases: number; attempts: Record<Mode, number> }[];
  max_completion_tokens_per_attempt: number;
};
export function EvaluationLab() {
  const [options, setOptions] = useState<Options | null>(null);
  const [history, setHistory] = useState<RunSummary[]>([]);
  const [mode, setMode] = useState<Mode>("fixed_evidence");
  const [split, setSplit] = useState<Split>("development");
  const [model, setModel] = useState("");
  const [selected, setSelected] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState("");
  const [unauthorized, setUnauthorized] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const pending = useRef<{ id: string; settings: string } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const init = { signal: controller.signal };
    Promise.all([
      request<Options>("/evaluations/options", init),
      request<RunSummary[]>("/evaluations", init),
    ])
      .then(([found, runs]) => {
        if (controller.signal.aborted) return;
        setOptions(found);
        setModel(found.baseline_model);
        setHistory(runs);
        setSelected(runs.find((item) => item.status === "running")?.id ?? "");
      })
      .catch((failure: RequestError) => {
        if (controller.signal.aborted) return;
        if (failure.status === 401) setUnauthorized(true);
        else setError(failure.message);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selected || unauthorized) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const found = await request<Run>(`/evaluations/${selected}`, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        setRun(found);
        setHistory((runs) =>
          runs.map((item) => (item.id === found.id ? found : item)),
        );
        if (found.status === "running") timer = setTimeout(refresh, 2000);
      } catch (failure) {
        if (controller.signal.aborted) return;
        if (failure instanceof RequestError && failure.status === 401)
          setUnauthorized(true);
        else {
          setError((failure as Error).message);
          if (!(failure instanceof RequestError) || failure.status >= 500)
            timer = setTimeout(refresh, 4000);
        }
      }
    }
    void refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [selected, unauthorized]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    const input = { mode, split, candidate_model: model };
    const settings = JSON.stringify(input);
    if (pending.current?.settings !== settings)
      pending.current = { id: crypto.randomUUID(), settings };
    try {
      const found = await request<Run>("/evaluations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...input, request_id: pending.current.id }),
      });
      pending.current = null;
      setHistory((runs) =>
        [found, ...runs.filter((item) => item.id !== found.id)].slice(0, 20),
      );
      setSelected(found.id);
      setRun(found);
    } catch (failure) {
      if (failure instanceof RequestError && failure.status === 401)
        setUnauthorized(true);
      else setError((failure as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  const chosenSplit = options?.splits.find((item) => item.id === split);
  const otherRun = run?.status === "running";

  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <Link href="/support">← Support workbench</Link>
        <Link href="/evaluations">Public results ↗</Link>
      </header>
      <main className={styles.main}>
        <div className={styles.hero}>
          <h1>Evaluation lab</h1>
          <p>
            Test how a candidate model answers the same synthetic Relay
            questions as the baseline. Results from these experiments stay in
            the workbench.
          </p>
        </div>
        {error && (
          <p className={styles.error} role="alert">
            {error}
          </p>
        )}
        {unauthorized ? (
          <section className={styles.card}>
            <h2>Staff sign-in required</h2>
            <p>
              Sign in to the support workbench to start and review evaluation
              runs.
            </p>
            <Link href="/support">Go to staff sign-in →</Link>
          </section>
        ) : options ? (
          <>
            <form className={styles.card} onSubmit={submit}>
              <h2>New golden run</h2>
              <p>
                Baseline <strong>{options.baseline_model}</strong> ·{" "}
                <code>{options.dataset}</code>
              </p>
              <div className={styles.fields}>
                <label>
                  Candidate model
                  <select
                    value={model}
                    onChange={(event) => setModel(event.target.value)}
                  >
                    {options.models.map((name) => (
                      <option key={name}>{name}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Evidence mode
                  <select
                    value={mode}
                    onChange={(event) => setMode(event.target.value as Mode)}
                  >
                    <option value="fixed_evidence">Fixed evidence</option>
                    <option value="full_pipeline">Full pipeline</option>
                  </select>
                </label>
                <label>
                  Dataset split
                  <select
                    value={split}
                    onChange={(event) => setSplit(event.target.value as Split)}
                  >
                    {options.splits.map((option) => (
                      <option key={option.id} value={option.id}>
                        {splits[option.id]}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <p>
                {mode === "fixed_evidence"
                  ? "Both models receive the same labeled passages and resolved question. Retrieval is bypassed."
                  : "Each model runs the normal chat pipeline, including rewriting follow-ups and retrieving evidence."}
              </p>
              {options.models.length === 1 ? (
                <p className={styles.muted}>
                  One model is configured. Run it twice to measure variation, or
                  set <code>RELAY_EVAL_MODELS</code> on the server to compare
                  models.
                </p>
              ) : (
                model === options.baseline_model && (
                  <p className={styles.muted}>
                    Both arms use the same model. This run measures variation.
                  </p>
                )
              )}
              {chosenSplit && (
                <p className={styles.muted}>
                  {chosenSplit.cases} paired cases · Up to{" "}
                  {chosenSplit.attempts[mode]} provider attempts including
                  retries and review · Up to{" "}
                  {(
                    chosenSplit.attempts[mode] *
                    options.max_completion_tokens_per_attempt
                  ).toLocaleString("en-US")}{" "}
                  completion tokens. Input tokens are additional.
                </p>
              )}
              {!options.configured && (
                <p>Configure the server’s model provider to enable runs.</p>
              )}
              <button
                type="submit"
                disabled={!options.configured || submitting || otherRun}
              >
                {submitting ? "Starting…" : "Run comparison"}
              </button>
              {otherRun && (
                <span className={styles.muted}> A run is in progress.</span>
              )}
            </form>
            <section className={styles.card}>
              <h2>Recent runs</h2>
              {history.length ? (
                <ul className={styles.history}>
                  {history.map((item) => (
                    <li key={item.id}>
                      <button
                        type="button"
                        aria-pressed={item.id === selected}
                        onClick={() => {
                          setError("");
                          if (item.id === selected && !run) return;
                          setSelected(item.id);
                          if (item.id !== selected) setRun(null);
                        }}
                      >
                        <strong>{item.config.candidate_model}</strong>
                        <span>
                          {modes[item.config.mode]} ·{" "}
                          {splits[item.config.split]} · {item.status}
                        </span>
                        <time dateTime={item.created_at}>
                          {new Date(item.created_at).toLocaleString("en-IN", {
                            timeZone: "Asia/Kolkata",
                          })}{" "}
                          IST
                        </time>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>Completed and in-progress runs will appear here.</p>
              )}
            </section>
            {run && run.id === selected && <RunResults run={run} />}
          </>
        ) : (
          !error && <p role="status">Loading evaluation lab…</p>
        )}
      </main>
    </div>
  );
}
