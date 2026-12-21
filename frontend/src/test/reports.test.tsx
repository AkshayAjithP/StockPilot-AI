import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReportsPage } from "../pages/ReportsPage";

vi.mock("../context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u1", role: "company_admin", full_name: "Admin", email: "admin@test.com", company_id: "c1" },
  }),
}));

vi.mock("../api/companies", () => ({ listCompaniesRequest: vi.fn(() => Promise.resolve([])) }));
vi.mock("../api/warehouses", () => ({ listWarehousesRequest: vi.fn(() => Promise.resolve([{ id: "w1", code: "WH1", name: "Main WH" }])) }));
vi.mock("../api/categories", () => ({ listCategoriesRequest: vi.fn(() => Promise.resolve([])) }));
vi.mock("../api/products", () => ({ listProductsRequest: vi.fn(() => Promise.resolve([])) }));
vi.mock("../api/suppliers", () => ({ listSuppliersRequest: vi.fn(() => Promise.resolve([])) }));
vi.mock("../api/customers", () => ({ listCustomersRequest: vi.fn(() => Promise.resolve([])) }));

const mockDownloadCsv = vi.fn().mockResolvedValue(undefined);
const mockGetOverview = vi.fn();
const mockGetCurrentStock = vi.fn();
const mockGetValuation = vi.fn();

vi.mock("../api/reports", () => ({
  downloadReportCsv: (...args: unknown[]) => mockDownloadCsv(...args),
  reportsApi: {
    getOverview: (...args: unknown[]) => mockGetOverview(...args),
    getInventorySummary: vi.fn().mockResolvedValue({
      generated_at: "2026-12-21T00:00:00Z",
      total_active_products: 2,
      total_warehouses: 1,
      total_on_hand_qty: "65.0000",
      total_reserved_qty: "3.0000",
      total_available_qty: "62.0000",
      total_incoming_qty: "10.0000",
      valuation_available: false,
      valuation_note: "Costing not configured.",
      low_stock_count: 1,
      out_of_stock_count: 0,
      warehouse_breakdown: [],
      category_breakdown: [],
    }),
    getCurrentStock: (...args: unknown[]) => mockGetCurrentStock(...args),
    getLowStock: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getStockMovements: vi.fn().mockResolvedValue({ date_from: "", date_to: "", group_by: "day", generated_at: "", opening_balance: "0.0000", total_incoming_qty: "0.0000", total_outgoing_qty: "0.0000", closing_balance: "0.0000", groups: [], items: [], total: 0, page: 1, page_size: 25, total_pages: 1 }),
    getStockLedger: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1 }),
    getPurchaseSummary: vi.fn().mockResolvedValue({ date_from: "", date_to: "", generated_at: "", total_purchase_orders: 0, draft_orders: 0, submitted_orders: 0, approved_orders: 0, partially_received_orders: 0, fully_received_orders: 0, cancelled_orders: 0, ordered_values_by_currency: [], total_ordered_qty: "0.0000", total_received_accepted_qty: "0.0000", total_rejected_qty: "0.0000", outstanding_qty: "0.0000", accepted_receipt_values_by_currency: [], activity_over_time: [] }),
    getPurchaseOrders: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getSupplierPurchases: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getProductPurchases: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getGoodsReceipts: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getSalesSummary: vi.fn().mockResolvedValue({ date_from: "", date_to: "", generated_at: "", total_sales_orders: 0, draft_orders: 0, submitted_orders: 0, approved_orders: 0, partially_fulfilled_orders: 0, fully_fulfilled_orders: 0, cancelled_orders: 0, ordered_values_by_currency: [], fulfilled_values_by_currency: [], total_ordered_qty: "0.0000", total_fulfilled_qty: "0.0000", outstanding_fulfilment_qty: "0.0000", activity_over_time: [] }),
    getSalesOrders: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getCustomerSales: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getProductSales: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getGoodsIssues: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getTransferSummary: vi.fn().mockResolvedValue({ date_from: "", date_to: "", generated_at: "", total_transfers: 0, draft_transfers: 0, submitted_transfers: 0, approved_transfers: 0, partially_received_transfers: 0, fully_received_transfers: 0, cancelled_transfers: 0, total_dispatched_qty: "0.0000", total_accepted_received_qty: "0.0000", total_rejected_qty: "0.0000", outstanding_in_transit_qty: "0.0000", activity_over_time: [] }),
    getTransferOrders: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getTransferInTransit: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getTransferHistory: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, total_pages: 1, generated_at: "" }),
    getValuation: (...args: unknown[]) => mockGetValuation(...args),
  },
}));

describe("ReportsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGetOverview.mockResolvedValue({
      date_from: "2026-12-01",
      date_to: "2026-12-21",
      generated_at: "2026-12-21T00:00:00Z",
      total_products: 5,
      total_warehouses: 2,
      total_on_hand_qty: "120.0000",
      total_reserved_qty: "10.0000",
      total_available_qty: "110.0000",
      total_incoming_qty: "15.0000",
      low_stock_count: 1,
      out_of_stock_count: 0,
      open_purchase_orders: 3,
      outstanding_sales_orders: 2,
      transfers_in_transit_count: 1,
      transfers_in_transit_qty: "4.0000",
      stock_movements_over_time: [{ period: "2026-12-20", incoming_qty: "20.0000", outgoing_qty: "5.0000", net_qty: "15.0000", order_count: 2, quantity: "0.0000" }],
      purchase_activity_over_time: [],
      sales_activity_over_time: [],
      transfer_activity_over_time: [],
      warehouse_distribution: [{ warehouse_id: "w1", warehouse_code: "WH1", warehouse_name: "Main WH", product_count: 5, on_hand_qty: "120.0000", reserved_qty: "10.0000", available_qty: "110.0000", incoming_qty: "15.0000", low_stock_count: 1, out_of_stock_count: 0 }],
      top_purchased_products: [],
      top_fulfilled_sales_products: [],
      low_stock_products: [],
    });
    mockGetCurrentStock.mockResolvedValue({
      items: [
        {
          warehouse_id: "w1",
          warehouse_code: "WH1",
          warehouse_name: "Main WH",
          product_id: "p1",
          sku: "SKU-001",
          product_name: "Hex Bolt",
          category_id: "c1",
          category_name: "Hardware",
          unit_of_measure: "Piece (pcs)",
          on_hand_qty: "120.0000",
          reserved_qty: "10.0000",
          available_qty: "110.0000",
          incoming_qty: "15.0000",
          low_stock_threshold: "20.0000",
          stock_status: "IN_STOCK",
        },
      ],
      total: 1,
      page: 1,
      page_size: 25,
      total_pages: 1,
      generated_at: "2026-12-21T00:00:00Z",
    });
    mockGetValuation.mockResolvedValue({
      generated_at: "2026-12-21T00:00:00Z",
      available: false,
      costing_method: null,
      total_valuation: null,
      currency_code: null,
      explanation: "Inventory valuation is currently unavailable because no perpetual costing data exists.",
      required_costing_data: ["Per-SKU unit cost"],
      total_active_products: 5,
      total_on_hand_qty: "120.0000",
      warehouse_stock_context: [],
    });
  });

  it("renders operational overview, switches to Current Stock, exports CSV, and shows honest Valuation unavailable state", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <ReportsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Reports & Analytics")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText("120").length).toBeGreaterThanOrEqual(1));
    expect(screen.getByText("Stock Movement Over Time")).toBeInTheDocument();

    // Switch to Inventory Reports -> Current Stock and export CSV
    await user.click(screen.getByRole("tab", { name: /Inventory Reports/i }));
    await user.click(await screen.findByRole("tab", { name: /Current Stock/i }));
    expect(await screen.findByText("SKU-001")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Export CSV/i }));
    await waitFor(() => expect(mockDownloadCsv).toHaveBeenCalledTimes(1));

    // Switch to Stock Valuation
    await user.click(screen.getByRole("tab", { name: /Stock Valuation/i }));
    expect(await screen.findByText(/Stock Valuation Unavailable/i)).toBeInTheDocument();
    expect(screen.getByText("Per-SKU unit cost")).toBeInTheDocument();
  });

  it("displays error alert when API fails and resets filters", async () => {
    mockGetOverview.mockRejectedValueOnce(new Error("Report service error"));
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <ReportsPage />
      </MemoryRouter>
    );
    expect(await screen.findByText("Report service error")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Reset Filters/i }));
    await waitFor(() => expect(mockGetOverview).toHaveBeenCalledTimes(2));
  });
});
