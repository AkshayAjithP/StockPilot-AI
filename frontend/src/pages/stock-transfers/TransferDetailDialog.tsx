import { CheckCircle2, Edit3, PackageCheck, Send, Truck, XCircle } from "lucide-react";
import { useState } from "react";
import { ApiError } from "../../api/client";
import { approveTransfer, cancelTransfer, submitTransfer } from "../../api/stockTransfers";
import type { StockTransferDetail, TransferStatus } from "../../types/stockTransfers";
import { Alert, Button, ConfirmDialog, Dialog, FormField, FulfilmentMeter, ProgressSegments, StatusBadge, Textarea } from "../../components/ui";
import { formatQty } from "../../utils/inventoryFormat";

export const TRANSFER_STATUS_META: Record<
  TransferStatus,
  { label: string; variant: "neutral" | "info" | "primary" | "success" | "warning" | "danger" }
> = {
  DRAFT: { label: "Draft", variant: "neutral" },
  SUBMITTED: { label: "Submitted", variant: "info" },
  APPROVED: { label: "Approved", variant: "primary" },
  PARTIALLY_RECEIVED: { label: "Partially Received", variant: "warning" },
  FULLY_RECEIVED: { label: "Fully Received", variant: "success" },
  CANCELLED: { label: "Cancelled", variant: "neutral" },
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
        <div className="sp-doc">
          <div className="sp-doc-header">
            {error && <Alert variant="danger">{error}</Alert>}
            <div className="sp-doc-bar">
              <div className="sp-doc-facts">
                <StatusBadge variant={meta.variant} dot>{meta.label}</StatusBadge>
                <span>Date: {transfer.transfer_date}</span>
                {transfer.expected_arrival_date && <span>· ETA: {transfer.expected_arrival_date}</span>}
              </div>
              <div className="sp-doc-buttons">
                {canEdit && <Button variant="secondary" onClick={() => onEditDraft(transfer)}><Edit3 size={14} /> Edit Draft</Button>}
                {canSubmit && <Button onClick={() => setConfirmAction("submit")} isLoading={isBusy}><Send size={14} /> Submit</Button>}
                {canApprove && <Button onClick={() => setConfirmAction("approve")} isLoading={isBusy}><CheckCircle2 size={14} /> Approve</Button>}
                {canDispatch && <Button variant={canReceive ? "secondary" : "primary"} onClick={() => onDispatch(transfer)}><Truck size={14} /> Dispatch</Button>}
                {canReceive && <Button onClick={() => onReceive(transfer)}><PackageCheck size={14} /> Receive</Button>}
                {canCancel && (
                  <div className="sp-doc-cancel">
                    <Button variant="danger" onClick={() => setShowCancel(true)} disabled={isBusy}><XCircle size={14} /> Cancel</Button>
                  </div>
                )}
              </div>
            </div>
            <ProgressSegments status={transfer.status} />
          </div>

          {transfer.cancel_reason && (
            <div className="sp-doc-alert">
              <Alert variant="danger"><strong>Cancelled:</strong> {transfer.cancel_reason}</Alert>
            </div>
          )}

          <div className="sp-table-wrap">
            <table className="sp-table sp-ruled-list sp-doc-lines" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  <th role="columnheader">Product</th>
                  <th role="columnheader" className="sp-num-cell sp-rule-left">Requested</th>
                  <th role="columnheader" className="sp-num-cell">Approved</th>
                  <th role="columnheader" className="sp-num-cell">Dispatched</th>
                  <th role="columnheader" className="sp-num-cell">Accepted</th>
                  <th role="columnheader" className="sp-num-cell">Rejected</th>
                  <th role="columnheader" className="sp-num-cell">In Transit</th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {transfer.lines.map((ln) => (
                  <tr role="row" key={ln.id}>
                    <td role="cell" className="sp-line-product">
                      <strong>{ln.product.name}</strong>
                      <div><span className="sp-mono-code">{ln.product.sku}</span> · {ln.uom}</div>
                    </td>
                    <td role="cell" className="sp-num-cell sp-line-ordered sp-rule-left" data-label="Requested">{formatQty(ln.requested_qty)}</td>
                    <td role="cell" className="sp-num-cell" data-label="Approved">{formatQty(ln.approved_qty)}</td>
                    <td role="cell" className="sp-num-cell" data-label="Dispatched">{formatQty(ln.dispatched_qty)}</td>
                    <td role="cell" className="sp-num-cell" data-label="Accepted">
                      {formatQty(ln.received_accepted_qty)}
                      <FulfilmentMeter value={ln.received_accepted_qty} total={ln.approved_qty} />
                    </td>
                    <td
                      className={`sp-num-cell sp-line-rejected ${Number(ln.received_rejected_qty) > 0 ? "sp-qty-neg" : "is-zero"}`}
                      data-label="Rejected"
                    >
                      {formatQty(ln.received_rejected_qty)}
                    </td>
                    <td
                      className={`sp-num-cell sp-line-remaining ${Number(ln.in_transit_qty) > 0 ? "" : "is-zero"}`.trim()}
                      data-label="In Transit"
                    >
                      {formatQty(ln.in_transit_qty)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="sp-doc-split is-thirds">
            <section>
              <h4 className="sp-doc-heading">Dispatches ({transfer.dispatches.length})</h4>
              {transfer.dispatches.length === 0 ? (
                <p className="sp-muted">None yet.</p>
              ) : (
                <ul className="sp-doc-records">
                  {transfer.dispatches.map((d) => (
                    <li key={d.id}>
                      <div className="sp-doc-row">
                        <strong className="sp-mono-code">{d.dispatch_number}</strong>
                        <span className="sp-doc-meta">{new Date(d.dispatch_date).toLocaleString()}</span>
                      </div>
                      <div className="sp-doc-meta">by {d.dispatched_by.full_name}</div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section>
              <h4 className="sp-doc-heading">Receipts ({transfer.receipts.length})</h4>
              {transfer.receipts.length === 0 ? (
                <p className="sp-muted">None yet.</p>
              ) : (
                <ul className="sp-doc-records">
                  {transfer.receipts.map((r) => (
                    <li key={r.id}>
                      <div className="sp-doc-row">
                        <strong className="sp-mono-code">{r.receipt_number}</strong>
                        <span className="sp-doc-meta">{new Date(r.receipt_date).toLocaleString()}</span>
                      </div>
                      <div className="sp-doc-meta">by {r.received_by.full_name}</div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section>
              <h4 className="sp-doc-heading">History</h4>
              <ol className="sp-doc-timeline">
                {transfer.history.map((h) => (
                  <li key={h.id}>
                    <div className="sp-doc-row">
                      <strong>{h.action.replace(/_/g, " ")}</strong>
                      <span className="sp-doc-meta">{new Date(h.created_at).toLocaleString()}</span>
                    </div>
                    <div className="sp-doc-meta">{h.actor.full_name} · {h.to_status}</div>
                  </li>
                ))}
              </ol>
            </section>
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
