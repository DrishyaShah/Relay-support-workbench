import styles from "./lab.module.css";

export type Mode = "fixed_evidence" | "full_pipeline";
export type Split = "development" | "holdout";
type Source = { chunk_id: string; article_id: string; title: string };
type Attempt = { attempts: number; total_tokens?: number };
type Arm = {
  outcome: string | null;
  routing_pass: boolean;
  evidence_covered: boolean | null;
  content_pass: boolean | null;
  elapsed_seconds: number;
  generation_calls: Attempt[];
  review_calls: Attempt[];
  answer: string | null;
  retrieved: (Source & { content: string })[];
  sources: (Source & { number: number; excerpt: string })[];
  review: {
    supported_by_citations: boolean;
    required_facts_present: boolean;
    forbidden_claim_absent: boolean;
    explanation: string;
  } | null;
  review_error: string | null;
  error: string | null;
  resolved_question: string | null;
};
type Case = {
  id: string;
  question: string;
  outcome: string;
  history: { role: string; content: string }[];
  required: string[];
  forbidden: string[];
  baseline: Arm;
  candidate: Arm;
};
export type RunSummary = {
  id: string;
  status: "running" | "complete" | "failed";
  created_at: string;
  config: {
    dataset: string;
    dataset_sha256: string;
    corpus_fingerprint: string;
    split: Split;
    mode: Mode;
    provider: string;
    baseline_model: string;
    candidate_model: string;
    review_model: string;
    rubric: string;
    prompt_version: string;
  };
};
export type Run = RunSummary & {
  result: { cases: Case[] } | null;
  error_code: string | null;
};

export const modes: Record<Mode, string> = {
  fixed_evidence: "Fixed evidence",
  full_pipeline: "Full pipeline",
};
export const splits: Record<Split, string> = {
  development: "Development",
  holdout: "Held-out",
};
const outcomes: Record<string, string> = {
  answered: "Answer",
  needs_support: "Handoff",
  needs_clarification: "Clarify",
};

function tokenLabel(calls: Attempt[]) {
  if (!calls.length) return "—";
  const tokens = calls.map((call) => call.total_tokens);
  return tokens.every((count) => typeof count === "number")
    ? tokens.reduce((total, count) => total + count, 0).toLocaleString("en-US")
    : "Incomplete";
}

function Check({ value }: { value: boolean | null }) {
  return (
    <span data-check={value == null ? "unscored" : value ? "pass" : "fail"}>
      {value == null ? "Unscored" : value ? "Pass" : "Fail"}
    </span>
  );
}

function ArmDetail({ arm, name }: { arm: Arm; name: string }) {
  return (
    <div className={styles.arm}>
      <h4>{name}</h4>
      <dl className={styles.checks}>
        <div>
          <dt>Outcome</dt>
          <dd>{arm.outcome ? (outcomes[arm.outcome] ?? arm.outcome) : "—"}</dd>
        </div>
        <div>
          <dt>Routing</dt>
          <dd>
            <Check value={arm.routing_pass} />
          </dd>
        </div>
        <div>
          <dt>Evidence coverage@4</dt>
          <dd>
            <Check value={arm.evidence_covered} />
          </dd>
        </div>
        <div>
          <dt>Grounded answer</dt>
          <dd>
            <Check value={arm.content_pass} />
          </dd>
        </div>
        <div>
          <dt>Answer latency</dt>
          <dd>{arm.elapsed_seconds.toFixed(2)} s</dd>
        </div>
        <div>
          <dt>Generation tokens</dt>
          <dd>{tokenLabel(arm.generation_calls)}</dd>
        </div>
        <div>
          <dt>Review tokens</dt>
          <dd>{tokenLabel(arm.review_calls)}</dd>
        </div>
      </dl>
      {arm.resolved_question && (
        <p>
          <strong>Search query</strong> {arm.resolved_question}
        </p>
      )}
      <p className={styles.answer}>{arm.answer ?? "No answer returned."}</p>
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
        <section aria-label="Content review">
          <p>
            <strong>Review</strong> {arm.review.explanation}
          </p>
          <ul>
            <li>
              Claims supported by citations{" "}
              <Check value={arm.review.supported_by_citations} />
            </li>
            <li>
              Required facts present{" "}
              <Check value={arm.review.required_facts_present} />
            </li>
            <li>
              Forbidden claim absent{" "}
              <Check value={arm.review.forbidden_claim_absent} />
            </li>
          </ul>
        </section>
      )}
      {arm.retrieved.length > 0 && (
        <details>
          <summary>Evidence supplied ({arm.retrieved.length})</summary>
          {arm.retrieved.map((source) => {
            const citation = arm.sources.find(
              (item) => item.chunk_id === source.chunk_id,
            );
            return (
              <details key={source.chunk_id} className={styles.passage}>
                <summary>
                  {source.article_id} · {source.title}
                  {citation && ` [${citation.number}]`}
                </summary>
                <p className={styles.answer}>{source.content}</p>
              </details>
            );
          })}
        </details>
      )}
    </div>
  );
}

export function RunResults({
  run,
  failuresOnly = false,
}: {
  run: Run;
  failuresOnly?: boolean;
}) {
  const cases = run.result?.cases ?? [];
  const operationalErrors = cases
    .flatMap((item) => [item.baseline, item.candidate])
    .filter((arm) => arm.error || arm.review_error).length;
  const shown = failuresOnly
    ? cases.filter((item) =>
        [item.baseline, item.candidate].some(
          (arm) =>
            !arm.routing_pass ||
            arm.content_pass === false ||
            arm.evidence_covered === false ||
            arm.review_error,
        ),
      )
    : cases;
  return (
    <section className={styles.card} aria-labelledby="run-heading">
      <h2 id="run-heading">Run results</h2>
      <p className={styles.muted}>
        {modes[run.config.mode]} · {splits[run.config.split]} ·{" "}
        <code>{run.config.dataset}</code>
      </p>
      <dl className={styles.checks}>
        <div>
          <dt>Baseline</dt>
          <dd>{run.config.baseline_model}</dd>
        </div>
        <div>
          <dt>Candidate</dt>
          <dd>{run.config.candidate_model}</dd>
        </div>
        <div>
          <dt>Reviewer</dt>
          <dd>{run.config.review_model}</dd>
        </div>
      </dl>
      {run.status === "running" && (
        <p role="status">
          Running both configurations. You can leave and reopen this run.
        </p>
      )}
      {run.status === "failed" && (
        <p role="alert">
          Run stopped. <code>{run.error_code}</code>
        </p>
      )}
      {operationalErrors > 0 && (
        <p className={styles.error}>
          {operationalErrors} of {cases.length * 2} case results had an answer
          or review error. Open those cases to see which checks could run.
        </p>
      )}
      {cases.length > 0 && (
        <>
          <table className={styles.summary}>
            <thead>
              <tr>
                <th scope="col">Metric</th>
                <th scope="col">Baseline</th>
                <th scope="col">Candidate</th>
              </tr>
            </thead>
            <tbody>
              {(
                [
                  ["Routing", "routing_pass"],
                  ["Evidence coverage@4", "evidence_covered"],
                  ["Grounded answer", "content_pass"],
                ] as const
              ).map(([label, field]) => (
                <tr key={field}>
                  <th scope="row">{label}</th>
                  {(["baseline", "candidate"] as const).map((arm) => {
                    const checks = cases
                      .map((item) => item[arm][field])
                      .filter((value) => value != null);
                    return (
                      <td key={arm}>
                        {checks.length
                          ? `${checks.filter(Boolean).length} / ${checks.length}`
                          : "Unscored"}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          <p className={styles.muted}>
            Routing compares the observed and expected outcomes across all
            cases, counting missing answers as failures. Coverage checks whether
            the top four results contain the labeled passages for answerable
            cases with available retrieval. Grounding counts reviewed answers
            that pass all three content checks. Skipped reviews and retrieval
            failures are visible on each case.
          </p>
        </>
      )}
      {failuresOnly && !shown.length && (
        <p>No failures or review errors in this run.</p>
      )}
      {shown.map((item) => (
        <details className={styles.case} key={item.id}>
          <summary>
            <strong>{item.question}</strong>{" "}
            <span>
              {item.id} · Expect {outcomes[item.outcome]}
            </span>
          </summary>
          {item.history.length > 0 && (
            <details className={styles.passage}>
              <summary>Prior turns</summary>
              {item.history.map((turn, index) => (
                <p key={index}>
                  <strong>{turn.role}</strong> {turn.content}
                </p>
              ))}
            </details>
          )}
          {item.required.length > 0 && (
            <p>
              <strong>Required</strong> {item.required.join(" ")}
            </p>
          )}
          {item.forbidden.length > 0 && (
            <p>
              <strong>Forbidden</strong> {item.forbidden.join(" ")}
            </p>
          )}
          <div className={styles.pair}>
            <ArmDetail arm={item.baseline} name="Baseline" />
            <ArmDetail arm={item.candidate} name="Candidate" />
          </div>
        </details>
      ))}
      <details className={styles.passage}>
        <summary>Run configuration</summary>
        <dl className={styles.checks}>
          <div>
            <dt>Run ID</dt>
            <dd>
              <code>{run.id}</code>
            </dd>
          </div>
          <div>
            <dt>Dataset fingerprint</dt>
            <dd>
              <code>{run.config.dataset_sha256}</code>
            </dd>
          </div>
          <div>
            <dt>Corpus fingerprint</dt>
            <dd>
              <code>{run.config.corpus_fingerprint}</code>
            </dd>
          </div>
          <div>
            <dt>Answer prompt</dt>
            <dd>
              <code>{run.config.prompt_version}</code>
            </dd>
          </div>
          <div>
            <dt>Scoring rubric</dt>
            <dd>
              <code>{run.config.rubric}</code>
            </dd>
          </div>
        </dl>
      </details>
    </section>
  );
}
