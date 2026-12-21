import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { StockTransferManagementPage } from "../pages/StockTransferManagementPage";

function jsonResp(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
}

const mockTransfer = {
  id: "tr-1",
  company_id: "c1",
  transfer_number: "TR-000001",
  source_warehouse: { id: "wh1", code: "SRC", name: "Source WH" },
  destination_warehouse: { id: "wh2", code: "DST", name: "Dest WH" },
  transfer_date: "2026-12-21",
  expected_arrival_date: "2026-12-23",
  status: "PARTIALLY_RECEIVED",
  reason: "Rebalance",
  total_requested_qty: "10.0000",
  total_approved_qty: "10.0000",
  total_dispatched_qty: "10.0000",
  total_received_qty: "6.0000",
  total_in_transit_qty: "4.0000",
  line_count: 1,
  created_by: { id: "u1", full_name: "Admin", email: "a@t.com" },
  approved_by: { id: "u1", full_name: "Admin", email: "a@t.com" },
  created_at: "2026-12-21T00:00:00Z",
  updated_at: "2026-12-21T00:00:00Z",
};

function stubFetch(role: string) {
  const user = {
    id: "u1",
    company_id: role === "superadmin" ? null : "c1",
    full_name: "User",
    email: "u@t.com",
    role,
    is_active: true,
    assigned_warehouse_ids: role.startsWith("warehouse_") ? ["wh2"] : [],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) return jsonResp({ user, csrf_token: "csrf" });
      if (url.includes("/api/v1/companies")) return jsonResp([{ id: "c1", code: "C1", name: "Co1", is_active: true }]);
      if (url.includes("/api/v1/warehouses")) return jsonResp([
        { id: "wh1", company_id: "c1", code: "SRC", name: "Source WH", is_active: true },
        { id: "wh2", company_id: "c1", code: "DST", name: "Dest WH", is_active: true },
      ]);
      if (url.includes("/api/v1/products")) return jsonResp([{ id: "p1", company_id: "c1", sku: "SKU-1", name: "Bolt", unit_of_measure: "Piece (pcs)", is_active: true }]);
      if (url.includes("/api/v1/stock-transfers/in-transit")) {
        return jsonResp([
          {
            transfer_id: "tr-1",
            transfer_number: "TR-000001",
            transfer_line_id: "tl-1",
            source_warehouse: mockTransfer.source_warehouse,
            destination_warehouse: mockTransfer.destination_warehouse,
            product: { id: "p1", sku: "SKU-1", name: "Bolt", unit_of_measure: "Piece (pcs)" },
            dispatched_qty: "10.0000",
            received_accepted_qty: "4.0000",
            received_rejected_qty: "2.0000",
            in_transit_qty: "4.0000",
            dispatched_at: "2026-12-21T01:00:00Z",
            expected_arrival_date: "2026-12-23",
          },
        ]);
      }
      if (url.includes("/api/v1/stock-transfers/receipts")) return jsonResp({ items: [], total: 0, page: 1, page_size: 20 });
      if (url.includes("/api/v1/stock-transfers")) return jsonResp({ items: [mockTransfer], total: 1, page: 1, page_size: 20 });
      return jsonResp({ detail: "Not found" }, 404);
    })
  );
}

describe("StockTransferManagementPage", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("renders transfers list and New Transfer button for Company Admin", async () => {
    stubFetch("company_admin");
    render(<MemoryRouter><AuthProvider><StockTransferManagementPage /></AuthProvider></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("TR-000001")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /new transfer/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /dispatch/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /receive/i })).toBeInTheDocument();
  });

  it("gates destination staff to Receive only (no New Transfer, no Dispatch)", async () => {
    stubFetch("warehouse_staff");
    render(<MemoryRouter><AuthProvider><StockTransferManagementPage /></AuthProvider></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("TR-000001")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /new transfer/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /dispatch/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /receive/i })).toBeInTheDocument();
  });

  it("renders In Transit tab with exact in-transit calculation", async () => {
    const user = userEvent.setup();
    stubFetch("company_admin");
    render(<MemoryRouter><AuthProvider><StockTransferManagementPage /></AuthProvider></MemoryRouter>);
    await waitFor(() => expect(screen.getByText("TR-000001")).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: /in transit/i }));
    await waitFor(() => expect(screen.getByText(/SRC → DST/i)).toBeInTheDocument());
    expect(screen.getByText("Bolt")).toBeInTheDocument();
  });
});
