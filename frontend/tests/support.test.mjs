import assert from "node:assert/strict";
import { test } from "node:test";
import React, { act, createElement as h } from "react";
import { JSDOM } from "jsdom";
import { SupportWorkbench } from "../app/support/workbench.tsx";

const dom = new JSDOM('<div id="root"></div>', {
  url: "http://relay.local/support",
});
globalThis.window = dom.window;
globalThis.self = dom.window;
globalThis.document = dom.window.document;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const { createRoot } = await import("react-dom/client");
const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

test("staff can open a case's suggested delivery and an unavailable lookup clears the old evidence", async () => {
  const summary = {
    id: "case-1",
    title: "Northstar Commerce",
    created_at: "2026-11-21T06:00:00Z",
  };
  const customerCase = { ...summary, id: "case-2", title: "Customer question" };
  const originalFetch = globalThis.fetch;
  const paths = [];
  globalThis.fetch = async (url, init = {}) => {
    const path = String(url);
    paths.push(path);
    switch (path) {
      case "/api/support/session":
        return json({ email: "staff@example.test" });
      case "/api/support/cases":
        return json([summary, customerCase]);
      case "/api/support/cases/case-1":
        return json({
          ...summary,
          description: "Will Relay retry?",
          transcript: [],
          demo_delivery: { suggested_id: "del_northstar" },
        });
      case "/api/support/cases/case-2":
        return json({
          ...customerCase,
          description: "My question",
          transcript: [],
          demo_delivery: null,
        });
      case "/api/support/cases/case-1/deliveries/del_northstar/diagnosis":
        assert.equal(init.method, "POST");
        return json({
          request_id: "request-1",
          delivery_id: "del_northstar",
          observation: "Attempt 1 returned HTTP 401.",
          assessment: {
            text: "The receiver rejected the delivery.",
            references: ["S1"],
          },
          unknowns: ["Which signing secret the receiver uses."],
          next_steps: [
            { text: "Confirm the deployed key version.", references: ["S1"] },
          ],
          sources: [
            {
              reference: "S1",
              article_id: "RL-07",
              title: "Receiver authentication",
              revision: 1,
              chunk_id: "example",
              excerpt: "Confirm the deployed receiver secret.",
            },
          ],
        });
      case "/api/support/cases/case-1/deliveries/del_northstar":
        return json({
          delivery_id: "del_northstar",
          resource_version: 1,
          observed_at: "2026-01-15T10:15:00Z",
          event_id: "evt_1",
          event_type: "order.paid",
          endpoint_name: "Orders primary",
          status: "needs_attention",
          failure_code: "SIGNATURE_INVALID",
          next_attempt_at: null,
          attempts: [
            {
              number: 1,
              mode: "automatic",
              started_at: "2026-01-15T10:00:00Z",
              duration_ms: 110,
              http_status: 401,
              failure_code: "SIGNATURE_INVALID",
            },
          ],
        });
      default:
        return json(
          { detail: { message: "Delivery unavailable in this case." } },
          404,
        );
    }
  };

  const root = createRoot(document.getElementById("root"));
  try {
    await act(async () => root.render(h(SupportWorkbench)));
    await act(async () =>
      document.querySelector(".support-cases button").click(),
    );
    assert.ok(document.body.textContent.includes("Will Relay retry?"));
    await act(async () =>
      document.querySelector(".delivery-suggestion").click(),
    );
    const inspector = document.querySelector(".delivery-inspector");
    assert.equal(
      inspector.previousElementSibling,
      document.querySelector(".support-detail"),
    );
    for (const expected of [
      "Delivery evidence",
      "Demo data",
      "Needs attention",
      "HTTP 401",
      "None scheduled",
      "Snapshot",
      "Orders primary",
    ]) {
      assert.ok(inspector.textContent.includes(expected), expected);
    }
    assert.ok(!paths.some((path) => path.endsWith("/diagnosis")));
    await act(async () =>
      inspector.querySelector(".delivery-diagnosis button").click(),
    );
    const diagnosis = inspector.querySelector(".diagnosis-result");
    assert.ok(
      diagnosis.textContent.includes("Which signing secret the receiver uses."),
    );
    assert.ok(
      diagnosis.textContent.includes("Confirm the deployed key version."),
    );
    assert.equal(
      diagnosis.querySelector('a[href="#delivery-record"]').textContent,
      "[D1]",
    );
    assert.ok(
      diagnosis
        .querySelector("#diagnosis-source-S1")
        .textContent.includes("Confirm the deployed receiver secret."),
    );
    await act(async () => {
      const field = document.querySelector("#delivery-id");
      Object.getOwnPropertyDescriptor(
        window.HTMLInputElement.prototype,
        "value",
      ).set.call(field, "del_cedar");
      field.dispatchEvent(new window.Event("input", { bubbles: true }));
    });
    await act(async () =>
      document.querySelector(".delivery-lookup button").click(),
    );
    assert.ok(paths.includes("/api/support/cases/case-1/deliveries/del_cedar"));
    assert.equal(
      inspector.querySelector('[role="alert"]').textContent,
      "Delivery unavailable in this case.",
    );
    assert.equal(inspector.querySelector(".delivery-result"), null);
    await act(async () =>
      document.querySelectorAll(".support-cases button")[1].click(),
    );
    assert.ok(
      document
        .querySelector(".support-detail")
        .textContent.includes("My question"),
    );
    assert.equal(document.querySelector(".delivery-inspector"), null);
  } finally {
    await act(async () => root.unmount());
    globalThis.fetch = originalFetch;
  }
});
