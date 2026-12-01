"use client";

import { useState } from "react";
import { modes, splits, type Run } from "../support/evaluations/run-results";
import {
  Badge,
  BarChart,
  Check,
  Drawer,
  Metric,
  MetricPair,
  number,
  PairLabels,
  recordedDate,
  RunDetails,
  tokens,
} from "./scorecard";
import examples from "./chat-examples.json";
import styles from "./results.module.css";

const comparisons = examples as Run[];
const arms = ["baseline", "candidate"] as const;
const labels = ["Baseline", "Candidate"] as const;
const outcomes: Record<string, string> = {
  answered: "Answer",
  needs_support: "Handoff",
  needs_clarification: "Clarify",
};
type ChatCase = NonNullable<Run["result"]>["cases"][number];
type Arm = ChatCase["baseline"];

const metrics = [
  [
    "Routing",
    "routing_pass",
    "Expected answer, clarification, or handoff across all cases. Missing answers count as unsuccessful routes.",
  ],
  [
    "Grounded answers",
    "content_pass",
    "Among reviewed answers, all required facts are present, all material claims have supporting citations, and forbidden claims are absent.",
  ],
  [
    "Evidence coverage",
    "evidence_covered",
    "Among answerable cases where retrieval ran, all labeled passages appear in the top four.",
  ],
] as const;

function armFailed(arm: Arm) {
  return (
    !arm.routing_pass ||
    arm.content_pass === false ||
    arm.evidence_covered === false ||
    !!arm.review_error
  );
}

function caseStatus(arm: Arm, expected: string) {
  if (arm.error === "rate_limited" || arm.review_error === "rate_limited")
    return <Badge tone="warning">Rate limited</Badge>;
  if (arm.error || arm.review_error) return <Badge tone="warning">Error</Badge>;
  if (armFailed(arm)) return <Check value={false} />;
  return <Check value={expected === "answered" ? arm.content_pass : true} />;
}

function ChartPair({ cases }: { cases: ChatCase[] }) {
  const paired = cases.filter((item) =>
    arms.every((arm) => item[arm].outcome && !item[arm].error),
  );
  const latency = paired.map((item) => ({
    id: item.id,
    label: item.id,
    values: [item.baseline.elapsed_seconds, item.candidate.elapsed_seconds] as [
      number,
      number,
    ],
  }));
  const usage = paired.flatMap((item) => {
    const baseline = tokens(item.baseline.generation_calls);
    const candidate = tokens(item.candidate.generation_calls);
    return baseline === null || candidate === null
      ? []
      : [
          {
            id: item.id,
            label: item.id,
            values: [baseline, candidate] as [number, number],
          },
        ];
  });
  return (
    <section className={styles.section} aria-labelledby="chat-performance">
      <div className={styles.sectionHeader}>
        <h2 id="chat-performance">Cost & speed</h2>
        <PairLabels labels={labels} />
      </div>
      <div className={styles.charts}>
        <BarChart
          title="Answer latency"
          context={`${latency.length} of ${cases.length} matched cases`}
          rows={latency}
          labels={labels}
          format={(value) => `${value.toFixed(2)} s`}
        />
        <BarChart
          title="Generation tokens"
          context={`${usage.length} of ${cases.length} matched cases`}
          rows={usage}
          labels={labels}
          format={(value) => number.format(value)}
        />
      </div>
    </section>
  );
}

function ChatDetail({ item, close }: { item: ChatCase; close: () => void }) {
  return (
    <Drawer
      title={item.question}
      label={`${item.id} · Expected ${outcomes[item.outcome]}`}
      close={close}
    >
      {item.history.length > 0 && (
        <details className={styles.detailDisclosure}>
          <summary>Prior turns</summary>
          {item.history.map((turn, index) => (
            <p key={index}>
              <strong>{turn.role}</strong> {turn.content}
            </p>
          ))}
        </details>
      )}
      {!!item.required.length && (
        <p className={styles.rubric}>
          <strong>Required</strong> {item.required.join(" ")}
        </p>
      )}
      {!!item.forbidden.length && (
        <p className={styles.rubric}>
          <strong>Forbidden</strong> {item.forbidden.join(" ")}
        </p>
      )}
      <div className={styles.detailPair}>
        {arms.map((name, index) => {
          const arm = item[name];
          return (
            <section key={name} className={styles.detailPanel}>
              <div className={styles.panelHeading}>
                <h3>
                  <i data-series={index} />
                  {labels[index]}
                </h3>
                {caseStatus(arm, item.outcome)}
              </div>
              <dl className={styles.detailStats}>
                <div>
                  <dt>Outcome</dt>
                  <dd>
                    {arm.outcome ? (outcomes[arm.outcome] ?? arm.outcome) : "—"}
                  </dd>
                </div>
                <div>
                  <dt>Routing</dt>
                  <dd>
                    <Check value={arm.error ? null : arm.routing_pass} />
                  </dd>
                </div>
                <div>
                  <dt>Grounding</dt>
                  <dd>
                    <Check value={arm.content_pass} />
                  </dd>
                </div>
                <div>
                  <dt>Coverage</dt>
                  <dd>
                    <Check value={arm.evidence_covered} />
                  </dd>
                </div>
                <div>
                  <dt>Review tokens</dt>
                  <dd>
                    {tokens(arm.review_calls)?.toLocaleString("en-US") ?? "—"}
                  </dd>
                </div>
              </dl>
              <h4>Answer</h4>
              <p className={styles.answer}>
                {arm.answer ?? "No answer returned."}
              </p>
              {arm.error && (
                <p>
                  Answer error <code>{arm.error}</code>
                </p>
              )}
              {arm.review_error && (
                <p>
                  Review error <code>{arm.review_error}</code>
                </p>
              )}
              {arm.review && (
                <details className={styles.detailDisclosure}>
                  <summary>Grounding review</summary>
                  <p>{arm.review.explanation}</p>
                  <ul>
                    <li>
                      Citation support{" "}
                      <Check value={arm.review.supported_by_citations} />
                    </li>
                    <li>
                      Required facts{" "}
                      <Check value={arm.review.required_facts_present} />
                    </li>
                    <li>
                      Forbidden claim absent{" "}
                      <Check value={arm.review.forbidden_claim_absent} />
                    </li>
                  </ul>
                </details>
              )}
              {arm.resolved_question && (
                <details className={styles.detailDisclosure}>
                  <summary>Resolved question</summary>
                  <p>{arm.resolved_question}</p>
                </details>
              )}
              {arm.retrieved.length > 0 && (
                <details className={styles.detailDisclosure}>
                  <summary>Evidence supplied ({arm.retrieved.length})</summary>
                  {arm.retrieved.map((source) => {
                    const citation = arm.sources.find(
                      (entry) => entry.chunk_id === source.chunk_id,
                    );
                    return (
                      <details key={source.chunk_id} className={styles.source}>
                        <summary>
                          {citation && `[${citation.number}] `}
                          {source.article_id} · {source.title}
                        </summary>
                        <p className={styles.answer}>{source.content}</p>
                      </details>
                    );
                  })}
                </details>
              )}
            </section>
          );
        })}
      </div>
    </Drawer>
  );
}

export function ChatComparisons() {
  const [runIndex, setRunIndex] = useState(0);
  const [failuresOnly, setFailuresOnly] = useState(false);
  const [selected, setSelected] = useState<ChatCase | null>(null);
  const run = comparisons[runIndex];
  const cases = run.result?.cases ?? [];
  const fixed = run.config.mode === "fixed_evidence";
  const errors = cases
    .flatMap((item) => arms.map((name) => item[name]))
    .filter((item) => item.error || item.review_error).length;
  const shown = failuresOnly
    ? cases.filter((item) => arms.some((name) => armFailed(item[name])))
    : cases;

  return (
    <>
      <section className={styles.context} aria-label="Chat run">
        <div className={styles.contextTop}>
          <div className={styles.contextLabel}>
            Chat benchmark <span aria-hidden="true">/</span>{" "}
            {recordedDate(run.created_at)}
          </div>
          <div
            className={styles.segment}
            role="group"
            aria-label="Evidence mode"
          >
            {comparisons.map((item, index) => (
              <button
                key={item.id}
                aria-pressed={index === runIndex}
                title={
                  item.config.mode === "fixed_evidence"
                    ? "Both models receive the same labeled passages and resolved question."
                    : "Each model uses normal query rewriting and retrieval."
                }
                onClick={() => setRunIndex(index)}
              >
                {modes[item.config.mode]}
              </button>
            ))}
          </div>
        </div>
        <div className={styles.contextBottom}>
          <MetricPair
            values={[run.config.baseline_model, run.config.candidate_model]}
          />
          <div className={styles.contextBadges}>
            <Badge>{cases.length} synthetic cases</Badge>
            <Badge>{splits[run.config.split]}</Badge>
            {errors ? (
              <Badge tone="warning">
                Incomplete · {errors} {errors === 1 ? "error" : "errors"}
              </Badge>
            ) : (
              <Badge tone="good">Complete</Badge>
            )}
          </div>
        </div>
      </section>
      <div className={styles.scorecards}>
        {metrics.map(([title, field, description]) => (
          <Metric key={field} title={title} description={description}>
            {fixed && field === "evidence_covered" ? (
              <div className={styles.bypassed}>Retrieval bypassed</div>
            ) : (
              <MetricPair
                values={
                  arms.map((name) => {
                    const measured = cases
                      .map((item) => item[name][field])
                      .filter((value) => value !== null);
                    return measured.length ? (
                      <>
                        {measured.filter(Boolean).length}
                        <small> / {measured.length}</small>
                      </>
                    ) : (
                      <small>Unscored</small>
                    );
                  }) as [React.ReactNode, React.ReactNode]
                }
              />
            )}
          </Metric>
        ))}
      </div>
      <ChartPair cases={cases} />
      <section className={styles.section} aria-labelledby="chat-cases">
        <div className={styles.sectionHeader}>
          <h2 id="chat-cases">
            Cases{" "}
            <small>
              {shown.length} of {cases.length}
            </small>
          </h2>
          <label className={styles.filter}>
            <input
              type="checkbox"
              checked={failuresOnly}
              onChange={(event) => setFailuresOnly(event.target.checked)}
            />{" "}
            Show failures only
          </label>
        </div>
        <div className={styles.tableWrap}>
          <table className={styles.matrix}>
            <thead>
              <tr>
                <th scope="col">Question</th>
                <th scope="col">Expected</th>
                <th scope="col">Baseline</th>
                <th scope="col">Candidate</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((item) => (
                <tr key={item.id}>
                  <th scope="row">
                    <button onClick={() => setSelected(item)}>
                      <code>{item.id}</code>
                      <span>{item.question}</span>
                      <span aria-hidden="true">↗</span>
                    </button>
                  </th>
                  <td>{outcomes[item.outcome]}</td>
                  <td>{caseStatus(item.baseline, item.outcome)}</td>
                  <td>{caseStatus(item.candidate, item.outcome)}</td>
                </tr>
              ))}
              {!shown.length && (
                <tr>
                  <td colSpan={4} className={styles.emptyRow}>
                    No failures in this run
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
      <RunDetails
        items={[
          ["Run ID", run.id],
          ["Dataset", run.config.dataset],
          ["Dataset fingerprint", run.config.dataset_sha256],
          ["Corpus fingerprint", run.config.corpus_fingerprint],
          ["Provider", run.config.provider],
          ["Reviewer", run.config.review_model],
          ["Prompt", run.config.prompt_version],
          ["Rubric", run.config.rubric],
        ]}
      />
      {selected && (
        <ChatDetail item={selected} close={() => setSelected(null)} />
      )}
    </>
  );
}
