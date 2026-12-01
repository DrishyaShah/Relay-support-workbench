import assert from "node:assert/strict";
import { test } from "node:test";
import React, { act, createElement as h, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { JSDOM } from "jsdom";
import Markdown from "react-markdown";
import {
  articleHref,
  readArticleLocation,
  documentationLink,
  headingSlug,
  sectionAnchors,
  chatBounds,
  clampChatWidth,
} from "../app/workspace-state.ts";
import { useChatPanel } from "../app/use-chat-panel.tsx";
import { useArticleNavigation } from "../app/use-article-navigation.ts";

function environment(url = "http://relay.local/") {
  const dom = new JSDOM('<div id="root"></div>', { url });
  globalThis.window = dom.window;
  globalThis.document = dom.window.document;
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const frames = new Map();
  let serial = 0;
  globalThis.requestAnimationFrame = (callback) => {
    frames.set(++serial, callback);
    return serial;
  };
  globalThis.cancelAnimationFrame = (id) => frames.delete(id);
  window.matchMedia = () => ({ matches: false });
  window.scrollTo = ({ top }) => {
    Object.defineProperty(window, "scrollY", {
      value: top,
      configurable: true,
    });
  };
  const scrolled = [];
  dom.window.HTMLElement.prototype.scrollTo = function ({ top }) {
    this.scrollTop = top;
    this.dispatchEvent(new window.Event("scroll"));
  };
  dom.window.HTMLElement.prototype.scrollIntoView = function () {
    scrolled.push(this.id);
  };
  dom.window.HTMLElement.prototype.getBoundingClientRect = function () {
    return { width: 380 };
  };
  dom.window.HTMLElement.prototype.setPointerCapture = function (id) {
    this.captured = id;
  };
  dom.window.HTMLElement.prototype.hasPointerCapture = function (id) {
    return this.captured === id;
  };
  dom.window.HTMLElement.prototype.releasePointerCapture = function () {
    this.captured = null;
  };
  let observed;
  globalThis.ResizeObserver = class {
    constructor(callback) {
      this.callback = callback;
      observed = this;
    }
    observe(node) {
      this.node = node;
      Object.defineProperty(node, "clientWidth", {
        value: 1100,
        configurable: true,
      });
      this.callback([]);
    }
    disconnect() {}
  };
  const root = createRoot(document.getElementById("root"));
  return {
    root,
    scrolled,
    async flush() {
      for (let i = 0; frames.size && i < 10; i++) {
        const callbacks = [...frames.values()];
        frames.clear();
        await act(async () => callbacks.forEach((callback) => callback(0)));
      }
    },
    async resize(width) {
      await act(async () => {
        Object.defineProperty(observed.node, "clientWidth", {
          value: width,
          configurable: true,
        });
        observed.callback([]);
      });
    },
    async close() {
      await act(async () => root.unmount());
      dom.window.close();
    },
  };
}

function pointer(node, type, x) {
  const event = new window.MouseEvent(type, {
    bubbles: true,
    button: 0,
    clientX: x,
  });
  Object.defineProperty(event, "pointerId", { value: 1 });
  node.dispatchEvent(event);
}

test("article URLs round-trip fragments, Unicode, and malformed input safely", () => {
  const url = new URL(
    articleHref("RL-02", "example request / café"),
    "http://relay.local/",
  );
  assert.deepEqual(readArticleLocation(url.search, url.hash), {
    articleId: "RL-02",
    anchor: "example request / café",
  });
  assert.deepEqual(readArticleLocation("", "#%broken"), {
    articleId: "RL-00",
    anchor: "%broken",
  });
  const current = {
    article_id: "RL-01",
    url: "https://docs.relay.test/events",
  };
  const target = {
    article_id: "RL-02",
    url: "https://docs.relay.test/publishing",
  };
  assert.deepEqual(
    documentationLink("/publishing#example-request", current, [
      current,
      target,
    ]),
    { articleId: "RL-02", anchor: "example-request" },
  );
  assert.deepEqual(documentationLink("#example", current, [current]), {
    articleId: "RL-01",
    anchor: "example",
  });
  assert.equal(
    documentationLink("https://outside.test/publishing", current, [target]),
    null,
  );
  assert.equal(
    documentationLink("javascript:alert(1)", current, [target]),
    null,
  );
});

test("Markdown heading anchors include formatted text and avoid duplicate/colliding IDs", () => {
  const html = renderToStaticMarkup(
    h(
      Markdown,
      { rehypePlugins: [sectionAnchors] },
      "## Example\n\n## Example\n\n## Example-1\n\n## **API** & `keys`\n\n## Café",
    ),
  );
  for (const id of ["example", "example-1", "example-1-1", "api-keys", "café"])
    assert.ok(html.includes(`id="${id}"`), html);
  assert.equal(headingSlug("!!!"), "section");
});

test("chat width is clamped to the available reading space", () => {
  const bounds = chatBounds(1100);
  assert.deepEqual(bounds, { min: 300, max: 740 });
  assert.equal(clampChatWidth(900, bounds), 740);
  assert.equal(clampChatWidth(-100, bounds), 300);
  assert.deepEqual(chatBounds(580), { min: 290, max: 290 });
});

test("chat supports full-screen exit, keyboard, pointer resizing, and viewport shrink", async () => {
  const env = environment();
  function Panel() {
    const panel = useChatPanel();
    return h(
      "div",
      { className: "content-grid", ref: panel.grid, style: panel.style },
      panel.separator,
      h(
        "aside",
        {
          className: `assistant ${panel.fullscreen ? "is-fullscreen" : ""}`,
          id: "relay-assistant",
          role: panel.fullscreen ? "dialog" : undefined,
        },
        panel.expandButton,
      ),
    );
  }
  try {
    await act(async () => env.root.render(h(Panel)));
    const grid = document.querySelector(".content-grid");
    const handle = document.querySelector('[role="separator"]');
    const button = document.querySelector("button");
    const width = () => grid.style.getPropertyValue("--chat-width");
    assert.equal(width(), "380px");
    await act(async () => button.click());
    assert.ok(
      document
        .getElementById("relay-assistant")
        .classList.contains("is-fullscreen"),
    );
    assert.equal(
      document.getElementById("relay-assistant").getAttribute("role"),
      "dialog",
    );
    assert.equal(button.getAttribute("aria-label"), "Exit full-screen chat");
    assert.equal(document.body.style.overflow, "hidden");
    assert.equal(handle.hidden, true);
    await act(async () =>
      window.dispatchEvent(
        new window.KeyboardEvent("keydown", {
          key: "Escape",
          cancelable: true,
        }),
      ),
    );
    assert.equal(button.getAttribute("aria-label"), "Open chat full screen");
    assert.equal(document.body.style.overflow, "");
    assert.equal(handle.hidden, false);
    assert.equal(width(), "380px");
    await act(async () =>
      handle.dispatchEvent(
        new window.KeyboardEvent("keydown", {
          key: "ArrowLeft",
          bubbles: true,
        }),
      ),
    );
    assert.equal(width(), "404px");
    await act(async () => pointer(handle, "pointerdown", 700));
    await act(async () => pointer(handle, "pointermove", 600));
    await act(async () => pointer(handle, "pointerup", 600));
    assert.equal(width(), "504px");
    assert.equal(handle.getAttribute("aria-valuenow"), "504");
    await env.resize(600);
    assert.equal(width(), "300px");
  } finally {
    await env.close();
  }
});

test("deep links wait for content; history restores article and reading position without losing local state", async () => {
  const env = environment("http://relay.local/?article=RL-02#example-request");
  let model;
  function Navigation() {
    const reader = useRef(null);
    const [loaded, setLoaded] = useState();
    const [question] = useState("Keep my current question");
    const navigation = useArticleNavigation(reader, loaded);
    model = { ...navigation, setLoaded };
    return h(
      "main",
      { ref: reader },
      h("input", { value: question, readOnly: true }),
      loaded &&
        h("h2", { id: "example-request", tabIndex: -1 }, "Example request"),
    );
  }
  try {
    await act(async () => env.root.render(h(Navigation)));
    await env.flush();
    assert.equal(model.active, "RL-02");
    assert.deepEqual(env.scrolled, []);
    await act(async () => model.setLoaded("RL-02"));
    await env.flush();
    assert.deepEqual(env.scrolled, ["example-request"]);
    assert.equal(document.activeElement.id, "example-request");
    const reader = document.querySelector("main");
    reader.scrollTop = 180;
    await act(async () => reader.dispatchEvent(new window.Event("scroll")));
    await env.flush();
    await act(async () => model.navigate("RL-01"));
    await env.flush();
    assert.equal(window.location.search, "?article=RL-01");
    await act(async () => model.setLoaded("RL-01"));
    await env.flush();
    reader.scrollTop = 80;
    await act(async () => reader.dispatchEvent(new window.Event("scroll")));
    await env.flush();
    async function traverse(direction, article) {
      await act(async () => {
        const arrived = new Promise((resolve) =>
          window.addEventListener("popstate", resolve, { once: true }),
        );
        window.history[direction]();
        await arrived;
      });
      assert.equal(model.active, article);
      await act(async () => model.setLoaded(article));
      await env.flush();
    }
    await traverse("back", "RL-02");
    assert.equal(reader.scrollTop, 180);
    await traverse("forward", "RL-01");
    assert.equal(reader.scrollTop, 80);
    assert.equal(
      document.querySelector("input").value,
      "Keep my current question",
    );
    const count = window.history.length;
    await act(async () => model.navigate("RL-01"));
    await env.flush();
    assert.equal(window.history.length, count);
  } finally {
    await env.close();
  }
});
