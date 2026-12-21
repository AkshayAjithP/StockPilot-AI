import { CheckCircle2, Edit3, PackageMinus, Send, XCircle } from "lucide-react";
import { useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { approveSalesOrder, cancelSalesOrder, submitSalesOrder } from "../../api/salesOrders";
import type { SalesOrderDetail } from "../../types/salesOrders";
import { Alert, Button, ConfirmDialog, Dialog, FormField, StatusBadge, Textarea } from "../../components/ui";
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
        <div className="sp-inventory-stack">
          {error && <Alert variant="danger">{error}</Alert>}

          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "var(--space-2)" }}>
            <div style={{ display: "flex", gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
              <StatusBadge variant={meta.variant} dot>{meta.label}</StatusBadge>
              <span className="sp-muted">Order Date: {so.order_date}</span>
              {so.requested_delivery_date && <span className="sp-muted">· Req. Delivery: {so.requested_delivery_date}</span>}
              {so.customer_reference && <span className="sp-muted">· Ref: {so.customer_reference}</span>}
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-2)" }}>
              {canEditThis && (
                <Button variant="secondary" size="sm" onClick={() => onEditDraft(so)}>
                  <Edit3 size={14} /> Edit Draft
                </Button>
              )}
              {canSubmit && (
                <Button size="sm" onClick={() => setShowSubmit(true)} isLoading={isBusy}>
                  <Send size={14} /> Submit
                </Button>
              )}
              {canApprove && (
                <Button size="sm" onClick={() => { setError(null); setShowApprove(true); }} isLoading={isBusy}>
                  <CheckCircle2 size={14} /> Approve & Reserve
                </Button>
              )}
              {canIssue && (
                <Button size="sm" onClick={() => onGoodsIssue(so)}>
                  <PackageMinus size={14} /> Goods Issue
                </Button>
              )}
              {canCancel && (
                <Button variant="danger" size="sm" onClick={() => setShowCancel(true)} disabled={isBusy}>
                  <XCircle size={14} /> Cancel SO
                </Button>
              )}
            </div>
          </div>

          {so.cancel_reason && <Alert variant="danger"><strong>Cancelled:</strong> {so.cancel_reason}</Alert>}
          {so.insufficient_stock_override && (
            <Alert variant="warning"><strong>Insufficient stock override:</strong> {so.override_reason}</Alert>
          )}

          <div className="sp-card" style={{ padding: "var(--space-3)" }}>
            <strong style={{ display: "block", marginBottom: "var(--space-2)" }}>Order Lines</strong>
            <div className="sp-po-lines-scroll">
              <table className="sp-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Product</th>
                    <th className="sp-num-cell">Ordered</th>
                    <th className="sp-num-cell">Reserved</th>
                    <th className="sp-num-cell">Fulfilled</th>
                    <th className="sp-num-cell">Remaining</th>
                    <th className="sp-num-cell">Unit Price</th>
                    <th className="sp-num-cell">Tax</th>
                    <th className="sp-num-cell">Line Total</th>
                  </tr>
                </thead>
                <tbody>
                  {so.lines.map((ln) => (
                    <tr key={ln.id}>
                      <td>{ln.line_number}</td>
                      <td>
                        <strong>{ln.product.name}</strong>
                        <div className="sp-muted sp-mono-code">{ln.product.sku} · {ln.uom}</div>
                      </td>
                      <td className="sp-num-cell">{formatQty(ln.ordered_qty)}</td>
                      <td className="sp-num-cell">{formatQty(ln.reserved_qty)}</td>
                      <td className="sp-num-cell sp-qty-pos">{formatQty(ln.fulfilled_qty)}</td>
                      <td className="sp-num-cell">{formatQty(ln.remaining_qty)}</td>
                      <td className="sp-num-cell">{formatMoney(ln.unit_price, so.currency_code)}</td>
                      <td className="sp-num-cell">{formatMoney(ln.tax_amount, so.currency_code)}</td>
                      <td className="sp-num-cell">{formatMoney(ln.line_total, so.currency_code)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "var(--space-3)" }}>
              <div className="sp-po-summary-box" style={{ minWidth: 260 }}>
                <div className="sp-po-summary-row"><span>Discount</span><span className="sp-po-summary-value">{formatMoney(so.discount_amount, so.currency_code)}</span></div>
                <div className="sp-po-summary-row"><span>Subtotal</span><span className="sp-po-summary-value">{formatMoney(so.subtotal_amount, so.currency_code)}</span></div>
                <div className="sp-po-summary-row"><span>Tax</span><span className="sp-po-summary-value">{formatMoney(so.tax_amount, so.currency_code)}</span></div>
                <div className="sp-po-summary-row sp-po-summary-total"><span>Grand Total</span><span className="sp-po-summary-value">{formatMoney(so.grand_total, so.currency_code)}</span></div>
              </div>
            </div>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "var(--space-3)" }}>
            <div className="sp-card" style={{ padding: "var(--space-3)" }}>
              <strong style={{ display: "block", marginBottom: "var(--space-2)" }}>Goods Issues ({so.goods_issues.length})</strong>
              {so.goods_issues.length === 0 ? (
                <p className="sp-muted">No Goods Issues posted yet.</p>
              ) : (
                <div className="sp-inventory-stack">
                  {so.goods_issues.map((gi) => (
                    <div key={gi.id} className="sp-preview-box">
                      <div className="sp-preview-row">
                        <strong className="sp-mono-code">{gi.issue_number}</strong>
                        <StatusBadge variant="success">{gi.status}</StatusBadge>
                      </div>
                      <div className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>
                        {new Date(gi.issue_date).toLocaleString()} · by {gi.issued_by.full_name}
                      </div>
                      {gi.lines.map((gl) => (
                        <div key={gl.id} className="sp-preview-row" style={{ fontSize: "var(--text-xs)" }}>
                          <span>{gl.product.sku}</span>
                          <span className="sp-qty-neg">−{formatQty(gl.issued_qty)}</span>
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="sp-card" style={{ padding: "var(--space-3)" }}>
              <strong style={{ display: "block", marginBottom: "var(--space-2)" }}>Audit & Approval History</strong>
              <div className="sp-inventory-stack">
                {so.history.map((h) => (
                  <div key={h.id} className="sp-preview-box">
                    <div className="sp-preview-row">
                      <strong>{h.action.replace(/_/g, " ")}</strong>
                      <span className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>{new Date(h.created_at).toLocaleString()}</span>
                    </div>
                    <div className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>
                      {h.actor.full_name} · {h.from_status ? `${h.from_status} → ` : ""}{h.to_status}
                    </div>
                    {h.remarks && <div style={{ fontSize: "var(--text-xs)" }}>{h.remarks}</div>}
                  </div>
                ))}
              </div>
            </div>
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
          <label style={{ display: "flex", gap: "var(--space-2)", alignItems: "center", cursor: "pointer" }}>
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
