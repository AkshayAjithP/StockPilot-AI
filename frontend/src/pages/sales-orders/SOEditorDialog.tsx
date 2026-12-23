import { Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { createSalesOrder, updateDraftSalesOrder } from "../../api/salesOrders";
import type { ManagedCompany } from "../../types/companies";
import type { Customer } from "../../types/customers";
import type { Product } from "../../types/products";
import type { DiscountType } from "../../types/purchaseOrders";
import type { SalesOrderDetail, SalesOrderLineInput } from "../../types/salesOrders";
import type { Warehouse } from "../../types/warehouses";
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
  };
}

interface SOEditorDialogProps {
  isOpen: boolean;
  onClose: () => void;
  onSaved: (so: SalesOrderDetail) => void;
  editingSO: SalesOrderDetail | null;
  isSuperAdmin: boolean;
  companies: ManagedCompany[];
  customers: Customer[];
  warehouses: Warehouse[];
  products: Product[];
  defaultCompanyId?: string;
}

export function SOEditorDialog({
  isOpen,
  onClose,
  onSaved,
  editingSO,
  isSuperAdmin,
  companies,
  customers,
  warehouses,
  products,
  defaultCompanyId = "",
}: SOEditorDialogProps) {
  const [companyId, setCompanyId] = useState(defaultCompanyId);
  const [customerId, setCustomerId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [orderDate, setOrderDate] = useState(todayDateOnly());
  const [requestedDeliveryDate, setRequestedDeliveryDate] = useState("");
  const [currencyCode, setCurrencyCode] = useState("INR");
  const [customerReference, setCustomerReference] = useState("");
  const [notes, setNotes] = useState("");
  const [deliveryInstructions, setDeliveryInstructions] = useState("");
  const [lines, setLines] = useState<EditableLine[]>([emptyLine()]);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const inFlightRef = useRef(false);

  useEffect(() => {
    if (!isOpen) return;
    setError(null);
    if (editingSO) {
      setCompanyId(editingSO.company_id);
      setCustomerId(editingSO.customer.id);
      setWarehouseId(editingSO.warehouse.id);
      setOrderDate(editingSO.order_date);
      setRequestedDeliveryDate(editingSO.requested_delivery_date ?? "");
      setCurrencyCode(editingSO.currency_code);
      setCustomerReference(editingSO.customer_reference ?? "");
      setNotes(editingSO.notes ?? "");
      setDeliveryInstructions(editingSO.delivery_instructions ?? "");
      setLines(
        editingSO.lines.map((ln) => ({
          key: ln.id,
          product_id: ln.product.id,
          ordered_qty: ln.ordered_qty,
          unit_price: ln.unit_price,
          discount_type: ln.discount_type,
          discount_value: ln.discount_value,
          tax_percent: ln.tax_percent,
        }))
      );
    } else {
      setCompanyId(defaultCompanyId);
      setCustomerId("");
      setWarehouseId("");
      setOrderDate(todayDateOnly());
      setRequestedDeliveryDate("");
      setCurrencyCode("INR");
      setCustomerReference("");
      setNotes("");
      setDeliveryInstructions("");
      setLines([emptyLine()]);
    }
  }, [isOpen, editingSO, defaultCompanyId]);

  const activeCustomers = useMemo(
    () => customers.filter((c) => c.is_active && (!companyId || c.company_id === companyId)),
    [customers, companyId]
  );
  const activeWarehouses = useMemo(
    () => warehouses.filter((w) => w.is_active && (!companyId || w.company_id === companyId)),
    [warehouses, companyId]
  );
  const activeProducts = useMemo(
    () => products.filter((p) => p.is_active && (!companyId || p.company_id === companyId)),
    [products, companyId]
  );
  const productMap = useMemo(() => new Map(activeProducts.map((p) => [p.id, p])), [activeProducts]);

  const totals = useMemo(() => {
    let subtotal = 0, discount = 0, tax = 0, grand = 0;
    lines.forEach((ln) => {
      const p = previewLineAmounts(ln);
      subtotal += p.subtotal;
      discount += p.discount;
      tax += p.tax;
      grand += p.total;
    });
    return { subtotal, discount, tax, grand };
  }, [lines]);

  const updateLine = (key: string, patch: Partial<EditableLine>) =>
    setLines((prev) => prev.map((ln) => (ln.key === key ? { ...ln, ...patch } : ln)));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;
    setError(null);
    if (isSuperAdmin && !editingSO && !companyId) return setError("Please select a company.");
    if (!customerId) return setError("Please select a customer.");
    if (!warehouseId) return setError("Please select a fulfilment warehouse.");
    if (requestedDeliveryDate && requestedDeliveryDate < orderDate) {
      return setError("Requested delivery date cannot be earlier than order date.");
    }

    const linePayloads: SalesOrderLineInput[] = [];
    for (let i = 0; i < lines.length; i++) {
      const ln = lines[i];
      if (!ln.product_id) return setError(`Line ${i + 1}: please select a product.`);
      if (!(Number(ln.ordered_qty) > 0)) return setError(`Line ${i + 1}: quantity must be greater than zero.`);
      if (!(Number(ln.unit_price) >= 0)) return setError(`Line ${i + 1}: unit price cannot be negative.`);
      linePayloads.push({
        product_id: ln.product_id,
        ordered_qty: ln.ordered_qty.trim(),
        unit_price: ln.unit_price.trim(),
        discount_type: ln.discount_type,
        discount_value: ln.discount_type === "NONE" ? "0" : (ln.discount_value || "0").trim(),
        tax_percent: (ln.tax_percent || "0").trim(),
      });
    }

    inFlightRef.current = true;
    setIsSaving(true);
    try {
      const saved = editingSO
        ? await updateDraftSalesOrder(editingSO.id, {
            customer_id: customerId,
            warehouse_id: warehouseId,
            order_date: orderDate,
            requested_delivery_date: requestedDeliveryDate || null,
            currency_code: currencyCode.trim().toUpperCase(),
            customer_reference: customerReference.trim() || null,
            notes: notes.trim() || null,
            delivery_instructions: deliveryInstructions.trim() || null,
            lines: linePayloads,
          })
        : await createSalesOrder({
            company_id: isSuperAdmin ? companyId : undefined,
            customer_id: customerId,
            warehouse_id: warehouseId,
            order_date: orderDate,
            requested_delivery_date: requestedDeliveryDate || null,
            currency_code: currencyCode.trim().toUpperCase(),
            customer_reference: customerReference.trim() || null,
            notes: notes.trim() || null,
            delivery_instructions: deliveryInstructions.trim() || null,
            lines: linePayloads,
          });
      onSaved(saved);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save sales order.");
    } finally {
      inFlightRef.current = false;
      setIsSaving(false);
    }
  };

  const formId = "sp-so-editor-form";

  return (
    <Dialog
      open={isOpen}
      onClose={onClose}
      title={editingSO ? `Edit Draft ${editingSO.so_number}` : "Create Sales Order"}
      description="Draft and Submitted orders do not reserve stock until approved."
      size="xl"
      footer={
        <>
          <Button type="button" variant="secondary" onClick={onClose} disabled={isSaving}>
            Cancel
          </Button>
          <Button type="submit" form={formId} isLoading={isSaving}>
            {editingSO ? "Save Draft Changes" : "Create Draft SO"}
          </Button>
        </>
      }
    >
      <form id={formId} onSubmit={handleSubmit} className="sp-inventory-stack sp-po-editor sp-so-editor">
        {error && <Alert variant="danger">{error}</Alert>}

        <div className="sp-po-header-grid">
          {isSuperAdmin && !editingSO && (
            <FormField label="Company" required>
              <Select
                value={companyId}
                onChange={(e) => {
                  setCompanyId(e.target.value);
                  setCustomerId("");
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
          <FormField label="Customer" required>
            <SearchableSelect
              options={activeCustomers.map((c) => ({ value: c.id, label: c.name, sublabel: c.code }))}
              value={customerId}
              onChange={setCustomerId}
              placeholder="Select customer..."
            />
          </FormField>
          <FormField label="Fulfilment Warehouse" required>
            <SearchableSelect
              options={activeWarehouses.map((w) => ({ value: w.id, label: w.name, sublabel: w.code }))}
              value={warehouseId}
              onChange={setWarehouseId}
              placeholder="Select warehouse..."
            />
          </FormField>
          <FormField label="Order Date" required>
            <Input type="date" value={orderDate} onChange={(e) => setOrderDate(e.target.value)} required />
          </FormField>
          <FormField label="Requested Delivery Date">
            <Input type="date" value={requestedDeliveryDate} onChange={(e) => setRequestedDeliveryDate(e.target.value)} />
          </FormField>
          <FormField label="Currency" required>
            <Input maxLength={3} value={currencyCode} onChange={(e) => setCurrencyCode(e.target.value.toUpperCase())} required />
          </FormField>
          <FormField label="Customer Reference">
            <Input value={customerReference} onChange={(e) => setCustomerReference(e.target.value)} placeholder="PO / ref #" />
          </FormField>
        </div>

        <div className="sp-po-lines-card">
          <div className="sp-po-lines-header">
            <span className="sp-po-lines-title">Order Lines ({lines.length})</span>
            <Button type="button" variant="secondary" size="sm" onClick={() => setLines((p) => [...p, emptyLine()])}>
              <Plus size={14} /> Add Line
            </Button>
          </div>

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
                {lines.map((ln) => {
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
                        <span className="sp-po-uom-pill">{prod?.unit_of_measure ?? "—"}</span>
                      </td>
                      <td className="sp-po-col-qty">
                        <Input type="number" step="0.0001" min="0.0001" value={ln.ordered_qty} onChange={(e) => updateLine(ln.key, { ordered_qty: e.target.value })} />
                      </td>
                      <td className="sp-po-col-price">
                        <Input type="number" step="0.01" min="0" value={ln.unit_price} onChange={(e) => updateLine(ln.key, { unit_price: e.target.value })} />
                      </td>
                      <td className="sp-po-col-disctype">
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
                      </td>
                      <td className="sp-po-col-discval">
                        <Input type="number" step="0.01" min="0" disabled={ln.discount_type === "NONE"} value={ln.discount_value} onChange={(e) => updateLine(ln.key, { discount_value: e.target.value })} />
                      </td>
                      <td className="sp-po-col-tax">
                        <Input type="number" step="0.01" min="0" max="100" value={ln.tax_percent} onChange={(e) => updateLine(ln.key, { tax_percent: e.target.value })} />
                      </td>
                      <td className="sp-po-col-total sp-num-cell">{formatMoney(preview.total, currencyCode)}</td>
                      <td className="sp-po-col-action">
                        {lines.length > 1 && (
                          <Button type="button" variant="ghost" size="sm" aria-label="Remove line" onClick={() => setLines((p) => p.filter((x) => x.key !== ln.key))}>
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
                      <Button type="button" variant="ghost" size="sm" onClick={() => setLines((p) => p.filter((x) => x.key !== ln.key))}>
                        <Trash2 size={14} />
                      </Button>
                    )}
                  </div>
                  <FormField label="Product" required>
                    <SearchableSelect
                      options={activeProducts.map((p) => ({ value: p.id, label: p.name, sublabel: `${p.sku} · ${p.unit_of_measure}` }))}
                      value={ln.product_id}
                      onChange={(val) => updateLine(ln.key, { product_id: val })}
                      placeholder="Select product..."
                    />
                  </FormField>
                  <div className="sp-po-line-card-grid">
                    <FormField label="Qty" required><Input type="number" step="0.0001" min="0.0001" value={ln.ordered_qty} onChange={(e) => updateLine(ln.key, { ordered_qty: e.target.value })} /></FormField>
                    <FormField label="Unit Price" required><Input type="number" step="0.01" min="0" value={ln.unit_price} onChange={(e) => updateLine(ln.key, { unit_price: e.target.value })} /></FormField>
                    <FormField label="Disc. Type">
                      <Select value={ln.discount_type} onChange={(e) => updateLine(ln.key, { discount_type: e.target.value as DiscountType })}>
                        <option value="NONE">None</option><option value="PERCENT">%</option><option value="AMOUNT">Amt</option>
                      </Select>
                    </FormField>
                    <FormField label="Disc. Val"><Input type="number" step="0.01" min="0" disabled={ln.discount_type === "NONE"} value={ln.discount_value} onChange={(e) => updateLine(ln.key, { discount_value: e.target.value })} /></FormField>
                    <FormField label="Tax %"><Input type="number" step="0.01" min="0" max="100" value={ln.tax_percent} onChange={(e) => updateLine(ln.key, { tax_percent: e.target.value })} /></FormField>
                  </div>
                  <div className="sp-po-line-card-total">
                    <span className="sp-muted">Line Total</span>
                    <strong className="sp-po-summary-value">{formatMoney(preview.total, currencyCode)}</strong>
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
          <FormField label="Delivery Instructions">
            <Textarea rows={3} value={deliveryInstructions} onChange={(e) => setDeliveryInstructions(e.target.value)} />
          </FormField>
          <div className="sp-po-summary-box">
            <div className="sp-po-summary-row"><span>Discount</span><span className="sp-po-summary-value">{formatMoney(totals.discount, currencyCode)}</span></div>
            <div className="sp-po-summary-row"><span>Subtotal</span><span className="sp-po-summary-value">{formatMoney(totals.subtotal, currencyCode)}</span></div>
            <div className="sp-po-summary-row"><span>Tax</span><span className="sp-po-summary-value">{formatMoney(totals.tax, currencyCode)}</span></div>
            <div className="sp-po-summary-row sp-po-summary-total"><span>Estimated Total</span><span className="sp-po-summary-value">{formatMoney(totals.grand, currencyCode)}</span></div>
          </div>
        </div>
      </form>
    </Dialog>
  );
}
