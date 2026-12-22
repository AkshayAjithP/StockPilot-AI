import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReturnsPage } from "../pages/ReturnsPage";

const mockUseAuth = vi.fn();
vi.mock("../context/AuthContext", () => ({
  useAuth: () => mockUseAuth(),
}));

const mockListPR = vi.fn();
const mockListSR = vi.fn();
vi.mock("../api/returns", () => ({
  listPurchaseReturns: (...args: unknown[]) => mockListPR(...args),
  listSalesReturns: (...args: unknown[]) => mockListSR(...args),
  postPurchaseReturn: vi.fn(),
  cancelPurchaseReturn: vi.fn(),
  postSalesReturn: vi.fn(),
  cancelSalesReturn: vi.fn(),
}));

describe("ReturnsPage (G-09)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders purchase return draft with Post/Cancel actions for Company Admin", async () => {
    mockUseAuth.mockReturnValue({ user: { role: "company_admin" } });
    mockListPR.mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
      items: [
        {
          id: "pr-1",
          company_id: "c1",
          return_type: "PURCHASE_RETURN",
          return_number: "PR-20261222-ABC123",
          status: "DRAFT",
          warehouse_id: "w1",
          warehouse_code: "WH1",
          warehouse_name: "Main",
          party_name: "Supplier A",
          order_number: "PO-001",
          source_document_id: "gr-1",
          source_document_number: "GRN-001",
          reason: "Damaged",
          notes: null,
          created_by_name: "Admin",
          posted_at: null,
          cancelled_at: null,
          cancel_reason: null,
          created_at: "",
          lines: [],
        },
      ],
    });

    render(<ReturnsPage />);
    await waitFor(() => {
      expect(screen.getByText("PR-20261222-ABC123")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^post$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^cancel$/i })).toBeInTheDocument();
  });

  it("hides Post/Cancel actions from Warehouse Staff", async () => {
    mockUseAuth.mockReturnValue({ user: { role: "warehouse_staff" } });
    mockListPR.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
    render(<ReturnsPage />);
    await waitFor(() => {
      expect(screen.getByText(/no purchase returns found/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /^post$/i })).not.toBeInTheDocument();
  });
});
