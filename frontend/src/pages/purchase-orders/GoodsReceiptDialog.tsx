import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { postGoodsReceipt } from "../../api/purchaseOrders";
import type { GoodsReceipt, PurchaseOrderDetail } from "../../types/purchaseOrders";
import {
  Alert,
  Button,
  ConfirmDialog,
  Dialog,
  FormField,
  Input,
  Textarea,
} from "../../components/ui";
import { formatQty, generateIdempotencyKey } from "../../utils/inventoryFormat";

interface ReceiptDraftLine {
  po_line_id: string;
  accepted_qty: string;
  rejected_qty: string;
  rejection_reason: string;
  remarks: string;
  batch_number: string;
  expiry_date: string;
  serial_numbers: string;
  bin_id: string;
}

interface GoodsReceiptDialogProps {
  isOpen: boolean;
  onClose: () => void;
  po: PurchaseOrderDetail | null;
  canOverrideOverReceive: boolean;
  onPosted: (receipt: GoodsReceipt) => void;
}

export function GoodsReceiptDialog({
  isOpen,
  onClose,
  po,
  canOverrideOverReceive,
  onPosted,
}: GoodsReceiptDialogProps) {
  const [draftLines, setDraftLines] = useState<ReceiptDraftLine[]>([]);
  const [notes, setNotes] = useState("");
  const [overrideChecked, setOverrideChecked] = useState(false);
  const [overrideReason, setOverrideReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [showConfirm, setShowConfirm] = useState(false);
  const [isPosting, setIsPosting] = useState(false);
  const idempotencyKeyRef = useRef<string>(generateIdempotencyKey());
  const inFlightRef = useRef(false);

  useEffect(() => {
    if (!isOpen || !po) return;
    idempotencyKeyRef.current = generateIdempotencyKey();
    setError(null);
    setNotes("");
    setOverrideChecked(false);
    setOverrideReason("");
    setShowConfirm(false);
    setDraftLines(
      po.lines.map((ln) => ({
        po_line_id: ln.id,
        accepted_qty: "0",
        rejected_qty: "0",
        rejection_reason: "",
        remarks: "",
        batch_number: "",
        expiry_date: "",
        serial_numbers: "",
        bin_id: "",
      }))
    );
  }, [isOpen, po]);

  if (!po) return null;

  const updateDraft = (poLineId: string, patch: Partial<ReceiptDraftLine>) => {
    setDraftLines((prev) =>
      prev.map((dl) => (dl.po_line_id === poLineId ? { ...dl, ...patch } : dl))
    );
  };

  const activeEntries = draftLines.filter((dl) => {
    const a = Number(dl.accepted_qty || 0);
    const r = Number(dl.rejected_qty || 0);
    return a > 0 || r > 0;
  });

  const hasOverReceive = po.lines.some((ln) => {
    const dl = draftLines.find((d) => d.po_line_id === ln.id);
    if (!dl) return false;
    const total = Number(dl.accepted_qty || 0) + Number(dl.rejected_qty || 0);
    return total > Number(ln.remaining_qty);
  });

  const totalAccepted = draftLines.reduce((acc, dl) => acc + (Number(dl.accepted_qty) || 0), 0);
  const totalRejected = draftLines.reduce((acc, dl) => acc + (Number(dl.rejected_qty) || 0), 0);

  const validateBeforeConfirm = () => {
    setError(null);
    if (activeEntries.length === 0) {
      setError("Enter an accepted or rejected quantity on at least one line.");
      return;
    }
    for (const dl of activeEntries) {
      const a = Number(dl.accepted_qty || 0);
      const r = Number(dl.rejected_qty || 0);
      if (a < 0 || r < 0) {
        setError("Quantities cannot be negative.");
        return;
      }
      if (r > 0 && !dl.rejection_reason.trim()) {
        setError("Rejection reason is required for any line with rejected quantity.");
        return;
      }
    }
    if (hasOverReceive) {
      if (!canOverrideOverReceive) {
        setError(
          "One or more lines exceed the remaining PO quantity. Only Super Admin or Company Admin can override over-receiving."
        );
        return;
      }
      if (!overrideChecked || !overrideReason.trim()) {
        setError("Please enable the over-receive override and provide a mandatory reason.");
        return;
      }
    }
    setShowConfirm(true);
  };

  const handleConfirmPost = async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setIsPosting(true);
    setError(null);
    try {
      const receipt = await postGoodsReceipt(
        po.id,
        {
          notes: notes.trim() || null,
          over_receive_override: hasOverReceive && overrideChecked,
          over_receive_reason: hasOverReceive && overrideChecked ? overrideReason.trim() : null,
          lines: activeEntries.map((dl) => ({
            purchase_order_line_id: dl.po_line_id,
            accepted_qty: (dl.accepted_qty || "0").trim(),
            rejected_qty: (dl.rejected_qty || "0").trim(),
            rejection_reason: dl.rejection_reason.trim() || null,
            remarks: dl.remarks.trim() || null,
            batch_number: dl.batch_number.trim() || null,
            expiry_date: dl.expiry_date.trim() || null,
            serial_numbers: dl.serial_numbers.trim()
              ? dl.serial_numbers.split(",").map((s) => s.trim()).filter(Boolean)
              : null,
            bin_id: dl.bin_id.trim() || null,
          })),
        },
        idempotencyKeyRef.current
      );
      idempotencyKeyRef.current = generateIdempotencyKey();
      setShowConfirm(false);
      onPosted(receipt);
      onClose();
    } catch (err) {
      setShowConfirm(false);
      setError(err instanceof ApiError ? err.message : "Failed to post goods receipt.");
    } finally {
      inFlightRef.current = false;
      setIsPosting(false);
    }
  };

  return (
    <>
      <Dialog
        open={isOpen}
        onClose={onClose}
        title={`Receive Goods — ${po.po_number}`}
        description={`Warehouse: ${po.warehouse.name} (${po.warehouse.code}) · Accepted quantities increase on-hand stock atomically.`}
        size="xl"
        footer={
          <>
            <Button variant="secondary" onClick={onClose} disabled={isPosting}>
              Cancel
            </Button>
            <Button onClick={validateBeforeConfirm} isLoading={isPosting}>
              Review & Post Receipt
            </Button>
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
                  <th role="columnheader" className="sp-num-cell sp-rule-left">Ordered</th>
                  <th role="columnheader" className="sp-num-cell">Prev Acc.</th>
                  <th role="columnheader" className="sp-num-cell">Prev Rej.</th>
                  <th role="columnheader" className="sp-num-cell">Remaining</th>
                  <th role="columnheader" className="sp-receipt-qty sp-rule-left">Accept Now</th>
                  <th role="columnheader" className="sp-receipt-qty">Reject Now</th>
                  <th role="columnheader" className="sp-receipt-reason">Rejection Reason</th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {po.lines.map((ln) => {
                  const dl = draftLines.find((d) => d.po_line_id === ln.id);
                  if (!dl) return null;
                  const exceeds =
                    Number(dl.accepted_qty || 0) + Number(dl.rejected_qty || 0) >
                    Number(ln.remaining_qty);
                  return (
                    <tr role="row" key={ln.id}>
                      <td role="cell" className="sp-line-product">
                        <strong>{ln.product.name}</strong>
                        <div>
                          <span className="sp-mono-code">{ln.product.sku}</span> · {ln.uom}
                        </div>
                      </td>
                      <td role="cell" className="sp-num-cell sp-line-ordered sp-rule-left" data-label="Ordered">{formatQty(ln.ordered_qty)}</td>
                      <td role="cell" className="sp-num-cell" data-label="Prev Acc.">{formatQty(ln.received_accepted_qty)}</td>
                      <td role="cell" className="sp-num-cell sp-line-rejected" data-label="Prev Rej.">{formatQty(ln.received_rejected_qty)}</td>
                      <td role="cell" className={`sp-num-cell sp-line-remaining ${exceeds ? "sp-qty-neg" : ""}`.trim()} data-label="Remaining">
                        {formatQty(ln.remaining_qty)}
                      </td>
                      <td role="cell" className="sp-receipt-accept sp-rule-left" data-label="Accept Now">
                        <Input
                          type="number"
                          min="0"
                          step="0.0001"
                          value={dl.accepted_qty}
                          onChange={(e) => updateDraft(ln.id, { accepted_qty: e.target.value })}
                        />
                      </td>
                      <td role="cell" className="sp-receipt-reject" data-label="Reject Now">
                        <Input
                          type="number"
                          min="0"
                          step="0.0001"
                          value={dl.rejected_qty}
                          onChange={(e) => updateDraft(ln.id, { rejected_qty: e.target.value })}
                        />
                      </td>
                      <td role="cell" className="sp-receipt-reason" data-label="Rejection Reason">
                        <Input
                          placeholder={Number(dl.rejected_qty) > 0 ? "Required..." : "Optional"}
                          value={dl.rejection_reason}
                          onChange={(e) => updateDraft(ln.id, { rejection_reason: e.target.value })}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {hasOverReceive && canOverrideOverReceive && (
            <Alert variant="warning">
              <div className="sp-inventory-stack">
                <label className="sp-receipt-override">
                  <input
                    type="checkbox"
                    checked={overrideChecked}
                    onChange={(e) => setOverrideChecked(e.target.checked)}
                  />
                  <strong>Authorize Over-Receiving Override</strong>
                </label>
                {overrideChecked && (
                  <FormField label="Override Reason" required>
                    <Textarea
                      rows={2}
                      value={overrideReason}
                      onChange={(e) => setOverrideReason(e.target.value)}
                      placeholder="Explain why over-receiving is authorized..."
                    />
                  </FormField>
                )}
              </div>
            </Alert>
          )}

          {hasOverReceive && !canOverrideOverReceive && (
            <Alert variant="danger">
              Received quantity exceeds remaining PO quantity. Over-receiving requires Super Admin or Company Admin authorization.
            </Alert>
          )}

          <div className="sp-receipt-under">
            <FormField label="Receipt Notes">
              <Textarea
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Delivery challan reference, inspection remarks..."
              />
            </FormField>

            <dl className="sp-doc-totals">
              <div>
                <dt>Lines to Post</dt>
                <dd>{activeEntries.length}</dd>
              </div>
              <div>
                <dt>Total Accepted (adds to On-Hand)</dt>
                <dd className="sp-qty-pos">{totalAccepted}</dd>
              </div>
              <div>
                <dt>Total Rejected (does NOT add to On-Hand)</dt>
                <dd className="sp-qty-neg">{totalRejected}</dd>
              </div>
            </dl>
          </div>
        </div>
      </Dialog>

      <ConfirmDialog
        open={showConfirm}
        onClose={() => setShowConfirm(false)}
        onConfirm={handleConfirmPost}
        title="Confirm Goods Receipt Posting"
        description={`Post ${activeEntries.length} line(s) for ${po.po_number}? Accepted qty: ${totalAccepted}, Rejected qty: ${totalRejected}. This updates inventory balances and the immutable stock ledger immediately.`}
        confirmLabel="Post Goods Receipt"
        isLoading={isPosting}
      />
    </>
  );
}
