/** Pure URL, heading, and layout rules shared by the workspace and its tests. */
export function articleHref(articleId: string, anchor = "") {
  return `?article=${encodeURIComponent(articleId)}${anchor ? `#${encodeURIComponent(anchor)}` : ""}`;
}

export function readArticleLocation(search: string, hash: string) {
  let anchor = hash.replace(/^#/, "");
  try {
    anchor = decodeURIComponent(anchor);
  } catch {
    /* Malformed fragments stay literal. */
  }
  return {
    articleId: new URLSearchParams(search).get("article") || "RL-00",
    anchor,
  };
}

export function headingSlug(text: string) {
  return (
    text
      .toLowerCase()
      .normalize("NFKC")
      .replace(/[^\p{L}\p{N}\s_-]/gu, "")
      .trim()
      .replace(/[\s_]+/g, "-") || "section"
  );
}

type HeadingNode = {
  type: string;
  tagName?: string;
  value?: string;
  properties?: Record<string, unknown>;
  children?: HeadingNode[];
};
export function sectionAnchors() {
  return (tree: HeadingNode) => {
    const used = new Set<string>();
    function text(node: HeadingNode): string {
      return node.value || node.children?.map(text).join("") || "";
    }
    function visit(node: HeadingNode) {
      if (/^h[1-6]$/.test(node.tagName || "")) {
        const base = headingSlug(text(node));
        let id = base;
        for (let suffix = 1; used.has(id); suffix++) id = `${base}-${suffix}`;
        used.add(id);
        node.properties = { ...node.properties, id };
      }
      node.children?.forEach(visit);
    }
    visit(tree);
  };
}

export function documentationLink(
  href: string,
  current: { url: string; article_id: string },
  articles: { url: string; article_id: string }[],
) {
  try {
    const url = new URL(href, current.url);
    const article = articles.find((a) => {
      const canonical = new URL(a.url);
      return (
        canonical.origin === url.origin &&
        canonical.pathname.replace(/\/$/, "") ===
          url.pathname.replace(/\/$/, "")
      );
    });
    if (!article) return null;
    return {
      articleId: article.article_id,
      anchor: readArticleLocation("", url.hash).anchor,
    };
  } catch {
    return null;
  }
}

export function chatBounds(available: number) {
  const min = Math.round(Math.min(300, available / 2));
  return {
    min,
    max: Math.max(min, Math.min(760, Math.round(available - 360))),
  };
}
export function clampChatWidth(
  width: number,
  bounds: { min: number; max: number },
) {
  return Math.round(Math.min(bounds.max, Math.max(bounds.min, width)));
}
