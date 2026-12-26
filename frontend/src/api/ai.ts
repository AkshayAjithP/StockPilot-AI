import { DEFAULT_RAG_ENGINE, RAG_ENGINE_LABELS, type RagEngine } from "../utils/ragEngine";
import { API_BASE_URL, ApiError, apiRequest } from "./client";

export interface AiCitation {
  document_title: string;
  document_code: string;
  version: string;
  page_start: number;
  page_end: number;
  section_heading?: string | null;
  similarity?: number | null;
}

export interface AiAskResponse {
  answer: string;
  grounded: boolean;
  insufficient_evidence: boolean;
  citations: AiCitation[];
  embedding_model: string;
  chat_model: string;
  rag_engine: RagEngine;
}

export interface AiKnowledgeDocument {
  document_code: string;
  title: string;
  version: string;
  scope: string;
  page_count: number;
  chunk_count: number;
  embedding_model: string;
  embedding_dim: number;
}

export interface AiDocumentsResponse {
  documents: AiKnowledgeDocument[];
}

export async function askAiAssistant(
  question: string,
  topK?: number,
  ragEngine: RagEngine = DEFAULT_RAG_ENGINE,
): Promise<AiAskResponse> {
  const response = await apiRequest<Partial<AiAskResponse>>("/api/v1/ai/ask", {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify({
      question,
      ...(topK !== undefined ? { top_k: topK } : {}),
      rag_engine: ragEngine,
    }),
  });
  // A backend from before this option ignores rag_engine, reports none, and always uses Rust.
  const answeredBy = response.rag_engine ?? "rust";
  if (answeredBy !== ragEngine) {
    throw new ApiError(
      `The server did not use ${RAG_ENGINE_LABELS[ragEngine]} for this question, so the answer is not shown.`,
      0,
    );
  }
  return { ...response, rag_engine: answeredBy } as AiAskResponse;
}

export function listAiDocuments(): Promise<AiDocumentsResponse> {
  return apiRequest<AiDocumentsResponse>("/api/v1/ai/documents", {
    method: "GET",
  });
}

export function getAiDocumentPageUrl(
  documentCode: string,
  page?: number,
  zoom?: number,
): string {
  const base = `${API_BASE_URL}/api/v1/ai/documents/${encodeURIComponent(documentCode)}`;
  const fragments: string[] = [];
  if (page && page >= 1) fragments.push(`page=${page}`);
  if (zoom && zoom > 0) fragments.push(`zoom=${zoom}`);
  return fragments.length > 0 ? `${base}#${fragments.join("&")}` : base;
}

export function getAiDocumentDownloadUrl(documentCode: string): string {
  return `${API_BASE_URL}/api/v1/ai/documents/${encodeURIComponent(documentCode)}?download=true`;
}
