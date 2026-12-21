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
          <div className="sp-po-lines-scroll">
            <table className="sp-table">
              <thead>
                <tr><th>Product</th><th className="sp-num-cell">Dispatched</th><th className="sp-num-cell">Prev Rec.</th><th className="sp-num-cell">In Transit</th><th style={{ width: 105 }}>Accept</th><th style={{ width: 105 }}>Reject</th><th style={{ minWidth: 160 }}>Rejection Reason</th></tr>
              </thead>
              <tbody>
                {transfer.lines.map((ln) => {
                  const d = drafts.find((x) => x.id === ln.id);
                  if (!d) return null;
                  return (
                    <tr key={ln.id}>
                      <td><strong>{ln.product.name}</strong><div className="sp-muted sp-mono-code">{ln.product.sku} · {ln.uom}</div></td>
                      <td className="sp-num-cell">{formatQty(ln.dispatched_qty)}</td>
                      <td className="sp-num-cell">{formatQty(ln.received_accepted_qty)}</td>
                      <td className="sp-num-cell">{formatQty(ln.in_transit_qty)}</td>
                      <td><Input type="number" min="0" step="0.0001" value={d.accepted} onChange={(e) => setDrafts((p) => p.map((x) => (x.id === ln.id ? { ...x, accepted: e.target.value } : x)))} /></td>
                      <td><Input type="number" min="0" step="0.0001" value={d.rejected} onChange={(e) => setDrafts((p) => p.map((x) => (x.id === ln.id ? { ...x, rejected: e.target.value } : x)))} /></td>
                      <td><Input placeholder={Number(d.rejected) > 0 ? "Required..." : "Optional"} value={d.reason} onChange={(e) => setDrafts((p) => p.map((x) => (x.id === ln.id ? { ...x, reason: e.target.value } : x)))} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <FormField label="Receipt Notes"><Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></FormField>
          <div className="sp-po-summary-box">
            <div className="sp-po-summary-row"><span>Total Accepted (TRANSFER_IN)</span><strong className="sp-qty-pos">{totalAcc}</strong></div>
            <div className="sp-po-summary-row"><span>Total Rejected (no stock added)</span><strong className="sp-qty-neg">{totalRej}</strong></div>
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
