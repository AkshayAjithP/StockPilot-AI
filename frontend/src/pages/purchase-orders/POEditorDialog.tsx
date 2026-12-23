import { Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPurchaseOrder, updateDraftPurchaseOrder } from "../../api/purchaseOrders";
import { ApiError } from "../../api/client";
import type { ManagedCompany } from "../../types/companies";
import type { Product } from "../../types/products";
import type { Supplier } from "../../types/suppliers";
import type { Warehouse } from "../../types/warehouses";
import type {
  DiscountType,
  PurchaseOrderDetail,
  PurchaseOrderLineInput,
} from "../../types/purchaseOrders";
import {
  Alert,
  Button,
  Dialog,
  FormField,
  Input,
  SearchableSelect,
  Select,
  Textarea,
} from "../../components/ui";
import { formatMoney, previewLineAmounts, todayDateOnly } from "../../utils/poFormat";

interface EditableLine {
  key: string;
  product_id: string;
  ordered_qty: string;
  unit_price: string;
  discount_type: DiscountType;
  discount_value: string;
  tax_percent: string;
  notes: string;
}

function emptyLine(): EditableLine {
  return {
    key: crypto.randomUUID ? crypto.randomUUID() : String(Math.random()),
    product_id: "",
    ordered_qty: "1",
    unit_price: "0",
    discount_type: "NONE",
    discount_value: "0",
    tax_percent: "0",
    notes: "",
  };
}

interface POEditorDialogProps {
  isOpen: boolean;
  onClose: () => void;
  onSaved: (po: PurchaseOrderDetail) => void;
  editingPO: PurchaseOrderDetail | null;
  isSuperAdmin: boolean;
  companies: ManagedCompany[];
  suppliers: Supplier[];
  warehouses: Warehouse[];
  products: Product[];
  defaultCompanyId?: string;
}

export function POEditorDialog({
  isOpen,
  onClose,
  onSaved,
  editingPO,
  isSuperAdmin,
  companies,
  suppliers,
  warehouses,
  products,
  defaultCompanyId = "",
}: POEditorDialogProps) {
  const [companyId, setCompanyId] = useState(defaultCompanyId);
  const [supplierId, setSupplierId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [poDate, setPoDate] = useState(todayDateOnly());
  const [expectedDeliveryDate, setExpectedDeliveryDate] = useState("");
  const [currencyCode, setCurrencyCode] = useState("INR");
  const [notes, setNotes] = useState("");
  const [terms, setTerms] = useState("");
  const [lines, setLines] = useState<EditableLine[]>([emptyLine()]);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const inFlightRef = useRef(false);

  useEffect(() => {
    if (!isOpen) return;
    setError(null);
    if (editingPO) {
      setCompanyId(editingPO.company_id);
      setSupplierId(editingPO.supplier.id);
      setWarehouseId(editingPO.warehouse.id);
      setPoDate(editingPO.po_date);
      setExpectedDeliveryDate(editingPO.expected_delivery_date ?? "");
      setCurrencyCode(editingPO.currency_code);
      setNotes(editingPO.notes ?? "");
      setTerms(editingPO.terms ?? "");
      setLines(
        editingPO.lines.map((ln) => ({
          key: ln.id,
          product_id: ln.product.id,
          ordered_qty: ln.ordered_qty,
          unit_price: ln.unit_price,
          discount_type: ln.discount_type,
          discount_value: ln.discount_value,
          tax_percent: ln.tax_percent,
          notes: ln.notes ?? "",
        }))
      );
    } else {
      setCompanyId(defaultCompanyId);
      setSupplierId("");
      setWarehouseId("");
      setPoDate(todayDateOnly());
      setExpectedDeliveryDate("");
      setCurrencyCode("INR");
      setNotes("");
      setTerms("");
      setLines([emptyLine()]);
    }
  }, [isOpen, editingPO, defaultCompanyId]);

  const activeSuppliers = useMemo(
    () =>
      suppliers.filter(
        (s) => s.is_active && (!companyId || s.company_id === companyId)
      ),
    [suppliers, companyId]
  );

  const activeWarehouses = useMemo(
    () =>
      warehouses.filter(
        (w) => w.is_active && (!companyId || w.company_id === companyId)
      ),
    [warehouses, companyId]
  );

  const activeProducts = useMemo(
    () =>
      products.filter(
        (p) => p.is_active && (!companyId || p.company_id === companyId)
      ),
    [products, companyId]
  );

  const productMap = useMemo(
    () => new Map(activeProducts.map((p) => [p.id, p])),
    [activeProducts]
  );

  const totals = useMemo(() => {
    let subtotal = 0;
    let discount = 0;
    let tax = 0;
    let grand = 0;
    lines.forEach((ln) => {
      const p = previewLineAmounts(ln);
      subtotal += p.subtotal;
      discount += p.discount;
      tax += p.tax;
      grand += p.total;
    });
    return { subtotal, discount, tax, grand };
  }, [lines]);

  const updateLine = (key: string, patch: Partial<EditableLine>) => {
    setLines((prev) => prev.map((ln) => (ln.key === key ? { ...ln, ...patch } : ln)));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;
    setError(null);

    if (isSuperAdmin && !editingPO && !companyId) {
      setError("Please select a company.");
      return;
    }
    if (!supplierId) {
      setError("Please select a supplier.");
      return;
    }
    if (!warehouseId) {
      setError("Please select a destination warehouse.");
      return;
    }
    if (expectedDeliveryDate && expectedDeliveryDate < poDate) {
      setError("Expected delivery date cannot be earlier than PO date.");
      return;
    }
    if (lines.length === 0) {
      setError("Add at least one product line.");
      return;
    }

    const linePayloads: PurchaseOrderLineInput[] = [];
    for (let i = 0; i < lines.length; i++) {
      const ln = lines[i];
      if (!ln.product_id) {
        setError(`Line ${i + 1}: please select a product.`);
        return;
      }
      const q = Number(ln.ordered_qty);
      if (!Number.isFinite(q) || q <= 0) {
        setError(`Line ${i + 1}: ordered quantity must be greater than zero.`);
        return;
      }
      const price = Number(ln.unit_price);
      if (!Number.isFinite(price) || price < 0) {
        setError(`Line ${i + 1}: unit price cannot be negative.`);
        return;
      }
      linePayloads.push({
        product_id: ln.product_id,
        ordered_qty: ln.ordered_qty.trim(),
        unit_price: ln.unit_price.trim(),
        discount_type: ln.discount_type,
        discount_value: ln.discount_type === "NONE" ? "0" : (ln.discount_value || "0").trim(),
        tax_percent: (ln.tax_percent || "0").trim(),
        notes: ln.notes.trim() || null,
      });
    }

    inFlightRef.current = true;
    setIsSaving(true);
    try {
      const result = editingPO
        ? await updateDraftPurchaseOrder(editingPO.id, {
            supplier_id: supplierId,
            warehouse_id: warehouseId,
            po_date: poDate,
            expected_delivery_date: expectedDeliveryDate || null,
            currency_code: currencyCode.trim().toUpperCase(),
            notes: notes.trim() || null,
            terms: terms.trim() || null,
            lines: linePayloads,
          })
        : await createPurchaseOrder({
            company_id: isSuperAdmin ? companyId : undefined,
            supplier_id: supplierId,
            warehouse_id: warehouseId,
            po_date: poDate,
            expected_delivery_date: expectedDeliveryDate || null,
            currency_code: currencyCode.trim().toUpperCase(),
            notes: notes.trim() || null,
            terms: terms.trim() || null,
            lines: linePayloads,
          });
      onSaved(result);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save purchase order.");
    } finally {
      inFlightRef.current = false;
      setIsSaving(false);
    }
  };

  const formId = "sp-po-editor-form";

  return (
    <Dialog
      open={isOpen}
      onClose={onClose}
      title={editingPO ? `Edit Draft ${editingPO.po_number}` : "Create Purchase Order"}
      description="Server calculates and validates all line totals and grand totals on save."
      size="xl"
      footer={
        <>
          <Button type="button" variant="secondary" onClick={onClose} disabled={isSaving}>
            Cancel
          </Button>
          <Button type="submit" form={formId} isLoading={isSaving}>
            {editingPO ? "Save Draft Changes" : "Create Draft PO"}
          </Button>
        </>
      }
    >
      <form id={formId} onSubmit={handleSubmit} className="sp-inventory-stack sp-po-editor">
        {error && <Alert variant="danger">{error}</Alert>}

        <div className="sp-po-header-grid">
          {isSuperAdmin && !editingPO && (
            <FormField label="Company" required>
              <Select
                value={companyId}
                onChange={(e) => {
                  setCompanyId(e.target.value);
                  setSupplierId("");
                  setWarehouseId("");
                  setLines([emptyLine()]);
                }}
              >
                <option value="">Select company...</option>
                {companies.filter((c) => c.is_active).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.code})
                  </option>
                ))}
              </Select>
            </FormField>
          )}

          <FormField label="Supplier" required>
            <SearchableSelect
              options={activeSuppliers.map((s) => ({
                value: s.id,
                label: s.name,
                sublabel: s.code,
              }))}
              value={supplierId}
              onChange={setSupplierId}
              placeholder="Select supplier..."
            />
          </FormField>

          <FormField label="Destination Warehouse" required>
            <SearchableSelect
              options={activeWarehouses.map((w) => ({
                value: w.id,
                label: w.name,
                sublabel: w.code,
              }))}
              value={warehouseId}
              onChange={setWarehouseId}
              placeholder="Select warehouse..."
            />
          </FormField>

          <FormField label="PO Date" required>
            <Input type="date" value={poDate} onChange={(e) => setPoDate(e.target.value)} required />
          </FormField>

          <FormField label="Expected Delivery Date">
            <Input
              type="date"
              value={expectedDeliveryDate}
              onChange={(e) => setExpectedDeliveryDate(e.target.value)}
            />
          </FormField>

          <FormField label="Currency" required>
            <Input
              maxLength={3}
              value={currencyCode}
              onChange={(e) => setCurrencyCode(e.target.value.toUpperCase())}
              placeholder="INR"
              required
            />
          </FormField>
        </div>

        <div className="sp-po-lines-card">
          <div className="sp-po-lines-header">
            <span className="sp-po-lines-title">Product Lines ({lines.length})</span>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setLines((prev) => [...prev, emptyLine()])}
            >
              <Plus size={14} /> Add Line
            </Button>
          </div>

          {/* Desktop aligned table with controlled horizontal scrolling */}
          <div className="sp-po-lines-scroll">
            <table className="sp-po-lines-table">
              <thead>
                <tr>
                  <th className="sp-po-col-product">Product</th>
                  <th className="sp-po-col-uom">UOM</th>
                  <th className="sp-po-col-qty">Qty</th>
                  <th className="sp-po-col-price">Unit Price</th>
                  <th className="sp-po-col-disctype">Disc. Type</th>
                  <th className="sp-po-col-discval">Disc. Val</th>
                  <th className="sp-po-col-tax">Tax %</th>
                  <th className="sp-po-col-total sp-num-cell">Line Total</th>
                  <th className="sp-po-col-action" aria-label="Remove" />
                </tr>
              </thead>
              <tbody>
                {lines.map((ln, idx) => {
                  const prod = productMap.get(ln.product_id);
                  const preview = previewLineAmounts(ln);
                  return (
                    <tr key={ln.key}>
                      <td className="sp-po-col-product">
                        <SearchableSelect
                          options={activeProducts.map((p) => ({
                            value: p.id,
                            label: p.name,
                            sublabel: `${p.sku} · ${p.unit_of_measure}`,
                          }))}
                          value={ln.product_id}
                          onChange={(val) => updateLine(ln.key, { product_id: val })}
                          placeholder="Select product..."
                        />
                      </td>
                      <td className="sp-po-col-uom">
                        <span className="sp-po-uom-pill" title={prod?.unit_of_measure ?? ""}>
                          {prod?.unit_of_measure ?? "—"}
                        </span>
                      </td>
                      <td className="sp-po-col-qty">
                        <Input
                          type="number"
                          step="0.0001"
                          min="0.0001"
                          aria-label={`Line ${idx + 1} quantity`}
                          value={ln.ordered_qty}
                          onChange={(e) => updateLine(ln.key, { ordered_qty: e.target.value })}
                        />
                      </td>
                      <td className="sp-po-col-price">
                        <Input
                          type="number"
                          step="0.01"
                          min="0"
                          aria-label={`Line ${idx + 1} unit price`}
                          value={ln.unit_price}
                          onChange={(e) => updateLine(ln.key, { unit_price: e.target.value })}
                        />
                      </td>
                      <td className="sp-po-col-disctype">
                        <Select
                          aria-label={`Line ${idx + 1} discount type`}
                          value={ln.discount_type}
                          onChange={(e) =>
                            updateLine(ln.key, {
                              discount_type: e.target.value as DiscountType,
                              discount_value: e.target.value === "NONE" ? "0" : ln.discount_value,
                            })
                          }
                        >
                          <option value="NONE">None</option>
                          <option value="PERCENT">%</option>
                          <option value="AMOUNT">Amt</option>
                        </Select>
                      </td>
                      <td className="sp-po-col-discval">
                        <Input
                          type="number"
                          step="0.01"
                          min="0"
                          aria-label={`Line ${idx + 1} discount value`}
                          disabled={ln.discount_type === "NONE"}
                          value={ln.discount_value}
                          onChange={(e) => updateLine(ln.key, { discount_value: e.target.value })}
                        />
                      </td>
                      <td className="sp-po-col-tax">
                        <Input
                          type="number"
                          step="0.01"
                          min="0"
                          max="100"
                          aria-label={`Line ${idx + 1} tax percent`}
                          value={ln.tax_percent}
                          onChange={(e) => updateLine(ln.key, { tax_percent: e.target.value })}
                        />
                      </td>
                      <td className="sp-po-col-total sp-num-cell">
                        {formatMoney(preview.total, currencyCode)}
                      </td>
                      <td className="sp-po-col-action">
                        {lines.length > 1 && (
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            aria-label="Remove line"
                            onClick={() => setLines((prev) => prev.filter((item) => item.key !== ln.key))}
                          >
                            <Trash2 size={14} />
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Responsive stacked card layout on narrow screens */}
          <div className="sp-po-lines-cards">
            {lines.map((ln, idx) => {
              const prod = productMap.get(ln.product_id);
              const preview = previewLineAmounts(ln);
              return (
                <div key={ln.key} className="sp-po-line-card">
                  <div className="sp-po-line-card-top">
                    <span className="sp-po-line-card-label">
                      Line {idx + 1} {prod ? `· ${prod.unit_of_measure}` : ""}
                    </span>
                    {lines.length > 1 && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        aria-label={`Remove line ${idx + 1}`}
                        onClick={() => setLines((prev) => prev.filter((item) => item.key !== ln.key))}
                      >
                        <Trash2 size={14} />
                      </Button>
                    )}
                  </div>
                  <FormField label="Product" required>
                    <SearchableSelect
                      options={activeProducts.map((p) => ({
                        value: p.id,
                        label: p.name,
                        sublabel: `${p.sku} · ${p.unit_of_measure}`,
                      }))}
                      value={ln.product_id}
                      onChange={(val) => updateLine(ln.key, { product_id: val })}
                      placeholder="Select product..."
                    />
                  </FormField>
                  <div className="sp-po-line-card-grid">
                    <FormField label="Qty" required>
                      <Input
                        type="number"
                        step="0.0001"
                        min="0.0001"
                        value={ln.ordered_qty}
                        onChange={(e) => updateLine(ln.key, { ordered_qty: e.target.value })}
                      />
                    </FormField>
                    <FormField label="Unit Price" required>
                      <Input
                        type="number"
                        step="0.01"
                        min="0"
                        value={ln.unit_price}
                        onChange={(e) => updateLine(ln.key, { unit_price: e.target.value })}
                      />
                    </FormField>
                    <FormField label="Disc. Type">
                      <Select
                        value={ln.discount_type}
                        onChange={(e) =>
                          updateLine(ln.key, {
                            discount_type: e.target.value as DiscountType,
                            discount_value: e.target.value === "NONE" ? "0" : ln.discount_value,
                          })
                        }
                      >
                        <option value="NONE">None</option>
                        <option value="PERCENT">%</option>
                        <option value="AMOUNT">Amt</option>
                      </Select>
                    </FormField>
                    <FormField label="Disc. Val">
                      <Input
                        type="number"
                        step="0.01"
                        min="0"
                        disabled={ln.discount_type === "NONE"}
                        value={ln.discount_value}
                        onChange={(e) => updateLine(ln.key, { discount_value: e.target.value })}
                      />
                    </FormField>
                    <FormField label="Tax %">
                      <Input
                        type="number"
                        step="0.01"
                        min="0"
                        max="100"
                        value={ln.tax_percent}
                        onChange={(e) => updateLine(ln.key, { tax_percent: e.target.value })}
                      />
                    </FormField>
                  </div>
                  <div className="sp-po-line-card-total">
                    <span className="sp-muted">Line Total</span>
                    <strong className="sp-po-summary-value">
                      {formatMoney(preview.total, currencyCode)}
                    </strong>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="sp-po-bottom-grid">
          <FormField label="Notes">
            <Textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </FormField>
          <FormField label="Terms & Conditions">
            <Textarea rows={3} value={terms} onChange={(e) => setTerms(e.target.value)} />
          </FormField>
          <div className="sp-po-summary-box">
            <div className="sp-po-summary-row">
              <span>Discount</span>
              <span className="sp-po-summary-value">{formatMoney(totals.discount, currencyCode)}</span>
            </div>
            <div className="sp-po-summary-row">
              <span>Subtotal</span>
              <span className="sp-po-summary-value">{formatMoney(totals.subtotal, currencyCode)}</span>
            </div>
            <div className="sp-po-summary-row">
              <span>Tax</span>
              <span className="sp-po-summary-value">{formatMoney(totals.tax, currencyCode)}</span>
            </div>
            <div className="sp-po-summary-row sp-po-summary-total">
              <span>Estimated Total</span>
              <span className="sp-po-summary-value">{formatMoney(totals.grand, currencyCode)}</span>
            </div>
          </div>
        </div>
      </form>
    </Dialog>
  );
}
