import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { performance } from "node:perf_hooks";
import { chromium } from "playwright";

const base = process.env.RELAY_TEST_BASE_URL;
const output = process.env.RELAY_TEST_TRIAL_FILE;
const mode = process.env.RELAY_TEST_MODE;
const live = mode === "live";
const startupWarmup = process.env.RELAY_TEST_STARTUP_WARMUP === "1";
const answersOnly = process.env.RELAY_TEST_ANSWERS_ONLY === "1";
assert(base && output && process.env.RELAY_TEST_STAFF_PASSWORD);
const initialQuestion =
  "How long does routine signing-secret rotation overlap last?";
const followupQuestion = "What about emergency revocation?";
const answerTimeout = live ? 60_000 : 15_000;
const report = { phases: {}, traces: [] };
const contexts = new Map();
let browser;
let cold;
let warm;
let shared;

function elapsed(start) {
  return Math.round(performance.now() - start);
}

async function phase(name, operation) {
  const started = performance.now();
  const entry = (report.phases[name] = { status: "running" });
  try {
    await operation(entry);
    entry.status = "passed";
  } catch (error) {
    entry.status = "failed";
    entry.error = error.message;
  } finally {
    entry.phase_ms = elapsed(started);
  }
  return entry.status === "passed";
}

function skip(name, reason) {
  report.phases[name] = { status: "skipped", reason };
}

async function browserContext(name) {
  const context = await browser.newContext({
    viewport: { width: 1360, height: 900 },
  });
  contexts.set(name, context);
  await context.tracing.start({
    screenshots: true,
    snapshots: true,
    sources: false,
  });
  return context;
}

async function openChat(context) {
  const page = await context.newPage();
  page.setDefaultTimeout(12_000);
  await page.goto(base);
  await page.getByRole("heading", { name: "Ask Relay", exact: true }).waitFor();
  return page;
}

async function send(page, question, expected, index, entry) {
  const input = page.getByRole("textbox", {
    name: "Ask about Relay",
    exact: true,
  });
  await input.fill(question);
  await page
    .getByRole("button", { name: "Send question" })
    .and(page.locator("button:enabled"))
    .waitFor();
  const responsePromise = page
    .waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        /\/api\/conversations\/[^/]+\/messages$/.test(
          new URL(response.url()).pathname,
        ),
      { timeout: answerTimeout },
    )
    .catch((error) => error);
  const started = performance.now();
  try {
    await input.press("Enter");
    const response = await responsePromise;
    if (response instanceof Error) throw response;
    entry.response_status = response.status();
    const view = await response.json();
    assert(response.ok(), view.detail?.message ?? "Message submission failed");
    const answer = view.messages.at(-1);
    entry.answer_status = answer.status;
    entry.run_id = answer.run?.id ?? view.active_run_id ?? null;
    entry.conversation_id = view.id;
    entry.provider = answer.run?.provider;
    entry.model = answer.run?.model;
    entry.server = answer.run?.metrics ?? null;
    entry.error_code = answer.run?.error_code ?? null;
    assert.equal(answer.status, "complete", answer.content);
    assert.equal(answer.run.result.citation_validation, "passed");
    assert(
      answer.run.result.sources.some((source) => source.article_id === "RL-06"),
    );
    const turn = page
      .getByRole("region", { name: "Relay answer", exact: true })
      .nth(index);
    await turn.locator(".answer-text").filter({ hasText: expected }).waitFor();
    await turn
      .getByRole("button", { name: /^Open source / })
      .first()
      .waitFor();
    return { view, turn, answer };
  } finally {
    entry.enter_to_result_ms = elapsed(started);
  }
}

try {
  const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH;
  browser = await chromium.launch(executablePath ? { executablePath } : {});
  const customer = await browserContext("customer");
  let page;
  await phase(startupWarmup ? "first" : "cold", async (entry) => {
    page = await openChat(customer);
    cold = await send(page, initialQuestion, /24[\s\-‑]+hour/i, 0, entry);
    if (live) {
      assert.equal(
        typeof entry.server?.timings?.query_encoding_seconds,
        "number",
      );
      assert.equal(
        typeof entry.server.timings.encoder_load_seconds,
        startupWarmup ? "undefined" : "number",
        "Encoder load did not match the selected startup mode",
      );
    }
  });
  await phase("warm", async (entry) => {
    if (cold) {
      await page
        .locator(".chat-toolbar")
        .getByRole("button", { name: "New chat", exact: true })
        .click();
    } else {
      page = await openChat(await browserContext("warm-recovery"));
    }
    warm = await send(page, initialQuestion, /24[\s\-‑]+hour/i, 0, entry);
    assert.notEqual(warm.view.id, cold?.view.id);
    if (live) {
      assert.equal(
        typeof entry.server?.timings?.query_encoding_seconds,
        "number",
      );
      assert.equal(
        entry.server.timings.encoder_load_seconds,
        undefined,
        "Warm turn loaded an encoder after cold trial failure or unexpected cache reset",
      );
    }
  });
  if (!answersOnly) {
    if (cold && warm) {
      let followup;
      await phase("followup", async (entry) => {
        await page
          .getByRole("button", { name: "Show conversation history" })
          .click();
        const history = page.getByRole("complementary", {
          name: "Conversation history",
        });
        await history
          .locator(".history-item:not([aria-current='true'])")
          .filter({ hasText: cold.view.title })
          .click();
        await page
          .getByRole("region", { name: "Relay answer", exact: true })
          .first()
          .getByRole("button", { name: /^Open source / })
          .first()
          .waitFor();
        followup = await send(
          page,
          followupQuestion,
          /immediate|no overlap|without.*overlap/i,
          1,
          entry,
        );
        assert.equal(followup.view.id, cold.view.id);
        assert.equal(entry.server.context_message_ids.length, 2);
      });
      if (report.phases.followup.status === "passed") {
        await phase("handoff", async (entry) => {
          await followup.turn
            .getByRole("button", { name: "Get help from support" })
            .click();
          await page
            .getByRole("heading", { name: "Preview for support" })
            .waitFor();
          assert.equal(
            await page
              .getByRole("checkbox", { name: "Include entire chat" })
              .isChecked(),
            false,
          );
          const preview = page.locator(".handoff-preview article > p");
          const transcript = await preview.allTextContents();
          assert.deepEqual(transcript, [
            followupQuestion,
            followup.answer.content,
          ]);
          const responsePromise = page
            .waitForResponse(
              (response) =>
                response.request().method() === "POST" &&
                new URL(response.url()).pathname.endsWith("/share"),
              { timeout: 12_000 },
            )
            .catch((error) => error);
          const started = performance.now();
          await page.getByRole("button", { name: "Send to support" }).click();
          const response = await responsePromise;
          if (response instanceof Error) throw response;
          assert(response.ok());
          const { case_id: caseId } = await response.json();
          await page.getByText(caseId, { exact: true }).waitFor();
          entry.submit_to_confirmation_ms = elapsed(started);
          entry.case_id = caseId;
          shared = { caseId, transcript };
        });
      } else {
        skip("handoff", "The follow-up did not complete.");
      }
    } else {
      skip(
        "followup",
        "Cold and warm answers are required to verify the return to the original conversation.",
      );
      skip("handoff", "No follow-up available to share.");
    }
    if (shared) {
      await phase("staff", async (entry) => {
        const casePath = `/api/support/cases/${shared.caseId}`;
        entry.visitor_denial_status = (
          await customer.request.get(base + casePath)
        ).status();
        assert.equal(entry.visitor_denial_status, 401);
        const staff = await browserContext("staff");
        const page = await staff.newPage();
        page.setDefaultTimeout(12_000);
        await page.goto(base + "/support");
        await page
          .getByLabel("Email", { exact: true })
          .fill(process.env.RELAY_TEST_STAFF_EMAIL);
        await page
          .getByLabel("Password", { exact: true })
          .fill(process.env.RELAY_TEST_STAFF_PASSWORD);
        await page
          .getByRole("button", { name: "Sign in", exact: true })
          .click();
        await page
          .getByRole("region", { name: "Case inbox" })
          .getByRole("button", {
            name: followupQuestion,
            exact: false,
          })
          .click();
        const detail = page.getByRole("region", { name: "Case detail" });
        await detail.getByText(shared.caseId, { exact: true }).waitFor();
        assert.deepEqual(
          await detail
            .locator(".support-transcript > li > .support-message")
            .allTextContents(),
          shared.transcript,
        );
        await detail.getByText(/Sources ·/).waitFor();
        entry.transcript_turns = shared.transcript.length;
        entry.case_id = shared.caseId;
      });
    } else {
      skip("staff", "No support case was created.");
    }
  }
} catch (error) {
  report.error = error.message;
} finally {
  const failed =
    !!report.error ||
    Object.values(report.phases).some((entry) => entry.status !== "passed");
  for (const [name, context] of contexts) {
    const trace = output.replace(/\.json$/, `-${name}-trace.zip`);
    if (failed) report.traces.push(trace.split("/").at(-1));
    try {
      await context.tracing.stop(failed ? { path: trace } : {});
    } catch (error) {
      report.trace_error = error.message;
    }
  }
  await browser?.close();
  await writeFile(output, JSON.stringify(report, null, 2) + "\n");
  process.exitCode = failed ? 1 : 0;
}
