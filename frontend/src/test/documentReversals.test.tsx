import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DocumentReversalsTab } from "../components/reversals/DocumentReversalsTab";

const mockList = vi.fn();
vi.mock("../api/reversals", () => ({
  listDocumentReversals: (...args: unknown[]) => mockList(...args),
}));

const samplePage = {
  total: 1,
  page: 1,
  page_size: 20,
  total_pages: 1,
  items: [
    {
      id: "rev-1",
      company_id: "c1",
      warehouse: { id: "w1", code: "WH1", name: "Main WH" },
      document_type: "GOODS_RECEIPT" as const,
      original_document_id: "gr-1",
      original_document_number: "GRN-0001",
      reversal_number: "GRNR-20261222-ABC123",
      parent_order_id: "po-1",
      parent_order_number: "PO-0001",
      reason: "Wrong batch received",
      notes: null,
      status: "REVERSED",
      reversed_by: { id: "u1", email: "mgr@example.com", full_name: "Manager One", role: "warehouse_manager" },
      reversed_at: "2026-12-22T10:00:00Z",
      line_summary_json: [
        {
          product_id: "p1",
          reversed_accepted_qty: "7.0000",
          ignored_rejected_qty: "3.0000",
          original_ledger_entry_id: "led-1",
          compensating_ledger_entry_id: "led-2",
        },
      ],
      created_at: "2026-12-22T10:00:00Z",
    },
  ],
};

const warehouses = [{ id: "w1", code: "WH1", name: "Main WH", company_id: "c1", address: null, description: null, is_active: true, created_at: "", updated_at: "" }];

describe("DocumentReversalsTab (G-08)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders reversal history and opens detail modal", async () => {
    mockList.mockResolvedValue(samplePage);
    const user = userEvent.setup();

    render(<DocumentReversalsTab warehouses={warehouses} />);
    await waitFor(() => {
      expect(screen.getByText("GRNR-20261222-ABC123")).toBeInTheDocument();
    });
    expect(screen.getByText("GRN-0001")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /view/i }));
    await waitFor(() => {
      expect(screen.getByText("Document Reversal Details")).toBeInTheDocument();
    });
    expect(screen.getByText("Wrong batch received")).toBeInTheDocument();
  });

  it("shows empty state when no reversals exist", async () => {
    mockList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
    render(<DocumentReversalsTab warehouses={warehouses} />);
    await waitFor(() => {
      expect(screen.getByText(/no reversals recorded/i)).toBeInTheDocument();
    });
  });
});
