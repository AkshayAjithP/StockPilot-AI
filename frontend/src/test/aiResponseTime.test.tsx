import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AIAssistantPage } from "../pages/AIAssistantPage";

function openAssistant() {
  render(
    <MemoryRouter>
      <AIAssistantPage />
    </MemoryRouter>,
  );
  return screen.getByRole<HTMLSelectElement>("combobox", { name: "RAG engine" });
}

async function ask(user: ReturnType<typeof userEvent.setup>, text: string) {
  await user.type(screen.getByLabelText("Ask StockPilot AI"), text);
  await user.click(screen.getByRole("button", { name: "Send" }));
}

function messageContaining(text: string) {
  return within(screen.getByText(text).closest<HTMLElement>(".sp-ai-message")!);
}

describe("AI Assistant response-time measurement", () => {
  beforeEach(() => window.localStorage.clear());

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("displays distinct formatted durations for Rust and Python answers", async () => {
    let now = 1000;
    vi.spyOn(performance, "now").mockImplementation(() => now);

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (!String(input).endsWith("/api/v1/ai/ask")) {
          return new Response(JSON.stringify({ documents: [] }), { status: 200 });
        }
        const req = JSON.parse(String(init?.body)) as { rag_engine: string };
        now += req.rag_engine === "rust" ? 3160 : 1420;
        return new Response(
          JSON.stringify({
            answer: `Reply from **${req.rag_engine}**`,
            grounded: true,
            insufficient_evidence: false,
            citations: [],
            embedding_model: "emb",
            chat_model: "llm",
            rag_engine: req.rag_engine,
          }),
          { status: 200 },
        );
      }),
    );

    const user = userEvent.setup();
    const select = openAssistant();

    await ask(user, "First question");
    await screen.findByText("rust");
    const rustMsg = messageContaining("rust");
    expect(rustMsg.getByText("Rust RAG")).toBeInTheDocument();
    expect(rustMsg.getByText("Grounded")).toBeInTheDocument();
    expect(rustMsg.getByText("3.16 sec")).toBeInTheDocument();

    await user.selectOptions(select, "python");
    await ask(user, "Second question");
    await screen.findByText("python");

    const pyMsg = messageContaining("python");
    expect(pyMsg.getByText("Python RAG")).toBeInTheDocument();
    expect(pyMsg.getByText("1.42 sec")).toBeInTheDocument();

    // Earlier Rust answer retains its own duration
    expect(messageContaining("rust").getByText("3.16 sec")).toBeInTheDocument();
    expect(messageContaining("First question").queryByText(/sec$/)).not.toBeInTheDocument();
  });

  it("does not display a response time when the API request fails", async () => {
    vi.spyOn(performance, "now").mockReturnValueOnce(1000).mockReturnValueOnce(4500);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        if (!String(input).endsWith("/api/v1/ai/ask")) {
          return new Response(JSON.stringify({ documents: [] }), { status: 200 });
        }
        return new Response(
          JSON.stringify({ detail: "Python RAG is temporarily unavailable." }),
          { status: 503 },
        );
      }),
    );

    const user = userEvent.setup();
    openAssistant();
    await ask(user, "Will fail");

    expect(
      await screen.findByText("Python RAG is temporarily unavailable."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/\d+\.\d{2} sec/)).not.toBeInTheDocument();
  });

  it("does not display a response time on engine mismatch errors", async () => {
    window.localStorage.setItem("sp:ai-rag-engine", "python");
    vi.spyOn(performance, "now").mockReturnValueOnce(2000).mockReturnValueOnce(3800);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        if (!String(input).endsWith("/api/v1/ai/ask")) {
          return new Response(JSON.stringify({ documents: [] }), { status: 200 });
        }
        return new Response(
          JSON.stringify({
            answer: "Wrong engine",
            grounded: true,
            insufficient_evidence: false,
            citations: [],
            embedding_model: "emb",
            chat_model: "llm",
            rag_engine: "rust",
          }),
          { status: 200 },
        );
      }),
    );

    const user = userEvent.setup();
    openAssistant();
    await ask(user, "Mismatch test");

    expect(
      await screen.findByText(/The server did not use Python RAG/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/\d+\.\d{2} sec/)).not.toBeInTheDocument();
  });
});
