import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AdjustmentApprovalsTab } from "../pages/inventory/AdjustmentApprovalsTab";

const mockUseAuth = vi.fn();
vi.mock("../context/AuthContext", () => ({
  useAuth: () => mockUseAuth(),
}));

const mockList = vi.fn();
const mockCreate = vi.fn();
const mockApprove = vi.fn();
const mockReject = vi.fn();
const mockCancel = vi.fn();

vi.mock("../api/adjustmentRequests", () => ({
  listAdjustmentRequests: (...args: unknown[]) => mockList(...args),
  createAdjustmentRequest: (...args: unknown[]) => mockCreate(...args),
  approveAdjustmentRequest: (...args: unknown[]) => mockApprove(...args),
  rejectAdjustmentRequest: (...args: unknown[]) => mockReject(...args),
  cancelAdjustmentRequest: (...args: unknown[]) => mockCancel(...args),
}));

const sampleItem = {
  id: "req-1",
  company_id: "c1",
  request_number: "SAR-20261222-ABC123",
  warehouse: { id: "w1", code: "WH1", name: "Main WH" },
  product: { id: "p1", sku: "SKU-1", name: "Steel Bolt", unit_of_measure: "Piece (pcs)" },
  adjustment_type: "DECREASE" as const,
  quantity: "5.0000",
  quantity_delta: "-5.0000",
  system_on_hand_at_request: "50.0000",
  system_reserved_at_request: "10.0000",
  expected_on_hand_after: "45.0000",
  reason_code: "DAMAGED" as const,
  notes: "Damaged box",
  status: "PENDING_APPROVAL" as const,
  requested_by: { id: "u-staff", email: "staff@example.com", full_name: "Staff One", role: "warehouse_staff" },
  submitted_at: "2026-12-22T10:00:00Z",
  reviewed_by: null,
  reviewed_at: null,
  decision_notes: null,
  stock_adjustment_id: null,
  ledger_entry_id: null,
  created_at: "2026-12-22T10:00:00Z",
  updated_at: "2026-12-22T10:00:00Z",
};

const warehouses = [{ id: "w1", code: "WH1", name: "Main WH", company_id: "c1", address: null, description: null, is_active: true, created_at: "", updated_at: "" }];
const products = [{ id: "p1", sku: "SKU-1", name: "Steel Bolt", company_id: "c1", category_id: "cat1", category: { id: "cat1", code: "CAT", name: "Cat", is_active: true }, unit_of_measure: "Piece (pcs)", description: null, barcode: null, is_active: true, created_at: "", updated_at: "" }];

describe("AdjustmentApprovalsTab (G-07)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("hides approve button for requester (no self-approval) and for staff", async () => {
    mockUseAuth.mockReturnValue({ user: { id: "u-staff", role: "warehouse_staff" } });
    mockList.mockResolvedValue({ items: [sampleItem], total: 1, page: 1, page_size: 20, total_pages: 1 });

    render(<AdjustmentApprovalsTab warehouses={warehouses} products={products} onInventoryChanged={vi.fn()} />);
    await waitFor(() => {
      expect(screen.getByText("SAR-20261222-ABC123")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /^approve$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^reject$/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^cancel$/i })).toBeInTheDocument();
  });

  it("allows another approver to approve a pending request", async () => {
    mockUseAuth.mockReturnValue({ user: { id: "u-mgr", role: "warehouse_manager" } });
    mockList.mockResolvedValue({ items: [sampleItem], total: 1, page: 1, page_size: 20, total_pages: 1 });
    mockApprove.mockResolvedValue({ ...sampleItem, status: "APPROVED" });
    const onChanged = vi.fn();
    const user = userEvent.setup();

    render(<AdjustmentApprovalsTab warehouses={warehouses} products={products} onInventoryChanged={onChanged} />);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^approve$/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /^approve$/i }));
    await user.click(screen.getByRole("button", { name: /approve & post/i }));

    await waitFor(() => {
      expect(mockApprove).toHaveBeenCalledWith("req-1");
      expect(onChanged).toHaveBeenCalled();
    });
  });

  it("requires a rejection reason before rejecting", async () => {
    mockUseAuth.mockReturnValue({ user: { id: "u-mgr", role: "warehouse_manager" } });
    mockList.mockResolvedValue({ items: [sampleItem], total: 1, page: 1, page_size: 20, total_pages: 1 });
    mockReject.mockResolvedValue({ ...sampleItem, status: "REJECTED" });
    const user = userEvent.setup();

    render(<AdjustmentApprovalsTab warehouses={warehouses} products={products} onInventoryChanged={vi.fn()} />);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^reject$/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /^reject$/i }));
    await user.click(screen.getByRole("button", { name: /reject request/i }));
    expect(screen.getByText(/at least 3 characters/i)).toBeInTheDocument();
    expect(mockReject).not.toHaveBeenCalled();

    await user.type(screen.getByPlaceholderText(/explain why/i), "Recount required");
    await user.click(screen.getByRole("button", { name: /reject request/i }));
    await waitFor(() => {
      expect(mockReject).toHaveBeenCalledWith("req-1", "Recount required");
    });
  });

  it("shows empty state when no requests exist", async () => {
    mockUseAuth.mockReturnValue({ user: { id: "u-admin", role: "company_admin" } });
    mockList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });

    render(<AdjustmentApprovalsTab warehouses={warehouses} products={products} onInventoryChanged={vi.fn()} />);
    await waitFor(() => {
      expect(screen.getByText(/no adjustment requests found/i)).toBeInTheDocument();
    });
  });
});
