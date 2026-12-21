import { CheckCircle2, Edit3, PackageCheck, Send, XCircle } from "lucide-react";
import { useState } from "react";
import { ApiError } from "../../api/client";
import {
  approvePurchaseOrder,
  cancelPurchaseOrder,
  submitPurchaseOrder,
} from "../../api/purchaseOrders";
import type { PurchaseOrderDetail } from "../../types/purchaseOrders";
import {
  Alert,
  Button,
  ConfirmDialog,
  Dialog,
  FormField,
  StatusBadge,
  Textarea,
} from "../../components/ui";
import { formatQty } from "../../utils/inventoryFormat";
import { PO_STATUS_META, formatMoney } from "../../utils/poFormat";

interface PODetailDialogProps {
  isOpen: boolean;
  onClose: () => void;
  po: PurchaseOrderDetail | null;
  currentUserId: string;
  canCreateOrSubmit: boolean;
  canAdmin: boolean;
  canReceive: boolean;
  onUpdated: (po: PurchaseOrderDetail) => void;
  onEditDraft: (po: PurchaseOrderDetail) => void;
  onReceiveGoods: (po: PurchaseOrderDetail) => void;
}

export function PODetailDialog({
  isOpen,
  onClose,
  po,
  currentUserId,
  canCreateOrSubmit,
  canAdmin,
  canReceive,
  onUpdated,
  onEditDraft,
  onReceiveGoods,
}: PODetailDialogProps) {
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [confirmAction, setConfirmAction] = useState<"submit" | "approve" | null>(null);
  const [showCancelModal, setShowCancelModal] = useState(false);
  const [cancelReason, setCancelReason] = useState("");

  if (!po) return null;

  const statusMeta = PO_STATUS_META[po.status];
  const canEditThisDraft =
    po.status === "DRAFT" &&
    (canAdmin || (canCreateOrSubmit && po.created_by.id === currentUserId));
  const canSubmit = po.status === "DRAFT" && canCreateOrSubmit;
  const canApprove = po.status === "SUBMITTED" && canAdmin;
  const canCancel =
    canAdmin &&
    (po.status === "DRAFT" ||
      po.status === "SUBMITTED" ||
      po.status === "APPROVED" ||
      po.status === "PARTIALLY_RECEIVED");
  const canReceiveThis =
    canReceive && (po.status === "APPROVED" || po.status === "PARTIALLY_RECEIVED");

  const runAction = async (fn: () => Promise<PurchaseOrderDetail>) => {
    setError(null);
    setIsBusy(true);
    try {
      const updated = await fn();
      setConfirmAction(null);
      setShowCancelModal(false);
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
        title={`Purchase Order ${po.po_number}`}
        description={`${po.supplier.name} (${po.supplier.code}) → ${po.warehouse.name} (${po.warehouse.code})`}
        size="lg"
      >
        <div className="sp-inventory-stack">
          {error && <Alert variant="danger">{error}</Alert>}

          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "space-between",
              alignItems: "center",
              gap: "var(--space-2)",
            }}
          >
            <div style={{ display: "flex", gap: "var(--space-2)", alignItems: "center" }}>
              <StatusBadge variant={statusMeta.variant} dot>
                {statusMeta.label}
              </StatusBadge>
              <span className="sp-muted">PO Date: {po.po_date}</span>
              {po.expected_delivery_date && (
                <span className="sp-muted">· ETA: {po.expected_delivery_date}</span>
              )}
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
              {canEditThisDraft && (
                <Button variant="secondary" size="sm" onClick={() => onEditDraft(po)}>
                  <Edit3 size={14} /> Edit Draft
                </Button>
              )}
              {canSubmit && (
                <Button size="sm" onClick={() => setConfirmAction("submit")} isLoading={isBusy}>
                  <Send size={14} /> Submit
                </Button>
              )}
              {canApprove && (
                <Button size="sm" onClick={() => setConfirmAction("approve")} isLoading={isBusy}>
                  <CheckCircle2 size={14} /> Approve
                </Button>
              )}
              {canReceiveThis && (
                <Button size="sm" onClick={() => onReceiveGoods(po)}>
                  <PackageCheck size={14} /> Receive Goods
                </Button>
              )}
              {canCancel && (
                <Button
                  variant="danger"
                  size="sm"
                  onClick={() => setShowCancelModal(true)}
                  disabled={isBusy}
                >
                  <XCircle size={14} /> Cancel PO
                </Button>
              )}
            </div>
          </div>

          {po.cancel_reason && (
            <Alert variant="danger">
              <strong>Cancellation reason:</strong> {po.cancel_reason}
            </Alert>
          )}

          <div className="sp-card" style={{ padding: "var(--space-3)" }}>
            <strong style={{ display: "block", marginBottom: "var(--space-2)" }}>Order Lines</strong>
            <div style={{ overflowX: "auto" }}>
              <table className="sp-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Product</th>
                    <th className="sp-num-cell">Ordered</th>
                    <th className="sp-num-cell">Accepted</th>
                    <th className="sp-num-cell">Rejected</th>
                    <th className="sp-num-cell">Remaining</th>
                    <th className="sp-num-cell">Unit Price</th>
                    <th className="sp-num-cell">Tax</th>
                    <th className="sp-num-cell">Line Total</th>
                  </tr>
                </thead>
                <tbody>
                  {po.lines.map((ln) => (
                    <tr key={ln.id}>
                      <td>{ln.line_number}</td>
                      <td>
                        <strong>{ln.product.name}</strong>
                        <div className="sp-muted sp-mono-code">
                          {ln.product.sku} · {ln.uom}
                        </div>
                      </td>
                      <td className="sp-num-cell">{formatQty(ln.ordered_qty)}</td>
                      <td className="sp-num-cell sp-qty-pos">{formatQty(ln.received_accepted_qty)}</td>
                      <td className="sp-num-cell sp-qty-neg">{formatQty(ln.received_rejected_qty)}</td>
                      <td className="sp-num-cell">{formatQty(ln.remaining_qty)}</td>
                      <td className="sp-num-cell">{formatMoney(ln.unit_price, po.currency_code)}</td>
                      <td className="sp-num-cell">{formatMoney(ln.tax_amount, po.currency_code)}</td>
                      <td className="sp-num-cell">{formatMoney(ln.line_total, po.currency_code)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "var(--space-3)" }}>
              <div className="sp-preview-box" style={{ minWidth: 260 }}>
                <div className="sp-preview-row">
                  <span>Discount</span>
                  <span className="sp-mono-code">{formatMoney(po.discount_amount, po.currency_code)}</span>
                </div>
                <div className="sp-preview-row">
                  <span>Subtotal</span>
                  <span className="sp-mono-code">{formatMoney(po.subtotal_amount, po.currency_code)}</span>
                </div>
                <div className="sp-preview-row">
                  <span>Tax</span>
                  <span className="sp-mono-code">{formatMoney(po.tax_amount, po.currency_code)}</span>
                </div>
                <div className="sp-preview-row" style={{ fontWeight: 600 }}>
                  <span>Grand Total</span>
                  <span className="sp-mono-code">{formatMoney(po.grand_total, po.currency_code)}</span>
                </div>
              </div>
            </div>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "var(--space-3)" }}>
            <div className="sp-card" style={{ padding: "var(--space-3)" }}>
              <strong style={{ display: "block", marginBottom: "var(--space-2)" }}>
                Goods Receipts ({po.goods_receipts.length})
              </strong>
              {po.goods_receipts.length === 0 ? (
                <p className="sp-muted">No receipts posted yet.</p>
              ) : (
                <div className="sp-inventory-stack">
                  {po.goods_receipts.map((gr) => (
                    <div key={gr.id} className="sp-preview-box">
                      <div className="sp-preview-row">
                        <strong className="sp-mono-code">{gr.receipt_number}</strong>
                        <StatusBadge variant="success">{gr.status}</StatusBadge>
                      </div>
                      <div className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>
                        {new Date(gr.receipt_date).toLocaleString()} · by {gr.received_by.full_name}
                      </div>
                      {gr.over_receive_override && (
                        <div style={{ fontSize: "var(--text-xs)", color: "var(--color-warning)" }}>
                          Over-receive override: {gr.over_receive_reason}
                        </div>
                      )}
                      {gr.lines.map((gl) => (
                        <div key={gl.id} className="sp-preview-row" style={{ fontSize: "var(--text-xs)" }}>
                          <span>{gl.product.sku}</span>
                          <span>
                            +{formatQty(gl.accepted_qty)} acc
                            {Number(gl.rejected_qty) > 0 ? ` / ${formatQty(gl.rejected_qty)} rej` : ""}
                          </span>
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="sp-card" style={{ padding: "var(--space-3)" }}>
              <strong style={{ display: "block", marginBottom: "var(--space-2)" }}>
                Audit & Approval History
              </strong>
              <div className="sp-inventory-stack">
                {po.history.map((h) => (
                  <div key={h.id} className="sp-preview-box">
                    <div className="sp-preview-row">
                      <strong>{h.action.replace(/_/g, " ")}</strong>
                      <span className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>
                        {new Date(h.created_at).toLocaleString()}
                      </span>
                    </div>
                    <div className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>
                      {h.actor.full_name} · {h.from_status ? `${h.from_status} → ` : ""}
                      {h.to_status}
                    </div>
                    {h.remarks && <div style={{ fontSize: "var(--text-xs)" }}>{h.remarks}</div>}
                  </div>
                ))}
              </div>
            </div>
          </div>

          {(po.notes || po.terms) && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "var(--space-3)" }}>
              {po.notes && (
                <div className="sp-card" style={{ padding: "var(--space-3)" }}>
                  <strong>Notes</strong>
                  <p className="sp-muted" style={{ marginTop: "var(--space-1)" }}>{po.notes}</p>
                </div>
              )}
              {po.terms && (
                <div className="sp-card" style={{ padding: "var(--space-3)" }}>
                  <strong>Terms & Conditions</strong>
                  <p className="sp-muted" style={{ marginTop: "var(--space-1)" }}>{po.terms}</p>
                </div>
              )}
            </div>
          )}
        </div>
      </Dialog>

      <ConfirmDialog
        open={confirmAction === "submit"}
        onClose={() => setConfirmAction(null)}
        onConfirm={() => runAction(() => submitPurchaseOrder(po.id))}
        title="Submit Purchase Order"
        description={`Submit ${po.po_number} for approval? Once submitted, supplier, warehouse, and lines cannot be edited.`}
        confirmLabel="Submit PO"
        isLoading={isBusy}
      />

      <ConfirmDialog
        open={confirmAction === "approve"}
        onClose={() => setConfirmAction(null)}
        onConfirm={() => runAction(() => approvePurchaseOrder(po.id))}
        title="Approve Purchase Order"
        description={`Approve ${po.po_number}? This reserves incoming stock quantity (does NOT increase on-hand stock until goods are physically received).`}
        confirmLabel="Approve PO"
        isLoading={isBusy}
      />

      <Dialog
        open={showCancelModal}
        onClose={() => setShowCancelModal(false)}
        title={`Cancel ${po.po_number}`}
        description="Provide a mandatory reason. Any remaining unreceived incoming stock will be released."
      >
        <div className="sp-inventory-stack">
          <FormField label="Cancellation Reason" required>
            <Textarea
              rows={3}
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder="Explain why this PO is being cancelled..."
            />
          </FormField>
          <div style={{ display: "flex", justifyContent: "flex-end", gap: "var(--space-2)" }}>
            <Button variant="secondary" onClick={() => setShowCancelModal(false)} disabled={isBusy}>
              Keep PO
            </Button>
            <Button
              variant="danger"
              isLoading={isBusy}
              disabled={!cancelReason.trim()}
              onClick={() => runAction(() => cancelPurchaseOrder(po.id, cancelReason.trim()))}
            >
              Confirm Cancellation
            </Button>
          </div>
        </div>
      </Dialog>
    </>
  );
}
