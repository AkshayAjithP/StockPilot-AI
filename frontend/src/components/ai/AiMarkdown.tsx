import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

const ALLOWED_PROTOCOLS = new Set(["http:", "https:", "mailto:"]);
// Match ASCII control chars and whitespace before checking protocol prefixes.
const CONTROL_CHARS = /[\u0000-\u001f\u007f]/g;

export function sanitizeMarkdownUrl(rawUrl: string): string {
  const cleaned = rawUrl.replace(CONTROL_CHARS, "").trim();
  if (!cleaned) return "";
  if (cleaned.startsWith("#")) return cleaned;
  if (cleaned.startsWith("/") && !cleaned.startsWith("//")) return cleaned;
  try {
    const parsed = new URL(cleaned);
    if (!ALLOWED_PROTOCOLS.has(parsed.protocol)) return "";
    return parsed.toString();
  } catch {
    return "";
  }
}

const MARKDOWN_COMPONENTS: Components = {
  a({ href, children }) {
    const safeHref = href ? sanitizeMarkdownUrl(href) : "";
    if (!safeHref) {
      return <span>{children}</span>;
    }
    const isExternal = /^https?:/i.test(safeHref);
    return (
      <a
        href={safeHref}
        {...(isExternal ? { target: "_blank", rel: "noopener noreferrer" } : {})}
      >
        {children}
      </a>
    );
  },
  img({ alt }) {
    return alt ? <span>{alt}</span> : null;
  },
  table({ children }) {
    return (
      <div
        className="sp-ai-md-table-wrap"
        tabIndex={0}
        role="region"
        aria-label="Table"
      >
        <table>{children}</table>
      </div>
    );
  },
  pre({ children }) {
    return (
      <pre className="sp-ai-md-pre" tabIndex={0}>
        {children}
      </pre>
    );
  },
};

interface AiMarkdownProps {
  content: string;
}

export function AiMarkdown({ content }: AiMarkdownProps) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      urlTransform={sanitizeMarkdownUrl}
      components={MARKDOWN_COMPONENTS}
      skipHtml
    >
      {content}
    </ReactMarkdown>
  );
}
