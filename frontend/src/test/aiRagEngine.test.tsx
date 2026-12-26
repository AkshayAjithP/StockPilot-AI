import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AIAssistantPage } from "../pages/AIAssistantPage";

const KEY = "sp:ai-rag-engine";

type Reply = { status?: number; body: Record<string, unknown> };

/** Answers with the requested engine unless a test overrides the reply. */
function mockApi(reply?: (request: Record<string, unknown>) => Reply | Promise<Reply>) {
  const asked: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (!String(input).endsWith("/api/v1/ai/ask")) {
        return new Response(JSON.stringify({ documents: [] }), { status: 200 });
      }
      const request = JSON.parse(String(init?.body)) as Record<string, unknown>;
      asked.push(request);
      const { status = 200, body } = reply ? await reply(request) : answer(request.rag_engine);
      return new Response(JSON.stringify(body), { status });
    }),
  );
  return asked;
}

function answer(engine: unknown): Reply {
  return {
    body: {
      answer: `Answer number from ${String(engine)}`,
      grounded: true,
      insufficient_evidence: false,
      citations: [],
      embedding_model: "emb",
      chat_model: "llm",
      ...(engine === undefined ? {} : { rag_engine: engine }),
    },
  };
}

function open() {
  render(
    <MemoryRouter>
      <AIAssistantPage />
    </MemoryRouter>,
  );
  return screen.getByRole<HTMLSelectElement>("combobox", { name: "RAG engine" });
}

async function send(user: ReturnType<typeof userEvent.setup>, text: string) {
  await user.type(screen.getByLabelText("Ask StockPilot AI"), text);
  await user.click(screen.getByRole("button", { name: "Send" }));
}

function messageWith(text: string) {
  return within(screen.getByText(text).closest<HTMLElement>(".sp-ai-message")!);
}

describe("RAG engine selector", () => {
  beforeEach(() => window.localStorage.clear());

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("starts with Rust, sits in the page header and labels the answer", async () => {
    const asked = mockApi();
    const user = userEvent.setup();
    const select = open();
    expect(select).toHaveValue("rust");
    expect(select.closest(".sp-page-header-actions")).not.toBeNull();
    expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Rust RAG",
      "Python RAG",
    ]);

    await send(user, "What roles exist?");
    await screen.findByText("Answer number from rust");
    expect(asked).toEqual([{ question: "What roles exist?", rag_engine: "rust" }]);
    expect(messageWith("Answer number from rust").getByText("Rust RAG")).toBeInTheDocument();
    expect(messageWith("What roles exist?").queryByText("Rust RAG")).not.toBeInTheDocument();
  });

  it("remembers the choice in this browser", async () => {
    mockApi();
    const user = userEvent.setup();
    await user.selectOptions(open(), "Python RAG");
    expect(window.localStorage.getItem(KEY)).toBe("python");
    cleanup();
    expect(open()).toHaveValue("python");
  });

  it.each(["go", "", "Python", '"python"'])("treats the saved value %j as Rust", async (saved) => {
    window.localStorage.setItem(KEY, saved);
    const asked = mockApi();
    const user = userEvent.setup();
    expect(open()).toHaveValue("rust");
    await send(user, "Hi");
    await screen.findByText("Answer number from rust");
    expect(asked[0].rag_engine).toBe("rust");
  });

  it("still works when browser storage is blocked", async () => {
    const blocked = () => {
      throw new DOMException("blocked", "SecurityError");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked);
    const asked = mockApi();
    const user = userEvent.setup();
    const select = open();
    expect(select).toHaveValue("rust");
    await user.selectOptions(select, "python");
    await send(user, "Hi");
    await screen.findByText("Answer number from python");
    expect(asked[0].rag_engine).toBe("python");
  });

  it("uses the choice for starter questions and locks while loading", async () => {
    let finish: () => void = () => {};
    const gate = new Promise<void>((resolve) => (finish = resolve));
    const asked = mockApi(async (request) => {
      await gate;
      return answer(request.rag_engine);
    });
    const user = userEvent.setup();
    const select = open();
    await user.selectOptions(select, "python");
    await user.click(screen.getByRole("button", { name: /What roles exist/ }));
    expect(asked[0].rag_engine).toBe("python");
    expect(select).toBeDisabled();
    finish();
    await screen.findByText("Answer number from python");
    expect(select).toBeEnabled();
  });

  it("keeps the conversation and each answer's label after switching", async () => {
    mockApi();
    const user = userEvent.setup();
    const select = open();
    await send(user, "First");
    await screen.findByText("Answer number from rust");
    await user.selectOptions(select, "python");
    await send(user, "Second");
    await screen.findByText("Answer number from python");
    expect(messageWith("Answer number from rust").getByText("Rust RAG")).toBeInTheDocument();
    expect(messageWith("Answer number from python").getByText("Python RAG")).toBeInTheDocument();
  });

  it.each([
    ["python", "rust"],
    ["python", undefined],
    ["rust", "python"],
  ])("does not show an answer when %s was asked but %s replied", async (wanted, got) => {
    window.localStorage.setItem(KEY, wanted);
    mockApi(() => answer(got));
    const user = userEvent.setup();
    open();
    await send(user, "Hi");
    expect(await screen.findByText(/The server did not use (Python|Rust) RAG/)).toBeInTheDocument();
    expect(screen.queryByText(/Answer number/)).not.toBeInTheDocument();
  });

  it("accepts a Rust answer from an older backend that reports no engine", async () => {
    mockApi(() => answer(undefined));
    const user = userEvent.setup();
    open();
    await send(user, "Hi");
    await screen.findByText("Answer number from undefined");
    expect(messageWith("Answer number from undefined").getByText("Rust RAG")).toBeInTheDocument();
  });

  it("shows the error when Python is disabled and lets the user switch back", async () => {
    window.localStorage.setItem(KEY, "python");
    const detail =
      "Python RAG is not available. Choose Rust RAG or contact your administrator.";
    const asked = mockApi((request) =>
      request.rag_engine === "python" ? { status: 503, body: { detail } } : answer("rust"),
    );
    const user = userEvent.setup();
    const select = open();
    await send(user, "Hi");
    expect(await screen.findByText(detail)).toBeInTheDocument();
    expect(asked).toHaveLength(1); // No automatic fallback.
    expect(select).toHaveValue("python");

    await user.selectOptions(select, "rust");
    await send(user, "Again");
    await screen.findByText("Answer number from rust");
    await waitFor(() => expect(screen.queryByText(detail)).not.toBeInTheDocument());
  });

  it("can be reached with the keyboard", async () => {
    mockApi();
    const user = userEvent.setup();
    const select = open();
    await user.tab();
    expect(select).toHaveFocus();
  });
});
