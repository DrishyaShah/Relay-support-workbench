"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

type Finding = { text: string; references: string[] };

export type DeliveryDiagnosis = {
  request_id: string;
  delivery_id: string;
  observation: string;
  assessment: Finding;
  unknowns: string[];
  next_steps: Finding[];
  sources: {
    reference: string;
    article_id: string;
    title: string;
    revision: number;
    chunk_id: string;
    excerpt: string;
  }[];
};

function References({ values }: { values: string[] }) {
  return (
    <>
      {[...new Set(values)].map((reference) => (
        <a
          className="diagnosis-reference"
          key={reference}
          aria-label={
            reference === "D1" ? "Delivery record" : `Open source ${reference}`
          }
          href={
            reference === "D1"
              ? "#delivery-record"
              : `#diagnosis-source-${reference}`
          }
          onClick={() => {
            const source = document.getElementById(
              `diagnosis-source-${reference}`,
            );
            if (source instanceof HTMLDetailsElement) source.open = true;
          }}
        >
          [{reference}]
        </a>
      ))}
    </>
  );
}

export function DeliveryDiagnosisPanel({
  diagnose,
}: {
  diagnose: (signal: AbortSignal) => Promise<DeliveryDiagnosis>;
}) {
  const [result, setResult] = useState<DeliveryDiagnosis | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);

  useEffect(() => () => active.current?.abort(), []);

  async function explain() {
    if (active.current) return;

    const controller = new AbortController();
    active.current = controller;
    setPending(true);
    setError("");
    try {
      const diagnosis = await diagnose(controller.signal);
      if (!controller.signal.aborted) setResult(diagnosis);
    } catch (error) {
      if (!controller.signal.aborted) setError((error as Error).message);
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <section className="delivery-diagnosis" aria-labelledby="diagnosis-heading">
      <h3 id="diagnosis-heading">AI diagnosis</h3>
      {!result && (
        <button
          className="support-primary"
          disabled={pending}
          onClick={() => void explain()}
        >
          {pending ? "Analyzing…" : "Explain this failure"}
        </button>
      )}
      {pending && (
        <p className="support-muted" role="status">
          Reading delivery evidence and Relay docs…
        </p>
      )}
      {error && (
        <p className="support-error" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div className="diagnosis-result" aria-live="polite">
          <h4>What happened</h4>
          <p>
            {result.observation} <References values={["D1"]} />
          </p>
          <h4>What Relay’s policy says</h4>
          <p>
            {result.assessment.text}{" "}
            <References values={result.assessment.references} />
          </p>
          <h4>What’s still unknown</h4>
          <ul>
            {result.unknowns.map((item, index) => (
              <li key={index}>{item}</li>
            ))}
          </ul>
          <h4>What to check next</h4>
          <ol>
            {result.next_steps.map((step, index) => (
              <li key={index}>
                {step.text} <References values={step.references} />
              </li>
            ))}
          </ol>
          <h4>Documentation</h4>
          {result.sources.map((source) => (
            <details
              className="diagnosis-source"
              key={source.reference}
              id={`diagnosis-source-${source.reference}`}
            >
              <summary>
                [{source.reference}] {source.title}
              </summary>
              <blockquote>{source.excerpt}</blockquote>
              <Link href={`/?article=${encodeURIComponent(source.article_id)}`}>
                Open Relay article
              </Link>
            </details>
          ))}
          <details className="diagnosis-source diagnosis-run">
            <summary>Run details</summary>
            <p>
              Request <code>{result.request_id}</code>
            </p>
          </details>
        </div>
      )}
    </section>
  );
}
