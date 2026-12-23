import { Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { createTransfer, updateDraftTransfer } from "../../api/stockTransfers";
import type { ManagedCompany } from "../../types/companies";
import type { Product } from "../../types/products";
import type { StockTransferDetail } from "../../types/stockTransfers";
import type { Warehouse } from "../../types/warehouses";
import { Alert, Button, Dialog, FormField, Input, SearchableSelect, Select, Textarea } from "../../components/ui";
import { todayDateOnly } from "../../utils/poFormat";

interface EditableLine {
  key: string;
  product_id: string;
  requested_qty: string;
  remarks: string;
}

const emptyLine = (): EditableLine => ({
  key: crypto.randomUUID ? crypto.randomUUID() : String(Math.random()),
  product_id: "",
  requested_qty: "1",
  remarks: "",
});

export function TransferEditorDialog({
  isOpen,
  onClose,
  onSaved,
  editing,
  isSuperAdmin,
  companies,
  warehouses,
  products,
  defaultCompanyId = "",
}: {
  isOpen: boolean;
  onClose: () => void;
  onSaved: (tr: StockTransferDetail) => void;
  editing: StockTransferDetail | null;
  isSuperAdmin: boolean;
  companies: ManagedCompany[];
  warehouses: Warehouse[];
  products: Product[];
  defaultCompanyId?: string;
}) {
  const [companyId, setCompanyId] = useState(defaultCompanyId);
  const [srcId, setSrcId] = useState("");
  const [dstId, setDstId] = useState("");
  const [transferDate, setTransferDate] = useState(todayDateOnly());
  const [expectedArrival, setExpectedArrival] = useState("");
  const [reason, setReason] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<EditableLine[]>([emptyLine()]);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const inFlightRef = useRef(false);

  useEffect(() => {
    if (!isOpen) return;
    setError(null);
    if (editing) {
      setCompanyId(editing.company_id);
      setSrcId(editing.source_warehouse.id);
      setDstId(editing.destination_warehouse.id);
      setTransferDate(editing.transfer_date);
      setExpectedArrival(editing.expected_arrival_date ?? "");
      setReason(editing.reason ?? "");
      setNotes(editing.notes ?? "");
      setLines(editing.lines.map((ln) => ({ key: ln.id, product_id: ln.product.id, requested_qty: ln.requested_qty, remarks: ln.remarks ?? "" })));
    } else {
      setCompanyId(defaultCompanyId);
      setSrcId("");
      setDstId("");
      setTransferDate(todayDateOnly());
      setExpectedArrival("");
      setReason("");
      setNotes("");
      setLines([emptyLine()]);
    }
  }, [isOpen, editing, defaultCompanyId]);

  const activeWarehouses = useMemo(() => warehouses.filter((w) => w.is_active && (!companyId || w.company_id === companyId)), [warehouses, companyId]);
  const activeProducts = useMemo(() => products.filter((p) => p.is_active && (!companyId || p.company_id === companyId)), [products, companyId]);
  const productMap = useMemo(() => new Map(activeProducts.map((p) => [p.id, p])), [activeProducts]);

  const updateLine = (key: string, patch: Partial<EditableLine>) => setLines((p) => p.map((x) => (x.key === key ? { ...x, ...patch } : x)));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;
    setError(null);
    if (isSuperAdmin && !editing && !companyId) return setError("Please select a company.");
    if (!srcId || !dstId) return setError("Select both source and destination warehouses.");
    if (srcId === dstId) return setError("Source and destination warehouses must be different.");
    if (expectedArrival && expectedArrival < transferDate) return setError("Expected arrival cannot be earlier than transfer date.");

    const payloadLines = [];
    for (let i = 0; i < lines.length; i++) {
      if (!lines[i].product_id) return setError(`Line ${i + 1}: select a product.`);
      if (!(Number(lines[i].requested_qty) > 0)) return setError(`Line ${i + 1}: quantity must be greater than zero.`);
      payloadLines.push({ product_id: lines[i].product_id, requested_qty: lines[i].requested_qty.trim(), remarks: lines[i].remarks.trim() || null });
    }

    inFlightRef.current = true;
    setIsSaving(true);
    try {
      const saved = editing
        ? await updateDraftTransfer(editing.id, { source_warehouse_id: srcId, destination_warehouse_id: dstId, transfer_date: transferDate, expected_arrival_date: expectedArrival || null, reason: reason.trim() || null, notes: notes.trim() || null, lines: payloadLines })
        : await createTransfer({ company_id: isSuperAdmin ? companyId : undefined, source_warehouse_id: srcId, destination_warehouse_id: dstId, transfer_date: transferDate, expected_arrival_date: expectedArrival || null, reason: reason.trim() || null, notes: notes.trim() || null, lines: payloadLines });
      onSaved(saved);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save stock transfer.");
    } finally {
      inFlightRef.current = false;
      setIsSaving(false);
    }
  };

  return (
    <Dialog
      open={isOpen}
      onClose={onClose}
      title={editing ? `Edit Draft ${editing.transfer_number}` : "Create Stock Transfer"}
      description="Stock only moves from source on dispatch and arrives at destination on receipt."
      size="xl"
      footer={
        <>
          <Button type="button" variant="secondary" onClick={onClose} disabled={isSaving}>Cancel</Button>
          <Button type="submit" form="sp-tr-editor-form" isLoading={isSaving}>{editing ? "Save Draft" : "Create Draft Transfer"}</Button>
        </>
      }
    >
      <form id="sp-tr-editor-form" onSubmit={handleSubmit} className="sp-inventory-stack sp-po-editor sp-tr-editor">
        {error && <Alert variant="danger">{error}</Alert>}
        <div className="sp-po-header-grid">
          {isSuperAdmin && !editing && (
            <FormField label="Company" required>
              <Select value={companyId} onChange={(e) => { setCompanyId(e.target.value); setSrcId(""); setDstId(""); setLines([emptyLine()]); }}>
                <option value="">Select company...</option>
                {companies.filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.name} ({c.code})</option>)}
              </Select>
            </FormField>
          )}
          <FormField label="Source Warehouse" required>
            <SearchableSelect options={activeWarehouses.filter((w) => w.id !== dstId).map((w) => ({ value: w.id, label: w.name, sublabel: w.code }))} value={srcId} onChange={setSrcId} placeholder="Source warehouse..." />
          </FormField>
          <FormField label="Destination Warehouse" required>
            <SearchableSelect options={activeWarehouses.filter((w) => w.id !== srcId).map((w) => ({ value: w.id, label: w.name, sublabel: w.code }))} value={dstId} onChange={setDstId} placeholder="Destination warehouse..." />
          </FormField>
          <FormField label="Transfer Date" required>
            <Input type="date" value={transferDate} onChange={(e) => setTransferDate(e.target.value)} required />
          </FormField>
          <FormField label="Expected Arrival Date">
            <Input type="date" value={expectedArrival} onChange={(e) => setExpectedArrival(e.target.value)} />
          </FormField>
          <FormField label="Reason">
            <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Rebalancing, branch request..." />
          </FormField>
        </div>

        <div className="sp-po-lines-card">
          <div className="sp-po-lines-header">
            <span className="sp-po-lines-title">Product Lines ({lines.length})</span>
            <Button type="button" variant="secondary" size="sm" onClick={() => setLines((p) => [...p, emptyLine()])}><Plus size={14} /> Add Line</Button>
          </div>
          <div className="sp-po-lines-scroll">
            <table className="sp-table sp-ruled-list sp-tr-lines" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  <th role="columnheader" className="sp-tr-product">Product</th>
                  <th role="columnheader" className="sp-tr-uom">UOM</th>
                  <th role="columnheader" className="sp-tr-qty">Requested Qty</th>
                  <th role="columnheader">Remarks</th>
                  <th role="columnheader" className="sp-tr-remove" />
                </tr>
              </thead>
              <tbody role="rowgroup">
                {lines.map((ln) => (
                  <tr role="row" key={ln.key}>
                    <td role="cell" className="sp-tr-product" data-label="Product">
                      <SearchableSelect options={activeProducts.map((p) => ({ value: p.id, label: p.name, sublabel: `${p.sku} · ${p.unit_of_measure}` }))} value={ln.product_id} onChange={(v) => updateLine(ln.key, { product_id: v })} placeholder="Select product..." />
                    </td>
                    <td role="cell" className="sp-tr-uom" data-label="UOM"><span className="sp-muted">{productMap.get(ln.product_id)?.unit_of_measure ?? "—"}</span></td>
                    <td role="cell" className="sp-tr-qty" data-label="Requested Qty"><Input type="number" step="0.0001" min="0.0001" value={ln.requested_qty} onChange={(e) => updateLine(ln.key, { requested_qty: e.target.value })} /></td>
                    <td role="cell" className="sp-tr-remarks" data-label="Remarks"><Input placeholder="Optional..." value={ln.remarks} onChange={(e) => updateLine(ln.key, { remarks: e.target.value })} /></td>
                    <td role="cell" className="sp-tr-remove">
                      {lines.length > 1 && (
                        <Button type="button" variant="ghost" size="sm" aria-label="Remove line" onClick={() => setLines((p) => p.filter((x) => x.key !== ln.key))}><Trash2 size={14} /></Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <FormField label="Notes">
          <Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </FormField>
      </form>
    </Dialog>
  );
}
