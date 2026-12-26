export type RagEngine = "rust" | "python";

export const DEFAULT_RAG_ENGINE: RagEngine = "rust";

export const RAG_ENGINE_LABELS: Record<RagEngine, string> = {
  rust: "Rust RAG",
  python: "Python RAG",
};

export const RAG_ENGINES = Object.keys(RAG_ENGINE_LABELS) as RagEngine[];

const STORAGE_KEY = "sp:ai-rag-engine";

export function toRagEngine(value: unknown): RagEngine {
  return RAG_ENGINES.find((engine) => engine === value) ?? DEFAULT_RAG_ENGINE;
}

/** The choice belongs to this browser, not to the signed-in user. */
export function loadRagEngine(): RagEngine {
  try {
    return toRagEngine(window.localStorage.getItem(STORAGE_KEY));
  } catch {
    return DEFAULT_RAG_ENGINE;
  }
}

export function saveRagEngine(engine: RagEngine): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, engine);
  } catch {
    // Storage can be full or blocked. The choice still works until the page closes.
  }
}
