import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { receiveTransfer } from "../../api/stockTransfers";
import type { StockTransferDetail, StockTransferReceipt } from "../../types/stockTransfers";
import { Alert, Button, ConfirmDialog, Dialog, FormField, Input, Textarea } from "../../components/ui";
import { formatQty, generateIdempotencyKey } from "../../utils/inventoryFormat";

interface RecLine {
  id: string;
  accepted: string;
  rejected: string;
  reason: string;
}

export function TransferReceiptDialog({
  isOpen,
  onClose,
  transfer,
  onReceived,
}: {
  isOpen: boolean;
  onClose: () => void;
  transfer: StockTransferDetail | null;
  onReceived: (r: StockTransferReceipt) => void;
}) {
  const [drafts, setDrafts] = useState<RecLine[]>([]);
  const [notes, setNotes] = useState("");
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
    setShowConfirm(false);
    setDrafts(transfer.lines.map((ln) => ({ id: ln.id, accepted: ln.in_transit_qty, rejected: "0", reason: "" })));
  }, [isOpen, transfer]);

  if (!transfer) return null;

  const active = drafts.filter((d) => Number(d.accepted || 0) > 0 || Number(d.rejected || 0) > 0);
  const totalAcc = active.reduce((s, d) => s + Number(d.accepted || 0), 0);
  const totalRej = active.reduce((s, d) => s + Number(d.rejected || 0), 0);

  const validate = () => {
    setError(null);
    if (active.length === 0) return setError("Enter accepted or rejected quantity on at least one line.");
    for (const d of active) {
      const ln = transfer.lines.find((l) => l.id === d.id);
      if (!ln) continue;
      if (Number(d.rejected || 0) > 0 && !d.reason.trim()) return setError(`${ln.product.sku}: rejection reason is required.`);
      if (Number(d.accepted || 0) + Number(d.rejected || 0) > Number(ln.in_transit_qty)) {
        return setError(`${ln.product.sku}: receipt exceeds in-transit qty (${formatQty(ln.in_transit_qty)}).`);
      }
    }
    setShowConfirm(true);
  };

  const confirm = async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setIsBusy(true);
    setError(null);
    try {
      const res = await receiveTransfer(
        transfer.id,
        {
          notes: notes.trim() || null,
          lines: active.map((d) => ({
            transfer_line_id: d.id,
            accepted_qty: (d.accepted || "0").trim(),
            rejected_qty: (d.rejected || "0").trim(),
            rejection_reason: d.reason.trim() || null,
          })),
        },
        idemRef.current
      );
      idemRef.current = generateIdempotencyKey();
      setShowConfirm(false);
      onReceived(res);
      onClose();
    } catch (err) {
      setShowConfirm(false);
      setError(err instanceof ApiError ? err.message : "Failed to post receipt.");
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
        title={`Receive Transfer — ${transfer.transfer_number}`}
        description={`Destination: ${transfer.destination_warehouse.name} (${transfer.destination_warehouse.code}) · Only accepted qty increases on-hand stock.`}
        size="xl"
        footer={
          <>
            <Button variant="secondary" onClick={onClose} disabled={isBusy}>Cancel</Button>
            <Button onClick={validate} isLoading={isBusy}>Review & Post Receipt</Button>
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
                  <th role="columnheader" className="sp-num-cell sp-rule-left">Dispatched</th>
                  <th role="columnheader" className="sp-num-cell">Prev Rec.</th>
                  <th role="columnheader" className="sp-num-cell">In Transit</th>
                  <th role="columnheader" className="sp-receipt-qty sp-rule-left">Accept</th>
                  <th role="columnheader" className="sp-receipt-qty">Reject</th>
                  <th role="columnheader" className="sp-receipt-reason">Rejection Reason</th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {transfer.lines.map((ln) => {
                  const d = drafts.find((x) => x.id === ln.id);
                  if (!d) return null;
                  return (
                    <tr role="row" key={ln.id}>
                      <td role="cell" className="sp-line-product">
                        <strong>{ln.product.name}</strong>
                        <div><span className="sp-mono-code">{ln.product.sku}</span> · {ln.uom}</div>
                      </td>
                      <td role="cell" className="sp-num-cell is-third sp-line-ordered sp-rule-left" data-label="Dispatched">{formatQty(ln.dispatched_qty)}</td>
                      <td role="cell" className="sp-num-cell is-third" data-label="Prev Rec.">{formatQty(ln.received_accepted_qty)}</td>
                      <td role="cell" className="sp-num-cell is-third sp-line-remaining" data-label="In Transit">{formatQty(ln.in_transit_qty)}</td>
                      <td role="cell" className="sp-receipt-accept sp-rule-left" data-label="Accept"><Input type="number" min="0" step="0.0001" value={d.accepted} onChange={(e) => setDrafts((p) => p.map((x) => (x.id === ln.id ? { ...x, accepted: e.target.value } : x)))} /></td>
                      <td role="cell" className="sp-receipt-reject" data-label="Reject"><Input type="number" min="0" step="0.0001" value={d.rejected} onChange={(e) => setDrafts((p) => p.map((x) => (x.id === ln.id ? { ...x, rejected: e.target.value } : x)))} /></td>
                      <td role="cell" className="sp-receipt-reason" data-label="Rejection Reason"><Input placeholder={Number(d.rejected) > 0 ? "Required..." : "Optional"} value={d.reason} onChange={(e) => setDrafts((p) => p.map((x) => (x.id === ln.id ? { ...x, reason: e.target.value } : x)))} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="sp-receipt-under">
            <FormField label="Receipt Notes"><Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></FormField>
            <dl className="sp-doc-totals">
              <div>
                <dt>Total Accepted (TRANSFER_IN)</dt>
                <dd className="sp-qty-pos">{totalAcc}</dd>
              </div>
              <div>
                <dt>Total Rejected (no stock added)</dt>
                <dd className="sp-qty-neg">{totalRej}</dd>
              </div>
            </dl>
          </div>
        </div>
      </Dialog>
      <ConfirmDialog
        open={showConfirm}
        onClose={() => setShowConfirm(false)}
        onConfirm={confirm}
        title="Confirm Transfer Receipt"
        description={`Post receipt at ${transfer.destination_warehouse.code}? Accepted: ${totalAcc}, Rejected: ${totalRej}.`}
        confirmLabel="Post Receipt"
        isLoading={isBusy}
      />
    </>
  );
}
