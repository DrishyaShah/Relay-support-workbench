"use client";
import { useEffect, useRef, useState, type RefObject } from "react";
import { articleHref, readArticleLocation } from "./workspace-state";

type Position = { reader: number; page: number };
type Destination = {
  articleId: string;
  anchor: string;
  position: Position | null;
  revision: number;
};

/** Article location is URL state. Conversation state is deliberately independent. */
export function useArticleNavigation(
  reader: RefObject<HTMLElement | null>,
  loadedArticle?: string,
) {
  const [destination, setDestination] = useState<Destination>({
    articleId: "RL-00",
    anchor: "",
    position: null,
    revision: 0,
  });
  const [ready, setReady] = useState(false);
  const mounted = useRef(false);
  const navigating = useRef(true);
  useEffect(() => {
    function sync() {
      navigating.current = true;
      const location = readArticleLocation(
        window.location.search,
        window.location.hash,
      );
      setDestination((previous) => ({
        ...location,
        position: window.history.state?.relayScroll ?? null,
        revision: previous.revision + 1,
      }));
    }
    sync();
    setReady(true);
    mounted.current = true;
    const restoration = window.history.scrollRestoration;
    window.history.scrollRestoration = "manual";
    window.addEventListener("popstate", sync);
    window.addEventListener("hashchange", sync);
    return () => {
      mounted.current = false;
      window.history.scrollRestoration = restoration;
      window.removeEventListener("popstate", sync);
      window.removeEventListener("hashchange", sync);
    };
  }, []);
  useEffect(() => {
    const node = reader.current;
    if (!node) return;
    let frame = 0;
    function savePosition() {
      if (navigating.current) return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (navigating.current) return;
        window.history.replaceState(
          {
            ...window.history.state,
            relayScroll: { reader: node!.scrollTop, page: window.scrollY },
          },
          "",
        );
      });
    }
    node.addEventListener("scroll", savePosition);
    window.addEventListener("scroll", savePosition);
    return () => {
      cancelAnimationFrame(frame);
      node.removeEventListener("scroll", savePosition);
      window.removeEventListener("scroll", savePosition);
    };
  }, [reader]);
  useEffect(() => {
    if (!ready || loadedArticle !== destination.articleId) return;
    const frame = requestAnimationFrame(() => {
      if (destination.position) {
        reader.current?.scrollTo({
          top: destination.position.reader,
          behavior: "instant",
        });
        window.scrollTo({
          top: destination.position.page,
          behavior: "instant",
        });
      } else {
        const target =
          destination.anchor && document.getElementById(destination.anchor);
        if (target && reader.current?.contains(target)) {
          target.scrollIntoView({ block: "start", behavior: "instant" });
          target.focus({ preventScroll: true });
        } else {
          reader.current?.scrollTo({ top: 0, behavior: "instant" });
          window.scrollTo({ top: 0, behavior: "instant" });
        }
      }
      navigating.current = false;
    });
    return () => cancelAnimationFrame(frame);
  }, [destination, ready, loadedArticle, reader]);

  function navigate(articleId: string, anchor = "") {
    if (!mounted.current) return;
    navigating.current = true;
    window.history.replaceState(
      {
        ...window.history.state,
        relayScroll: {
          reader: reader.current?.scrollTop ?? 0,
          page: window.scrollY,
        },
      },
      "",
    );
    const href = articleHref(articleId, anchor);
    if (window.location.search + window.location.hash !== href) {
      window.history.pushState(
        { ...window.history.state, relayScroll: null },
        "",
        href,
      );
    }
    setDestination((previous) => ({
      articleId,
      anchor,
      position: null,
      revision: previous.revision + 1,
    }));
  }
  return {
    active: destination.articleId,
    revision: destination.revision,
    ready,
    navigate,
  };
}
