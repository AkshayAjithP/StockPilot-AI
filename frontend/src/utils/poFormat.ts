import type { DiscountType, POStatus } from "../types/purchaseOrders";

export const PO_STATUS_META: Record<
  POStatus,
  { label: string; variant: "neutral" | "info" | "primary" | "success" | "warning" | "danger" }
> = {
  DRAFT: { label: "Draft", variant: "neutral" },
  SUBMITTED: { label: "Submitted", variant: "info" },
  APPROVED: { label: "Approved", variant: "primary" },
  PARTIALLY_RECEIVED: { label: "Partially Received", variant: "warning" },
  FULLY_RECEIVED: { label: "Fully Received", variant: "success" },
  CANCELLED: { label: "Cancelled", variant: "neutral" },
};

export function formatMoney(amount: string | number | null | undefined, currency = "INR"): string {
  const num = Number(amount ?? 0);
  if (!Number.isFinite(num)) return `${currency} 0.00`;
  return `${currency} ${num.toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function previewLineAmounts(line: {
  ordered_qty: string;
  unit_price: string;
  discount_type: DiscountType;
  discount_value: string;
  tax_percent: string;
}): { gross: number; discount: number; subtotal: number; tax: number; total: number } {
  const qty = Number(line.ordered_qty);
  const price = Number(line.unit_price);
  const discVal = Number(line.discount_value || 0);
  const taxPct = Number(line.tax_percent || 0);

  if (!Number.isFinite(qty) || qty <= 0 || !Number.isFinite(price) || price < 0) {
    return { gross: 0, discount: 0, subtotal: 0, tax: 0, total: 0 };
  }
  const round2 = (v: number) => Math.round((v + Number.EPSILON) * 100) / 100;
  const gross = round2(qty * price);
  let discount = 0;
  if (line.discount_type === "PERCENT" && Number.isFinite(discVal) && discVal >= 0) {
    discount = round2((gross * Math.min(discVal, 100)) / 100);
  } else if (line.discount_type === "AMOUNT" && Number.isFinite(discVal) && discVal >= 0) {
    discount = round2(Math.min(discVal, gross));
  }
  const subtotal = round2(Math.max(0, gross - discount));
  const tax = Number.isFinite(taxPct) && taxPct >= 0 ? round2((subtotal * taxPct) / 100) : 0;
  const total = round2(subtotal + tax);
  return { gross, discount, subtotal, tax, total };
}

export function todayDateOnly(): string {
  return new Date().toISOString().slice(0, 10);
}
