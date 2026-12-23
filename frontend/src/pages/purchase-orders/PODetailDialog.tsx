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
  FulfilmentMeter,
  ProgressSegments,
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
        size="xl"
      >
        <div className="sp-doc">
          <div className="sp-doc-header">
            {error && <Alert variant="danger">{error}</Alert>}
            <div className="sp-doc-bar">
              <div className="sp-doc-facts">
                <StatusBadge variant={statusMeta.variant} dot>
                  {statusMeta.label}
                </StatusBadge>
                <span>PO Date: {po.po_date}</span>
                {po.expected_delivery_date && (
                  <span>· ETA: {po.expected_delivery_date}</span>
                )}
              </div>
              <div className="sp-doc-buttons">
                {canEditThisDraft && (
                  <Button variant="secondary" onClick={() => onEditDraft(po)}>
                    <Edit3 size={14} /> Edit Draft
                  </Button>
                )}
                {canSubmit && (
                  <Button onClick={() => setConfirmAction("submit")} isLoading={isBusy}>
                    <Send size={14} /> Submit
                  </Button>
                )}
                {canApprove && (
                  <Button onClick={() => setConfirmAction("approve")} isLoading={isBusy}>
                    <CheckCircle2 size={14} /> Approve
                  </Button>
                )}
                {canReceiveThis && (
                  <Button onClick={() => onReceiveGoods(po)}>
                    <PackageCheck size={14} /> Receive Goods
                  </Button>
                )}
                {canCancel && (
                  <div className="sp-doc-cancel">
                    <Button
                      variant="danger"
                      onClick={() => setShowCancelModal(true)}
                      disabled={isBusy}
                    >
                      <XCircle size={14} /> Cancel PO
                    </Button>
                  </div>
                )}
              </div>
            </div>
            <ProgressSegments status={po.status} />
          </div>

          {po.cancel_reason && (
            <div className="sp-doc-alert">
              <Alert variant="danger">
                <strong>Cancellation reason:</strong> {po.cancel_reason}
              </Alert>
            </div>
          )}

          <section>
            <h4 className="sp-doc-heading">Order Lines</h4>
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-doc-lines" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">#</th>
                    <th role="columnheader">Product</th>
                    <th role="columnheader" className="sp-num-cell sp-rule-left">Ordered</th>
                    <th role="columnheader" className="sp-num-cell">Accepted</th>
                    <th role="columnheader" className="sp-num-cell">Rejected</th>
                    <th role="columnheader" className="sp-num-cell">Remaining</th>
                    <th role="columnheader" className="sp-num-cell sp-rule-left">Unit Price</th>
                    <th role="columnheader" className="sp-num-cell">Tax</th>
                    <th role="columnheader" className="sp-num-cell">Line Total</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {po.lines.map((ln) => (
                    <tr role="row" key={ln.id}>
                      <td role="cell" className="sp-line-no">{ln.line_number}</td>
                      <td role="cell" className="sp-line-product">
                        <strong>{ln.product.name}</strong>
                        <div>
                          <span className="sp-mono-code">{ln.product.sku}</span> · {ln.uom}
                        </div>
                      </td>
                      <td role="cell" className="sp-num-cell sp-line-ordered sp-rule-left" data-label="Ordered">{formatQty(ln.ordered_qty)}</td>
                      <td role="cell" className="sp-num-cell" data-label="Accepted">
                        {formatQty(ln.received_accepted_qty)}
                        <FulfilmentMeter value={ln.received_accepted_qty} total={ln.ordered_qty} />
                      </td>
                      <td
                        role="cell"
                        className={`sp-num-cell sp-line-rejected ${Number(ln.received_rejected_qty) > 0 ? "sp-qty-neg" : "is-zero"}`}
                        data-label="Rejected"
                      >
                        {formatQty(ln.received_rejected_qty)}
                      </td>
                      <td
                        role="cell"
                        className={`sp-num-cell sp-line-remaining ${Number(ln.remaining_qty) > 0 ? "" : "is-zero"}`.trim()}
                        data-label="Remaining"
                      >
                        {formatQty(ln.remaining_qty)}
                      </td>
                      <td role="cell" className="sp-num-cell sp-line-price sp-rule-left" data-label="Unit Price">{formatMoney(ln.unit_price, po.currency_code)}</td>
                      <td role="cell" className="sp-num-cell sp-line-tax" data-label="Tax">{formatMoney(ln.tax_amount, po.currency_code)}</td>
                      <td role="cell" className="sp-num-cell sp-line-total" data-label="Line Total">{formatMoney(ln.line_total, po.currency_code)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="sp-doc-under">
            {(po.notes || po.terms) && (
              <div className="sp-doc-words">
                {po.notes && (
                  <div>
                    <h4 className="sp-doc-heading">Notes</h4>
                    <p>{po.notes}</p>
                  </div>
                )}
                {po.terms && (
                  <div>
                    <h4 className="sp-doc-heading">Terms & Conditions</h4>
                    <p>{po.terms}</p>
                  </div>
                )}
              </div>
            )}
            <dl className="sp-doc-totals">
              <div>
                <dt>Discount</dt>
                <dd>{formatMoney(po.discount_amount, po.currency_code)}</dd>
              </div>
              <div>
                <dt>Subtotal</dt>
                <dd>{formatMoney(po.subtotal_amount, po.currency_code)}</dd>
              </div>
              <div>
                <dt>Tax</dt>
                <dd>{formatMoney(po.tax_amount, po.currency_code)}</dd>
              </div>
              <div className="is-grand">
                <dt>Grand Total</dt>
                <dd>{formatMoney(po.grand_total, po.currency_code)}</dd>
              </div>
            </dl>
          </div>

          <div className="sp-doc-split">
            <section>
              <h4 className="sp-doc-heading">
                Goods Receipts ({po.goods_receipts.length})
              </h4>
              {po.goods_receipts.length === 0 ? (
                <p className="sp-muted">No receipts posted yet.</p>
              ) : (
                <ul className="sp-doc-records">
                  {po.goods_receipts.map((gr) => (
                    <li key={gr.id}>
                      <div className="sp-doc-row">
                        <strong className="sp-mono-code">{gr.receipt_number}</strong>
                        <StatusBadge variant="success">{gr.status}</StatusBadge>
                      </div>
                      <div className="sp-doc-meta">
                        {new Date(gr.receipt_date).toLocaleString()} · by {gr.received_by.full_name}
                      </div>
                      {gr.over_receive_override && (
                        <div className="sp-doc-override">
                          Over-receive override: {gr.over_receive_reason}
                        </div>
                      )}
                      {gr.lines.map((gl) => (
                        <div key={gl.id} className="sp-doc-row">
                          <span className="sp-mono-code">{gl.product.sku}</span>
                          <span>
                            +{formatQty(gl.accepted_qty)} acc
                            {Number(gl.rejected_qty) > 0 ? ` / ${formatQty(gl.rejected_qty)} rej` : ""}
                          </span>
                        </div>
                      ))}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section>
              <h4 className="sp-doc-heading">
                Audit & Approval History
              </h4>
              <ol className="sp-doc-timeline">
                {po.history.map((h) => (
                  <li key={h.id}>
                    <div className="sp-doc-row">
                      <strong>{h.action.replace(/_/g, " ")}</strong>
                      <span className="sp-doc-meta">
                        {new Date(h.created_at).toLocaleString()}
                      </span>
                    </div>
                    <div className="sp-doc-meta">
                      {h.actor.full_name} · {h.from_status ? `${h.from_status} → ` : ""}
                      {h.to_status}
                    </div>
                    {h.remarks && <div className="sp-doc-remark">{h.remarks}</div>}
                  </li>
                ))}
              </ol>
            </section>
          </div>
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
        footer={
          <>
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
          </>
        }
      >
        <FormField label="Cancellation Reason" required>
          <Textarea
            rows={3}
            value={cancelReason}
            onChange={(e) => setCancelReason(e.target.value)}
            placeholder="Explain why this PO is being cancelled..."
          />
        </FormField>
      </Dialog>
    </>
  );
}
