import type { SOStatus } from "../types/salesOrders";

export const SO_STATUS_META: Record<
  SOStatus,
  { label: string; variant: "neutral" | "primary" | "success" | "warning" | "danger" }
> = {
  DRAFT: { label: "Draft", variant: "neutral" },
  SUBMITTED: { label: "Submitted", variant: "primary" },
  APPROVED: { label: "Approved", variant: "warning" },
  PARTIALLY_FULFILLED: { label: "Partially Fulfilled", variant: "primary" },
  FULLY_FULFILLED: { label: "Fully Fulfilled", variant: "success" },
  CANCELLED: { label: "Cancelled", variant: "danger" },
};
