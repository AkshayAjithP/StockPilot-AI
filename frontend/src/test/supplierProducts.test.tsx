import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SupplierCatalogueSection } from "../components/suppliers/SupplierCatalogueSection";

const mockUseAuth = vi.fn();
vi.mock("../context/AuthContext", () => ({
  useAuth: () => mockUseAuth(),
}));

const mockList = vi.fn();
vi.mock("../api/supplierProducts", () => ({
  listSupplierProducts: (...args: unknown[]) => mockList(...args),
  createSupplierProduct: vi.fn(),
  setPreferredSupplierProduct: vi.fn(),
  setSupplierProductStatus: vi.fn(),
}));

const suppliers = [{ id: "s1", company_id: "c1", code: "SUPA", name: "Supplier A", contact_person: null, email: null, phone: null, alternate_phone: null, address: null, city: null, state: null, postal_code: null, country: null, tax_id: null, website: null, notes: null, is_active: true, created_at: "", updated_at: "" }];
const products = [{ id: "p1", sku: "PROD-001", name: "Valve", company_id: "c1", category_id: "cat1", category: { id: "cat1", code: "CAT", name: "Cat", is_active: true }, unit_of_measure: "Piece (pcs)", description: null, barcode: null, is_active: true, created_at: "", updated_at: "" }];

describe("SupplierCatalogueSection (G-16)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows Link Product button for Company Admin and renders catalogue items", async () => {
    mockUseAuth.mockReturnValue({ user: { role: "company_admin" } });
    mockList.mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
      items: [
        {
          id: "sp-1",
          company_id: "c1",
          supplier: { id: "s1", code: "SUPA", name: "Supplier A", is_active: true },
          product: { id: "p1", sku: "PROD-001", name: "Valve", unit_of_measure: "Piece (pcs)", is_active: true },
          supplier_sku: "SUPA-1001",
          supplier_description: null,
          unit_price: "42.500000",
          currency: "INR",
          min_order_qty: "10.0000",
          lead_time_days: 5,
          is_preferred: true,
          is_active: true,
          notes: null,
          created_at: "",
          updated_at: "",
        },
      ],
    });

    render(<SupplierCatalogueSection suppliers={suppliers} products={products} />);
    await waitFor(() => {
      expect(screen.getByText("SUPA-1001")).toBeInTheDocument();
    });
    expect(screen.getAllByText("Preferred").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByRole("button", { name: /link product/i })).toBeInTheDocument();
  });

  it("hides write controls for Warehouse Manager", async () => {
    mockUseAuth.mockReturnValue({ user: { role: "warehouse_manager" } });
    mockList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });

    render(<SupplierCatalogueSection suppliers={suppliers} products={products} />);
    await waitFor(() => {
      expect(screen.getByText(/no supplier-product links found/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /link product/i })).not.toBeInTheDocument();
  });
});
