"use client";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { chatBounds, clampChatWidth } from "./workspace-state";

export function useChatPanel() {
  const grid = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState<number | null>(null);
  const [bounds, setBounds] = useState({ min: 300, max: 760 });
  const [fullscreen, setFullscreen] = useState(false);
  const expandControl = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(true);
  function exitFullscreen(focus = true) {
    restoreFocus.current = focus;
    setFullscreen(false);
  }
  useEffect(() => {
    if (!fullscreen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    expandControl.current?.focus();
    function keyboard(event: KeyboardEvent) {
      if (event.defaultPrevented) return;
      if (event.key === "Escape") {
        event.preventDefault();
        exitFullscreen();
      }
      if (event.key === "Tab") {
        const panel = document.getElementById("relay-assistant");
        const controls = Array.from(
          panel?.querySelectorAll<HTMLElement>(
            'button:not(:disabled), a[href], input:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]',
          ) || [],
        ).filter((element) => element.getClientRects().length > 0);
        if (!controls.length) {
          event.preventDefault();
          return;
        }
        const first = controls[0],
          last = controls[controls.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    }
    window.addEventListener("keydown", keyboard);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", keyboard);
      if (restoreFocus.current) expandControl.current?.focus();
      restoreFocus.current = true;
    };
  }, [fullscreen]);
  const [dragging, setDragging] = useState(false);
  const drag = useRef({ x: 0, width: 0 });
  useEffect(() => {
    const node = grid.current;
    if (!node) return;
    const observer = new ResizeObserver(() => {
      if (window.matchMedia("(max-width: 780px)").matches) return;
      const next = chatBounds(node.clientWidth);
      setBounds(next);
      setWidth((previous) =>
        clampChatWidth(
          previous ??
            node.querySelector(".assistant")!.getBoundingClientRect().width,
          next,
        ),
      );
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  const effective = clampChatWidth(width ?? 440, bounds);
  function resize(value: number) {
    setWidth(clampChatWidth(value, bounds));
  }
  const style =
    width === null
      ? undefined
      : ({ "--chat-width": `${effective}px` } as CSSProperties);
  const separator = (
    <div
      className="chat-resizer"
      hidden={fullscreen}
      role="separator"
      aria-label="Resize chat panel"
      aria-orientation="vertical"
      aria-controls="relay-assistant"
      tabIndex={0}
      aria-valuemin={bounds.min}
      aria-valuemax={bounds.max}
      aria-valuenow={effective}
      aria-valuetext={`${effective} pixels wide`}
      title="Drag to resize. Arrow Left widens chat; Arrow Right narrows it."
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        event.preventDefault();
        event.currentTarget.focus();
        event.currentTarget.setPointerCapture(event.pointerId);
        drag.current = { x: event.clientX, width: effective };
        setDragging(true);
      }}
      onPointerMove={(event) => {
        if (event.currentTarget.hasPointerCapture(event.pointerId))
          resize(drag.current.width + drag.current.x - event.clientX);
      }}
      onPointerUp={(event) => {
        if (event.currentTarget.hasPointerCapture(event.pointerId))
          event.currentTarget.releasePointerCapture(event.pointerId);
        setDragging(false);
      }}
      onLostPointerCapture={() => setDragging(false)}
      onPointerCancel={() => setDragging(false)}
      onKeyDown={(event) => {
        const next = {
          ArrowLeft: effective + 24,
          ArrowRight: effective - 24,
          Home: bounds.min,
          End: bounds.max,
        }[event.key];
        if (next !== undefined) {
          event.preventDefault();
          resize(next);
        }
      }}
    >
      <span />
    </div>
  );
  const expandButton = (
    <button
      ref={expandControl}
      className="icon-button chat-expand"
      aria-label={
        fullscreen ? "Exit full-screen chat" : "Open chat full screen"
      }
      title={
        fullscreen ? "Exit full-screen chat (Esc)" : "Open chat full screen"
      }
      aria-pressed={fullscreen}
      onClick={() => (fullscreen ? exitFullscreen() : setFullscreen(true))}
    >
      <svg
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        {fullscreen ? (
          <path d="M9 3v6H3m18 0h-6V3M3 15h6v6m6 0v-6h6" />
        ) : (
          <path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5" />
        )}
      </svg>
      <span>{fullscreen ? "Back to docs" : "Full screen"}</span>
    </button>
  );
  return {
    grid,
    style,
    dragging,
    separator,
    expandButton,
    fullscreen,
    exitFullscreen,
  };
}
