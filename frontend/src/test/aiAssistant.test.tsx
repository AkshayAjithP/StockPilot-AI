import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { API_BASE_URL } from "../api/client";
import { FloatingAiLauncher } from "../components/layout/FloatingAiLauncher";
import { AIAssistantPage } from "../pages/AIAssistantPage";

describe("AIAssistantPage (Phase E RAG)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("loads documents, submits a question, renders grounded answer and clickable page citation", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/ai/documents")) {
        return new Response(
          JSON.stringify({
            documents: [
              {
                document_code: "SP-KB-01",
                title: "StockPilot System Overview",
                version: "1.0",
                scope: "GLOBAL",
                page_count: 30,
                chunk_count: 82,
                embedding_model: "openai/text-embedding-3-small",
                embedding_dim: 1536,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/ai/ask")) {
        return new Response(
          JSON.stringify({
            answer: "StockPilot has four roles: superadmin, company_admin, warehouse_manager, and warehouse_staff.",
            grounded: true,
            insufficient_evidence: false,
            citations: [
              {
                document_title: "StockPilot System Overview",
                document_code: "SP-KB-01",
                version: "1.0",
                page_start: 4,
                page_end: 4,
                section_heading: "3.3 How users work in StockPilot",
                similarity: 0.91,
              },
            ],
            embedding_model: "openai/text-embedding-3-small",
            chat_model: "openai/gpt-4o-mini",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("not found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <AIAssistantPage />
      </MemoryRouter>,
    );

    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /Knowledge Sources · 1 document/i }),
      ).toBeInTheDocument(),
    );

    // Collapsed by default; redundant header buttons removed
    const sourcesToggle = screen.getByRole("button", {
      name: /Knowledge Sources · 1 document/i,
    });
    expect(sourcesToggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: /download pdf/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /view document/i })).not.toBeInTheDocument();

    // Expanding shows document metadata, View Document, and Download actions
    await user.click(sourcesToggle);
    expect(sourcesToggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("SP-KB-01")).toBeInTheDocument();
    expect(screen.getByText("30 pages")).toBeInTheDocument();

    const downloadLinks = screen.getAllByRole("link", { name: /download/i });
    expect(downloadLinks[0]).toHaveAttribute(
      "href",
      `${API_BASE_URL}/api/v1/ai/documents/SP-KB-01?download=true`,
    );

    // Collapse again before chatting
    await user.click(sourcesToggle);
    expect(sourcesToggle).toHaveAttribute("aria-expanded", "false");

    const input = screen.getByLabelText("Ask StockPilot AI");
    await user.type(input, "What roles exist?");
    await user.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() =>
      expect(
        screen.getByText(/StockPilot has four roles/i),
      ).toBeInTheDocument(),
    );

    expect(screen.getByText("Grounded")).toBeInTheDocument();
    const citeLink = screen.getByRole("link", {
      name: /StockPilot System Overview \(v1\.0, p\. 4\)/i,
    });
    expect(citeLink).toHaveAttribute(
      "href",
      `${API_BASE_URL}/api/v1/ai/documents/SP-KB-01#page=4`,
    );

    // Clicking citation opens embedded PDF viewer at page 4 with navigation & zoom
    await user.click(citeLink);
    const frame = await screen.findByTitle("StockPilot System Overview PDF viewer");
    expect(frame).toHaveAttribute(
      "src",
      `${API_BASE_URL}/api/v1/ai/documents/SP-KB-01#page=4&zoom=100`,
    );

    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(screen.getByTitle("StockPilot System Overview PDF viewer")).toHaveAttribute(
      "src",
      `${API_BASE_URL}/api/v1/ai/documents/SP-KB-01#page=5&zoom=100`,
    );

    await user.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(screen.getByTitle("StockPilot System Overview PDF viewer")).toHaveAttribute(
      "src",
      `${API_BASE_URL}/api/v1/ai/documents/SP-KB-01#page=5&zoom=125`,
    );
  });

  it("renders all 4 collapsible knowledge sources and submits suggested question chip", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/ai/documents")) {
        return new Response(
          JSON.stringify({
            documents: [
              { document_code: "SP-KB-01", title: "StockPilot System Overview", version: "1.0", scope: "GLOBAL", page_count: 30, chunk_count: 82, embedding_model: "openai/text-embedding-3-small", embedding_dim: 1536 },
              { document_code: "SP-KB-02", title: "StockPilot Inventory Operations & Business Rules", version: "1.0", scope: "GLOBAL", page_count: 13, chunk_count: 43, embedding_model: "openai/text-embedding-3-small", embedding_dim: 1536 },
              { document_code: "SP-KB-03", title: "StockPilot Administration, Master Data & Access Control", version: "1.0", scope: "GLOBAL", page_count: 11, chunk_count: 22, embedding_model: "openai/text-embedding-3-small", embedding_dim: 1536 },
              { document_code: "SP-KB-04", title: "StockPilot Procurement, Sales & Order Management", version: "1.0", scope: "GLOBAL", page_count: 8, chunk_count: 23, embedding_model: "openai/text-embedding-3-small", embedding_dim: 1536 },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/ai/ask")) {
        return new Response(
          JSON.stringify({
            answer: "Inventory movements are recorded in the immutable stock ledger.",
            grounded: true,
            insufficient_evidence: false,
            citations: [],
            embedding_model: "openai/text-embedding-3-small",
            chat_model: "openai/gpt-4o-mini",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("not found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <AIAssistantPage />
      </MemoryRouter>,
    );

    const toggle = await screen.findByRole("button", {
      name: /Knowledge Sources · 4 documents/i,
    });
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    await user.click(toggle);
    expect(screen.getAllByRole("button", { name: /view document/i })).toHaveLength(4);
    expect(screen.getAllByRole("link", { name: /download/i })).toHaveLength(4);
    expect(screen.getByText("SP-KB-04")).toBeInTheDocument();

    // Clicking a suggested question chip submits it directly
    await user.click(
      screen.getByRole("button", {
        name: /How does StockPilot track inventory movements/i,
      }),
    );

    await waitFor(() =>
      expect(
        screen.getByText(/immutable stock ledger/i),
      ).toBeInTheDocument(),
    );
  });

  it("shows insufficient evidence badge and handles API errors", async () => {
    let callCount = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/ai/documents")) {
        return new Response(JSON.stringify({ documents: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      callCount += 1;
      if (callCount === 1) {
        return new Response(
          JSON.stringify({
            answer: "The StockPilot knowledge base does not contain enough information.",
            grounded: false,
            insufficient_evidence: true,
            citations: [],
            embedding_model: "openai/text-embedding-3-small",
            chat_model: "openai/gpt-4o-mini",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({ detail: "AI Assistant service is temporarily unavailable." }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <AIAssistantPage />
      </MemoryRouter>,
    );

    const input = screen.getByLabelText("Ask StockPilot AI");
    await user.type(input, "What is the capital of Mars?");
    await user.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() =>
      expect(screen.getByText("Insufficient evidence")).toBeInTheDocument(),
    );

    await user.type(input, "Trigger error");
    await user.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() =>
      expect(
        screen.getByText(/temporarily unavailable/i),
      ).toBeInTheDocument(),
    );
  });

  it("FloatingAiLauncher shows tooltip, navigates to /dashboard/ai-assistant, and hides on assistant route", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/dashboard/products"]}>
        <Routes>
          <Route path="/dashboard/products" element={<FloatingAiLauncher />} />
          <Route
            path="/dashboard/ai-assistant"
            element={
              <>
                <div>AI Assistant Destination</div>
                <FloatingAiLauncher />
              </>
            }
          />
        </Routes>
      </MemoryRouter>,
    );

    const fab = screen.getByRole("button", { name: "Ask StockPilot AI" });
    expect(fab).toHaveAttribute("title", "Ask StockPilot AI");
    expect(screen.getByRole("tooltip")).toHaveTextContent("Ask StockPilot AI");

    await user.click(fab);
    await waitFor(() =>
      expect(screen.getByText("AI Assistant Destination")).toBeInTheDocument(),
    );
    expect(screen.queryByRole("button", { name: "Ask StockPilot AI" })).not.toBeInTheDocument();
  });
});
