import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { dispatchTransfer } from "../../api/stockTransfers";
import type { StockTransferDetail, StockTransferDispatch } from "../../types/stockTransfers";
import { Alert, Button, ConfirmDialog, Dialog, FormField, Input, Textarea } from "../../components/ui";
import { formatQty, generateIdempotencyKey } from "../../utils/inventoryFormat";

export function TransferDispatchDialog({
  isOpen,
  onClose,
  transfer,
  canOverride,
  onDispatched,
}: {
  isOpen: boolean;
  onClose: () => void;
  transfer: StockTransferDetail | null;
  canOverride: boolean;
  onDispatched: (d: StockTransferDispatch) => void;
}) {
  const [qtys, setQtys] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState("");
  const [overrideChecked, setOverrideChecked] = useState(false);
  const [overrideReason, setOverrideReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [showConfirm, setShowConfirm] = useState(false);
  const [isBusy, setIsBusy] = useState(false);
  const idemRef = useRef(generateIdempotencyKey());
  const inFlightRef = useRef(false);

  useEffect(() => {
    if (!isOpen || !transfer) return;
    idemRef.current = generateIdempotencyKey();
    setError(null);
    setNotes("");
    setOverrideChecked(false);
    setOverrideReason("");
    setShowConfirm(false);
    const map: Record<string, string> = {};
    transfer.lines.forEach((ln) => { map[ln.id] = ln.outstanding_dispatch_qty; });
    setQtys(map);
  }, [isOpen, transfer]);

  if (!transfer) return null;

  const active = transfer.lines.filter((ln) => Number(qtys[ln.id] || 0) > 0);
  const exceedsApproved = active.some((ln) => Number(qtys[ln.id] || 0) > Number(ln.outstanding_dispatch_qty));
  const totalQty = active.reduce((s, ln) => s + Number(qtys[ln.id] || 0), 0);

  const validate = () => {
    setError(null);
    if (active.length === 0) return setError("Enter a dispatch quantity greater than zero on at least one line.");
    if (exceedsApproved) {
      if (!canOverride) return setError("Dispatch exceeds approved quantity. Admin override required.");
      if (!overrideChecked || !overrideReason.trim()) return setError("Enable override and enter a mandatory reason.");
    }
    setShowConfirm(true);
  };

  const confirm = async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setIsBusy(true);
    setError(null);
    try {
      const res = await dispatchTransfer(
        transfer.id,
        {
          notes: notes.trim() || null,
          override_mismatch: exceedsApproved && overrideChecked,
          override_reason: exceedsApproved && overrideChecked ? overrideReason.trim() : null,
          lines: active.map((ln) => ({ transfer_line_id: ln.id, dispatched_qty: qtys[ln.id].trim() })),
        },
        idemRef.current
      );
      idemRef.current = generateIdempotencyKey();
      setShowConfirm(false);
      onDispatched(res);
      onClose();
    } catch (err) {
      setShowConfirm(false);
      setError(err instanceof ApiError ? err.message : "Failed to dispatch goods.");
    } finally {
      inFlightRef.current = false;
      setIsBusy(false);
    }
  };

  return (
    <>
      <Dialog
        open={isOpen}
        onClose={onClose}
        title={`Dispatch Stock — ${transfer.transfer_number}`}
        description={`Source: ${transfer.source_warehouse.name} (${transfer.source_warehouse.code}) → Destination unchanged until receipt.`}
        size="xl"
        footer={
          <>
            <Button variant="secondary" onClick={onClose} disabled={isBusy}>Cancel</Button>
            <Button onClick={validate} isLoading={isBusy}>Review & Dispatch</Button>
          </>
        }
      >
        <div className="sp-inventory-stack">
          {error && <Alert variant="danger">{error}</Alert>}
          <div className="sp-table-wrap sp-lines-panel">
            <table className="sp-table sp-ruled-list sp-receipt-lines" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  <th role="columnheader">Product</th>
                  <th role="columnheader" className="sp-num-cell sp-rule-left">Approved</th>
                  <th role="columnheader" className="sp-num-cell">Dispatched</th>
                  <th role="columnheader" className="sp-num-cell">Remaining</th>
                  <th role="columnheader" className="sp-receipt-qty sp-rule-left">Dispatch Now</th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {transfer.lines.map((ln) => (
                  <tr role="row" key={ln.id}>
                    <td role="cell" className="sp-line-product">
                      <strong>{ln.product.name}</strong>
                      <div><span className="sp-mono-code">{ln.product.sku}</span> · {ln.uom}</div>
                    </td>
                    <td role="cell" className="sp-num-cell is-third sp-line-ordered sp-rule-left" data-label="Approved">{formatQty(ln.approved_qty)}</td>
                    <td role="cell" className="sp-num-cell is-third" data-label="Dispatched">{formatQty(ln.dispatched_qty)}</td>
                    <td role="cell" className="sp-num-cell is-third sp-line-remaining" data-label="Remaining">{formatQty(ln.outstanding_dispatch_qty)}</td>
                    <td role="cell" className="sp-receipt-only sp-rule-left" data-label="Dispatch Now"><Input type="number" min="0" step="0.0001" value={qtys[ln.id] ?? "0"} onChange={(e) => setQtys((p) => ({ ...p, [ln.id]: e.target.value }))} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {exceedsApproved && canOverride && (
            <Alert variant="warning">
              <div className="sp-inventory-stack">
                <label className="sp-receipt-override">
                  <input type="checkbox" checked={overrideChecked} onChange={(e) => setOverrideChecked(e.target.checked)} />
                  <strong>Override approved quantity mismatch</strong>
                </label>
                {overrideChecked && <FormField label="Override Reason" required><Textarea rows={2} value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)} /></FormField>}
              </div>
            </Alert>
          )}
          <FormField label="Dispatch Notes"><Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></FormField>
        </div>
      </Dialog>
      <ConfirmDialog
        open={showConfirm}
        onClose={() => setShowConfirm(false)}
        onConfirm={confirm}
        title="Confirm Transfer Dispatch"
        description={`Dispatch ${totalQty} unit(s) from ${transfer.source_warehouse.code}? Source on-hand decreases immediately (TRANSFER_OUT). Destination increases only when received.`}
        confirmLabel="Dispatch Goods"
        isLoading={isBusy}
      />
    </>
  );
}
