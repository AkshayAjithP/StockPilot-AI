type Quantity = string | number | null | undefined;

/** Reads an API quantity. Missing, blank or non-numeric values give null, never NaN. */
function toQuantity(value: Quantity): number | null {
  if (value === null || value === undefined) return null;
  if (typeof value === "string" && value.trim() === "") return null;
  const num = Number(value);
  return Number.isFinite(num) ? num : null;
}

export interface FulfilmentMeterProps {
  /** Quantity received or fulfilled so far */
  value: Quantity;
  /** Quantity ordered */
  total: Quantity;
}

/** Thin bar for "received / ordered". Shows nothing until something has been received. */
export function FulfilmentMeter({ value, total }: FulfilmentMeterProps) {
  const done = toQuantity(value);
  const ordered = toQuantity(total);
  if (done === null || ordered === null || done <= 0 || ordered <= 0) return null;

  const isComplete = done >= ordered;
  const percent = isComplete ? 100 : (done / ordered) * 100;
  return (
    <span
      className={`sp-meter ${isComplete ? "is-complete" : ""}`.trim()}
      role="img"
      aria-label={`${Math.max(1, Math.floor(percent))}% complete`}
    >
      <span className="sp-meter-fill" style={{ width: `${percent}%` }} />
    </span>
  );
}

export interface StockLevelBarProps {
  onHand: Quantity;
  /** Low-stock threshold. With none, or 0, there is nothing to compare and no bar */
  threshold: Quantity;
}

/** On hand against the low-stock threshold, on a scale from 0 to the larger of the two. */
export function StockLevelBar({ onHand, threshold }: StockLevelBarProps) {
  const quantity = toQuantity(onHand);
  const limit = toQuantity(threshold);
  if (quantity === null || limit === null || limit <= 0) return null;

  const stock = Math.max(0, quantity);
  const scale = Math.max(stock, limit);
  const isAbove = stock > limit;
  return (
    <span
      className={`sp-stock-bar ${isAbove ? "is-above" : ""}`.trim()}
      role="img"
      aria-label={isAbove ? "Above the low-stock threshold" : "At or below the low-stock threshold"}
    >
      <span className="sp-stock-bar-fill" style={{ width: `${(stock / scale) * 100}%` }} />
      <span className="sp-stock-bar-mark" style={{ left: `max(2px, ${(limit / scale) * 100}%)` }} />
    </span>
  );
}

const PROGRESS_STEPS = ["draft", "submitted", "approved", "complete"];

/** Steps finished for each document status. A half step means the last one is under way. */
const STEPS_DONE: Record<string, number> = {
  DRAFT: 1,
  SUBMITTED: 2,
  APPROVED: 3,
  PARTIALLY_RECEIVED: 3.5,
  PARTIALLY_FULFILLED: 3.5,
  FULLY_RECEIVED: 4,
  FULLY_FULFILLED: 4,
};

export interface ProgressSegmentsProps {
  /** Order or transfer status. Cancelled and unknown statuses show nothing */
  status: string | null | undefined;
}

/** Unlabelled draft, submitted, approved and complete segments. */
export function ProgressSegments({ status }: ProgressSegmentsProps) {
  const done = status && Object.hasOwn(STEPS_DONE, status) ? STEPS_DONE[status] : null;
  if (done === null) return null;

  const isPartial = done % 1 !== 0;
  const label = isPartial
    ? "Step 4 of 4, partly complete"
    : `Step ${done} of 4, ${PROGRESS_STEPS[done - 1]}`;
  return (
    <span className="sp-progress" role="img" aria-label={label}>
      {PROGRESS_STEPS.map((step, index) => {
        const state = index + 1 <= done ? "is-done" : index < done ? "is-partial" : "";
        return <span key={step} className={`sp-progress-segment ${state}`.trim()} />;
      })}
    </span>
  );
}
