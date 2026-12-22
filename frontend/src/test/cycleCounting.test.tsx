import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CycleCountingTab } from "../pages/inventory/CycleCountingTab";

const mockUseAuth = vi.fn();
vi.mock("../context/AuthContext", () => ({
  useAuth: () => mockUseAuth(),
}));

const mockList = vi.fn();
vi.mock("../api/cycleCounts", () => ({
  listCycleCounts: (...args: unknown[]) => mockList(...args),
  getCycleCountDetail: vi.fn(),
  createCycleCount: vi.fn(),
  startCycleCount: vi.fn(),
  recordCycleCountEntry: vi.fn(),
  submitCycleCount: vi.fn(),
  reconcileCycleCount: vi.fn(),
  completeCycleCount: vi.fn(),
  cancelCycleCount: vi.fn(),
}));

const warehouses = [{ id: "w1", code: "WH1", name: "Main WH", company_id: "c1", address: null, description: null, is_active: true, created_at: "", updated_at: "" }];
const products = [{ id: "p1", sku: "SKU-1", name: "Steel Bolt", company_id: "c1", category_id: "cat1", category: { id: "cat1", code: "CAT", name: "Cat", is_active: true }, unit_of_measure: "Piece (pcs)", description: null, barcode: null, is_active: true, created_at: "", updated_at: "" }];

describe("CycleCountingTab (G-14)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("hides New Count Session button from Warehouse Staff", async () => {
    mockUseAuth.mockReturnValue({ user: { id: "u-staff", role: "warehouse_staff" } });
    mockList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });

    render(<CycleCountingTab warehouses={warehouses} products={products} onInventoryChanged={vi.fn()} />);
    await waitFor(() => {
      expect(screen.getByText(/no cycle count sessions found/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /new count session/i })).not.toBeInTheDocument();
  });

  it("renders session list and New Count Session button for managers", async () => {
    mockUseAuth.mockReturnValue({ user: { id: "u-mgr", role: "warehouse_manager" } });
    mockList.mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
      items: [
        {
          id: "cc-1",
          company_id: "c1",
          session_number: "CC-20261222-ABC123",
          name: "Q4 Blind Count",
          description: null,
          warehouse: { id: "w1", code: "WH1", name: "Main WH" },
          scope_type: "FULL_WAREHOUSE",
          blind_count: true,
          status: "IN_PROGRESS",
          assigned_counter: null,
          created_by: { id: "u-mgr", email: "m@example.com", full_name: "Mgr", role: "warehouse_manager" },
          total_lines: 2,
          counted_lines: 1,
          discrepancy_lines: 1,
          unresolved_lines: 1,
          started_at: "2026-12-22T10:00:00Z",
          submitted_at: null,
          completed_at: null,
          cancelled_at: null,
          cancel_reason: null,
          created_at: "2026-12-22T09:00:00Z",
          updated_at: "2026-12-22T10:00:00Z",
        },
      ],
    });

    render(<CycleCountingTab warehouses={warehouses} products={products} onInventoryChanged={vi.fn()} />);
    await waitFor(() => {
      expect(screen.getByText("CC-20261222-ABC123")).toBeInTheDocument();
    });
    expect(screen.getByText("Q4 Blind Count")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /new count session/i })).toBeInTheDocument();
  });
});
