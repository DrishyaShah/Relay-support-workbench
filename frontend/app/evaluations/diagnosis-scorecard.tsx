"use client";

import Link from "next/link";
import { useState } from "react";
import { articleHref } from "../workspace-state";
import {
  Badge,
  BarChart,
  Check,
  Drawer,
  Metric,
  number,
  PairLabels,
  recordedDate,
  RunDetails,
  tokens,
} from "./scorecard";
import baseline from "./release-baseline.json";
import report from "./release-report.json";
import styles from "./results.module.css";

type DiagnosisCase = (typeof report.cases)[number];
const labels = ["Original", "Revised"] as const;
const before = new Map(baseline.cases.map((item) => [item.id, item]));
const matched = report.cases.flatMap((item) => {
  const original = before.get(item.id);
  return original ? [{ original, item }] : [];
});
const timeout = report.cases.find((item) => item.id === "DEV-09");
const timeoutOriginal = before.get("DEV-09");
const statuses: Record<string, string> = {
  accepted: "Accepted",
  needs_revision: "Needs revision",
  passed: "Passed",
  partial: "Partial",
  passed_on_retry: "Passed on rerun",
  failed: "Failed",
};

function ReviewStatus({ status }: { status: string | undefined }) {
  if (status === "accepted") return <Badge tone="good">Accepted</Badge>;
  if (status === "needs_revision")
    return <Badge tone="warning">Needs revision</Badge>;
  return <Badge>Unscored</Badge>;
}

function DiagnosisDetail({
  item,
  close,
}: {
  item: DiagnosisCase;
  close: () => void;
}) {
  const original = before.get(item.id);
  return (
    <Drawer
      title={item.title}
      label={`${item.id} · ${item.split === "holdout" ? "Held-out" : "Development"}`}
      close={close}
    >
      <p className={styles.rubric}>
        <strong>Question</strong> {item.question}
      </p>
      <p className={styles.rubric}>
        <strong>Expected</strong> {item.expected}
      </p>
      {item.result && (
        <p className={styles.rubric}>
          <strong>Observed</strong> {item.result.observation}
        </p>
      )}
      <div className={styles.detailPair}>
        {[original, item].map((entry, index) => (
          <section key={labels[index]} className={styles.detailPanel}>
            <div className={styles.panelHeading}>
              <h3>
                <i data-series={index} />
                {labels[index]}
              </h3>
              <ReviewStatus status={entry?.review?.status} />
            </div>
            {!entry ? (
              <p>First evaluated in this run.</p>
            ) : (
              <>
                {entry.result && (
                  <>
                    <h4>Policy</h4>
                    <p>
                      {entry.result.assessment.text}{" "}
                      <sup>{entry.result.assessment.references.join(", ")}</sup>
                    </p>
                    {entry.result.unknowns.map((value) => (
                      <p key={value}>{value}</p>
                    ))}
                    <h4>Suggested checks</h4>
                    <ol>
                      {entry.result.next_steps.map((step) => (
                        <li key={step.text}>
                          {step.text} <sup>{step.references.join(", ")}</sup>
                        </li>
                      ))}
                    </ol>
                    <details className={styles.detailDisclosure}>
                      <summary>
                        Cited evidence ({entry.result.sources.length})
                      </summary>
                      {entry.result.sources.map((source) => (
                        <details
                          className={styles.source}
                          key={source.reference}
                        >
                          <summary>
                            {source.reference} · {source.title}
                          </summary>
                          <p className={styles.answer}>{source.excerpt}</p>
                          <Link href={`/${articleHref(source.article_id)}`}>
                            Open article ↗
                          </Link>
                        </details>
                      ))}
                    </details>
                  </>
                )}
                {entry.review && (
                  <details className={styles.detailDisclosure}>
                    <summary>Content review</summary>
                    <p>{entry.review.note}</p>
                  </details>
                )}
                <details className={styles.detailDisclosure}>
                  <summary>Automated checks</summary>
                  <ul>
                    {Object.entries(entry.checks).map(([label, ok]) => (
                      <li key={label}>
                        {label} <Check value={ok} />
                      </li>
                    ))}
                  </ul>
                </details>
              </>
            )}
          </section>
        ))}
      </div>
    </Drawer>
  );
}

export function DiagnosisScorecard() {
  const [selected, setSelected] = useState<DiagnosisCase | null>(null);
  const repeatedBefore = matched.filter(
    ({ original }) => original.review?.status === "needs_revision",
  ).length;
  const repeatedAfter = matched.filter(
    ({ item }) => item.review?.status === "needs_revision",
  ).length;
  const accepted = report.cases.filter(
    (item) => item.review?.status === "accepted",
  ).length;
  const skipped = report.not_run.length;
  const total = report.cases.length + skipped;
  const chart = matched.flatMap(({ original, item }) => {
    if (!original.result || !item.result) return [];
    const first = tokens(original.calls);
    const second = tokens(item.calls);
    return first === null || second === null
      ? []
      : [
          {
            id: item.id,
            label: item.id,
            values: [first, second] as [number, number],
          },
        ];
  });
  const timeoutBefore = timeoutOriginal?.result?.next_steps
    .flatMap((step) => step.text.match(/Absence of such evidence[^.]*\./) ?? [])
    .at(0);
  const timeoutAfter = timeout?.result?.next_steps
    .flatMap(
      (step) => step.text.match(/If they find no matching record[^.]*\./) ?? [],
    )
    .at(0);

  return (
    <>
      <section className={styles.context} aria-label="Diagnosis run">
        <div className={styles.contextTop}>
          <div className={styles.contextLabel}>
            Diagnosis benchmark <span aria-hidden="true">/</span>{" "}
            {recordedDate(report.generated_at)}
          </div>
          <div className={styles.contextBadges}>
            <Badge>{report.cases.length} synthetic cases</Badge>
            <Badge>Development + held-out</Badge>
          </div>
        </div>
        <div className={styles.contextBottom}>
          <span className={styles.diagnosisModel}>{report.model}</span>
          <Badge tone="good">Offline reviewed</Badge>
        </div>
      </section>
      <div className={styles.scorecards}>
        <Metric
          title="Answers needing revision"
          description="Counts cases flagged by offline content review across the same cases in both runs."
        >
          <div className={styles.heroMetric}>
            {repeatedBefore} <span aria-hidden="true">→</span>
            <span className="sr-only">to</span> {repeatedAfter}
          </div>
          <span className={styles.muted}>{matched.length} repeated cases</span>
        </Metric>
        <Metric
          title="Content review"
          description="Offline review checks that the guidance is relevant, cited, and preserves uncertainty about receiver behavior."
        >
          <div className={styles.heroMetric}>
            {accepted}
            <small> / {report.cases.length}</small>
          </div>
          <span className={styles.muted}>Accepted</span>
        </Metric>
        <Metric
          title="Scenario coverage"
          description="Cases selected for the read-only diagnosis benchmark from the full investigation suite."
        >
          <div className={styles.heroMetric}>
            {report.cases.length}
            <small> / {total}</small>
          </div>
          <span className={styles.muted}>{skipped} outside this run</span>
        </Metric>
      </div>
      {timeoutBefore && timeoutAfter && (
        <section className={styles.section} aria-labelledby="timeout-case">
          <div className={styles.sectionHeader}>
            <h2 id="timeout-case">Why the timeout answer changed</h2>
            {timeout && (
              <button
                className={styles.linkButton}
                onClick={() => setSelected(timeout)}
              >
                Open full case ↗
              </button>
            )}
          </div>
          <div className={styles.timeoutGrid}>
            <div>
              <Badge tone="warning">Original</Badge>
              <blockquote>
                “<mark>{timeoutBefore}</mark>”
              </blockquote>
            </div>
            <div>
              <Badge tone="good">Revised</Badge>
              <blockquote>
                “<mark>{timeoutAfter}</mark>”
              </blockquote>
            </div>
          </div>
        </section>
      )}
      <section className={styles.section} aria-labelledby="diagnosis-usage">
        <div className={styles.sectionHeader}>
          <h2 id="diagnosis-usage">Provider usage</h2>
          <PairLabels labels={labels} />
        </div>
        <BarChart
          title="Diagnosis tokens"
          context={`${chart.length} of ${matched.length} matched cases`}
          rows={chart}
          labels={labels}
          format={(value) => number.format(value)}
        />
      </section>
      <section className={styles.section} aria-labelledby="diagnosis-cases">
        <div className={styles.sectionHeader}>
          <h2 id="diagnosis-cases">
            Cases <small>{report.cases.length}</small>
          </h2>
        </div>
        <div className={styles.tableWrap}>
          <table className={styles.matrix}>
            <thead>
              <tr>
                <th scope="col">Scenario</th>
                <th scope="col" className={styles.splitColumn}>
                  Split
                </th>
                <th scope="col">Original review</th>
                <th scope="col">Revised review</th>
              </tr>
            </thead>
            <tbody>
              {report.cases.map((item) => (
                <tr key={item.id}>
                  <th scope="row">
                    <button onClick={() => setSelected(item)}>
                      <code>
                        {item.id}
                        <span className={styles.splitInline}>
                          {" "}
                          ·{" "}
                          {item.split === "holdout"
                            ? "Held-out"
                            : "Development"}
                        </span>
                      </code>
                      <span>{item.title}</span>
                      <span aria-hidden="true">↗</span>
                    </button>
                  </th>
                  <td className={styles.splitColumn}>
                    {item.split === "holdout" ? "Held-out" : "Development"}
                  </td>
                  <td>
                    {before.has(item.id) ? (
                      <ReviewStatus
                        status={before.get(item.id)?.review?.status}
                      />
                    ) : (
                      <Badge>First run</Badge>
                    )}
                  </td>
                  <td>
                    <ReviewStatus status={item.review?.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <RunDetails
        items={[
          ["Revised run", report.run_id],
          ["Original run", baseline.run_id],
          [
            "Source revision",
            `${report.base_commit}${report.worktree_dirty ? " · local changes" : ""}`,
          ],
          ["Code and fixture fingerprint", report.code_fingerprint],
          ["Corpus fingerprint", report.corpus_fingerprint],
          ["Embedding index", report.index_fingerprint ?? "Bypassed"],
        ]}
      >
        <details className={styles.detailDisclosure}>
          <summary>Release checks</summary>
          <ul className={styles.releaseChecks}>
            {report.suites.map((suite) => (
              <li key={suite.name}>
                <strong>{suite.name}</strong>{" "}
                <Badge tone={suite.status === "passed" ? "good" : "warning"}>
                  {statuses[suite.status] ?? suite.status}
                </Badge>
                <p>{suite.detail}</p>
              </li>
            ))}
          </ul>
        </details>
        <details className={styles.detailDisclosure}>
          <summary>Scenarios outside this run ({skipped})</summary>
          <ul className={styles.omitted}>
            {report.not_run.map((item) => (
              <li key={item.id}>
                <code>{item.id}</code> {item.category.replaceAll("_", " ")}
              </li>
            ))}
          </ul>
        </details>
      </RunDetails>
      {selected && (
        <DiagnosisDetail item={selected} close={() => setSelected(null)} />
      )}
    </>
  );
}
