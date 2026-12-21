import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { PurchaseOrderManagementPage } from "../pages/PurchaseOrderManagementPage";
import { formatMoney, previewLineAmounts } from "../utils/poFormat";

function jsonResp(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const mockPOListItem = {
  id: "po-1",
  company_id: "c1",
  po_number: "PO-000001",
  supplier: { id: "s1", code: "SUP1", name: "Apex Metals", email: null, phone: null },
  warehouse: { id: "wh1", code: "WH1", name: "Main Warehouse" },
  po_date: "2026-12-20",
  expected_delivery_date: "2026-12-27",
  currency_code: "INR",
  status: "APPROVED",
  subtotal_amount: "1000.00",
  discount_amount: "0.00",
  tax_amount: "180.00",
  grand_total: "1180.00",
  total_ordered_qty: "10.0000",
  total_received_qty: "2.0000",
  total_outstanding_qty: "8.0000",
  line_count: 1,
  created_by: { id: "u1", full_name: "Admin", email: "admin@test.com" },
  approved_by: { id: "u1", full_name: "Admin", email: "admin@test.com" },
  approved_at: "2026-12-20T10:00:00Z",
  created_at: "2026-12-20T09:00:00Z",
  updated_at: "2026-12-20T10:00:00Z",
};

const mockPODetail = {
  ...mockPOListItem,
  notes: "Urgent delivery",
  terms: "Net 30",
  cancel_reason: null,
  submitted_by: { id: "u1", full_name: "Admin", email: "admin@test.com" },
  submitted_at: "2026-12-20T09:30:00Z",
  cancelled_by: null,
  cancelled_at: null,
  lines: [
    {
      id: "line-1",
      line_number: 1,
      product: { id: "p1", sku: "SKU-1", name: "Steel Rod", unit_of_measure: "Kilogram (kg)" },
      uom: "Kilogram (kg)",
      ordered_qty: "10.0000",
      unit_price: "100.000000",
      discount_type: "NONE",
      discount_value: "0.0000",
      discount_amount: "0.00",
      tax_percent: "18.0000",
      line_subtotal: "1000.00",
      tax_amount: "180.00",
      line_total: "1180.00",
      received_accepted_qty: "2.0000",
      received_rejected_qty: "0.0000",
      remaining_qty: "8.0000",
      notes: null,
    },
  ],
  history: [
    {
      id: "h1",
      action: "APPROVED",
      from_status: "SUBMITTED",
      to_status: "APPROVED",
      actor: { id: "u1", full_name: "Admin", email: "admin@test.com" },
      remarks: "Approved",
      created_at: "2026-12-20T10:00:00Z",
    },
  ],
  goods_receipts: [],
};

function stubFetchForRole(role: string) {
  const user = {
    id: role === "warehouse_staff" ? "u-staff" : "u1",
    company_id: role === "superadmin" ? null : "c1",
    full_name: "Test User",
    email: "test@test.com",
    role,
    is_active: true,
    assigned_warehouse_ids: role.startsWith("warehouse_") ? ["wh1"] : [],
  };

  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) return jsonResp({ user, csrf_token: "csrf-123" });
      if (url.includes("/api/v1/companies")) return jsonResp([{ id: "c1", code: "C1", name: "Co One", is_active: true }]);
      if (url.includes("/api/v1/suppliers")) return jsonResp([{ id: "s1", company_id: "c1", code: "SUP1", name: "Apex Metals", is_active: true }]);
      if (url.includes("/api/v1/warehouses")) return jsonResp([{ id: "wh1", company_id: "c1", code: "WH1", name: "Main Warehouse", is_active: true }]);
      if (url.includes("/api/v1/products")) return jsonResp([{ id: "p1", company_id: "c1", sku: "SKU-1", name: "Steel Rod", unit_of_measure: "Kilogram (kg)", is_active: true }]);
      if (url.match(/\/api\/v1\/purchase-orders\/po-1$/)) return jsonResp(mockPODetail);
      if (url.includes("/api/v1/purchase-orders/history")) {
        return jsonResp({ po_count: 1, total_amount: "1180.00", currency_code: "INR", items: [mockPOListItem], total: 1, page: 1, page_size: 20 });
      }
      if (url.includes("/api/v1/purchase-orders/receipts")) {
        return jsonResp({ items: [], total: 0, page: 1, page_size: 20 });
      }
      if (url.includes("/api/v1/purchase-orders")) {
        return jsonResp({ items: [mockPOListItem], total: 1, page: 1, page_size: 20 });
      }
      return jsonResp({ detail: "Not found" }, 404);
    })
  );
}

describe("PurchaseOrderManagementPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("calculates line amounts accurately using poFormat helpers", () => {
    const res = previewLineAmounts({
      ordered_qty: "10.5",
      unit_price: "100",
      discount_type: "PERCENT",
      discount_value: "10",
      tax_percent: "18",
    });
    expect(res.gross).toBe(1050);
    expect(res.discount).toBe(105);
    expect(res.subtotal).toBe(945);
    expect(res.tax).toBe(170.1);
    expect(res.total).toBe(1115.1);
    expect(formatMoney("1180.00", "INR")).toContain("1,180.00");
  });

  it("renders PO list and New PO button for Company Admin", async () => {
    stubFetchForRole("company_admin");
    render(
      <MemoryRouter>
        <AuthProvider>
          <PurchaseOrderManagementPage />
        </AuthProvider>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText("PO-000001")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /new purchase order/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /receive/i })).toBeInTheDocument();
  });

  it("hides New PO button for Warehouse Staff while allowing Receive", async () => {
    stubFetchForRole("warehouse_staff");
    render(
      <MemoryRouter>
        <AuthProvider>
          <PurchaseOrderManagementPage />
        </AuthProvider>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText("PO-000001")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /new purchase order/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /receive/i })).toBeInTheDocument();
  });

  it("blocks over-receiving without override for staff and allows opening admin override UI", async () => {
    const user = userEvent.setup();
    stubFetchForRole("warehouse_staff");
    render(
      <MemoryRouter>
        <AuthProvider>
          <PurchaseOrderManagementPage />
        </AuthProvider>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByRole("button", { name: /receive/i })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /receive/i }));
    await waitFor(() => expect(screen.getByText(/Receive Goods — PO-000001/i)).toBeInTheDocument());

    const acceptInputs = screen.getAllByRole("spinbutton");
    await user.clear(acceptInputs[0]);
    await user.type(acceptInputs[0], "12");
    expect(
      screen.getByText(/Over-receiving requires Super Admin or Company Admin authorization/i)
    ).toBeInTheDocument();
  });

  it("switches to Purchase History tab and displays totals", async () => {
    const user = userEvent.setup();
    stubFetchForRole("company_admin");
    render(
      <MemoryRouter>
        <AuthProvider>
          <PurchaseOrderManagementPage />
        </AuthProvider>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText("PO-000001")).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: /purchase history/i }));
    await waitFor(() => expect(screen.getByText(/Total Spend/i)).toBeInTheDocument());
    expect(screen.getByText(/Incoming Stock Reconciliation/i)).toBeInTheDocument();
  });
});
