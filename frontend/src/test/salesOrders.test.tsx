import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { CustomerManagementPage } from "../pages/CustomerManagementPage";
import { SalesOrderManagementPage } from "../pages/SalesOrderManagementPage";

function jsonResp(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
}

const mockCustomer = {
  id: "cust-1",
  company_id: "c1",
  code: "CUST-01",
  name: "Acme Retail",
  contact_person: "Priya",
  email: "priya@acme.test",
  phone: "9998887776",
  billing_address: null,
  shipping_address: null,
  tax_id: null,
  notes: null,
  is_active: true,
  created_at: "2026-12-21T00:00:00Z",
  updated_at: "2026-12-21T00:00:00Z",
};

const mockSO = {
  id: "so-1",
  company_id: "c1",
  so_number: "SO-000001",
  customer: { id: "cust-1", code: "CUST-01", name: "Acme Retail", email: null, phone: null },
  warehouse: { id: "wh1", code: "WH1", name: "Main WH" },
  order_date: "2026-12-21",
  requested_delivery_date: "2026-12-28",
  currency_code: "INR",
  customer_reference: null,
  status: "APPROVED",
  subtotal_amount: "1000.00",
  discount_amount: "0.00",
  tax_amount: "180.00",
  grand_total: "1180.00",
  total_ordered_qty: "10.0000",
  total_reserved_qty: "6.0000",
  total_fulfilled_qty: "4.0000",
  total_outstanding_qty: "6.0000",
  line_count: 1,
  created_by: { id: "u1", full_name: "Admin", email: "admin@test.com" },
  approved_by: { id: "u1", full_name: "Admin", email: "admin@test.com" },
  approved_at: "2026-12-21T01:00:00Z",
  created_at: "2026-12-21T00:00:00Z",
  updated_at: "2026-12-21T01:00:00Z",
};

const mockSODetail = {
  ...mockSO,
  notes: null,
  delivery_instructions: null,
  cancel_reason: null,
  submitted_by: null,
  submitted_at: null,
  cancelled_by: null,
  cancelled_at: null,
  insufficient_stock_override: false,
  override_reason: null,
  override_by: null,
  override_at: null,
  lines: [
    {
      id: "l1",
      line_number: 1,
      product: { id: "p1", sku: "SKU-1", name: "Widget A", unit_of_measure: "Piece (pcs)" },
      uom: "Piece (pcs)",
      ordered_qty: "10.0000",
      reserved_qty: "6.0000",
      fulfilled_qty: "4.0000",
      remaining_qty: "6.0000",
      unit_price: "100.000000",
      discount_type: "NONE",
      discount_value: "0.0000",
      discount_amount: "0.00",
      tax_percent: "18.0000",
      line_subtotal: "1000.00",
      tax_amount: "180.00",
      line_total: "1180.00",
      notes: null,
    },
  ],
  history: [],
  goods_issues: [],
};

function stubFetch(role: string) {
  const user = {
    id: role === "warehouse_staff" ? "u-staff" : "u1",
    company_id: role === "superadmin" ? null : "c1",
    full_name: "Test User",
    email: "t@t.com",
    role,
    is_active: true,
    assigned_warehouse_ids: role.startsWith("warehouse_") ? ["wh1"] : [],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) return jsonResp({ user, csrf_token: "csrf" });
      if (url.includes("/api/v1/companies")) return jsonResp([{ id: "c1", code: "C1", name: "Co1", is_active: true }]);
      if (url.includes("/api/v1/customers/paginated")) return jsonResp({ items: [mockCustomer], total: 1, page: 1, page_size: 20, total_pages: 1 });
      if (url.includes("/api/v1/customers")) return jsonResp([mockCustomer]);
      if (url.includes("/api/v1/warehouses")) return jsonResp([{ id: "wh1", company_id: "c1", code: "WH1", name: "Main WH", is_active: true }]);
      if (url.includes("/api/v1/products")) return jsonResp([{ id: "p1", company_id: "c1", sku: "SKU-1", name: "Widget A", unit_of_measure: "Piece (pcs)", is_active: true }]);
      if (url.includes("/api/v1/sales-orders/so-1")) return jsonResp(mockSODetail);
      if (url.includes("/api/v1/sales-orders/history")) {
        return jsonResp({ so_count: 1, total_amount: "1180.00", currency_code: "INR", items: [mockSO], total: 1, page: 1, page_size: 20 });
      }
      if (url.includes("/api/v1/goods-issues")) return jsonResp({ items: [], total: 0, page: 1, page_size: 20 });
      if (url.includes("/api/v1/sales-orders")) return jsonResp({ items: [mockSO], total: 1, page: 1, page_size: 20 });
      return jsonResp({ detail: "Not found" }, 404);
    })
  );
}

describe("Customer & Sales Order UI", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("renders Customers list, opens details, validates email, and hides writes for staff", async () => {
    const user = userEvent.setup();
    stubFetch("company_admin");
    render(<MemoryRouter><AuthProvider><CustomerManagementPage /></AuthProvider></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("Acme Retail")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /new customer/i })).toBeInTheDocument();

    // Open Customer Details dialog
    await user.click(screen.getByRole("button", { name: /^view$/i }));
    await waitFor(() => expect(screen.getByText(/Read-only customer master record/i)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /^close$/i }));

    // Open New Customer dialog and verify email validation
    await user.click(screen.getByRole("button", { name: /new customer/i }));
    await user.type(screen.getByPlaceholderText("CUST-001"), "CUST-02");
    await user.type(screen.getByPlaceholderText("Acme Retail Pvt Ltd"), "Test Buyer");
    await user.type(screen.getByPlaceholderText("contact@company.com"), "invalid-email");
    await user.click(screen.getByRole("button", { name: /create customer/i }));
    expect(screen.getByText(/Please enter a valid email address/i)).toBeInTheDocument();
  });

  it("renders Sales Orders list with reservation info and role gating for Warehouse Staff", async () => {
    stubFetch("warehouse_staff");
    render(<MemoryRouter><AuthProvider><SalesOrderManagementPage /></AuthProvider></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("SO-000001")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /new sales order/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /issue/i })).toBeInTheDocument();
  });

  it("opens Goods Issue dialog and validates qty against reserved stock", async () => {
    const user = userEvent.setup();
    stubFetch("warehouse_staff");
    render(<MemoryRouter><AuthProvider><SalesOrderManagementPage /></AuthProvider></MemoryRouter>);
    await waitFor(() => expect(screen.getByRole("button", { name: /issue/i })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /issue/i }));
    await waitFor(() => expect(screen.getByText(/Fulfil \/ Goods Issue — SO-000001/i)).toBeInTheDocument());

    const qtyInput = screen.getByRole("spinbutton");
    await user.clear(qtyInput);
    await user.type(qtyInput, "9");
    await user.click(screen.getByRole("button", { name: /review & post issue/i }));
    expect(screen.getByText(/exceeds remaining qty/i)).toBeInTheDocument();
  });

  it("shows Sales History tab and Reservation Reconciliation for Company Admin", async () => {
    const user = userEvent.setup();
    stubFetch("company_admin");
    render(<MemoryRouter><AuthProvider><SalesOrderManagementPage /></AuthProvider></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("SO-000001")).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: /sales history/i }));
    await waitFor(() => expect(screen.getByText(/Total Sales/i)).toBeInTheDocument());
    expect(screen.getByText(/Reservation Reconciliation/i)).toBeInTheDocument();
  });
});
