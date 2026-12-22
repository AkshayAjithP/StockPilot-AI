import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GlobalSearchModal } from "../components/layout/GlobalSearchModal";

vi.mock("../api/client", () => ({
  apiRequest: vi.fn().mockResolvedValue({
    query: "Alpha",
    total: 1,
    groups: {
      Products: [
        { entity_type: "product", id: "p1", title: "Alpha Bolt", subtitle: "P3-SKU1", href: "/dashboard/products" },
      ],
    },
  }),
}));

describe("GlobalSearchModal (G-18)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("opens on Ctrl+K, displays grouped results, and closes on Escape", async () => {
    render(
      <MemoryRouter>
        <GlobalSearchModal />
      </MemoryRouter>
    );

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const input = await screen.findByPlaceholderText(/Search products, orders/i);
    fireEvent.change(input, { target: { value: "Alpha" } });

    await waitFor(() => expect(screen.getByText("Alpha Bolt")).toBeInTheDocument());
    expect(screen.getByText("Products")).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
