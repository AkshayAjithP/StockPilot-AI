import { useEffect, useState, type FormEvent } from "react";
import { SlidersHorizontal } from "lucide-react";
import { ApiError } from "../../api/client";
import { getInventoryDetail, updateLowStockThreshold } from "../../api/inventory";
import {
  Alert,
  Button,
  DataTable,
  Dialog,
  EmptyState,
  FormField,
  Input,
  StatusBadge,
  TableSkeleton,
} from "../../components/ui";
import type { InventoryBalanceItem, InventoryDetail } from "../../types/inventory";
import {
  formatDateTime,
  formatQty,
  formatReasonCode,
  formatShortUom,
  formatSignedQty,
  getMovementTypeMeta,
  getStockStatusMeta,
  isNonNegativeDecimal,
} from "../../utils/inventoryFormat";

interface InventoryDetailDialogProps {
  open: boolean;
  item: InventoryBalanceItem | null;
  canSetThreshold: boolean;
  canAdjust: boolean;
  onClose: () => void;
  onAdjust: (item: InventoryBalanceItem) => void;
  onThresholdUpdated: (message: string) => void;
}

export function InventoryDetailDialog({
  open,
  item,
  canSetThreshold,
  canAdjust,
  onClose,
  onAdjust,
  onThresholdUpdated,
}: InventoryDetailDialogProps) {
  const [detail, setDetail] = useState<InventoryDetail | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [thresholdInput, setThresholdInput] = useState("");
  const [thresholdError, setThresholdError] = useState<string | null>(null);
  const [thresholdSuccess, setThresholdSuccess] = useState<string | null>(null);
  const [isSavingThreshold, setIsSavingThreshold] = useState(false);

  useEffect(() => {
    if (!open || !item) {
      setDetail(null);
      setLoadError(null);
      setThresholdError(null);
      setThresholdSuccess(null);
      return;
    }

    let active = true;
    setIsLoading(true);
    setLoadError(null);
    setThresholdError(null);
    setThresholdSuccess(null);
    setThresholdInput(
      item.low_stock_threshold !== null && item.low_stock_threshold !== undefined
        ? formatQty(item.low_stock_threshold).replace(/,/g, "")
        : ""
    );

    getInventoryDetail(item.warehouse_id, item.product_id)
      .then((res) => {
        if (!active) return;
        setDetail(res);
        setThresholdInput(
          res.low_stock_threshold !== null && res.low_stock_threshold !== undefined
            ? String(res.low_stock_threshold).replace(/\.?0+$/, (m) =>
                m.startsWith(".") ? "" : m
              )
            : ""
        );
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setLoadError(err.message);
        } else {
          setLoadError("Unable to load inventory balance details.");
        }
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [open, item]);

  const current = detail ?? item;
  const unit = formatShortUom(current?.product.unit_of_measure);
  const statusMeta = current ? getStockStatusMeta(current.stock_status) : null;

  async function handleSaveThreshold(event: FormEvent) {
    event.preventDefault();
    if (!current || !canSetThreshold) return;

    const trimmed = thresholdInput.trim();
    if (trimmed !== "" && !isNonNegativeDecimal(trimmed)) {
      setThresholdError("Enter a non-negative number with up to 4 decimal places, or leave blank to clear.");
      return;
    }

    setIsSavingThreshold(true);
    setThresholdError(null);
    setThresholdSuccess(null);
    try {
      const updated = await updateLowStockThreshold(
        current.warehouse_id,
        current.product_id,
        { low_stock_threshold: trimmed === "" ? null : trimmed }
      );
      setDetail((prev) =>
        prev
          ? {
              ...prev,
              low_stock_threshold: updated.low_stock_threshold,
              stock_status: updated.stock_status,
            }
          : null
      );
      const msg =
        trimmed === ""
          ? `Cleared low-stock threshold for ${current.product.sku} at ${current.warehouse.code}.`
          : `Updated low-stock threshold to ${formatQty(trimmed)} ${unit} for ${current.product.sku} at ${current.warehouse.code}.`;
      setThresholdSuccess(msg);
      onThresholdUpdated(msg);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setThresholdError(err.message);
      } else {
        setThresholdError("Unable to update threshold. Please try again.");
      }
    } finally {
      setIsSavingThreshold(false);
    }
  }

  return (
    <Dialog
      open={open && Boolean(item)}
      onClose={onClose}
      size="lg"
      title={current ? current.product.name : "Inventory Detail"}
      description={
        current
          ? `${current.product.sku} · ${current.warehouse.name} (${current.warehouse.code})`
          : undefined
      }
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
          {canAdjust && current && (
            <Button
              variant="primary"
              disabled={!current.product.is_active || !current.warehouse.is_active}
              onClick={() => {
                onClose();
                onAdjust(current);
              }}
            >
              <SlidersHorizontal size={14} />
              <span>Adjust Stock</span>
            </Button>
          )}
        </>
      }
    >
      {current && (
        <div className="sp-inventory-stack">
          {loadError && <Alert variant="danger">{loadError}</Alert>}

          <div className="sp-detail-grid">
            <div className="sp-detail-item">
              <div className="sp-detail-label">On-Hand Qty</div>
              <div className="sp-detail-value sp-num-cell" style={{ textAlign: "left" }}>
                {formatQty(current.on_hand_qty)} {unit}
              </div>
            </div>
            <div className="sp-detail-item">
              <div className="sp-detail-label">Reserved Qty</div>
              <div className="sp-detail-value sp-num-cell" style={{ textAlign: "left" }}>
                {formatQty(current.reserved_qty)} {unit}
              </div>
            </div>
            <div className="sp-detail-item">
              <div className="sp-detail-label">Available Qty</div>
              <div className="sp-detail-value sp-num-cell" style={{ textAlign: "left" }}>
                <strong>
                  {formatQty(current.available_qty)} {unit}
                </strong>
              </div>
            </div>
            <div className="sp-detail-item">
              <div className="sp-detail-label">Incoming Qty</div>
              <div className="sp-detail-value sp-num-cell" style={{ textAlign: "left" }}>
                {formatQty(current.incoming_qty)} {unit}
              </div>
            </div>
            <div className="sp-detail-item">
              <div className="sp-detail-label">Stock Status</div>
              <div className="sp-detail-value">
                {statusMeta && (
                  <StatusBadge variant={statusMeta.variant} dot>
                    {statusMeta.label}
                  </StatusBadge>
                )}
              </div>
            </div>
            <div className="sp-detail-item">
              <div className="sp-detail-label">Unit of Measure</div>
              <div className="sp-detail-value">{current.product.unit_of_measure}</div>
            </div>
            <div className="sp-detail-item">
              <div className="sp-detail-label">Opening Stock</div>
              <div className="sp-detail-value">
                {current.opening_stock_recorded ? "Recorded" : "Not yet recorded"}
              </div>
            </div>
            <div className="sp-detail-item">
              <div className="sp-detail-label">Last Updated</div>
              <div className="sp-detail-value">{formatDateTime(current.updated_at)}</div>
            </div>
          </div>

          <div className="sp-preview-box">
            <div className="sp-preview-title">Low-Stock Threshold</div>
            {canSetThreshold ? (
              <form onSubmit={handleSaveThreshold} className="sp-form-stack" noValidate>
                {thresholdError && <Alert variant="danger">{thresholdError}</Alert>}
                {thresholdSuccess && <Alert variant="success">{thresholdSuccess}</Alert>}
                <div style={{ display: "flex", alignItems: "flex-end", gap: "var(--space-3)", flexWrap: "wrap" }}>
                  <div style={{ flex: 1, minWidth: "200px" }}>
                    <FormField
                      label={`Reorder Threshold (${unit || "units"})`}
                      htmlFor="detail-low-stock-threshold"
                      optional
                      hint="Leave blank to clear threshold alerts for this warehouse-product pair."
                    >
                      <Input
                        id="detail-low-stock-threshold"
                        type="text"
                        inputMode="decimal"
                        placeholder="e.g. 25"
                        value={thresholdInput}
                        onChange={(e) => setThresholdInput(e.target.value)}
                        hasError={Boolean(thresholdError)}
                        disabled={isSavingThreshold}
                      />
                    </FormField>
                  </div>
                  <Button
                    type="submit"
                    variant="secondary"
                    isLoading={isSavingThreshold}
                  >
                    Save Threshold
                  </Button>
                </div>
              </form>
            ) : (
              <div className="sp-preview-row">
                <span>Configured threshold</span>
                <span className="sp-num-cell">
                  {current.low_stock_threshold !== null &&
                  current.low_stock_threshold !== undefined
                    ? `${formatQty(current.low_stock_threshold)} ${unit}`
                    : "Not set"}
                </span>
              </div>
            )}
          </div>

          <div>
            <div className="sp-form-section-title" style={{ marginBottom: "var(--space-2)" }}>
              Recent Ledger Movements
            </div>
            {isLoading ? (
              <TableSkeleton rows={3} columns={5} />
            ) : !detail || detail.recent_movements.length === 0 ? (
              <EmptyState
                title="No recent movements"
                description="Movements for this product and warehouse will appear here."
              />
            ) : (
              <DataTable>
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Movement</th>
                    <th>Reason / Ref</th>
                    <th style={{ textAlign: "right" }}>Delta</th>
                    <th style={{ textAlign: "right" }}>New Bal</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.recent_movements.map((mv) => {
                    const meta = getMovementTypeMeta(mv.movement_type);
                    const isNeg = String(mv.quantity_delta).trim().startsWith("-");
                    return (
                      <tr key={mv.id}>
                        <td style={{ whiteSpace: "nowrap" }}>
                          {formatDateTime(mv.created_at)}
                        </td>
                        <td>
                          <StatusBadge variant={meta.variant}>{meta.label}</StatusBadge>
                        </td>
                        <td>
                          {mv.reference_label ?? formatReasonCode(mv.reason_code)}
                        </td>
                        <td className={`sp-num-cell ${isNeg ? "sp-qty-neg" : "sp-qty-pos"}`}>
                          {formatSignedQty(mv.quantity_delta)} {unit}
                        </td>
                        <td className="sp-num-cell">
                          {formatQty(mv.new_balance)} {unit}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </DataTable>
            )}
          </div>
        </div>
      )}
    </Dialog>
  );
}
