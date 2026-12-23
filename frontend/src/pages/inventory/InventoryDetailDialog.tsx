import { useEffect, useState, type FormEvent } from "react";
import { SlidersHorizontal } from "lucide-react";
import { ApiError } from "../../api/client";
import { getInventoryDetail, updateLowStockThreshold } from "../../api/inventory";
import {
  Alert,
  Button,
  Dialog,
  EmptyState,
  FormField,
  Input,
  StatusBadge,
  StockLevelBar,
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
        <div className="sp-doc">
          {loadError && (
            <div className="sp-doc-alert">
              <Alert variant="danger">{loadError}</Alert>
            </div>
          )}

          <dl className="sp-stock-figures">
            <div>
              <dt>On-Hand Qty</dt>
              <dd>
                {formatQty(current.on_hand_qty)} {unit}
                <StockLevelBar onHand={current.on_hand_qty} threshold={current.low_stock_threshold} />
              </dd>
            </div>
            <div>
              <dt>Reserved Qty</dt>
              <dd>
                {formatQty(current.reserved_qty)} {unit}
              </dd>
            </div>
            <div className="is-lead">
              <dt>Available Qty</dt>
              <dd>
                {formatQty(current.available_qty)} {unit}
              </dd>
            </div>
            <div>
              <dt>Incoming Qty</dt>
              <dd>
                {formatQty(current.incoming_qty)} {unit}
              </dd>
            </div>
          </dl>
          <dl className="sp-doc-details">
            <div>
              <dt>Stock Status</dt>
              <dd>
                {statusMeta && (
                  <StatusBadge variant={statusMeta.variant} dot>
                    {statusMeta.label}
                  </StatusBadge>
                )}
              </dd>
            </div>
            <div>
              <dt>Unit of Measure</dt>
              <dd>{current.product.unit_of_measure}</dd>
            </div>
            <div>
              <dt>Opening Stock</dt>
              <dd>
                {current.opening_stock_recorded ? "Recorded" : "Not yet recorded"}
              </dd>
            </div>
            <div>
              <dt>Last Updated</dt>
              <dd>{formatDateTime(current.updated_at)}</dd>
            </div>
          </dl>

          <section>
            <h4 className="sp-doc-heading">Low-Stock Threshold</h4>
            <div className="sp-doc-reason">
              {canSetThreshold ? (
                <form onSubmit={handleSaveThreshold} className="sp-form-stack" noValidate>
                  {thresholdError && <Alert variant="danger">{thresholdError}</Alert>}
                  {thresholdSuccess && <Alert variant="success">{thresholdSuccess}</Alert>}
                  <div className="sp-threshold-row">
                    <div>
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
          </section>

          <section>
            <h4 className="sp-doc-heading">
              Recent Ledger Movements
            </h4>
            {isLoading ? (
              <TableSkeleton rows={3} columns={5} />
            ) : !detail || detail.recent_movements.length === 0 ? (
              <EmptyState
                title="No recent movements"
                description="Movements for this product and warehouse will appear here."
              />
            ) : (
              <div className="sp-table-wrap">
                <table className="sp-table sp-ruled-list sp-doc-lines sp-move-lines" role="table">
                  <thead role="rowgroup">
                    <tr role="row">
                      <th role="columnheader">Date</th>
                      <th role="columnheader">Movement</th>
                      <th role="columnheader">Reason / Ref</th>
                      <th role="columnheader" className="sp-num-cell">Delta</th>
                      <th role="columnheader" className="sp-num-cell">New Bal</th>
                    </tr>
                  </thead>
                  <tbody role="rowgroup">
                    {detail.recent_movements.map((mv) => {
                      const meta = getMovementTypeMeta(mv.movement_type);
                      const isNeg = String(mv.quantity_delta).trim().startsWith("-");
                      return (
                        <tr role="row" key={mv.id}>
                          <td role="cell" className="sp-doc-date" data-label="Date">
                            {formatDateTime(mv.created_at)}
                          </td>
                          <td role="cell" className="sp-move-type">
                            <StatusBadge variant={meta.variant}>{meta.label}</StatusBadge>
                          </td>
                          <td role="cell" className="sp-move-ref" data-label="Reason / Ref">
                            {mv.reference_label ?? formatReasonCode(mv.reason_code)}
                          </td>
                          <td role="cell" className={`sp-num-cell ${isNeg ? "sp-qty-out" : "sp-qty-pos"}`} data-label="Delta">
                            {formatSignedQty(mv.quantity_delta)} {unit}
                          </td>
                          <td role="cell" className="sp-num-cell sp-doc-total" data-label="New Bal">
                            {formatQty(mv.new_balance)} {unit}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </Dialog>
  );
}
