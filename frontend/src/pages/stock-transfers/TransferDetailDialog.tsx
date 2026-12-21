import { CheckCircle2, Edit3, PackageCheck, Send, Truck, XCircle } from "lucide-react";
import { useState } from "react";
import { ApiError } from "../../api/client";
import { approveTransfer, cancelTransfer, submitTransfer } from "../../api/stockTransfers";
import type { StockTransferDetail, TransferStatus } from "../../types/stockTransfers";
import { Alert, Button, ConfirmDialog, Dialog, FormField, StatusBadge, Textarea } from "../../components/ui";
import { formatQty } from "../../utils/inventoryFormat";

export const TRANSFER_STATUS_META: Record<
  TransferStatus,
  { label: string; variant: "neutral" | "primary" | "success" | "warning" | "danger" }
> = {
  DRAFT: { label: "Draft", variant: "neutral" },
  SUBMITTED: { label: "Submitted", variant: "primary" },
  APPROVED: { label: "Approved", variant: "warning" },
  PARTIALLY_RECEIVED: { label: "Partially Received", variant: "primary" },
  FULLY_RECEIVED: { label: "Fully Received", variant: "success" },
  CANCELLED: { label: "Cancelled", variant: "danger" },
};

export function TransferDetailDialog({
  isOpen,
  onClose,
  transfer,
  currentUserId,
  assignedWarehouseIds,
  canCreateOrSubmit,
  canAdmin,
  onUpdated,
  onEditDraft,
  onDispatch,
  onReceive,
}: {
  isOpen: boolean;
  onClose: () => void;
  transfer: StockTransferDetail | null;
  currentUserId: string;
  assignedWarehouseIds: string[];
  canCreateOrSubmit: boolean;
  canAdmin: boolean;
  onUpdated: (t: StockTransferDetail) => void;
  onEditDraft: (t: StockTransferDetail) => void;
  onDispatch: (t: StockTransferDetail) => void;
  onReceive: (t: StockTransferDetail) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [confirmAction, setConfirmAction] = useState<"submit" | "approve" | null>(null);
  const [showCancel, setShowCancel] = useState(false);
  const [cancelReason, setCancelReason] = useState("");

  if (!transfer) return null;

  const meta = TRANSFER_STATUS_META[transfer.status];
  const hasAnyDispatched = Number(transfer.total_dispatched_qty) > 0;
  const hasInTransit = Number(transfer.total_in_transit_qty) > 0;
  const canEdit = transfer.status === "DRAFT" && (canAdmin || (canCreateOrSubmit && transfer.created_by.id === currentUserId));
  const canSubmit = transfer.status === "DRAFT" && canCreateOrSubmit;
  const canApprove = transfer.status === "SUBMITTED" && canAdmin;
  const canCancel = canAdmin && ["DRAFT", "SUBMITTED", "APPROVED"].includes(transfer.status) && !hasAnyDispatched;
  const canDispatch = (canAdmin || assignedWarehouseIds.includes(transfer.source_warehouse.id)) && ["APPROVED", "PARTIALLY_RECEIVED"].includes(transfer.status);
  const canReceive = (canAdmin || assignedWarehouseIds.includes(transfer.destination_warehouse.id)) && ["APPROVED", "PARTIALLY_RECEIVED"].includes(transfer.status) && hasInTransit;

  const run = async (fn: () => Promise<StockTransferDetail>) => {
    setError(null);
    setIsBusy(true);
    try {
      const updated = await fn();
      setConfirmAction(null);
      setShowCancel(false);
      setCancelReason("");
      onUpdated(updated);
    } catch (err) {
      setConfirmAction(null);
      setError(err instanceof ApiError ? err.message : "Action failed.");
    } finally {
      setIsBusy(false);
    }
  };

  return (
    <>
      <Dialog
        open={isOpen}
        onClose={onClose}
        title={`Stock Transfer ${transfer.transfer_number}`}
        description={`${transfer.source_warehouse.name} (${transfer.source_warehouse.code}) → ${transfer.destination_warehouse.name} (${transfer.destination_warehouse.code})`}
        size="xl"
      >
        <div className="sp-inventory-stack">
          {error && <Alert variant="danger">{error}</Alert>}
          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "var(--space-2)" }}>
            <div style={{ display: "flex", gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
              <StatusBadge variant={meta.variant} dot>{meta.label}</StatusBadge>
              <span className="sp-muted">Date: {transfer.transfer_date}</span>
              {transfer.expected_arrival_date && <span className="sp-muted">· ETA: {transfer.expected_arrival_date}</span>}
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
              {canEdit && <Button variant="secondary" size="sm" onClick={() => onEditDraft(transfer)}><Edit3 size={14} /> Edit Draft</Button>}
              {canSubmit && <Button size="sm" onClick={() => setConfirmAction("submit")} isLoading={isBusy}><Send size={14} /> Submit</Button>}
              {canApprove && <Button size="sm" onClick={() => setConfirmAction("approve")} isLoading={isBusy}><CheckCircle2 size={14} /> Approve</Button>}
              {canDispatch && <Button size="sm" onClick={() => onDispatch(transfer)}><Truck size={14} /> Dispatch</Button>}
              {canReceive && <Button size="sm" onClick={() => onReceive(transfer)}><PackageCheck size={14} /> Receive</Button>}
              {canCancel && <Button variant="danger" size="sm" onClick={() => setShowCancel(true)} disabled={isBusy}><XCircle size={14} /> Cancel</Button>}
            </div>
          </div>

          {transfer.cancel_reason && <Alert variant="danger"><strong>Cancelled:</strong> {transfer.cancel_reason}</Alert>}

          <div className="sp-card" style={{ padding: "var(--space-3)" }}>
            <div className="sp-po-lines-scroll">
              <table className="sp-table">
                <thead>
                  <tr><th>Product</th><th className="sp-num-cell">Requested</th><th className="sp-num-cell">Approved</th><th className="sp-num-cell">Dispatched</th><th className="sp-num-cell">Accepted</th><th className="sp-num-cell">Rejected</th><th className="sp-num-cell">In Transit</th></tr>
                </thead>
                <tbody>
                  {transfer.lines.map((ln) => (
                    <tr key={ln.id}>
                      <td><strong>{ln.product.name}</strong><div className="sp-muted sp-mono-code">{ln.product.sku} · {ln.uom}</div></td>
                      <td className="sp-num-cell">{formatQty(ln.requested_qty)}</td>
                      <td className="sp-num-cell">{formatQty(ln.approved_qty)}</td>
                      <td className="sp-num-cell">{formatQty(ln.dispatched_qty)}</td>
                      <td className="sp-num-cell sp-qty-pos">{formatQty(ln.received_accepted_qty)}</td>
                      <td className="sp-num-cell sp-qty-neg">{formatQty(ln.received_rejected_qty)}</td>
                      <td className="sp-num-cell">{formatQty(ln.in_transit_qty)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: "var(--space-3)" }}>
            <div className="sp-card" style={{ padding: "var(--space-3)" }}>
              <strong style={{ display: "block", marginBottom: "var(--space-2)" }}>Dispatches ({transfer.dispatches.length})</strong>
              {transfer.dispatches.length === 0 ? <p className="sp-muted">None yet.</p> : transfer.dispatches.map((d) => (
                <div key={d.id} className="sp-preview-box" style={{ marginBottom: "var(--space-2)" }}>
                  <div className="sp-preview-row"><strong className="sp-mono-code">{d.dispatch_number}</strong><span className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>{new Date(d.dispatch_date).toLocaleString()}</span></div>
                  <div className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>by {d.dispatched_by.full_name}</div>
                </div>
              ))}
            </div>
            <div className="sp-card" style={{ padding: "var(--space-3)" }}>
              <strong style={{ display: "block", marginBottom: "var(--space-2)" }}>Receipts ({transfer.receipts.length})</strong>
              {transfer.receipts.length === 0 ? <p className="sp-muted">None yet.</p> : transfer.receipts.map((r) => (
                <div key={r.id} className="sp-preview-box" style={{ marginBottom: "var(--space-2)" }}>
                  <div className="sp-preview-row"><strong className="sp-mono-code">{r.receipt_number}</strong><span className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>{new Date(r.receipt_date).toLocaleString()}</span></div>
                  <div className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>by {r.received_by.full_name}</div>
                </div>
              ))}
            </div>
            <div className="sp-card" style={{ padding: "var(--space-3)" }}>
              <strong style={{ display: "block", marginBottom: "var(--space-2)" }}>History</strong>
              {transfer.history.map((h) => (
                <div key={h.id} className="sp-preview-box" style={{ marginBottom: "var(--space-2)" }}>
                  <div className="sp-preview-row"><strong>{h.action.replace(/_/g, " ")}</strong><span className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>{new Date(h.created_at).toLocaleString()}</span></div>
                  <div className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>{h.actor.full_name} · {h.to_status}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </Dialog>

      <ConfirmDialog open={confirmAction === "submit"} onClose={() => setConfirmAction(null)} onConfirm={() => run(() => submitTransfer(transfer.id))} title="Submit Stock Transfer" description={`Submit ${transfer.transfer_number} for approval?`} confirmLabel="Submit" isLoading={isBusy} />
      <ConfirmDialog open={confirmAction === "approve"} onClose={() => setConfirmAction(null)} onConfirm={() => run(() => approveTransfer(transfer.id))} title="Approve Stock Transfer" description={`Approve ${transfer.transfer_number}? Approval does not move stock until dispatched.`} confirmLabel="Approve" isLoading={isBusy} />
      <Dialog open={showCancel} onClose={() => setShowCancel(false)} title={`Cancel ${transfer.transfer_number}`} footer={<><Button variant="secondary" onClick={() => setShowCancel(false)}>Keep</Button><Button variant="danger" disabled={!cancelReason.trim()} isLoading={isBusy} onClick={() => run(() => cancelTransfer(transfer.id, cancelReason.trim()))}>Confirm Cancel</Button></>}>
        <FormField label="Cancellation Reason" required><Textarea rows={3} value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} /></FormField>
      </Dialog>
    </>
  );
}
