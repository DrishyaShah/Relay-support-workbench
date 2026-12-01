import assert from "node:assert/strict";
import { test } from "node:test";
import React, { act, createElement as h } from "react";
import { JSDOM } from "jsdom";
import { ConversationPanel } from "../app/conversation-panel.tsx";

import { SupportHandoff } from "../app/support-handoff.tsx";

const dom = new JSDOM('<div id="root"></div>', { url: "http://relay.local/" });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.sessionStorage = dom.window.sessionStorage;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
dom.window.HTMLElement.prototype.scrollTo = function () {};
let frame = 0;
const frames = new Map();
globalThis.requestAnimationFrame = (callback) => {
  frames.set(++frame, callback);
  return frame;
};
globalThis.cancelAnimationFrame = (id) => frames.delete(id);
const { createRoot } = await import("react-dom/client");
const json = (body) =>
  new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
const settle = async () => {
  await act(async () => new Promise((resolve) => setTimeout(resolve, 0)));
};
function input(node, value) {
  Object.getOwnPropertyDescriptor(
    window.HTMLTextAreaElement.prototype,
    "value",
  ).set.call(node, value);
  node.dispatchEvent(new window.Event("input", { bubbles: true }));
}

test("Enter clears the composer immediately; persisted turns reopen, accept feedback, share, and delete", async () => {
  sessionStorage.clear();
  let root = createRoot(document.getElementById("root"));
  let resolveTurn;
  let view = {
    id: "conversation-1",
    title: "Routine overlap?",
    support_preview_version: "version-1",
    messages: [],
    active_run_id: null,
  };
  let listed = false;
  const calls = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    const path = String(url);
    calls.push([path, init.method, init.body]);
    if (path === "/api/session") return json({ retention_days: 30 });
    if (path === "/api/conversations" && init.method === "POST") {
      listed = true;
      return json(view);
    }
    if (path === "/api/conversations")
      return json(listed ? [{ id: view.id, title: view.title }] : []);
    if (path.endsWith("/share")) {
      view.support_case_id = "case-1";
      return json({ case_id: view.support_case_id });
    }
    if (path.endsWith("/feedback")) {
      view.messages[1].helpful = JSON.parse(init.body).helpful;
      return json({ helpful: true });
    }
    if (path.endsWith("/messages"))
      return new Promise((resolve) => {
        resolveTurn = () => {
          const body = JSON.parse(init.body);
          view = {
            ...view,
            messages: [
              {
                id: "user-1",
                role: "user",
                content: body.question,
                status: "complete",
                client_request_id: body.client_request_id,
                run: null,
              },
              {
                id: "assistant-1",
                role: "assistant",
                content: "24 hours. [1]",
                status: "complete",
                helpful: null,
                run: {
                  id: "run-1",
                  provider: "groq",
                  model: "test",
                  result: {
                    outcome: "answered",
                    answer: "24 hours. [1]",
                    sources: [
                      {
                        number: 1,
                        article_id: "RL-06",
                        title: "Rotation",
                        revision: 2,
                        excerpt: "24-hour overlap",
                        chunk_id: "hash",
                      },
                    ],
                    review: "accepted",
                    request_id: "run-1",
                  },
                },
              },
            ],
          };
          resolve(json(view));
        };
      });
    if (init.method === "DELETE") {
      listed = false;
      return new Response(null, { status: 204 });
    }
    return json(view);
  };
  const openSources = [];
  const props = {
    enabled: true,
    articleCount: 14,
    openSource: (source) => openSources.push(source),
  };
  try {
    await act(async () => root.render(h(ConversationPanel, props)));
    await settle();
    let textarea = document.querySelector("textarea");
    await act(async () => input(textarea, "Routine overlap?"));
    assert.equal(textarea.value, "Routine overlap?");
    await act(async () =>
      root.render(h(ConversationPanel, { ...props, fullscreen: true })),
    );
    assert.equal(document.querySelector("textarea").value, "Routine overlap?");
    assert.equal(
      document.querySelector(".chat-workspace").dataset.fullscreen,
      "true",
    );
    assert.equal(document.querySelector("select"), null);
    await act(async () => root.render(h(ConversationPanel, props)));
    await act(async () =>
      textarea.dispatchEvent(
        new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
      ),
    );
    await settle();
    assert.equal(textarea.value, "");
    assert.ok(document.body.textContent.includes("Routine overlap?"));
    assert.equal(
      calls.filter(([path]) => path.endsWith("/messages")).length,
      1,
    );
    await act(async () => resolveTurn());
    await settle();
    assert.equal(document.querySelectorAll(".conversation-turn").length, 2);
    await act(async () => document.querySelector(".citation").click());
    assert.equal(openSources[0].article_id, "RL-06");
    await act(async () =>
      [...document.querySelectorAll("button")]
        .find((button) => button.textContent === "Yes")
        .click(),
    );
    await settle();
    assert.equal(
      [...document.querySelectorAll("button")]
        .find((button) => button.textContent === "Yes")
        .getAttribute("aria-pressed"),
      "true",
    );
    await act(async () => document.querySelector(".handoff-trigger").click());
    assert.ok(
      document
        .querySelector(".handoff-preview")
        .textContent.includes("24 hours."),
    );
    assert.equal(calls.filter(([path]) => path.endsWith("/share")).length, 0);
    await act(async () =>
      input(
        document.querySelector("#support-description"),
        "Still seeing failures.",
      ),
    );
    await act(async () =>
      [...document.querySelectorAll("button")]
        .find((button) => button.textContent === "Send to support")
        .click(),
    );
    await settle();
    const shareCall = calls.find(([path]) => path.endsWith("/share"));
    assert.equal(shareCall[1], "POST");
    assert.deepEqual(JSON.parse(shareCall[2]), {
      preview_version: "version-1",
      focus_message_id: "assistant-1",
      answer_ids: ["assistant-1"],
      description: "Still seeing failures.",
    });
    assert.ok(
      document
        .querySelector(".chat-case-reference")
        .textContent.includes("case-1"),
    );
    await act(async () => root.unmount());
    root = createRoot(document.getElementById("root"));
    await act(async () => root.render(h(ConversationPanel, props)));
    await settle();
    assert.equal(document.querySelectorAll(".conversation-turn").length, 2);
    assert.ok(document.body.textContent.includes("24 hours."));
    assert.ok(
      document
        .querySelector(".chat-case-reference")
        .textContent.includes("case-1"),
    );
    assert.equal(
      calls.filter(([path]) => path.endsWith("/messages")).length,
      1,
    );
    await act(async () =>
      document.querySelector('[aria-label="Conversation options"]').click(),
    );
    await act(async () =>
      [...document.querySelectorAll("button")]
        .find((button) => button.textContent === "Delete")
        .click(),
    );
    await act(async () =>
      [...document.querySelectorAll("button")]
        .find((button) => button.textContent === "Delete conversation")
        .click(),
    );
    await settle();
    assert.equal(document.querySelectorAll(".conversation-turn").length, 0);
  } finally {
    await act(async () => root.unmount());
    globalThis.fetch = originalFetch;
  }
});

test("a stale-tab rejection restores the draft and loads the latest parent message", async () => {
  sessionStorage.setItem("relay.selectedConversation", "existing-chat");
  const root = createRoot(document.getElementById("root"));
  const originalFetch = globalThis.fetch;
  let changed = false;
  const view = () => ({
    id: "existing-chat",
    title: "Existing",
    active_run_id: null,
    messages: changed
      ? [
          {
            id: "remote-user",
            role: "user",
            status: "complete",
            content: "A question from another tab",
            run: null,
          },
          {
            id: "remote-answer",
            role: "assistant",
            status: "complete",
            content: "An answer from another tab",
            helpful: null,
            run: {
              id: "remote-run",
              provider: "test",
              model: "test",
              result: {
                outcome: "needs_support",
                review: "not_run",
                sources: [],
                answer: "An answer from another tab",
                request_id: "remote-run",
              },
            },
          },
        ]
      : [],
  });
  globalThis.fetch = async (url, init = {}) => {
    const path = String(url);
    if (path === "/api/session") return json({ retention_days: 30 });
    if (path === "/api/conversations")
      return json([{ id: "existing-chat", title: "Existing" }]);
    if (path.endsWith("/messages")) {
      changed = true;
      return new Response(
        JSON.stringify({
          detail: {
            code: "conversation_changed",
            message: "Changed in another tab. Review the latest messages.",
          },
        }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      );
    }
    return json(view());
  };
  try {
    await act(async () =>
      root.render(
        h(ConversationPanel, {
          enabled: true,
          articleCount: 14,
          openSource: () => {},
        }),
      ),
    );
    await settle();
    const textarea = document.querySelector("textarea");
    await act(async () => input(textarea, "What about emergency revocation?"));
    await act(async () =>
      textarea.dispatchEvent(
        new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
      ),
    );
    await settle();
    assert.equal(textarea.value, "What about emergency revocation?");
    assert.ok(
      document.body.textContent.includes("A question from another tab"),
    );
    assert.ok(
      ![...document.querySelectorAll("button")].some(
        (button) => button.textContent === "Retry submission",
      ),
    );
  } finally {
    await act(async () => root.unmount());
    globalThis.fetch = originalFetch;
  }
});

test("a greeting renders as a normal reply without an evidence-failure notice", async () => {
  sessionStorage.setItem("relay.selectedConversation", "social-chat");
  const root = createRoot(document.getElementById("root"));
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url) => {
    const path = String(url);
    if (path === "/api/session") return json({ retention_days: 30 });
    if (path === "/api/conversations")
      return json([{ id: "social-chat", title: "Hi!" }]);
    return json({
      id: "social-chat",
      title: "Hi!",
      active_run_id: null,
      messages: [
        {
          id: "hello-user",
          role: "user",
          content: "Hi!",
          status: "complete",
          run: null,
        },
        {
          id: "hello-assistant",
          role: "assistant",
          content: "Hi! What would you like to understand about Relay?",
          status: "complete",
          helpful: null,
          run: {
            id: "local-run",
            provider: "groq",
            model: "test",
            result: {
              outcome: "conversational",
              answer: "Hi! What would you like to understand about Relay?",
              sources: [],
              review: "not_applicable",
              request_id: "local-run",
            },
          },
        },
      ],
    });
  };
  try {
    await act(async () =>
      root.render(
        h(ConversationPanel, {
          enabled: true,
          articleCount: 14,
          openSource: () => {},
        }),
      ),
    );
    await settle();
    assert.ok(
      document.body.textContent.includes(
        "What would you like to understand about Relay?",
      ),
    );
    assert.equal(document.querySelector(".abstention-note"), null);
    assert.equal(document.querySelector(".review-badge"), null);
    assert.equal(document.querySelector(".message-feedback"), null);
    assert.equal(document.querySelector(".run-details"), null);
  } finally {
    await act(async () => root.unmount());
    globalThis.fetch = originalFetch;
  }
});

test("an answer displays without evaluation content or background evaluation requests", async () => {
  sessionStorage.setItem("relay.selectedConversation", "review-chat");
  const root = createRoot(document.getElementById("root"));
  const originalFetch = globalThis.fetch;
  const quality = {
    assessment: "needs_improvement",
    explanation: "Explain the retry exception.",
  };
  const evaluation = {
    id: "evaluation-1",
    answer_run_id: "run-review",
    status: "complete",
    provider: "test",
    model: "judge",
    evaluator_version: "v1",
    result: {
      factual_support: "unsupported",
      findings: [
        {
          claim: "All failures retry.",
          cited_sources: [1],
          support: "unsupported",
          explanation: "401 requires attention.",
        },
      ],
      relevance: quality,
      clarity: quality,
      completeness: quality,
      adaptation: quality,
      suggested_changes: ["Qualify eligible failures."],
    },
  };
  const calls = [];
  globalThis.fetch = async (url, init = {}) => {
    const path = String(url);
    calls.push([path, init.method]);
    if (path === "/api/session") return json({ retention_days: 30 });
    if (path === "/api/conversations")
      return json([{ id: "review-chat", title: "Retries" }]);
    if (path.endsWith("/evaluations")) return json([evaluation]);
    return json({
      id: "review-chat",
      title: "Retries",
      active_run_id: null,
      messages: [
        {
          id: "assistant-review",
          role: "assistant",
          content: "Original delivered answer.",
          status: "complete",
          helpful: null,
          run: {
            id: "run-review",
            provider: "test",
            model: "generator",
            evaluations: [evaluation],
            result: {
              outcome: "answered",
              answer: "Original delivered answer.",
              sources: [],
              review: "not_run",
              request_id: "run-review",
            },
          },
        },
      ],
    });
  };
  try {
    await act(async () =>
      root.render(
        h(ConversationPanel, {
          enabled: true,
          articleCount: 15,
          openSource: () => {},
        }),
      ),
    );
    await settle();
    assert.ok(document.body.textContent.includes("Original delivered answer."));
    assert.equal(document.querySelector(".abstention-note"), null);
    assert.equal(document.querySelector(".review-badge"), null);
    await act(async () => window.dispatchEvent(new window.Event("focus")));
    await settle();
    assert.equal(document.querySelector(".answer-evaluation"), null);
    assert.ok(
      !document.body.textContent.includes("Qualify eligible failures."),
    );
    assert.ok(!document.body.textContent.includes("Refresh evaluation"));
    assert.equal(
      calls.filter(([path]) => path.endsWith("/evaluations")).length,
      0,
    );
  } finally {
    await act(async () => root.unmount());
    globalThis.fetch = originalFetch;
  }
});

test("support preview only includes additional turns the customer selects", async () => {
  const root = createRoot(document.getElementById("root"));
  const messages = [
    { id: "q1", role: "user", content: "Earlier question" },
    { id: "a1", role: "assistant", content: "Earlier answer" },
    { id: "q2", role: "user", content: "Question needing help" },
    { id: "a2", role: "assistant", content: "Answer needing help" },
    { id: "q3", role: "user", content: "Private later question" },
    { id: "a3", role: "assistant", content: "Private later answer" },
  ];
  const submissions = [];
  try {
    await act(async () =>
      root.render(
        h(SupportHandoff, {
          messages,
          focusId: "a2",
          submitting: false,
          error: "",
          onCancel: () => {},
          onSubmit: (answerIds) => submissions.push(answerIds),
        }),
      ),
    );
    const preview = document.querySelector(".handoff-preview");
    const submit = () =>
      act(async () => document.querySelector('button[type="submit"]').click());
    assert.ok(preview.textContent.includes("Answer needing help"));
    assert.ok(!preview.textContent.includes("Earlier answer"));
    assert.ok(!preview.textContent.includes("Private later answer"));
    await submit();
    await act(async () =>
      document.querySelector(".handoff-earlier input").click(),
    );
    assert.ok(preview.textContent.includes("Earlier answer"));
    assert.ok(!preview.textContent.includes("Private later answer"));
    await submit();
    await act(async () =>
      document.querySelector("fieldset > label input").click(),
    );
    assert.ok(preview.textContent.includes("Private later answer"));
    await submit();
    assert.deepEqual(submissions, [["a2"], ["a1", "a2"], ["a1", "a2", "a3"]]);
  } finally {
    await act(async () => root.unmount());
  }
});
