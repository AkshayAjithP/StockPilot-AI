import type {
  AdjustmentReasonCode,
  MovementType,
  StockStatus,
} from "../types/inventory";

export const DECIMAL_INPUT_PATTERN = /^\d+(\.\d{1,4})?$/;

export const ADJUSTMENT_REASON_OPTIONS: {
  value: AdjustmentReasonCode;
  label: string;
}[] = [
  { value: "CYCLE_COUNT", label: "Cycle Count" },
  { value: "DAMAGED", label: "Damaged Goods" },
  { value: "EXPIRED", label: "Expired Stock" },
  { value: "FOUND", label: "Found / Surplus" },
  { value: "THEFT_LOSS", label: "Theft / Loss" },
  { value: "DATA_CORRECTION", label: "Data Correction" },
  { value: "REVERSAL", label: "Reversal" },
];

export const MOVEMENT_TYPE_OPTIONS: {
  value: MovementType;
  label: string;
}[] = [
  { value: "OPENING_STOCK", label: "Opening Stock" },
  { value: "ADJUSTMENT_IN", label: "Adjustment (+)" },
  { value: "ADJUSTMENT_OUT", label: "Adjustment (−)" },
  { value: "REVERSAL", label: "Reversal" },
  { value: "GOODS_RECEIPT", label: "Goods Receipt" },
  { value: "TRANSFER_IN", label: "Transfer In" },
  { value: "TRANSFER_OUT", label: "Transfer Out" },
  { value: "RESERVATION", label: "Reservation" },
  { value: "RESERVATION_RELEASE", label: "Reservation Release" },
  { value: "SALES_ISSUE", label: "Sales Issue" },
  { value: "RETURN_IN", label: "Return In" },
  { value: "PURCHASE_RETURN", label: "Purchase Return" },
];

export const STOCK_STATUS_OPTIONS: {
  value: "all" | StockStatus;
  label: string;
}[] = [
  { value: "all", label: "All statuses" },
  { value: "in_stock", label: "In Stock" },
  { value: "low_stock", label: "Low Stock" },
  { value: "out_of_stock", label: "Out of Stock" },
];

/**
 * Formats a decimal string or number cleanly without binary floating-point artifacts.
 * Trims unnecessary trailing zeros while preserving up to 4 fractional digits.
 */
export function formatQty(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "0";
  const raw = String(value).trim();
  if (!raw) return "0";
  const negative = raw.startsWith("-");
  const unsigned = negative ? raw.slice(1) : raw;
  const parts = unsigned.split(".");
  if (parts.length > 2 || !/^\d+$/.test(parts[0] || "0")) {
    return raw;
  }
  const intPart = (parts[0] || "0").replace(/^0+(?=\d)/, "");
  const fracPart = (parts[1] ?? "").replace(/0+$/, "");
  const groupedInt = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const formatted = fracPart ? `${groupedInt}.${fracPart}` : groupedInt;
  if (formatted === "0") return "0";
  return negative ? `-${formatted}` : formatted;
}

/**
 * Formats a signed delta value for ledger entries (+10, -2.5, 0).
 */
export function formatSignedQty(value: string | number | null | undefined): string {
  const formatted = formatQty(value);
  if (formatted === "0" || formatted.startsWith("-")) return formatted;
  return `+${formatted}`;
}

/**
 * Extracts a compact unit symbol from Product.unit_of_measure (e.g., "Kilogram (kg)" -> "kg").
 */
export function formatShortUom(unitOfMeasure: string | null | undefined): string {
  if (!unitOfMeasure) return "";
  const match = unitOfMeasure.match(/\(([^)]+)\)\s*$/);
  return match ? match[1] : unitOfMeasure;
}

/**
 * Exact integer-scaled decimal arithmetic (scale 10^4) for UI previews only.
 * The backend remains the single source of truth for persisted balances.
 */
const SCALE_DIGITS = 4;
const SCALE_FACTOR = 10_000n;

function toScaledBigInt(raw: string | number | null | undefined): bigint | null {
  if (raw === null || raw === undefined) return null;
  const str = String(raw).trim();
  if (!/^-?\d+(\.\d{1,4})?$/.test(str)) return null;
  const negative = str.startsWith("-");
  const unsigned = negative ? str.slice(1) : str;
  const [intStr, fracStr = ""] = unsigned.split(".");
  const paddedFrac = fracStr.padEnd(SCALE_DIGITS, "0");
  const magnitude = BigInt(intStr) * SCALE_FACTOR + BigInt(paddedFrac);
  return negative ? -magnitude : magnitude;
}

function fromScaledBigInt(value: bigint): string {
  const negative = value < 0n;
  const abs = negative ? -value : value;
  const intPart = abs / SCALE_FACTOR;
  const fracPart = (abs % SCALE_FACTOR).toString().padStart(SCALE_DIGITS, "0");
  const trimmedFrac = fracPart.replace(/0+$/, "");
  const base = trimmedFrac ? `${intPart.toString()}.${trimmedFrac}` : intPart.toString();
  return negative && base !== "0" ? `-${base}` : base;
}

export function previewAdjustedBalance(
  currentQty: string | number | null | undefined,
  deltaQty: string | number | null | undefined,
  direction: "INCREASE" | "DECREASE"
): { result: string | null; isNegative: boolean } {
  const current = toScaledBigInt(currentQty);
  const delta = toScaledBigInt(deltaQty);
  if (current === null || delta === null) {
    return { result: null, isNegative: false };
  }
  const next = direction === "INCREASE" ? current + delta : current - delta;
  return { result: fromScaledBigInt(next), isNegative: next < 0n };
}

export function isQtyExceeding(
  qty: string | number | null | undefined,
  limit: string | number | null | undefined
): boolean {
  const q = toScaledBigInt(qty);
  const l = toScaledBigInt(limit);
  if (q === null || l === null) return false;
  return q > l;
}

export function isPositiveDecimal(raw: string): boolean {
  const trimmed = raw.trim();
  if (!DECIMAL_INPUT_PATTERN.test(trimmed)) return false;
  const scaled = toScaledBigInt(trimmed);
  return scaled !== null && scaled > 0n;
}

export function isNonNegativeDecimal(raw: string): boolean {
  const trimmed = raw.trim();
  if (!DECIMAL_INPUT_PATTERN.test(trimmed)) return false;
  const scaled = toScaledBigInt(trimmed);
  return scaled !== null && scaled >= 0n;
}

export function getStockStatusMeta(status: StockStatus): {
  label: string;
  variant: "success" | "warning" | "danger";
} {
  switch (status) {
    case "in_stock":
      return { label: "In Stock", variant: "success" };
    case "low_stock":
      return { label: "Low Stock", variant: "warning" };
    case "out_of_stock":
      return { label: "Out of Stock", variant: "danger" };
  }
}

export function getMovementTypeMeta(type: MovementType): {
  label: string;
  variant: "primary" | "neutral" | "success" | "danger" | "warning";
} {
  switch (type) {
    case "OPENING_STOCK":
      return { label: "Opening Stock", variant: "primary" };
    case "ADJUSTMENT_IN":
    case "GOODS_RECEIPT":
    case "TRANSFER_IN":
    case "RETURN_IN":
      return {
        label:
          type === "ADJUSTMENT_IN"
            ? "Adjustment (+)"
            : type === "GOODS_RECEIPT"
              ? "Goods Receipt"
              : type === "TRANSFER_IN"
                ? "Transfer In"
                : "Return In",
        variant: "success",
      };
    case "ADJUSTMENT_OUT":
    case "TRANSFER_OUT":
    case "SALES_ISSUE":
    case "PURCHASE_RETURN":
      return {
        label:
          type === "ADJUSTMENT_OUT"
            ? "Adjustment (−)"
            : type === "TRANSFER_OUT"
              ? "Transfer Out"
              : type === "PURCHASE_RETURN"
                ? "Purchase Return"
                : "Sales Issue",
        variant: "neutral",
      };
    case "REVERSAL":
      return { label: "Reversal", variant: "warning" };
    case "RESERVATION":
      return { label: "Reservation", variant: "warning" };
    case "RESERVATION_RELEASE":
      return { label: "Release", variant: "neutral" };
  }
}

export function formatReasonCode(code: string | null | undefined): string {
  if (!code) return "—";
  const match = ADJUSTMENT_REASON_OPTIONS.find((opt) => opt.value === code);
  return match ? match.label : code.replace(/_/g, " ");
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function todayIsoDate(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `inv-${Date.now()}-${Math.random().toString(36).slice(2, 11)}`;
}
