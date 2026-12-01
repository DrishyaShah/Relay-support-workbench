"use client";

import { useEffect, useRef, type ReactNode } from "react";
import styles from "./results.module.css";

export const number = new Intl.NumberFormat("en-US");
const date = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium",
  timeZone: "Asia/Kolkata",
});

export function recordedDate(value: string) {
  return date.format(new Date(value));
}

export function tokens(calls: readonly { total_tokens?: number }[]) {
  const values = calls.map((call) => call.total_tokens);
  return values.length > 0 && values.every((value) => typeof value === "number")
    ? values.reduce((sum, value) => sum + value, 0)
    : null;
}

export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "good" | "bad" | "warning";
}) {
  return (
    <span className={styles.badge} data-tone={tone}>
      {children}
    </span>
  );
}

export function Check({ value }: { value: boolean | null }) {
  return value === null ? (
    <Badge>Unscored</Badge>
  ) : value ? (
    <Badge tone="good">Pass</Badge>
  ) : (
    <Badge tone="bad">Fail</Badge>
  );
}

export function PairLabels({ labels }: { labels: readonly [string, string] }) {
  return (
    <div className={styles.pairLabels}>
      {labels.map((label, index) => (
        <span key={label}>
          <i data-series={index} />
          {label}
        </span>
      ))}
    </div>
  );
}

export function Metric({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <article className={styles.metric}>
      <div className={styles.cardHeader}>
        <h2>{title}</h2>
        <details className={styles.info}>
          <summary aria-label={`About ${title}`}>i</summary>
          <div>{description}</div>
        </details>
      </div>
      {children}
    </article>
  );
}

export function MetricPair({
  values,
  labels = ["Baseline", "Candidate"],
}: {
  values: readonly [ReactNode, ReactNode];
  labels?: readonly [string, string];
}) {
  return (
    <dl className={styles.metricPair}>
      {values.map((value, index) => (
        <div key={labels[index]}>
          <dt>
            <i data-series={index} />
            {labels[index]}
          </dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function BarChart({
  title,
  context,
  rows,
  labels,
  format,
}: {
  title: string;
  context: string;
  rows: { id: string; label: string; values: [number, number] }[];
  labels: readonly [string, string];
  format: (value: number) => string;
}) {
  const max = Math.max(1, ...rows.flatMap((row) => row.values));
  return (
    <figure className={styles.chart}>
      <figcaption>
        <h3>{title}</h3>
        <span>{context}</span>
      </figcaption>
      <div className={styles.axis} aria-hidden="true">
        <span>{format(0)}</span>
        <span>{format(max)}</span>
      </div>
      {rows.length ? (
        <ul className={styles.chartRows}>
          {rows.map((row) => (
            <li key={row.id}>
              <span className={styles.chartCase} title={row.label}>
                {row.label}
              </span>
              {row.values.map((value, index) => (
                <div key={labels[index]} className={styles.barRow}>
                  <div className={styles.barTrack} aria-hidden="true">
                    <span
                      data-series={index}
                      style={{ width: `${(100 * value) / max}%` }}
                    />
                  </div>
                  <span className={styles.barValue}>
                    <span className="sr-only">{labels[index]} </span>
                    {format(value)}
                  </span>
                </div>
              ))}
            </li>
          ))}
        </ul>
      ) : (
        <p className={styles.emptyChart}>No complete pairs</p>
      )}
    </figure>
  );
}

export function Drawer({
  title,
  label,
  close,
  children,
}: {
  title: string;
  label: string;
  close: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current;
    const trigger = document.activeElement;
    node?.showModal();
    return () => {
      node?.close();
      if (trigger instanceof HTMLElement) trigger.focus();
    };
  }, []);

  return (
    <dialog
      ref={dialog}
      className={styles.drawer}
      aria-labelledby="case-drawer-title"
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div className={styles.drawerContent}>
        <div className={styles.drawerHeader}>
          <div>
            <span className={styles.eyebrow}>{label}</span>
            <h2 id="case-drawer-title">{title}</h2>
          </div>
          <button
            onClick={close}
            aria-label="Close case"
            className={styles.close}
          >
            ×
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

export function RunDetails({
  items,
  children,
}: {
  items: [string, ReactNode][];
  children?: ReactNode;
}) {
  return (
    <details className={styles.runDetails}>
      <summary>Run details</summary>
      <dl>
        {items.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {children}
    </details>
  );
}
