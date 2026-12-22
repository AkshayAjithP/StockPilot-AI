import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ValuationPage } from "../pages/ValuationPage";

const mockSummary = vi.fn();
const mockMovements = vi.fn();
vi.mock("../api/valuation", () => ({
  fetchValuationSummary: (...args: unknown[]) => mockSummary(...args),
  fetchValuationMovements: (...args: unknown[]) => mockMovements(...args),
  setOpeningCostRequest: vi.fn(),
}));

describe("ValuationPage (G-06)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders summary KPIs, valued/unvalued badges, and carrying costs", async () => {
    mockSummary.mockResolvedValue({
      currency: "INR",
      total_inventory_value: "3000.000000",
      total_cogs: "600.000000",
      valued_sku_count: 1,
      unvalued_sku_count: 1,
      warehouses: [],
      items: [
        {
          warehouse_id: "w1",
          warehouse_code: "WH1",
          warehouse_name: "Main",
          product_id: "p1",
          product_sku: "SKU-1",
          product_name: "Bearing",
          on_hand_qty: "20.0000",
          average_unit_cost: "150.000000",
          total_value: "3000.000000",
          currency: "INR",
          is_valued: true,
        },
        {
          warehouse_id: "w1",
          warehouse_code: "WH1",
          warehouse_name: "Main",
          product_id: "p2",
          product_sku: "SKU-2",
          product_name: "Washer",
          on_hand_qty: "5.0000",
          average_unit_cost: null,
          total_value: null,
          currency: "INR",
          is_valued: false,
        },
      ],
    });
    mockMovements.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });

    render(<ValuationPage />);
    await waitFor(() => {
      expect(screen.getAllByText("INR 3000.000000").length).toBeGreaterThanOrEqual(2);
    });
    expect(screen.getByText("INR 600.000000")).toBeInTheDocument();
    expect(screen.getByText("Valued")).toBeInTheDocument();
    expect(screen.getByText("Unvalued")).toBeInTheDocument();
  });
});
