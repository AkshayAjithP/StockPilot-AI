import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { BookOpen, ChevronDown, Download, Eye, Send, Sparkles } from "lucide-react";
import {
  askAiAssistant,
  getAiDocumentDownloadUrl,
  getAiDocumentPageUrl,
  listAiDocuments,
  type AiCitation,
  type AiKnowledgeDocument,
} from "../api/ai";
import { ApiError } from "../api/client";
import { AiMarkdown } from "../components/ai/AiMarkdown";
import { PdfViewerDialog } from "../components/ai/PdfViewerDialog";
import {
  Alert,
  Button,
  PageHeader,
  Select,
  Spinner,
  StatusBadge,
  Textarea,
} from "../components/ui";
import {
  RAG_ENGINES,
  RAG_ENGINE_LABELS,
  loadRagEngine,
  saveRagEngine,
  toRagEngine,
  type RagEngine,
} from "../utils/ragEngine";

interface ChatEntry {
  id: string;
  role: "user" | "assistant";
  content: string;
  grounded?: boolean;
  insufficientEvidence?: boolean;
  citations?: AiCitation[];
  ragEngine?: RagEngine;
  responseTimeMs?: number;
}

interface ViewerTarget {
  documentCode: string;
  documentTitle: string;
  version: string;
  pageCount: number;
  page: number;
}

const STARTER_QUESTIONS = [
  "What roles exist in StockPilot and what is each role's scope?",
  "How does StockPilot track inventory movements and prevent negative stock?",
  "How are Purchase Orders and Sales Orders structured in StockPilot?",
];

function formatPageLabel(c: AiCitation): string {
  return c.page_start === c.page_end
    ? `p. ${c.page_start}`
    : `pp. ${c.page_start}–${c.page_end}`;
}

function formatResponseTime(durationMs: number): string {
  return `${(Math.max(0, durationMs) / 1000).toFixed(2)} sec`;
}

export function AIAssistantPage() {
  const [messages, setMessages] = useState<ChatEntry[]>([]);
  const [question, setQuestion] = useState("");
  const [sending, setSending] = useState(false);
  const [ragEngine, setRagEngine] = useState<RagEngine>(loadRagEngine);
  const [error, setError] = useState<string | null>(null);
  const [documents, setDocuments] = useState<AiKnowledgeDocument[]>([]);
  const [docsLoading, setDocsLoading] = useState(true);
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [viewer, setViewer] = useState<ViewerTarget | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let active = true;
    listAiDocuments()
      .then((res) => {
        if (active) setDocuments(res.documents || []);
      })
      .catch(() => {
        if (active) setDocuments([]);
      })
      .finally(() => {
        if (active) setDocsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (messages.length > 0 || sending) {
      messagesEndRef.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, sending]);

  function openDocumentViewer(
    doc: {
      document_code: string;
      title: string;
      version: string;
      page_count: number;
    },
    page = 1,
  ) {
    setViewer({
      documentCode: doc.document_code,
      documentTitle: doc.title,
      version: doc.version,
      pageCount: doc.page_count,
      page,
    });
  }

  function openCitationViewer(c: AiCitation) {
    const known = documents.find((d) => d.document_code === c.document_code);
    setViewer({
      documentCode: c.document_code,
      documentTitle: c.document_title,
      version: c.version,
      pageCount: known?.page_count ?? Math.max(c.page_end, c.page_start, 30),
      page: c.page_start,
    });
  }

  function handleRagEngineChange(value: string) {
    const next = toRagEngine(value);
    setRagEngine(next);
    saveRagEngine(next);
  }

  async function submitQuestion(raw: string) {
    const trimmed = raw.trim();
    if (!trimmed || sending) return;

    setError(null);
    setQuestion("");
    setMessages((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: "user", content: trimmed },
    ]);
    setSending(true);

    const startedAt = performance.now();
    try {
      const res = await askAiAssistant(trimmed, undefined, ragEngine);
      const responseTimeMs = Math.max(0, performance.now() - startedAt);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: res.answer,
          grounded: res.grounded,
          insufficientEvidence: res.insufficient_evidence,
          citations: res.citations || [],
          ragEngine: res.rag_engine,
          responseTimeMs,
        },
      ]);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Unable to reach the AI Assistant right now. Please try again.",
      );
    } finally {
      setSending(false);
    }
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    void submitQuestion(question);
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void submitQuestion(question);
    }
  }

  const docCountLabel = `${documents.length} document${documents.length === 1 ? "" : "s"}`;

  return (
    <div className="sp-ai-page">
      <PageHeader
        title="AI Assistant"
        subtitle="Ask grounded questions about StockPilot using the shared knowledge base with page-level citations."
        actions={
          <div className="sp-ai-engine">
            <label htmlFor="sp-ai-engine-select" className="sp-label">
              RAG engine
            </label>
            <Select
              id="sp-ai-engine-select"
              value={ragEngine}
              onChange={(e) => handleRagEngineChange(e.target.value)}
              disabled={sending}
            >
              {RAG_ENGINES.map((engine) => (
                <option key={engine} value={engine}>
                  {RAG_ENGINE_LABELS[engine]}
                </option>
              ))}
            </Select>
          </div>
        }
      />

      {error ? (
        <div className="sp-ai-alert">
          <Alert variant="danger">{error}</Alert>
        </div>
      ) : null}

      <section className="sp-ai-workspace" aria-label="AI Assistant workspace">
        <div className="sp-ai-sources">
          <button
            type="button"
            className="sp-ai-sources-toggle"
            aria-expanded={sourcesOpen}
            aria-controls="sp-ai-sources-panel"
            onClick={() => setSourcesOpen((prev) => !prev)}
          >
            <span className="sp-ai-sources-label">
              <BookOpen size={15} aria-hidden="true" />
              <span>
                Knowledge Sources
                {docsLoading ? "" : ` · ${docCountLabel}`}
              </span>
              {docsLoading ? <Spinner /> : null}
            </span>
            <ChevronDown
              size={16}
              aria-hidden="true"
              className={`sp-ai-sources-chevron${sourcesOpen ? " is-open" : ""}`}
            />
          </button>

          {sourcesOpen ? (
            <div id="sp-ai-sources-panel" className="sp-ai-sources-list">
              {documents.length > 0 ? (
                documents.map((doc) => (
                  <div key={doc.document_code} className="sp-ai-source-row">
                    <div className="sp-ai-source-meta">
                      <span className="sp-mono-code">{doc.document_code}</span>
                      <span className="sp-ai-source-title">{doc.title}</span>
                      <StatusBadge variant="neutral">v{doc.version}</StatusBadge>
                      <span className="sp-ai-source-pages">
                        {doc.page_count} pages
                      </span>
                    </div>
                    <div className="sp-ai-source-actions">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => openDocumentViewer(doc, 1)}
                      >
                        <Eye size={13} /> View Document
                      </Button>
                      <a
                        href={getAiDocumentDownloadUrl(doc.document_code)}
                        download={`${doc.document_code}.pdf`}
                        className="sp-btn sp-btn-secondary sp-btn-sm"
                      >
                        <Download size={13} /> Download
                      </a>
                    </div>
                  </div>
                ))
              ) : !docsLoading ? (
                <div className="sp-ai-sources-empty">
                  No knowledge documents are currently indexed.
                </div>
              ) : null}
            </div>
          ) : null}
        </div>

        <div
          className="sp-ai-messages"
          aria-label="Conversation history"
        >
          {messages.length === 0 ? (
            <div className="sp-ai-welcome">
              <div className="sp-ai-welcome-icon" aria-hidden="true">
                <Sparkles size={18} />
              </div>
              <h2 className="sp-ai-welcome-title">
                Ask a question about StockPilot
              </h2>
              <p className="sp-ai-welcome-desc">
                Answers are grounded in your indexed knowledge base with
                clickable PDF page citations.
              </p>
              <div className="sp-ai-chips" role="group" aria-label="Suggested questions">
                {STARTER_QUESTIONS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    className="sp-ai-chip"
                    onClick={() => void submitQuestion(q)}
                    disabled={sending}
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`sp-ai-message ${
                  msg.role === "user"
                    ? "sp-ai-message-user"
                    : "sp-ai-message-assistant"
                }`}
              >
                <div className="sp-ai-message-meta">
                  <strong>
                    {msg.role === "user" ? "You" : "StockPilot AI"}
                  </strong>
                  {msg.ragEngine ? (
                    <StatusBadge variant="neutral">
                      {RAG_ENGINE_LABELS[msg.ragEngine]}
                    </StatusBadge>
                  ) : null}
                  {msg.role === "assistant" && msg.insufficientEvidence ? (
                    <StatusBadge variant="warning">
                      Insufficient evidence
                    </StatusBadge>
                  ) : null}
                  {msg.role === "assistant" && msg.grounded ? (
                    <StatusBadge variant="success">Grounded</StatusBadge>
                  ) : null}
                  {msg.role === "assistant" &&
                  msg.responseTimeMs !== undefined ? (
                    <span className="sp-ai-response-time">
                      {formatResponseTime(msg.responseTimeMs)}
                    </span>
                  ) : null}
                </div>
                {msg.role === "assistant" ? (
                  <div className="sp-ai-message-body sp-ai-md">
                    <AiMarkdown content={msg.content} />
                  </div>
                ) : (
                  <div className="sp-ai-message-body">{msg.content}</div>
                )}

                {msg.role === "assistant" &&
                msg.citations &&
                msg.citations.length > 0 ? (
                  <div className="sp-ai-citations" aria-label="Citations">
                    <span className="sp-ai-citations-label">Sources</span>
                    <div className="sp-ai-citations-list">
                      {msg.citations.map((c, idx) => (
                        <a
                          key={`${c.document_code}-${c.page_start}-${idx}`}
                          href={getAiDocumentPageUrl(
                            c.document_code,
                            c.page_start,
                          )}
                          target="_blank"
                          rel="noopener noreferrer"
                          onClick={(e) => {
                            e.preventDefault();
                            openCitationViewer(c);
                          }}
                          className="sp-btn sp-btn-secondary sp-ai-citation-link"
                        >
                          <span className="sp-mono-code">
                            {c.document_code}
                          </span>
                          <span>
                            {c.document_title} (v{c.version},{" "}
                            {formatPageLabel(c)})
                            {c.section_heading
                              ? ` · ${c.section_heading}`
                              : ""}
                          </span>
                          <Eye size={11} />
                        </a>
                      ))}
                    </div>
                  </div>
                ) : null}
              </div>
            ))
          )}

          {sending ? (
            <div className="sp-ai-thinking" role="status">
              <Spinner /> Searching knowledge base and drafting answer…
            </div>
          ) : null}
          <div ref={messagesEndRef} />
        </div>

        <form onSubmit={handleFormSubmit} className="sp-ai-composer">
          <div className="sp-ai-composer-field">
            <Textarea
              aria-label="Ask StockPilot AI"
              rows={1}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask about StockPilot… (Enter to send)"
              disabled={sending}
            />
          </div>
          <Button
            type="submit"
            className="sp-ai-composer-send"
            disabled={sending || !question.trim()}
          >
            <Send size={14} /> Send
          </Button>
        </form>
      </section>

      {viewer ? (
        <PdfViewerDialog
          open={Boolean(viewer)}
          onClose={() => setViewer(null)}
          documentCode={viewer.documentCode}
          documentTitle={viewer.documentTitle}
          version={viewer.version}
          pageCount={viewer.pageCount}
          initialPage={viewer.page}
        />
      ) : null}
    </div>
  );
}
