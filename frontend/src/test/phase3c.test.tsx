import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ProductImageUploader } from "../components/products/ProductImageUploader";
import { AdvancedReportsPanel } from "../components/reports/AdvancedReportsPanel";

vi.mock("../api/client", () => ({
  apiRequest: vi.fn().mockResolvedValue([]),
  getCsrfToken: () => "csrf-token",
  ApiError: class ApiError extends Error {},
}));

describe("Phase 3C Frontend (G-23 & G-24)", () => {
  it("renders AdvancedReportsPanel with XLSX export link and schedule controls", () => {
    render(<AdvancedReportsPanel />);
    expect(screen.getByText(/Export XLSX/i)).toBeInTheDocument();
    expect(screen.getByText(/Add Schedule/i)).toBeInTheDocument();
  });

  it("renders ProductImageUploader empty fallback and upload button for admins", () => {
    render(<ProductImageUploader productId="p1" hasImage={false} canWrite={true} />);
    expect(screen.getByLabelText("No product image")).toBeInTheDocument();
    expect(screen.getByText("Upload")).toBeInTheDocument();
  });
});
