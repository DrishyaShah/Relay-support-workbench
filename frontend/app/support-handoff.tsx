"use client";

import { useEffect, useRef, useState } from "react";
import type { Message } from "./conversation-panel";

export function SupportHandoff({
  messages,
  focusId,
  submitting,
  error,
  onCancel,
  onSubmit,
}: {
  messages: Message[];
  focusId: string;
  submitting: boolean;
  error: string;
  onCancel: () => void;
  onSubmit: (answerIds: string[], description: string) => void;
}) {
  const [description, setDescription] = useState("");
  const [extra, setExtra] = useState<string[]>([]);
  const [includeAllFrom, setIncludeAllFrom] = useState<Message[] | null>(null);
  const fullChat = includeAllFrom === messages;
  const notes = useRef<HTMLTextAreaElement>(null);
  useEffect(() => notes.current?.focus(), []);

  const pairs = messages.flatMap((answer, index) => {
    const question = messages[index - 1];
    return answer.role === "assistant" && question?.role === "user"
      ? [{ question, answer }]
      : [];
  });
  const focusIndex = pairs.findIndex(({ answer }) => answer.id === focusId);
  const earlier = pairs.slice(0, Math.max(focusIndex, 0));
  const selected = pairs.filter(
    ({ answer }) =>
      fullChat || answer.id === focusId || extra.includes(answer.id),
  );

  return (
    <div className="assistant-scroll support-handoff">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit(
            selected.map(({ answer }) => answer.id),
            description,
          );
        }}
      >
        <h2>Get help from support</h2>
        <label htmlFor="support-description">
          What do you still need help with? (optional)
        </label>
        <textarea
          id="support-description"
          ref={notes}
          rows={3}
          maxLength={2000}
          value={description}
          disabled={submitting}
          onChange={(event) => setDescription(event.target.value)}
        />
        <fieldset disabled={submitting}>
          <legend>Include conversation context</legend>
          <label>
            <input
              type="checkbox"
              checked={fullChat}
              onChange={(event) =>
                setIncludeAllFrom(event.target.checked ? messages : null)
              }
            />
            Include entire chat
          </label>
          {!fullChat && earlier.length > 0 && (
            <details className="handoff-earlier">
              <summary>Add earlier turns</summary>
              {earlier.map(({ question, answer }) => (
                <label key={answer.id}>
                  <input
                    type="checkbox"
                    checked={extra.includes(answer.id)}
                    onChange={(event) => {
                      const checked = event.target.checked;
                      setExtra((ids) =>
                        checked
                          ? [...ids, answer.id]
                          : ids.filter((id) => id !== answer.id),
                      );
                    }}
                  />
                  {question.content}
                </label>
              ))}
            </details>
          )}
        </fieldset>
        <h3>Preview for support</h3>
        <div className="handoff-preview">
          {description.trim() && (
            <p className="handoff-description">{description.trim()}</p>
          )}
          {selected.map(({ question, answer }) => (
            <article key={answer.id}>
              <strong>
                {answer.id === focusId
                  ? "Question you need help with"
                  : "Question"}
              </strong>
              <p>{question.content}</p>
              <strong>Relay</strong>
              <p>{answer.content}</p>
              {answer.helpful != null && (
                <p>Feedback: {answer.helpful ? "Helpful" : "Not helpful"}</p>
              )}
              {!!answer.run?.result?.sources.length && (
                <details>
                  <summary>
                    Sources · {answer.run.result.sources.length}
                  </summary>
                  {answer.run.result.sources.map((source) => (
                    <div key={source.number}>
                      <p>
                        [{source.number}] {source.title}
                      </p>
                      <blockquote>{source.excerpt}</blockquote>
                    </div>
                  ))}
                </details>
              )}
            </article>
          ))}
        </div>
        {error && <p role="alert">{error}</p>}
        <p className="handoff-retention">
          Deleting this chat also removes its support case.
        </p>
        <div className="chat-share-actions">
          <button type="submit" disabled={submitting || focusIndex < 0}>
            {submitting ? "Sending…" : "Send to support"}
          </button>
          <button type="button" onClick={onCancel} disabled={submitting}>
            Cancel
          </button>
        </div>
      </form>
    </div>
  );
}
