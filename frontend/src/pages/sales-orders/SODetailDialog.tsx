import { CheckCircle2, Edit3, PackageMinus, Send, XCircle } from "lucide-react";
import { useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { approveSalesOrder, cancelSalesOrder, submitSalesOrder } from "../../api/salesOrders";
import type { SalesOrderDetail } from "../../types/salesOrders";
import { Alert, Button, ConfirmDialog, Dialog, FormField, FulfilmentMeter, ProgressSegments, StatusBadge, Textarea } from "../../components/ui";
import { formatQty, generateIdempotencyKey } from "../../utils/inventoryFormat";
import { formatMoney } from "../../utils/poFormat";
import { SO_STATUS_META } from "../../utils/soFormat";

interface SODetailDialogProps {
  isOpen: boolean;
  onClose: () => void;
  so: SalesOrderDetail | null;
  currentUserId: string;
  canCreateOrSubmit: boolean;
  canAdmin: boolean;
  canFulfil: boolean;
  onUpdated: (so: SalesOrderDetail) => void;
  onEditDraft: (so: SalesOrderDetail) => void;
  onGoodsIssue: (so: SalesOrderDetail) => void;
}

export function SODetailDialog({
  isOpen,
  onClose,
  so,
  currentUserId,
  canCreateOrSubmit,
  canAdmin,
  canFulfil,
  onUpdated,
  onEditDraft,
  onGoodsIssue,
}: SODetailDialogProps) {
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [showSubmit, setShowSubmit] = useState(false);
  const [showApprove, setShowApprove] = useState(false);
  const [overrideChecked, setOverrideChecked] = useState(false);
  const [overrideReason, setOverrideReason] = useState("");
  const [showCancel, setShowCancel] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const approveIdemRef = useRef(generateIdempotencyKey());

  if (!so) return null;

  const meta = SO_STATUS_META[so.status];
  const canEditThis =
    so.status === "DRAFT" && (canAdmin || (canCreateOrSubmit && so.created_by.id === currentUserId));
  const canSubmit = so.status === "DRAFT" && canCreateOrSubmit;
  const canApprove = so.status === "SUBMITTED" && canAdmin;
  const canCancel =
    canAdmin && ["DRAFT", "SUBMITTED", "APPROVED", "PARTIALLY_FULFILLED"].includes(so.status);
  const canIssue =
    canFulfil && ["APPROVED", "PARTIALLY_FULFILLED"].includes(so.status);

  const run = async (fn: () => Promise<SalesOrderDetail>) => {
    setError(null);
    setIsBusy(true);
    try {
      const updated = await fn();
      setShowSubmit(false);
      setShowApprove(false);
      setShowCancel(false);
      setOverrideChecked(false);
      setOverrideReason("");
      setCancelReason("");
      approveIdemRef.current = generateIdempotencyKey();
      onUpdated(updated);
    } catch (err) {
      setShowSubmit(false);
      setError(err instanceof ApiError ? err.message : "Operation failed.");
    } finally {
      setIsBusy(false);
    }
  };

  return (
    <>
      <Dialog
        open={isOpen}
        onClose={onClose}
        title={`Sales Order ${so.so_number}`}
        description={`${so.customer.name} (${so.customer.code}) → ${so.warehouse.name} (${so.warehouse.code})`}
        size="xl"
      >
        <div className="sp-doc">
          <div className="sp-doc-header">
            {error && <Alert variant="danger">{error}</Alert>}
            <div className="sp-doc-bar">
              <div className="sp-doc-facts">
                <StatusBadge variant={meta.variant} dot>{meta.label}</StatusBadge>
                <span>Order Date: {so.order_date}</span>
                {so.requested_delivery_date && <span>· Req. Delivery: {so.requested_delivery_date}</span>}
                {so.customer_reference && <span>· Ref: {so.customer_reference}</span>}
              </div>
              <div className="sp-doc-buttons">
                {canEditThis && (
                  <Button variant="secondary" onClick={() => onEditDraft(so)}>
                    <Edit3 size={14} /> Edit Draft
                  </Button>
                )}
                {canSubmit && (
                  <Button onClick={() => setShowSubmit(true)} isLoading={isBusy}>
                    <Send size={14} /> Submit
                  </Button>
                )}
                {canApprove && (
                  <Button onClick={() => { setError(null); setShowApprove(true); }} isLoading={isBusy}>
                    <CheckCircle2 size={14} /> Approve & Reserve
                  </Button>
                )}
                {canIssue && (
                  <Button onClick={() => onGoodsIssue(so)}>
                    <PackageMinus size={14} /> Goods Issue
                  </Button>
                )}
                {canCancel && (
                  <div className="sp-doc-cancel">
                    <Button variant="danger" onClick={() => setShowCancel(true)} disabled={isBusy}>
                      <XCircle size={14} /> Cancel SO
                    </Button>
                  </div>
                )}
              </div>
            </div>
            <ProgressSegments status={so.status} />
          </div>

          {so.cancel_reason && (
            <div className="sp-doc-alert">
              <Alert variant="danger"><strong>Cancelled:</strong> {so.cancel_reason}</Alert>
            </div>
          )}
          {so.insufficient_stock_override && (
            <div className="sp-doc-alert">
              <Alert variant="warning"><strong>Insufficient stock override:</strong> {so.override_reason}</Alert>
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
                    <th role="columnheader" className="sp-num-cell">Reserved</th>
                    <th role="columnheader" className="sp-num-cell">Fulfilled</th>
                    <th role="columnheader" className="sp-num-cell">Remaining</th>
                    <th role="columnheader" className="sp-num-cell sp-rule-left">Unit Price</th>
                    <th role="columnheader" className="sp-num-cell">Tax</th>
                    <th role="columnheader" className="sp-num-cell">Line Total</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {so.lines.map((ln) => (
                    <tr role="row" key={ln.id}>
                      <td role="cell" className="sp-line-no">{ln.line_number}</td>
                      <td role="cell" className="sp-line-product">
                        <strong>{ln.product.name}</strong>
                        <div><span className="sp-mono-code">{ln.product.sku}</span> · {ln.uom}</div>
                      </td>
                      <td role="cell" className="sp-num-cell sp-line-ordered sp-rule-left" data-label="Ordered">{formatQty(ln.ordered_qty)}</td>
                      <td role="cell" className="sp-num-cell" data-label="Reserved">{formatQty(ln.reserved_qty)}</td>
                      <td role="cell" className="sp-num-cell" data-label="Fulfilled">
                        {formatQty(ln.fulfilled_qty)}
                        <FulfilmentMeter value={ln.fulfilled_qty} total={ln.ordered_qty} />
                      </td>
                      <td
                        className={`sp-num-cell sp-line-remaining ${Number(ln.remaining_qty) > 0 ? "" : "is-zero"}`.trim()}
                        data-label="Remaining"
                      >
                        {formatQty(ln.remaining_qty)}
                      </td>
                      <td role="cell" className="sp-num-cell sp-line-price sp-rule-left" data-label="Unit Price">{formatMoney(ln.unit_price, so.currency_code)}</td>
                      <td role="cell" className="sp-num-cell sp-line-tax" data-label="Tax">{formatMoney(ln.tax_amount, so.currency_code)}</td>
                      <td role="cell" className="sp-num-cell sp-line-total" data-label="Line Total">{formatMoney(ln.line_total, so.currency_code)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="sp-doc-under">
            <dl className="sp-doc-totals">
              <div>
                <dt>Discount</dt>
                <dd>{formatMoney(so.discount_amount, so.currency_code)}</dd>
              </div>
              <div>
                <dt>Subtotal</dt>
                <dd>{formatMoney(so.subtotal_amount, so.currency_code)}</dd>
              </div>
              <div>
                <dt>Tax</dt>
                <dd>{formatMoney(so.tax_amount, so.currency_code)}</dd>
              </div>
              <div className="is-grand">
                <dt>Grand Total</dt>
                <dd>{formatMoney(so.grand_total, so.currency_code)}</dd>
              </div>
            </dl>
          </div>

          <div className="sp-doc-split">
            <section>
              <h4 className="sp-doc-heading">Goods Issues ({so.goods_issues.length})</h4>
              {so.goods_issues.length === 0 ? (
                <p className="sp-muted">No Goods Issues posted yet.</p>
              ) : (
                <ul className="sp-doc-records">
                  {so.goods_issues.map((gi) => (
                    <li key={gi.id}>
                      <div className="sp-doc-row">
                        <strong className="sp-mono-code">{gi.issue_number}</strong>
                        <StatusBadge variant="success">{gi.status}</StatusBadge>
                      </div>
                      <div className="sp-doc-meta">
                        {new Date(gi.issue_date).toLocaleString()} · by {gi.issued_by.full_name}
                      </div>
                      {gi.lines.map((gl) => (
                        <div key={gl.id} className="sp-doc-row">
                          <span className="sp-mono-code">{gl.product.sku}</span>
                          <span>−{formatQty(gl.issued_qty)}</span>
                        </div>
                      ))}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section>
              <h4 className="sp-doc-heading">Audit & Approval History</h4>
              <ol className="sp-doc-timeline">
                {so.history.map((h) => (
                  <li key={h.id}>
                    <div className="sp-doc-row">
                      <strong>{h.action.replace(/_/g, " ")}</strong>
                      <span className="sp-doc-meta">{new Date(h.created_at).toLocaleString()}</span>
                    </div>
                    <div className="sp-doc-meta">
                      {h.actor.full_name} · {h.from_status ? `${h.from_status} → ` : ""}{h.to_status}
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
        open={showSubmit}
        onClose={() => setShowSubmit(false)}
        onConfirm={() => run(() => submitSalesOrder(so.id))}
        title="Submit Sales Order"
        description={`Submit ${so.so_number} for approval? Stock will NOT be reserved until approved.`}
        confirmLabel="Submit SO"
        isLoading={isBusy}
      />

      <Dialog
        open={showApprove}
        onClose={() => setShowApprove(false)}
        title={`Approve & Reserve — ${so.so_number}`}
        description="Approval reserves available stock (on-hand − reserved) without reducing on-hand quantity."
        footer={
          <>
            <Button variant="secondary" onClick={() => setShowApprove(false)} disabled={isBusy}>Cancel</Button>
            <Button
              isLoading={isBusy}
              disabled={overrideChecked && !overrideReason.trim()}
              onClick={() =>
                run(() =>
                  approveSalesOrder(
                    so.id,
                    {
                      insufficient_stock_override: overrideChecked,
                      override_reason: overrideChecked ? overrideReason.trim() : null,
                    },
                    approveIdemRef.current
                  )
                )
              }
            >
              Approve & Reserve Stock
            </Button>
          </>
        }
      >
        <div className="sp-inventory-stack">
          {error && <Alert variant="danger">{error}</Alert>}
          <label className="sp-receipt-override">
            <input type="checkbox" checked={overrideChecked} onChange={(e) => setOverrideChecked(e.target.checked)} />
            <span>Authorize insufficient-stock override (caps reservation at available stock)</span>
          </label>
          {overrideChecked && (
            <FormField label="Override Reason" required>
              <Textarea rows={2} value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)} placeholder="Explain why partial/zero-reservation approval is authorized..." />
            </FormField>
          )}
        </div>
      </Dialog>

      <Dialog
        open={showCancel}
        onClose={() => setShowCancel(false)}
        title={`Cancel ${so.so_number}`}
        description="Any remaining reserved stock will be released. Already-posted Goods Issues are preserved."
        footer={
          <>
            <Button variant="secondary" onClick={() => setShowCancel(false)} disabled={isBusy}>Keep SO</Button>
            <Button variant="danger" isLoading={isBusy} disabled={!cancelReason.trim()} onClick={() => run(() => cancelSalesOrder(so.id, cancelReason.trim()))}>
              Confirm Cancellation
            </Button>
          </>
        }
      >
        <FormField label="Cancellation Reason" required>
          <Textarea rows={3} value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} />
        </FormField>
      </Dialog>
    </>
  );
}
