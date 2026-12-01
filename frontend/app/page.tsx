"use client";

import {
  useEffect,
  useRef,
  useState,
  type MouseEvent,
  type ReactNode,
} from "react";
import {
  articleHref,
  documentationLink,
  headingSlug,
  sectionAnchors,
} from "./workspace-state";
import { useChatPanel } from "./use-chat-panel";
import { useArticleNavigation } from "./use-article-navigation";
import { ConversationPanel, type Source } from "./conversation-panel";
import Link from "next/link";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

type Article = {
  article_id: string;
  title: string;
  url: string;
  revision: number;
  product_version: string;
  content?: string;
};
type Health = {
  provider: string;
  model: string;
  ai_configured: boolean;
  index_ready: boolean;
  database_ready: boolean;
};
const groups = [
  { name: "START HERE", start: 0, end: 0 },
  { name: "FOUNDATIONS", start: 1, end: 4 },
  { name: "SECURITY & DELIVERY", start: 5, end: 10 },
  { name: "OPERATIONS", start: 11, end: 14 },
];

function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const paths: Record<string, React.ReactNode> = {
    book: (
      <>
        <path d="M4 4h6a3 3 0 0 1 2 1 3 3 0 0 1 2-1h6v15h-6a3 3 0 0 0-2 1 3 3 0 0 0-2-1H4z" />
        <path d="M12 5v15" />
      </>
    ),
    search: (
      <>
        <circle cx="10.5" cy="10.5" r="6.5" />
        <path d="m16 16 4 4" />
      </>
    ),
    arrow: (
      <>
        <path d="M12 19V5m-6 6 6-6 6 6" />
      </>
    ),
    spark: (
      <>
        <path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z" />
      </>
    ),
    file: (
      <>
        <path d="M5 3h9l5 5v13H5zM14 3v6h5M8 13h8M8 17h5" />
      </>
    ),
    check: <path d="m5 12 4 4L19 6" />,
    chevron: <path d="m9 5 7 7-7 7" />,
    close: <path d="m6 6 12 12M18 6 6 18" />,
    menu: <path d="M4 6h16M4 12h16M4 18h16" />,
  };
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name] || paths.file}
    </svg>
  );
}

export default function Workspace() {
  const [articles, setArticles] = useState<Article[]>([]);
  const [article, setArticle] = useState<Article | null>(null);
  const [filter, setFilter] = useState("");
  const [health, setHealth] = useState<Health | null>(null);
  const [loadError, setLoadError] = useState("");
  const [articleError, setArticleError] = useState("");
  const [source, setSource] = useState<Source | null>(null);
  const [navOpen, setNavOpen] = useState(false);
  const [reload, setReload] = useState(0);
  const reader = useRef<HTMLElement>(null);
  const navigation = useArticleNavigation(reader, article?.article_id);
  const { active } = navigation;
  const chatPanel = useChatPanel();
  const pendingSource = useRef<Source | null>(null);
  useEffect(() => {
    setSource(pendingSource.current);
    pendingSource.current = null;
  }, [navigation.revision]);
  const search = useRef<HTMLInputElement>(null);
  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (chatPanel.fullscreen) return;
      const target = event.target as HTMLElement;
      if (
        event.key === "/" &&
        !["INPUT", "TEXTAREA"].includes(target.tagName) &&
        !target.isContentEditable
      ) {
        event.preventDefault();
        setNavOpen(true);
        requestAnimationFrame(() => search.current?.focus());
      }
      if (event.key === "Escape") setNavOpen(false);
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [chatPanel.fullscreen]);
  useEffect(() => {
    const controller = new AbortController();
    setLoadError("");
    Promise.all([
      fetch("/api/articles", { signal: controller.signal }),
      fetch("/api/health", { signal: controller.signal }),
    ])
      .then(async ([docs, status]) => {
        if (!docs.ok || !status.ok)
          throw Error(
            "The Relay API is unavailable. Start the Python backend on port 8000, then retry.",
          );
        setArticles(await docs.json());
        setHealth(await status.json());
      })
      .catch((e) => {
        if (e.name !== "AbortError") setLoadError(e.message);
      });
    return () => controller.abort();
  }, [reload]);
  useEffect(() => {
    if (!navigation.ready) return;
    const controller = new AbortController();
    setArticle(null);
    setArticleError("");
    fetch(`/api/articles/${encodeURIComponent(active)}`, {
      signal: controller.signal,
    })
      .then(async (r) => {
        if (!r.ok) throw Error("This article could not be loaded.");
        setArticle(await r.json());
      })
      .catch((e) => {
        if (e.name !== "AbortError") setArticleError(e.message);
      });
    return () => controller.abort();
  }, [active, reload, navigation.ready]);

  function select(id: string, anchor = "") {
    navigation.navigate(id, anchor);
    setNavOpen(false);
  }
  function follow(
    event: MouseEvent<HTMLAnchorElement>,
    id: string,
    anchor = "",
  ) {
    if (
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey
    )
      return;
    event.preventDefault();
    select(id, anchor);
  }
  function openSource(item: Source) {
    if (chatPanel.fullscreen) {
      chatPanel.exitFullscreen(false);
      requestAnimationFrame(() =>
        reader.current?.focus({ preventScroll: true }),
      );
    }
    pendingSource.current = item;
    select(item.article_id);
  }
  function heading(level: 2 | 3 | 4 | 5 | 6) {
    return function SectionHeading({
      id,
      children,
    }: {
      id?: string;
      children?: ReactNode;
    }) {
      const Tag = `h${level}` as "h2" | "h3" | "h4" | "h5" | "h6";
      return (
        <Tag id={id} tabIndex={-1}>
          {children}
          <a
            className="heading-permalink"
            href={articleHref(active, id)}
            aria-label={`Link to section ${id?.replaceAll("-", " ")}`}
            onClick={(event) => follow(event, active, id)}
          >
            #
          </a>
        </Tag>
      );
    };
  }
  const index = articles.findIndex((a) => a.article_id === active);
  const next = articles[index + 1];
  const visible = articles.filter((a) =>
    a.title.toLowerCase().includes(filter.toLowerCase()),
  );
  const ready = !!(
    health?.ai_configured &&
    health?.index_ready &&
    health?.database_ready
  );
  const title =
    article?.title || articles.find((a) => a.article_id === active)?.title;

  return (
    <div className="workspace">
      <aside
        className={`sidebar ${navOpen ? "is-open" : ""}`}
        aria-label="Documentation navigation"
        inert={chatPanel.fullscreen}
      >
        <a className="brand" href="/" aria-label="Relay home">
          <span className="brand-mark">
            <i />
            <i />
            <i />
          </span>
          relay
        </a>
        <div className="workspace-label">
          <span className="workspace-avatar">R</span>
          <span>
            Relay workspace<small>Product documentation</small>
          </span>
          <span className="local-badge">LOCAL</span>
        </div>
        <div className="nav-heading">
          <Icon name="book" /> Knowledge <span>{articles.length || "—"}</span>
        </div>
        <label className="search">
          <Icon name="search" size={16} />
          <input
            ref={search}
            aria-label="Find an article"
            placeholder="Find an article…"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
          <kbd>/</kbd>
        </label>
        <nav>
          {groups.map((group) => (
            <div className="nav-group" key={group.name}>
              <h2>{group.name}</h2>
              {visible
                .filter((a) => {
                  const n = Number(a.article_id.slice(3));
                  return n >= group.start && n <= group.end;
                })
                .map((a) => (
                  <a
                    key={a.article_id}
                    className={`article-link ${active === a.article_id ? "selected" : ""}`}
                    href={articleHref(a.article_id)}
                    onClick={(event) => follow(event, a.article_id)}
                    aria-current={active === a.article_id ? "page" : undefined}
                  >
                    <Icon name="file" size={15} />
                    <span>{a.title}</span>
                  </a>
                ))}
            </div>
          ))}
          {!visible.length && articles.length > 0 && (
            <p className="no-match">No matching articles.</p>
          )}
          <div className="nav-group">
            <h2>PROJECT</h2>
            <Link className="article-link" href="/evaluations">
              <Icon name="check" size={15} />
              <span>Evaluation results</span>
            </Link>
          </div>
        </nav>
        <div className="sidebar-footer">
          <span className="status-dot" />
          <div>
            Relay sandbox<small>Fictional product · real evidence</small>
          </div>
          <span className="version">v0.1</span>
        </div>
      </aside>
      {navOpen && (
        <button
          className="nav-scrim"
          aria-label="Close navigation"
          onClick={() => setNavOpen(false)}
        />
      )}
      <div className="main-area">
        <header className="topbar" inert={chatPanel.fullscreen}>
          <div className="breadcrumbs">
            <button
              className="mobile-menu icon-button"
              aria-label="Open navigation"
              onClick={() => setNavOpen(true)}
            >
              <Icon name="menu" />
            </button>
            <Icon name="book" size={17} />
            <span>Knowledge</span>
            <span className="slash">/</span>
            <strong>Documentation</strong>
          </div>
          <span className="snapshot">
            <span className="status-dot" /> Versioned knowledge{" "}
            <span className="snapshot-version">v0.1.0</span>
          </span>
        </header>
        <div
          className="content-grid"
          ref={chatPanel.grid}
          style={chatPanel.style}
          data-resizing={chatPanel.dragging || undefined}
        >
          {chatPanel.separator}
          <main
            className="reader"
            ref={reader}
            tabIndex={-1}
            inert={chatPanel.fullscreen}
          >
            <div className="reader-inner">
              <div className="article-eyebrow">
                <span>RELAY DOCUMENTATION</span>
                <span>
                  {article
                    ? `ARTICLE ${String(index + 1).padStart(2, "0")} / ${articles.length}`
                    : "LOADING"}
                </span>
              </div>
              {loadError ? (
                <div className="error-box">
                  {loadError}
                  <button
                    className="text-button"
                    onClick={() => setReload((n) => n + 1)}
                  >
                    Retry connection
                  </button>
                </div>
              ) : articleError ? (
                <div className="error-box">
                  {articleError}
                  <button
                    className="text-button"
                    onClick={() => setReload((n) => n + 1)}
                  >
                    Retry
                  </button>
                </div>
              ) : !article ? (
                <div className="skeleton" aria-label="Loading article">
                  <div />
                  <div />
                  <div />
                </div>
              ) : (
                <>
                  <h1 id={headingSlug(title || "")} tabIndex={-1}>
                    {title}
                  </h1>
                  <div className="article-meta">
                    <span className="doc-avatar">
                      <Icon name="file" size={14} />
                    </span>
                    Relay product team<span className="meta-dot">·</span>
                    Revision {article.revision}
                    <span className="meta-dot">·</span>
                    {Math.max(
                      1,
                      Math.ceil(
                        (article.content?.split(/\s+/).length || 0) / 200,
                      ),
                    )}{" "}
                    min read
                  </div>
                  {source && (
                    <section
                      className="evidence-callout"
                      aria-label="Cited passage"
                    >
                      <div>
                        <Icon name="check" size={16} />
                        <strong>
                          Source [{source.number}] · Revision {source.revision}
                        </strong>
                        <button
                          className="icon-button"
                          onClick={() => setSource(null)}
                          aria-label="Close cited passage"
                        >
                          <Icon name="close" size={16} />
                        </button>
                      </div>
                      <p>{source.excerpt}</p>
                      <small>Exact passage used in the answer</small>
                    </section>
                  )}
                  <article className="prose">
                    <Markdown
                      remarkPlugins={[remarkGfm]}
                      rehypePlugins={[sectionAnchors]}
                      components={{
                        h2: heading(2),
                        h3: heading(3),
                        h4: heading(4),
                        h5: heading(5),
                        h6: heading(6),
                        h1: () => null,
                        a: ({ href, children }) => {
                          const match =
                            href && documentationLink(href, article, articles);
                          return match ? (
                            <a
                              className="inline-link"
                              href={articleHref(match.articleId, match.anchor)}
                              onClick={(event) =>
                                follow(event, match.articleId, match.anchor)
                              }
                            >
                              {children}
                            </a>
                          ) : (
                            <a
                              href={
                                href?.startsWith("https://") ? href : undefined
                              }
                              target="_blank"
                              rel="noreferrer"
                            >
                              {children}
                            </a>
                          );
                        },
                      }}
                    >
                      {article.content || ""}
                    </Markdown>
                  </article>
                  <div className="reader-note">
                    <Icon name="book" size={17} />
                    <p>
                      This is Relay’s product documentation.
                      <br />
                      <span>
                        Ask a question to explore it with cited answers.
                      </span>
                    </p>
                    <span className="note-spark">
                      <Icon name="spark" />
                    </span>
                  </div>
                  {next && (
                    <a
                      className="next-article"
                      href={articleHref(next.article_id)}
                      onClick={(event) => follow(event, next.article_id)}
                    >
                      <span>
                        <small>UP NEXT</small>
                        {next.title}
                      </span>
                      <Icon name="chevron" />
                    </a>
                  )}
                  <footer className="article-footer">
                    RELAY <span>Built for reliable delivery.</span>
                  </footer>
                </>
              )}
            </div>
          </main>
          <aside
            id="relay-assistant"
            className={`assistant ${chatPanel.fullscreen ? "is-fullscreen" : ""}`}
            role={chatPanel.fullscreen ? "dialog" : undefined}
            aria-modal={chatPanel.fullscreen || undefined}
            aria-labelledby="relay-chat-title"
          >
            <div className="assistant-heading">
              <span className="assistant-symbol">
                <Icon name="spark" size={20} />
              </span>
              <div>
                <h2 id="relay-chat-title">Ask Relay</h2>
                <p>Answers grounded in Relay documentation</p>
              </div>
              {chatPanel.expandButton}
            </div>
            {health && !ready && (
              <div className="setup-note">
                {!health.database_ready
                  ? "Start PostgreSQL and run the Relay migrations to enable conversations."
                  : !health.ai_configured
                    ? "Configure the selected provider API key to enable answers."
                    : "Build the Relay search index to enable answers."}
              </div>
            )}
            <ConversationPanel
              enabled={ready}
              fullscreen={chatPanel.fullscreen}
              articleCount={articles.length || 15}
              openSource={openSource}
            />
          </aside>
        </div>
      </div>
    </div>
  );
}
