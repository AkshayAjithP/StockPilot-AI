import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { DashboardOverviewPage } from "../pages/DashboardOverviewPage";
import type { OverviewReport } from "../types/reports";

const sampleOverview: OverviewReport = {
  date_from: "2026-11-23",
  date_to: "2026-12-22",
  generated_at: "2026-12-22T05:00:00Z",
  total_products: 42,
  total_warehouses: 3,
  total_on_hand_qty: "1250.5000",
  total_reserved_qty: "150.0000",
  total_available_qty: "1100.5000",
  total_incoming_qty: "300.0000",
  low_stock_count: 4,
  out_of_stock_count: 1,
  open_purchase_orders: 5,
  outstanding_sales_orders: 7,
  transfers_in_transit_count: 2,
  transfers_in_transit_qty: "40.0000",
  stock_movements_over_time: [
    { period: "2026-12-20", incoming_qty: "100", outgoing_qty: "25", net_qty: "75", order_count: 2, quantity: "125" },
    { period: "2026-12-21", incoming_qty: "40", outgoing_qty: "60", net_qty: "-20", order_count: 3, quantity: "100" },
  ],
  purchase_activity_over_time: [
    { period: "2026-12-20", incoming_qty: "0", outgoing_qty: "0", net_qty: "0", order_count: 2, quantity: "100" },
  ],
  sales_activity_over_time: [
    { period: "2026-12-21", incoming_qty: "0", outgoing_qty: "0", net_qty: "0", order_count: 3, quantity: "60" },
  ],
  transfer_activity_over_time: [],
  warehouse_distribution: [
    {
      warehouse_id: "wh-1",
      warehouse_code: "WH-MAIN",
      warehouse_name: "Main Warehouse",
      product_count: 30,
      on_hand_qty: "900",
      reserved_qty: "100",
      available_qty: "800",
      incoming_qty: "200",
      low_stock_count: 2,
      out_of_stock_count: 0,
    },
    {
      warehouse_id: "wh-2",
      warehouse_code: "WH-EAST",
      warehouse_name: "East Hub",
      product_count: 12,
      on_hand_qty: "350.5",
      reserved_qty: "50",
      available_qty: "300.5",
      incoming_qty: "100",
      low_stock_count: 2,
      out_of_stock_count: 1,
    },
  ],
  top_purchased_products: [
    {
      product_id: "p-1",
      sku: "SP-001",
      product_name: "Hydraulic Valve",
      unit_of_measure: "pcs",
      quantity: "250",
    },
  ],
  top_fulfilled_sales_products: [
    {
      product_id: "p-2",
      sku: "SP-002",
      product_name: "Steel Bolt",
      unit_of_measure: "box",
      quantity: "120",
    },
  ],
  low_stock_products: [
    {
      warehouse_id: "wh-2",
      warehouse_code: "WH-EAST",
      warehouse_name: "East Hub",
      product_id: "p-3",
      sku: "SP-003",
      product_name: "Copper Gasket",
      category_name: "Parts",
      unit_of_measure: "pcs",
      on_hand_qty: "0",
      reserved_qty: "0",
      available_qty: "0",
      incoming_qty: "25",
      low_stock_threshold: "10",
      suggested_replenishment_qty: "10",
      stock_status: "OUT_OF_STOCK",
    },
  ],
};

function makeAuthPayload(role: string) {
  return {
    user: {
      id: "11111111-1111-1111-1111-111111111111",
      email: "user@northstar.com",
      full_name: "Alex Morgan",
      role,
      is_active: true,
      last_login_at: "2026-12-22T04:00:00Z",
      company:
        role === "superadmin"
          ? null
          : {
              id: "22222222-2222-2222-2222-222222222222",
              name: "Northstar Logistics",
              slug: "northstar-logistics",
            },
    },
    csrf_token: "test-csrf-token",
  };
}

function renderDashboard() {
  return render(
    <MemoryRouter initialEntries={["/dashboard"]}>
      <AuthProvider>
        <DashboardOverviewPage />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("DashboardOverviewPage (G-02)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders live KPIs, charts, low-stock table, and removes Milestone 1 placeholder copy", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(makeAuthPayload("company_admin")), { status: 200 }));
      }
      if (url.includes("/api/v1/warehouses")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              { id: "wh-1", code: "WH-MAIN", name: "Main Warehouse", is_active: true },
              { id: "wh-2", code: "WH-EAST", name: "East Hub", is_active: true },
            ]),
            { status: 200 }
          )
        );
      }
      if (url.includes("/api/v1/reports/overview")) {
        return Promise.resolve(new Response(JSON.stringify(sampleOverview), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    renderDashboard();

    expect(await screen.findByText("42")).toBeInTheDocument();
    expect(screen.getByText("1,250.5")).toBeInTheDocument();
    expect(screen.getByText(/Available: 1,100.5/i)).toBeInTheDocument();
    expect(screen.getByText(/Reserved: 150/i)).toBeInTheDocument();
    expect(screen.getByText(/Incoming qty: 300/i)).toBeInTheDocument();
    expect(screen.getByText("Copper Gasket")).toBeInTheDocument();
    expect(screen.getByText("Hydraulic Valve")).toBeInTheDocument();
    expect(screen.getByText("Steel Bolt")).toBeInTheDocument();
    expect(screen.queryByText(/Milestone 1/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/All Warehouses \(Placeholder\)/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/company/i)).not.toBeInTheDocument();
  });

  it("shows company filter only for superadmin and refetches on warehouse filter change", async () => {
    const overviewUrls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(makeAuthPayload("superadmin")), { status: 200 }));
      }
      if (url.includes("/api/v1/companies")) {
        return Promise.resolve(
          new Response(JSON.stringify([{ id: "c-1", code: "ACME", name: "Acme Corp", is_active: true }]), { status: 200 })
        );
      }
      if (url.includes("/api/v1/warehouses")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              { id: "wh-1", code: "WH-MAIN", name: "Main Warehouse", is_active: true },
              { id: "wh-2", code: "WH-EAST", name: "East Hub", is_active: true },
            ]),
            { status: 200 }
          )
        );
      }
      if (url.includes("/api/v1/reports/overview")) {
        overviewUrls.push(url);
        return Promise.resolve(new Response(JSON.stringify(sampleOverview), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    const user = userEvent.setup();
    renderDashboard();

    expect(await screen.findByLabelText(/^company$/i)).toBeInTheDocument();
    const whSelect = await screen.findByLabelText(/^warehouse$/i);
    await user.selectOptions(whSelect, "wh-2");

    await waitFor(() => {
      expect(overviewUrls.some((u) => u.includes("warehouse_id=wh-2"))).toBe(true);
    });
  });

  it("renders empty state when workspace has no warehouses, products, or transactions", async () => {
    const emptyOverview: OverviewReport = {
      ...sampleOverview,
      total_products: 0,
      total_warehouses: 0,
      total_on_hand_qty: "0",
      total_reserved_qty: "0",
      total_available_qty: "0",
      total_incoming_qty: "0",
      low_stock_count: 0,
      out_of_stock_count: 0,
      open_purchase_orders: 0,
      outstanding_sales_orders: 0,
      transfers_in_transit_count: 0,
      transfers_in_transit_qty: "0",
      stock_movements_over_time: [],
      purchase_activity_over_time: [],
      sales_activity_over_time: [],
      transfer_activity_over_time: [],
      warehouse_distribution: [],
      top_purchased_products: [],
      top_fulfilled_sales_products: [],
      low_stock_products: [],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(makeAuthPayload("company_admin")), { status: 200 }));
      }
      if (url.includes("/api/v1/reports/overview")) {
        return Promise.resolve(new Response(JSON.stringify(emptyOverview), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    renderDashboard();

    expect(await screen.findByRole("heading", { name: /no operational data yet/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /add products/i })).toHaveAttribute("href", "/dashboard/products");
  });

  it("shows error state and retries when overview API fails", async () => {
    let calls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(makeAuthPayload("company_admin")), { status: 200 }));
      }
      if (url.includes("/api/v1/reports/overview")) {
        calls += 1;
        if (calls === 1) {
          return Promise.resolve(new Response(JSON.stringify({ detail: "Temporary database outage." }), { status: 503 }));
        }
        return Promise.resolve(new Response(JSON.stringify(sampleOverview), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    const user = userEvent.setup();
    renderDashboard();

    expect(await screen.findByRole("alert")).toHaveTextContent(/temporary database outage/i);
    await user.click(screen.getByRole("button", { name: /try again/i }));

    expect(await screen.findByText("42")).toBeInTheDocument();
    expect(calls).toBe(2);
  });

  it("validates custom date ranges where start date exceeds end date", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(makeAuthPayload("company_admin")), { status: 200 }));
      }
      if (url.includes("/api/v1/reports/overview")) {
        return Promise.resolve(new Response(JSON.stringify(sampleOverview), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    const user = userEvent.setup();
    renderDashboard();

    const preset = await screen.findByLabelText(/activity period/i);
    await user.selectOptions(preset, "custom");

    const fromInput = screen.getByLabelText(/^from$/i);
    const toInput = screen.getByLabelText(/^to$/i);
    await user.clear(fromInput);
    await user.type(fromInput, "2026-12-30");
    await user.clear(toInput);
    await user.type(toInput, "2026-12-01");

    expect(await screen.findByRole("alert")).toHaveTextContent(/start date cannot be after end date/i);
  });
});
