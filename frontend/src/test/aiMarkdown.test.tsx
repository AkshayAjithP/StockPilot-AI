import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AiMarkdown, sanitizeMarkdownUrl } from "../components/ai/AiMarkdown";
import { AIAssistantPage } from "../pages/AIAssistantPage";

describe("AiMarkdown", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders headings, bold, italic, lists, nested lists, code, blockquotes, tables, and safe links", () => {
    const markdown = [
      "## Roles Overview",
      "",
      "StockPilot enforces **strict RBAC** and *tenant isolation*.",
      "",
      "1. Super Admin",
      "   - Platform scope",
      "   - All companies",
      "2. Company Admin",
      "",
      "Use `insufficient_stock_override = true`:",
      "",
      "```json",
      '{"override": true}',
      "```",
      "",
      "> Only authorized admins can approve.",
      "",
      "| Role | Approve SO |",
      "| --- | --- |",
      "| superadmin | Yes |",
      "| warehouse_manager | No |",
      "",
      "See [Docs](https://stockpilot.cloud.run/docs) and [Local](/dashboard/ai-assistant).",
    ].join("\n");

    const { container } = render(<AiMarkdown content={markdown} />);

    expect(screen.getByRole("heading", { level: 2, name: "Roles Overview" })).toBeInTheDocument();
    expect(screen.getByText("strict RBAC").tagName).toBe("STRONG");
    expect(screen.getByText("tenant isolation").tagName).toBe("EM");

    const ordered = container.querySelector("ol");
    expect(ordered).not.toBeNull();
    expect(ordered?.querySelector("ul")).not.toBeNull();
    expect(screen.getByText("Platform scope")).toBeInTheDocument();

    expect(screen.getByText("insufficient_stock_override = true").tagName).toBe("CODE");
    const pre = container.querySelector("pre.sp-ai-md-pre");
    expect(pre).not.toBeNull();
    expect(pre?.getAttribute("tabindex")).toBe("0");
    expect(pre?.textContent).toContain('"override": true');

    expect(container.querySelector("blockquote")?.textContent).toContain("Only authorized admins");

    const tableRegion = screen.getByRole("region", { name: "Table" });
    expect(tableRegion).toHaveAttribute("tabindex", "0");
    expect(within(tableRegion).getByRole("columnheader", { name: "Approve SO" })).toBeInTheDocument();
    expect(within(tableRegion).getByRole("cell", { name: "warehouse_manager" })).toBeInTheDocument();

    const ext = screen.getByRole("link", { name: "Docs" });
    expect(ext).toHaveAttribute("href", "https://stockpilot.cloud.run/docs");
    expect(ext).toHaveAttribute("target", "_blank");
    expect(ext).toHaveAttribute("rel", "noopener noreferrer");

    const rel = screen.getByRole("link", { name: "Local" });
    expect(rel).toHaveAttribute("href", "/dashboard/ai-assistant");
    expect(rel).not.toHaveAttribute("target");
  });

  it("blocks raw HTML, scripts, images, and unsafe URLs", () => {
    const unsafe = [
      '<script>window.__xss = true;</script>',
      '<img src="x" onerror="window.__xss = true" />',
      '<iframe src="https://evil.example"></iframe>',
      '<svg onload="window.__xss = true"></svg>',
      '<a href="javascript:alert(1)" onclick="alert(1)">Raw link</a>',
      "[Bad JS](javascript:alert(1))",
      "[Bad Data](data:text/html,<script>alert(1)</script>)",
      "[Bad VB](vbscript:msgbox(1))",
      "[Bad Proto](//evil.example/steal)",
      "![Tracking pixel](https://evil.example/pixel.png)",
    ].join("\n\n");

    const { container } = render(<AiMarkdown content={unsafe} />);

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("iframe")).toBeNull();
    expect(container.querySelector("svg")).toBeNull();
    expect(container.querySelector("a")).toBeNull();
    expect((window as unknown as Record<string, unknown>).__xss).toBeUndefined();
    expect(screen.getByText("Bad JS")).toBeInTheDocument();
    expect(screen.getByText("Tracking pixel")).toBeInTheDocument();
  });

  it("sanitizes URL protocols strictly", () => {
    expect(sanitizeMarkdownUrl("https://example.com/a")).toBe("https://example.com/a");
    expect(sanitizeMarkdownUrl("http://example.com")).toBe("http://example.com/");
    expect(sanitizeMarkdownUrl("mailto:help@stockpilot.cloud.run")).toBe(
      "mailto:help@stockpilot.cloud.run",
    );
    expect(sanitizeMarkdownUrl("/dashboard/products")).toBe("/dashboard/products");
    expect(sanitizeMarkdownUrl("#section-1")).toBe("#section-1");
    expect(sanitizeMarkdownUrl("javascript:alert(1)")).toBe("");
    expect(sanitizeMarkdownUrl("java\tscript:alert(1)")).toBe("");
    expect(sanitizeMarkdownUrl("data:text/html;base64,PHNjcmlwdD4=")).toBe("");
    expect(sanitizeMarkdownUrl("vbscript:msgbox(1)")).toBe("");
    expect(sanitizeMarkdownUrl("//evil.example/path")).toBe("");
  });

  it("renders Markdown only in assistant messages while keeping user text plain and badges intact", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        if (!String(input).endsWith("/api/v1/ai/ask")) {
          return new Response(JSON.stringify({ documents: [] }), { status: 200 });
        }
        return new Response(
          JSON.stringify({
            answer: "**Yes**, roles include:\n- `superadmin`\n- *company_admin*",
            grounded: true,
            insufficient_evidence: false,
            citations: [
              {
                document_title: "StockPilot System Overview",
                document_code: "SP-KB-01",
                version: "1.0",
                page_start: 5,
                page_end: 5,
                section_heading: "3.3 Roles",
              },
            ],
            embedding_model: "emb",
            chat_model: "llm",
            rag_engine: "rust",
          }),
          { status: 200 },
        );
      }),
    );

    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <AIAssistantPage />
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText("Ask StockPilot AI"), "Check **literal** text");
    await user.click(screen.getByRole("button", { name: "Send" }));

    const userMsg = (await screen.findByText("Check **literal** text")).closest<HTMLElement>(
      ".sp-ai-message-user",
    )!;
    expect(userMsg.querySelector(".sp-ai-message-body strong")).toBeNull();

    const assistantMsg = (await screen.findByText("superadmin")).closest<HTMLElement>(
      ".sp-ai-message-assistant",
    )!;
    expect(within(assistantMsg).getByText("Yes").tagName).toBe("STRONG");
    expect(within(assistantMsg).getByText("superadmin").tagName).toBe("CODE");
    expect(within(assistantMsg).getByText("company_admin").tagName).toBe("EM");
    expect(within(assistantMsg).getByText("Rust RAG")).toBeInTheDocument();
    expect(within(assistantMsg).getByText("Grounded")).toBeInTheDocument();
    expect(within(assistantMsg).getByText("SP-KB-01")).toBeInTheDocument();
  });
});
