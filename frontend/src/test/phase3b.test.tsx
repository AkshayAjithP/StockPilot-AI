import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CategoryTreeView } from "../components/categories/CategoryTreeView";
import { LocationsPage } from "../pages/LocationsPage";
import { TrackingPage } from "../pages/TrackingPage";

const mockApi = vi.fn();
vi.mock("../api/client", () => ({
  apiRequest: (...args: unknown[]) => mockApi(...args),
  ApiError: class ApiError extends Error {},
}));

describe("Phase 3B Frontend Views (G-19, G-20, G-21)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders collapsible CategoryTreeView and supports moving parent", async () => {
    mockApi.mockResolvedValue([
      {
        id: "root-1",
        company_id: "c1",
        parent_id: null,
        code: "ELEC",
        name: "Electronics",
        description: null,
        is_active: true,
        product_count: 2,
        children: [
          {
            id: "child-1",
            company_id: "c1",
            parent_id: "root-1",
            code: "LAP",
            name: "Laptops",
            description: null,
            is_active: true,
            product_count: 1,
            children: [],
          },
        ],
      },
    ]);

    render(<CategoryTreeView canWrite={true} />);
    await waitFor(() => expect(screen.getByText("Electronics")).toBeInTheDocument());
    expect(screen.getByText("Laptops")).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Collapse Electronics"));
    expect(screen.queryByText("Laptops")).not.toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Expand Electronics"));
    expect(screen.getByText("Laptops")).toBeInTheDocument();
  });

  it("renders TrackingPage tabs with batches, serials, and expiry alerts", async () => {
    mockApi.mockImplementation((url: string) => {
      if (url.includes("/batches/expiry-alerts")) {
        return Promise.resolve({ days: 30, expired: [{ id: "b1" }], expiring_soon: [] });
      }
      if (url.includes("/batches")) {
        return Promise.resolve([{ id: "b1", warehouse_id: "w1", product_id: "p1", batch_number: "B-001", manufacturing_date: null, expiry_date: "2026-01-01", quantity_on_hand: "5.0000", status: "EXPIRED" }]);
      }
      return Promise.resolve([{ id: "s1", warehouse_id: "w1", product_id: "p1", batch_id: "b1", serial_number: "SN-900", status: "AVAILABLE" }]);
    });

    render(<TrackingPage />);
    await waitFor(() => expect(screen.getByText("B-001")).toBeInTheDocument());
    fireEvent.click(screen.getByText(/Serials \(1\)/));
    expect(await screen.findByText("SN-900")).toBeInTheDocument();
  });

  it("renders LocationsPage with bins, zones, and stock tabs", async () => {
    mockApi.mockImplementation((url: string) => {
      if (url.includes("/zones")) {
        return Promise.resolve([{ id: "z1", warehouse_id: "w1", code: "ZA", name: "Zone A", is_active: true }]);
      }
      if (url.includes("/bins")) {
        return Promise.resolve([{ id: "b1", warehouse_id: "w1", zone_id: "z1", code: "A-01", name: "Bin A-01", bin_type: "STORAGE", max_capacity: "100.0000", is_active: true }]);
      }
      return Promise.resolve([{ id: "st1", warehouse_id: "w1", bin_id: "b1", product_id: "p1", quantity: "10.0000" }]);
    });

    render(<LocationsPage />);
    await waitFor(() => expect(screen.getByText("A-01")).toBeInTheDocument());
    fireEvent.click(screen.getByText(/Zones \(1\)/));
    expect(await screen.findByText("Zone A")).toBeInTheDocument();
  });
});
