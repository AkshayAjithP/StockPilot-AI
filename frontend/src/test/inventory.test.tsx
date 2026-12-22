import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";
import type {
  InventoryBalanceItem,
  InventoryDetail,
  InventoryReconciliationResult,
  InventorySummary,
  PaginatedResponse,
  StockLedgerItem,
} from "../types/inventory";
import {
  formatQty,
  formatShortUom,
  formatSignedQty,
  isNonNegativeDecimal,
  isPositiveDecimal,
  previewAdjustedBalance,
} from "../utils/inventoryFormat";

const COMPANY_ID = "22222222-2222-2222-2222-222222222222";

const superAdminAuth = {
  user: {
    id: "11111111-1111-1111-1111-111111111111",
    email: "super@stockpilot.ai",
    full_name: "Super Admin",
    role: "superadmin",
    is_active: true,
    last_login_at: "2026-12-20T10:00:00Z",
    company: null,
  },
  csrf_token: "csrf-super",
};

const companyAdminAuth = {
  user: {
    id: "22222222-2222-2222-2222-222222222220",
    email: "admin@northstar.com",
    full_name: "Company Admin",
    role: "company_admin",
    is_active: true,
    last_login_at: "2026-12-20T10:00:00Z",
    company: { id: COMPANY_ID, name: "Northstar Logistics", slug: "northstar" },
  },
  csrf_token: "csrf-admin",
};

const managerAuth = {
  user: {
    id: "33333333-3333-3333-3333-333333333333",
    email: "mgr@northstar.com",
    full_name: "Warehouse Manager",
    role: "warehouse_manager",
    is_active: true,
    last_login_at: "2026-12-20T10:00:00Z",
    company: { id: COMPANY_ID, name: "Northstar Logistics", slug: "northstar" },
    assigned_warehouse_ids: ["wh-1"],
  },
  csrf_token: "csrf-mgr",
};

const staffAuth = {
  user: {
    id: "44444444-4444-4444-4444-444444444444",
    email: "staff@northstar.com",
    full_name: "Warehouse Staff",
    role: "warehouse_staff",
    is_active: true,
    last_login_at: "2026-12-20T10:00:00Z",
    company: { id: COMPANY_ID, name: "Northstar Logistics", slug: "northstar" },
    assigned_warehouse_ids: ["wh-1"],
  },
  csrf_token: "csrf-staff",
};

const sampleCompanies = [
  {
    id: COMPANY_ID,
    name: "Northstar Logistics",
    slug: "northstar",
    legal_name: "Northstar Logistics Ltd",
    registration_number: null,
    tax_id: null,
    email: null,
    phone: null,
    address: null,
    city: null,
    state: null,
    postal_code: null,
    country: null,
    is_active: true,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  },
];

const sampleWarehouses = [
  {
    id: "wh-1",
    company_id: COMPANY_ID,
    name: "Central Hub",
    code: "WH-1",
    address: "Dock 1",
    description: null,
    is_active: true,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  },
  {
    id: "wh-2",
    company_id: COMPANY_ID,
    name: "East Depot",
    code: "WH-2",
    address: "Dock 2",
    description: null,
    is_active: true,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  },
];

const sampleCategories = [
  {
    id: "cat-1",
    company_id: COMPANY_ID,
    name: "Fasteners",
    code: "FST",
    description: null,
    is_active: true,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  },
];

const sampleProducts = [
  {
    id: "prod-1",
    company_id: COMPANY_ID,
    name: "Steel Bolt M8",
    sku: "BOLT-M8",
    category_id: "cat-1",
    category: { id: "cat-1", name: "Fasteners", code: "FST", is_active: true },
    description: null,
    unit_of_measure: "Piece (pcs)",
    barcode: "123456",
    is_active: true,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  },
  {
    id: "prod-2",
    company_id: COMPANY_ID,
    name: "Industrial Oil",
    sku: "OIL-500",
    category_id: "cat-1",
    category: { id: "cat-1", name: "Fasteners", code: "FST", is_active: true },
    description: null,
    unit_of_measure: "Kilogram (kg)",
    barcode: "654321",
    is_active: true,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  },
];

const sampleSummary: InventorySummary = {
  total_products: 2,
  stocked_sku_warehouse_pairs: 2,
  low_stock_count: 1,
  out_of_stock_count: 0,
  active_warehouses: 2,
  totals_by_uom: [
    {
      unit_of_measure: "Piece (pcs)",
      on_hand_qty: "120.0000",
      reserved_qty: "20.0000",
      available_qty: "100.0000",
      incoming_qty: "0.0000",
    },
    {
      unit_of_measure: "Kilogram (kg)",
      on_hand_qty: "15.5000",
      reserved_qty: "0.5000",
      available_qty: "15.0000",
      incoming_qty: "5.0000",
    },
  ],
  warehouse_summaries: [
    {
      warehouse_id: "wh-1",
      warehouse_name: "Central Hub",
      warehouse_code: "WH-1",
      is_active: true,
      sku_count: 2,
      low_stock_count: 1,
      out_of_stock_count: 0,
      totals_by_uom: [],
    },
  ],
};

const sampleBalances: PaginatedResponse<InventoryBalanceItem> = {
  items: [
    {
      id: "bal-1",
      company_id: COMPANY_ID,
      warehouse_id: "wh-1",
      product_id: "prod-1",
      product: {
        id: "prod-1",
        name: "Steel Bolt M8",
        sku: "BOLT-M8",
        unit_of_measure: "Piece (pcs)",
        category_id: "cat-1",
        category_name: "Fasteners",
        is_active: true,
      },
      warehouse: { id: "wh-1", name: "Central Hub", code: "WH-1", is_active: true },
      on_hand_qty: "120.0000",
      reserved_qty: "20.0000",
      available_qty: "100.0000",
      incoming_qty: "0.0000",
      low_stock_threshold: "150.0000",
      stock_status: "low_stock",
      opening_stock_recorded: true,
      updated_at: "2026-12-20T09:00:00Z",
    },
  ],
  total: 25,
  page: 1,
  page_size: 20,
};

const sampleDetail: InventoryDetail = {
  ...sampleBalances.items[0],
  recent_movements: [],
};

const sampleLedger: PaginatedResponse<StockLedgerItem> = {
  items: [
    {
      id: "led-1",
      company_id: COMPANY_ID,
      warehouse_id: "wh-1",
      product_id: "prod-1",
      product: sampleBalances.items[0].product,
      warehouse: sampleBalances.items[0].warehouse,
      movement_type: "ADJUSTMENT_IN",
      quantity_delta: "12.5000",
      previous_balance: "107.5000",
      new_balance: "120.0000",
      reference_type: "stock_adjustment",
      reference_id: "adj-1",
      reference_label: "ADJ-0001",
      reason_code: "CYCLE_COUNT",
      remarks: "Annual count",
      transaction_date: "2026-12-20",
      created_at: "2026-12-20T09:30:00Z",
      created_by: companyAdminAuth.user.id,
      created_by_user: {
        id: companyAdminAuth.user.id,
        full_name: "Company Admin",
        email: "admin@northstar.com",
      },
      adjustment_status: "POSTED",
    },
  ],
  total: 1,
  page: 1,
  page_size: 20,
};

const sampleReconciliation: InventoryReconciliationResult = {
  checked_pairs: 2,
  mismatched_count: 0,
  items: [],
};

function createFetchMock(
  authPayload: typeof companyAdminAuth | typeof superAdminAuth | typeof managerAuth | typeof staffAuth,
  overrides: (url: string, init?: RequestInit) => Response | Promise<Response> | null = () => null
) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const custom = overrides(url, init);
    if (custom) return custom;

    if (url.endsWith("/api/v1/auth/me")) {
      return new Response(JSON.stringify(authPayload), { status: 200 });
    }
    if (url.includes("/api/v1/companies")) {
      return new Response(JSON.stringify(sampleCompanies), { status: 200 });
    }
    if (url.includes("/api/v1/warehouses")) {
      return new Response(JSON.stringify(sampleWarehouses), { status: 200 });
    }
    if (url.includes("/api/v1/categories")) {
      return new Response(JSON.stringify(sampleCategories), { status: 200 });
    }
    if (url.includes("/api/v1/products/paginated")) {
      return new Response(
        JSON.stringify({
          items: sampleProducts,
          total: sampleProducts.length,
          page: 1,
          page_size: 20,
          total_pages: sampleProducts.length ? 1 : 0,
        }),
        { status: 200 }
      );
    }
    if (url.includes("/api/v1/products")) {
      return new Response(JSON.stringify(sampleProducts), { status: 200 });
    }
    if (url.includes("/api/v1/inventory/summary")) {
      return new Response(JSON.stringify(sampleSummary), { status: 200 });
    }
    if (url.includes("/api/v1/inventory/reconciliation")) {
      return new Response(JSON.stringify(sampleReconciliation), { status: 200 });
    }
    if (url.includes("/api/v1/inventory/ledger")) {
      return new Response(JSON.stringify(sampleLedger), { status: 200 });
    }
    if (url.includes("/api/v1/inventory/wh-1/prod-1")) {
      return new Response(JSON.stringify(sampleDetail), { status: 200 });
    }
    if (url.includes("/api/v1/inventory")) {
      return new Response(JSON.stringify(sampleBalances), { status: 200 });
    }
    return new Response(JSON.stringify({}), { status: 200 });
  });
}

function renderInventory(initialPath = "/dashboard/inventory") {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("inventoryFormat utilities (BigInt decimal precision)", () => {
  it("formats quantities and short UOMs without binary floating-point artifacts", () => {
    expect(formatQty("120.0000")).toBe("120");
    expect(formatQty("1234.5600")).toBe("1,234.56");
    expect(formatQty("0.1000")).toBe("0.1");
    expect(formatSignedQty("5.2500")).toBe("+5.25");
    expect(formatSignedQty("-3.5000")).toBe("-3.5");
    expect(formatSignedQty("0.0000")).toBe("0");
    expect(formatShortUom("Kilogram (kg)")).toBe("kg");
    expect(formatShortUom("Piece (pcs)")).toBe("pcs");
    expect(formatShortUom("Box")).toBe("Box");
  });

  it("computes exact decimal adjustment previews (0.1 + 0.2 === 0.3)", () => {
    expect(previewAdjustedBalance("0.1", "0.2", "INCREASE")).toEqual({
      result: "0.3",
      isNegative: false,
    });
    expect(previewAdjustedBalance("10.0000", "12.5000", "DECREASE")).toEqual({
      result: "-2.5",
      isNegative: true,
    });
    expect(isPositiveDecimal("0")).toBe(false);
    expect(isPositiveDecimal("-1")).toBe(false);
    expect(isPositiveDecimal("1.12345")).toBe(false);
    expect(isPositiveDecimal("1.1234")).toBe(true);
    expect(isNonNegativeDecimal("0")).toBe(true);
  });
});

describe("InventoryManagementPage", () => {
  it("renders Overview KPIs, UOM-grouped totals, and admin reconciliation for Company Admin", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", createFetchMock(companyAdminAuth));
    renderInventory();

    expect(await screen.findByRole("link", { name: /^Inventory$/i })).toBeInTheDocument();
    expect(await screen.findByText("Products with Stock")).toBeInTheDocument();
    expect(await screen.findByText("120 pcs")).toBeInTheDocument();
    expect(screen.getByText("15.5 kg")).toBeInTheDocument();
    expect(screen.getByText("Central Hub")).toBeInTheDocument();

    // Admin actions visible
    expect(screen.getByRole("button", { name: /opening stock/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /adjust stock/i })).toBeInTheDocument();

    // Run reconciliation
    await user.click(screen.getByRole("button", { name: /run check/i }));
    expect(
      await screen.findByText(/All balances match their ledger totals exactly/i)
    ).toBeInTheDocument();
  });

  it("shows error banner and allows retrying Overview fetch", async () => {
    const user = userEvent.setup();
    let failOnce = true;
    vi.stubGlobal(
      "fetch",
      createFetchMock(companyAdminAuth, (url) => {
        if (url.includes("/api/v1/inventory/summary") && failOnce) {
          failOnce = false;
          return new Response(JSON.stringify({ detail: "Summary service offline" }), {
            status: 500,
          });
        }
        return null;
      })
    );
    renderInventory();

    expect(await screen.findByText("Summary service offline")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /retry/i }));
    expect(await screen.findByText("120 pcs")).toBeInTheDocument();
  });

  it("supports Listing tab filters, server pagination, and Super Admin company selector", async () => {
    const user = userEvent.setup();
    const fetchMock = createFetchMock(superAdminAuth);
    vi.stubGlobal("fetch", fetchMock);
    renderInventory();

    await user.click(await screen.findByRole("tab", { name: /stock listing/i }));
    const table = await screen.findByRole("table");
    expect(within(table).getByText("Steel Bolt M8")).toBeInTheDocument();
    expect(within(table).getByText("Low Stock")).toBeInTheDocument();
    expect(screen.getByLabelText("Filter by company")).toBeInTheDocument();
    expect(screen.getByText(/Page 1 of 2/i)).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Filter by stock status"), "low_stock");
    await waitFor(() => {
      const calls = fetchMock.mock.calls.map(([u]) => String(u));
      expect(calls.some((u) => u.includes("stock_status=low_stock"))).toBe(true);
    });

    await user.click(screen.getByRole("button", { name: /next/i }));
    await waitFor(() => {
      const calls = fetchMock.mock.calls.map(([u]) => String(u));
      expect(calls.some((u) => u.includes("page=2"))).toBe(true);
    });
  });

  it("restricts Warehouse Staff to read-only assigned warehouse scope", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", createFetchMock(staffAuth));
    renderInventory();

    expect(await screen.findByText("Products with Stock")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /opening stock/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /adjust stock/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /run check/i })).not.toBeInTheDocument();

    // Assigned warehouse scoping (only WH-1 shown, not WH-2)
    const whFilter = screen.getByLabelText("Filter overview by warehouse");
    expect(within(whFilter).getByText("Central Hub (WH-1)")).toBeInTheDocument();
    expect(within(whFilter).queryByText("East Depot (WH-2)")).not.toBeInTheDocument();

    // Listing tab has no Adjust button
    await user.click(screen.getByRole("tab", { name: /stock listing/i }));
    expect(await screen.findByText("Steel Bolt M8")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^adjust$/i })).not.toBeInTheDocument();

    // Detail dialog shows read-only threshold
    await user.click(screen.getByRole("button", { name: /detail/i }));
    expect(await screen.findByText("Configured threshold")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /save threshold/i })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^close$/i }));

    // Ledger tab has no Reverse button
    await user.click(screen.getByRole("tab", { name: /stock ledger/i }));
    expect(await screen.findByText("+12.5 pcs")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /reverse/i })).not.toBeInTheDocument();
  });

  it("allows Warehouse Manager to adjust & reverse but hides Opening Stock and Reconciliation", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", createFetchMock(managerAuth));
    renderInventory();

    expect(await screen.findByRole("button", { name: /adjust stock/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /opening stock/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /run check/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /stock ledger/i }));
    const ledgerTable = await screen.findByRole("table");
    expect(within(ledgerTable).getByText("Adjustment (+)")).toBeInTheDocument();
    expect(within(ledgerTable).getByRole("button", { name: /reverse/i })).toBeInTheDocument();
  });

  it("validates Opening Stock form, confirms, and reuses the same Idempotency-Key across retry", async () => {
    const user = userEvent.setup();
    const idempotencyKeys: string[] = [];
    let attempt = 0;

    vi.stubGlobal(
      "fetch",
      createFetchMock(companyAdminAuth, (url, init) => {
        if (url.endsWith("/api/v1/inventory/opening-stock") && init?.method === "POST") {
          const headers = new Headers(init.headers);
          idempotencyKeys.push(headers.get("Idempotency-Key") ?? "");
          attempt += 1;
          if (attempt === 1) {
            return new Response(JSON.stringify({ detail: "Temporary timeout" }), {
              status: 503,
            });
          }
          return new Response(
            JSON.stringify({
              balance: sampleBalances.items[0],
              ledger_entry: sampleLedger.items[0],
            }),
            { status: 201 }
          );
        }
        return null;
      })
    );

    renderInventory();
    await user.click(await screen.findByRole("button", { name: /opening stock/i }));

    // Select warehouse and product inside dialog
    const dialog = await screen.findByRole("dialog");
    await user.selectOptions(within(dialog).getByLabelText(/warehouse/i), "wh-1");
    await user.click(within(dialog).getByRole("combobox", { name: /product/i }));
    await user.click(await screen.findByRole("option", { name: /Steel Bolt M8/i }));

    // Invalid quantity (0)
    const qtyInput = screen.getByLabelText(/opening quantity/i);
    await user.type(qtyInput, "0");
    await user.click(screen.getByRole("button", { name: /review & confirm/i }));
    expect(
      await screen.findByText(/Quantity must be greater than 0/i)
    ).toBeInTheDocument();

    // Too many decimals
    await user.clear(qtyInput);
    await user.type(qtyInput, "5.12345");
    await user.click(screen.getByRole("button", { name: /review & confirm/i }));
    expect(
      await screen.findByText(/up to 4 decimal places/i)
    ).toBeInTheDocument();

    // Valid quantity -> confirm -> first attempt fails -> retry succeeds with SAME key
    await user.clear(qtyInput);
    await user.type(qtyInput, "25.5");
    await user.click(screen.getByRole("button", { name: /review & confirm/i }));
    expect(await screen.findByText("Confirm Opening Stock Entry")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /post opening stock/i }));
    expect(await screen.findByText("Temporary timeout")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /post opening stock/i }));
    expect(await screen.findByText(/Recorded opening stock of 25.5 pcs/i)).toBeInTheDocument();

    expect(idempotencyKeys).toHaveLength(2);
    expect(idempotencyKeys[0]).toBeTruthy();
    expect(idempotencyKeys[0]).toBe(idempotencyKeys[1]);
  });

  it("previews Stock Adjustment balance and blocks decrease exceeding available stock", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", createFetchMock(companyAdminAuth));
    renderInventory();

    await user.click(await screen.findByRole("tab", { name: /stock listing/i }));
    await user.click(await screen.findByRole("button", { name: /^adjust$/i }));

    // Select Decrease
    await user.click(screen.getByRole("radio", { name: /decrease/i }));
    const qtyInput = screen.getByLabelText(/quantity \(pcs\)/i);

    // Exceeds available (100 pcs available)
    await user.type(qtyInput, "150");
    expect(
      await screen.findByText(/This decrease exceeds available stock/i)
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /review & confirm/i }));
    expect(
      await screen.findByText(/^Decrease exceeds available stock \(100 pcs\)\.$/i)
    ).toBeInTheDocument();

    // Valid decrease shows live preview 120 -> -10 -> 110
    await user.clear(qtyInput);
    await user.type(qtyInput, "10");
    expect(await screen.findByText("110 pcs")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/reason code/i), "DAMAGED");
    await user.click(screen.getByRole("button", { name: /review & confirm/i }));
    expect(await screen.findByText("Confirm Stock Adjustment")).toBeInTheDocument();
    expect(screen.getByText("Damaged Goods")).toBeInTheDocument();
  });
});
