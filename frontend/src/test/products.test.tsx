import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";

const superAdminAuth = {
  user: {
    id: "11111111-1111-1111-1111-111111111111",
    email: "admin@northstar-logistics.com",
    full_name: "System Administrator",
    role: "superadmin",
    is_active: true,
    last_login_at: "2026-12-19T12:00:00Z",
    company: {
      id: "22222222-2222-2222-2222-222222222222",
      name: "Northstar Logistics",
      slug: "northstar-logistics",
    },
  },
  csrf_token: "test-csrf-token",
};

const regularUserAuth = {
  ...superAdminAuth,
  user: {
    ...superAdminAuth.user,
    id: "33333333-3333-3333-3333-333333333333",
    role: "user",
  },
};

const activeCategory = {
  id: "cat-1",
  name: "Electronics",
  code: "CAT-ELEC",
  description: "Hardware items",
  is_active: true,
  created_at: "2026-12-19T10:00:00Z",
  updated_at: "2026-12-19T10:00:00Z",
};

const inactiveCategory = {
  id: "cat-2",
  name: "Legacy",
  code: "CAT-LEG",
  description: "Retired category",
  is_active: false,
  created_at: "2026-12-19T10:00:00Z",
  updated_at: "2026-12-19T10:00:00Z",
};

function renderProducts() {
  return render(
    <MemoryRouter initialEntries={["/dashboard/products"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("Product Management page", () => {
  it("restricts regular users from managing products", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(regularUserAuth), { status: 200 })
    );

    renderProducts();

    expect(
      await screen.findByRole("heading", { name: /administrator access required/i })
    ).toBeInTheDocument();
  });

  it("shows only active categories for new products and allows create, edit, and deactivate", async () => {
    const createdProduct = {
      id: "prod-1",
      name: "Barcode Scanner",
      sku: "SKU-SCAN-01",
      category_id: activeCategory.id,
      category: {
        id: activeCategory.id,
        name: activeCategory.name,
        code: activeCategory.code,
        is_active: true,
      },
      description: "Handheld 2D scanner",
      unit_of_measure: "Pieces",
      barcode: "0123456789012",
      is_active: true,
      created_at: "2026-12-19T12:30:00Z",
      updated_at: "2026-12-19T12:30:00Z",
    };

    const updatedProduct = {
      ...createdProduct,
      name: "Barcode Scanner Pro",
      description: "Wireless handheld scanner",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.includes("/api/v1/auth/me")) {
        return new Response(JSON.stringify(superAdminAuth), { status: 200 });
      }
      if (url.includes("/api/v1/companies")) {
        return new Response(
          JSON.stringify([
            {
              id: "22222222-2222-2222-2222-222222222222",
              name: "Northstar Logistics",
              code: "NSL",
              is_active: true,
            },
          ]),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/categories")) {
        return new Response(JSON.stringify([activeCategory, inactiveCategory]), { status: 200 });
      }
      if (url.includes("/api/v1/products/paginated") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: currentProducts,
            total: currentProducts.length,
            page: 1,
            page_size: 20,
            total_pages: currentProducts.length ? 1 : 0,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/products") && method === "GET") {
        // Return updated/created product based on whether POST/PUT/PATCH happened
        return new Response(JSON.stringify(currentProducts), { status: 200 });
      }
      if (url.endsWith("/api/v1/products") && method === "POST") {
        currentProducts = [createdProduct];
        return new Response(JSON.stringify(createdProduct), { status: 201 });
      }
      if (url.endsWith(`/api/v1/products/${createdProduct.id}`) && method === "PUT") {
        currentProducts = [updatedProduct];
        return new Response(JSON.stringify(updatedProduct), { status: 200 });
      }
      if (url.endsWith(`/api/v1/products/${createdProduct.id}/status`) && method === "PATCH") {
        const toggled = { ...updatedProduct, is_active: false };
        currentProducts = [toggled];
        return new Response(JSON.stringify(toggled), { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    });

    let currentProducts: typeof createdProduct[] = [];
    const user = userEvent.setup();
    renderProducts();

    expect(await screen.findByText(/no products yet/i)).toBeInTheDocument();

    // Open Add Product form: inactive category must NOT be selectable in the form dropdown
    await user.click(screen.getByRole("button", { name: /add product/i }));
    const categorySelect = screen.getByLabelText(/^category$/i);
    expect(categorySelect).toHaveTextContent("Electronics");
    expect(categorySelect).not.toHaveTextContent("Legacy");

    await user.type(screen.getByLabelText(/product name/i), "Barcode Scanner");
    await user.type(screen.getByLabelText(/sku \/ product code/i), "sku-scan-01");
    await user.type(screen.getByLabelText(/barcode/i), "0123456789012");
    await user.type(screen.getByLabelText(/description/i), "Handheld 2D scanner");
    await user.click(screen.getByRole("button", { name: /create product/i }));

    expect(await screen.findByText("Barcode Scanner")).toBeInTheDocument();
    expect(screen.getByText("Handheld 2D scanner")).toBeInTheDocument();

    // Edit product name and description
    await user.click(screen.getByRole("button", { name: /edit/i }));
    const nameInput = screen.getByLabelText(/product name/i);
    const descInput = screen.getByLabelText(/description/i);
    await user.clear(nameInput);
    await user.type(nameInput, "Barcode Scanner Pro");
    await user.clear(descInput);
    await user.type(descInput, "Wireless handheld scanner");
    await user.click(screen.getByRole("button", { name: /save changes/i }));

    expect(await screen.findByText("Barcode Scanner Pro")).toBeInTheDocument();
    expect(screen.getByText("Wireless handheld scanner")).toBeInTheDocument();

    // Deactivate product
    await user.click(screen.getByRole("button", { name: /deactivate/i }));
    await waitFor(() => {
      expect(screen.getByText(/has been deactivated/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^activate$/i })).toBeInTheDocument();
  });

  it("renders grouped measurement units, supports custom unit, and generates editable SKU", async () => {
    const legacyProduct = {
      id: "prod-legacy",
      name: "Legacy Item",
      sku: "SKU-LEG-01",
      category_id: activeCategory.id,
      category: {
        id: activeCategory.id,
        name: activeCategory.name,
        code: activeCategory.code,
        is_active: true,
      },
      description: null,
      unit_of_measure: "Vintage Crate",
      barcode: null,
      is_active: true,
      created_at: "2026-12-19T12:30:00Z",
      updated_at: "2026-12-19T12:30:00Z",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.includes("/api/v1/auth/me")) {
        return new Response(JSON.stringify(superAdminAuth), { status: 200 });
      }
      if (url.includes("/api/v1/companies")) {
        return new Response(
          JSON.stringify([
            {
              id: "22222222-2222-2222-2222-222222222222",
              name: "Northstar Logistics",
              code: "NSL",
              is_active: true,
            },
          ]),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/categories")) {
        return new Response(JSON.stringify([activeCategory]), { status: 200 });
      }
      if (url.includes("/api/v1/products/generate-sku") && method === "POST") {
        return new Response(JSON.stringify({ sku: "SP-CATELEC-AB12CD" }), { status: 200 });
      }
      if (url.includes("/api/v1/products/paginated") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: [legacyProduct],
            total: 1,
            page: 1,
            page_size: 20,
            total_pages: 1,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/products") && method === "GET") {
        return new Response(JSON.stringify([legacyProduct]), { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    });

    const user = userEvent.setup();
    renderProducts();

    // Legacy product retains its unit value when opened in Edit mode
    expect(await screen.findByText("Legacy Item")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /edit/i }));
    const unitTrigger = screen.getByRole("combobox", { name: /^unit of measurement$/i });
    expect(unitTrigger).toHaveTextContent("Custom: Vintage Crate");
    expect(screen.getByLabelText(/custom unit of measurement/i)).toHaveValue("Vintage Crate");

    // Open searchable selector and verify all 6 measurement groups are present
    await user.click(unitTrigger);
    const listbox = screen.getByRole("listbox", { name: /units of measurement/i });
    for (const group of ["Count", "Weight", "Volume", "Length", "Area", "Packaging"]) {
      expect(listbox.querySelector(`[role="group"][aria-label="${group}"]`)).not.toBeNull();
    }

    // Search by abbreviation ("kg") and select Kilogram (kg) via keyboard
    const searchInput = screen.getByRole("textbox", { name: /search units of measurement/i });
    await user.type(searchInput, "kg");
    expect(screen.getByRole("option", { name: "Kilogram (kg)" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "Litre (L)" })).not.toBeInTheDocument();
    await user.keyboard("{Enter}");
    expect(unitTrigger).toHaveTextContent("Kilogram (kg)");

    // Search non-matching query and select Custom option
    await user.click(unitTrigger);
    const searchInput2 = screen.getByRole("textbox", { name: /search units of measurement/i });
    await user.type(searchInput2, "Drum");
    expect(screen.getByText(/no matching standard units found/i)).toBeInTheDocument();
    await user.click(screen.getByRole("option", { name: /use custom unit: "drum"/i }));
    expect(screen.getByLabelText(/custom unit of measurement/i)).toHaveValue("Drum");
    expect(unitTrigger).toHaveTextContent("Custom: Drum");

    // Generate SKU button populates the SKU input and leaves it editable
    await user.click(screen.getByRole("button", { name: /generate sku/i }));
    const skuInput = screen.getByLabelText(/sku \/ product code/i);
    expect(await screen.findByDisplayValue("SP-CATELEC-AB12CD")).toBeInTheDocument();
    await user.type(skuInput, "-X");
    expect(skuInput).toHaveValue("SP-CATELEC-AB12CD-X");
  });
});
