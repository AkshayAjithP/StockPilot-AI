import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { postGoodsIssue } from "../../api/salesOrders";
import type { GoodsIssue, SalesOrderDetail } from "../../types/salesOrders";
import { Alert, Button, ConfirmDialog, Dialog, FormField, Input, Textarea } from "../../components/ui";
import { formatQty, generateIdempotencyKey } from "../../utils/inventoryFormat";

interface DraftIssueLine {
  so_line_id: string;
  issued_qty: string;
  remarks: string;
  batch_number: string;
  serial_numbers: string;
  bin_id: string;
}

interface GoodsIssueDialogProps {
  isOpen: boolean;
  onClose: () => void;
  so: SalesOrderDetail | null;
  onPosted: (gi: GoodsIssue) => void;
}

export function GoodsIssueDialog({ isOpen, onClose, so, onPosted }: GoodsIssueDialogProps) {
  const [drafts, setDrafts] = useState<DraftIssueLine[]>([]);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [showConfirm, setShowConfirm] = useState(false);
  const [isPosting, setIsPosting] = useState(false);
  const idemRef = useRef(generateIdempotencyKey());
  const inFlightRef = useRef(false);

  useEffect(() => {
    if (!isOpen || !so) return;
    idemRef.current = generateIdempotencyKey();
    setError(null);
    setNotes("");
    setShowConfirm(false);
    setDrafts(so.lines.map((ln) => ({ so_line_id: ln.id, issued_qty: "0", remarks: "", batch_number: "", serial_numbers: "", bin_id: "" })));
  }, [isOpen, so]);

  if (!so) return null;

  const active = drafts.filter((d) => Number(d.issued_qty || 0) > 0);
  const totalIssued = active.reduce((acc, d) => acc + (Number(d.issued_qty) || 0), 0);

  const validate = () => {
    setError(null);
    if (active.length === 0) return setError("Enter an issue quantity greater than zero on at least one line.");
    for (const d of active) {
      const ln = so.lines.find((l) => l.id === d.so_line_id);
      if (!ln) continue;
      const qty = Number(d.issued_qty);
      if (qty > Number(ln.remaining_qty)) {
        return setError(`${ln.product.sku}: issue qty exceeds remaining qty (${formatQty(ln.remaining_qty)}).`);
      }
      if (qty > Number(ln.reserved_qty)) {
        return setError(`${ln.product.sku}: issue qty exceeds reserved stock (${formatQty(ln.reserved_qty)}).`);
      }
    }
    setShowConfirm(true);
  };

  const handleConfirm = async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setIsPosting(true);
    setError(null);
    try {
      const gi = await postGoodsIssue(
        so.id,
        {
          notes: notes.trim() || null,
          lines: active.map((d) => ({
            sales_order_line_id: d.so_line_id,
            issued_qty: d.issued_qty.trim(),
            remarks: d.remarks.trim() || null,
            batch_number: d.batch_number.trim() || null,
            serial_numbers: d.serial_numbers.trim()
              ? d.serial_numbers.split(",").map((s) => s.trim()).filter(Boolean)
              : null,
            bin_id: d.bin_id.trim() || null,
          })),
        },
        idemRef.current
      );
      idemRef.current = generateIdempotencyKey();
      setShowConfirm(false);
      onPosted(gi);
      onClose();
    } catch (err) {
      setShowConfirm(false);
      setError(err instanceof ApiError ? err.message : "Failed to post goods issue.");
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
        title={`Fulfil / Goods Issue — ${so.so_number}`}
        description={`Warehouse: ${so.warehouse.name} (${so.warehouse.code}) · Reduces both on-hand and reserved stock atomically.`}
        size="xl"
        footer={
          <>
            <Button variant="secondary" onClick={onClose} disabled={isPosting}>Cancel</Button>
            <Button onClick={validate} isLoading={isPosting}>Review & Post Issue</Button>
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
                  <th role="columnheader" className="sp-num-cell">Fulfilled</th>
                  <th role="columnheader" className="sp-num-cell">Reserved</th>
                  <th role="columnheader" className="sp-num-cell">Remaining</th>
                  <th role="columnheader" className="sp-receipt-qty sp-rule-left">Issue Now</th>
                  <th role="columnheader" className="sp-receipt-reason">Remarks</th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {so.lines.map((ln) => {
                  const d = drafts.find((x) => x.so_line_id === ln.id);
                  if (!d) return null;
                  return (
                    <tr role="row" key={ln.id}>
                      <td role="cell" className="sp-line-product">
                        <strong>{ln.product.name}</strong>
                        <div><span className="sp-mono-code">{ln.product.sku}</span> · {ln.uom}</div>
                      </td>
                      <td role="cell" className="sp-num-cell sp-line-ordered sp-rule-left" data-label="Ordered">{formatQty(ln.ordered_qty)}</td>
                      <td role="cell" className="sp-num-cell" data-label="Fulfilled">{formatQty(ln.fulfilled_qty)}</td>
                      <td role="cell" className="sp-num-cell" data-label="Reserved">{formatQty(ln.reserved_qty)}</td>
                      <td role="cell" className="sp-num-cell sp-line-remaining" data-label="Remaining">{formatQty(ln.remaining_qty)}</td>
                      <td role="cell" className="sp-receipt-only sp-rule-left" data-label="Issue Now">
                        <Input
                          type="number"
                          min="0"
                          step="0.0001"
                          value={d.issued_qty}
                          onChange={(e) =>
                            setDrafts((p) => p.map((x) => (x.so_line_id === ln.id ? { ...x, issued_qty: e.target.value } : x)))
                          }
                        />
                      </td>
                      <td role="cell" className="sp-receipt-reason" data-label="Remarks">
                        <Input
                          placeholder="Optional..."
                          value={d.remarks}
                          onChange={(e) =>
                            setDrafts((p) => p.map((x) => (x.so_line_id === ln.id ? { ...x, remarks: e.target.value } : x)))
                          }
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="sp-receipt-under">
            <FormField label="Issue Notes">
              <Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Dispatch reference, carrier details..." />
            </FormField>
            <dl className="sp-doc-totals">
              <div>
                <dt>Lines to Issue</dt>
                <dd>{active.length}</dd>
              </div>
              <div>
                <dt>Total Issue Qty</dt>
                <dd>{totalIssued}</dd>
              </div>
            </dl>
          </div>
        </div>
      </Dialog>

      <ConfirmDialog
        open={showConfirm}
        onClose={() => setShowConfirm(false)}
        onConfirm={handleConfirm}
        title="Confirm Goods Issue Posting"
        description={`Post Goods Issue for ${so.so_number} (${active.length} line(s), total ${totalIssued})? This decreases on-hand and reserved stock and records immutable SALES_ISSUE ledger entries.`}
        confirmLabel="Post Goods Issue"
        isLoading={isPosting}
      />
    </>
  );
}
