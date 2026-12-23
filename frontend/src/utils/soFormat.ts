import type { SOStatus } from "../types/salesOrders";

export const SO_STATUS_META: Record<
  SOStatus,
  { label: string; variant: "neutral" | "info" | "primary" | "success" | "warning" | "danger" }
> = {
  DRAFT: { label: "Draft", variant: "neutral" },
  SUBMITTED: { label: "Submitted", variant: "info" },
  APPROVED: { label: "Approved", variant: "primary" },
  PARTIALLY_FULFILLED: { label: "Partially Fulfilled", variant: "warning" },
  FULLY_FULFILLED: { label: "Fully Fulfilled", variant: "success" },
  CANCELLED: { label: "Cancelled", variant: "neutral" },
};
