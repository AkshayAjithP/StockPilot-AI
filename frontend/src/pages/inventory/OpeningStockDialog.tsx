import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { ArrowRight } from "lucide-react";
import { ApiError } from "../../api/client";
import { createOpeningStock } from "../../api/inventory";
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
import type { ManagedCompany } from "../../types/companies";
import type { Product } from "../../types/products";
import type { Warehouse } from "../../types/warehouses";
import {
  formatQty,
  formatShortUom,
  generateIdempotencyKey,
  isPositiveDecimal,
  todayIsoDate,
} from "../../utils/inventoryFormat";

interface OpeningStockDialogProps {
  open: boolean;
  onClose: () => void;
  isSuperAdmin: boolean;
  companies: ManagedCompany[];
  warehouses: Warehouse[];
  products: Product[];
  defaultCompanyId?: string;
  onSuccess: (message: string) => void;
}

interface FormErrors {
  companyId?: string;
  warehouseId?: string;
  productId?: string;
  quantity?: string;
  transactionDate?: string;
}

export function OpeningStockDialog({
  open,
  onClose,
  isSuperAdmin,
  companies,
  warehouses,
  products,
  defaultCompanyId = "",
  onSuccess,
}: OpeningStockDialogProps) {
  const [step, setStep] = useState<"form" | "confirm">("form");
  const [companyId, setCompanyId] = useState(defaultCompanyId);
  const [warehouseId, setWarehouseId] = useState("");
  const [productId, setProductId] = useState("");
  const [quantity, setQuantity] = useState("");
  const [transactionDate, setTransactionDate] = useState(todayIsoDate());
  const [remarks, setRemarks] = useState("");

  const [errors, setErrors] = useState<FormErrors>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const idempotencyKeyRef = useRef<string | null>(null);
  const inFlightRef = useRef(false);

  useEffect(() => {
    if (!open) return;
    setStep("form");
    setCompanyId(defaultCompanyId && defaultCompanyId !== "all" ? defaultCompanyId : "");
    setWarehouseId("");
    setProductId("");
    setQuantity("");
    setTransactionDate(todayIsoDate());
    setRemarks("");
    setErrors({});
    setSubmitError(null);
    setIsSubmitting(false);
    idempotencyKeyRef.current = generateIdempotencyKey();
  }, [open, defaultCompanyId]);

  const activeWarehouses = useMemo(() => {
    return warehouses.filter((w) => {
      if (!w.is_active) return false;
      if (isSuperAdmin && companyId) return w.company_id === companyId;
      return true;
    });
  }, [warehouses, isSuperAdmin, companyId]);

  const activeProducts = useMemo(() => {
    return products.filter((p) => {
      if (!p.is_active) return false;
      if (isSuperAdmin && companyId) return p.company_id === companyId;
      return true;
    });
  }, [products, isSuperAdmin, companyId]);

  const productOptions = useMemo(
    () =>
      activeProducts.map((p) => ({
        value: p.id,
        label: `${p.name} (${p.sku})`,
        description: `${p.category?.name ?? "Uncategorized"} · ${p.unit_of_measure}`,
        keywords: `${p.sku} ${p.barcode ?? ""}`,
      })),
    [activeProducts]
  );

  const selectedWarehouse = activeWarehouses.find((w) => w.id === warehouseId) ?? null;
  const selectedProduct = activeProducts.find((p) => p.id === productId) ?? null;
  const shortUnit = formatShortUom(selectedProduct?.unit_of_measure);

  function validate(): boolean {
    const next: FormErrors = {};
    if (isSuperAdmin && !companyId) {
      next.companyId = "Select a company.";
    }
    if (!warehouseId) {
      next.warehouseId = "Select an active warehouse.";
    }
    if (!productId) {
      next.productId = "Select an active product.";
    }
    if (!quantity.trim()) {
      next.quantity = "Enter an opening quantity.";
    } else if (!isPositiveDecimal(quantity)) {
      next.quantity = "Quantity must be greater than 0 with up to 4 decimal places.";
    }
    if (!transactionDate) {
      next.transactionDate = "Select a transaction date.";
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  function handleReview(event: FormEvent) {
    event.preventDefault();
    setSubmitError(null);
    if (validate()) {
      setStep("confirm");
    }
  }

  async function handleConfirmSubmit() {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setIsSubmitting(true);
    setSubmitError(null);

    try {
      const key = idempotencyKeyRef.current ?? generateIdempotencyKey();
      idempotencyKeyRef.current = key;
      await createOpeningStock(
        {
          company_id: isSuperAdmin ? companyId : undefined,
          warehouse_id: warehouseId,
          product_id: productId,
          quantity: quantity.trim(),
          transaction_date: transactionDate,
          remarks: remarks.trim() || null,
        },
        key
      );
      idempotencyKeyRef.current = null;
      const msg = `Recorded opening stock of ${formatQty(quantity)} ${shortUnit} for ${selectedProduct?.sku ?? "product"} at ${selectedWarehouse?.code ?? "warehouse"}.`;
      onSuccess(msg);
      onClose();
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setSubmitError(err.message);
      } else {
        setSubmitError("Unable to record opening stock. Please try again.");
      }
    } finally {
      inFlightRef.current = false;
      setIsSubmitting(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={() => !isSubmitting && onClose()}
      title="Record Opening Stock"
      description={
        step === "form"
          ? "Initialize the starting on-hand balance for a product in a warehouse."
          : "Confirm the details below before posting to the immutable stock ledger."
      }
      footer={
        step === "form" ? (
          <>
            <Button variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button variant="primary" onClick={handleReview}>
              Review &amp; Confirm
            </Button>
          </>
        ) : (
          <>
            <Button
              variant="secondary"
              onClick={() => setStep("form")}
              disabled={isSubmitting}
            >
              Back
            </Button>
            <Button
              variant="primary"
              onClick={handleConfirmSubmit}
              isLoading={isSubmitting}
            >
              Post Opening Stock
            </Button>
          </>
        )
      }
    >
      <div className="sp-form-stack">
        {submitError && (
          <Alert variant="danger" onDismiss={() => setSubmitError(null)}>
            {submitError}
          </Alert>
        )}

        {step === "form" ? (
          <form onSubmit={handleReview} className="sp-form-stack" noValidate>
            <p className="sp-form-required-note">* Required fields</p>

            {isSuperAdmin && (
              <FormField
                label="Company"
                htmlFor="opening-company"
                required
                error={errors.companyId}
              >
                <Select
                  id="opening-company"
                  value={companyId}
                  onChange={(e) => {
                    setCompanyId(e.target.value);
                    setWarehouseId("");
                    setProductId("");
                  }}
                  hasError={Boolean(errors.companyId)}
                >
                  <option value="">Select a company</option>
                  {companies
                    .filter((c) => c.is_active)
                    .map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                </Select>
              </FormField>
            )}

            <div className="sp-form-grid">
              <FormField
                label="Warehouse"
                htmlFor="opening-warehouse"
                required
                error={errors.warehouseId}
              >
                <Select
                  id="opening-warehouse"
                  value={warehouseId}
                  onChange={(e) => setWarehouseId(e.target.value)}
                  disabled={isSuperAdmin && !companyId}
                  hasError={Boolean(errors.warehouseId)}
                >
                  <option value="">Select active warehouse</option>
                  {activeWarehouses.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.name} ({w.code})
                    </option>
                  ))}
                </Select>
              </FormField>

              <FormField
                label="Transaction Date"
                htmlFor="opening-date"
                required
                error={errors.transactionDate}
              >
                <Input
                  id="opening-date"
                  type="date"
                  value={transactionDate}
                  onChange={(e) => setTransactionDate(e.target.value)}
                  hasError={Boolean(errors.transactionDate)}
                />
              </FormField>
            </div>

            <FormField
              label="Product"
              htmlFor="opening-product"
              required
              error={errors.productId}
            >
              <SearchableSelect
                id="opening-product"
                placeholder={
                  isSuperAdmin && !companyId
                    ? "Select a company first"
                    : "Search active products…"
                }
                searchPlaceholder="Search by name, SKU, or barcode…"
                options={productOptions}
                value={productId}
                onChange={setProductId}
                disabled={isSuperAdmin && !companyId}
                hasError={Boolean(errors.productId)}
                emptyMessage="No active products found."
              />
            </FormField>

            <FormField
              label={
                selectedProduct
                  ? `Opening Quantity (${shortUnit})`
                  : "Opening Quantity"
              }
              htmlFor="opening-qty"
              required
              hint="Must be greater than 0 (up to 4 decimal places). One-time entry per warehouse-product pair."
              error={errors.quantity}
            >
              <Input
                id="opening-qty"
                type="text"
                inputMode="decimal"
                placeholder="e.g. 100 or 25.5"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                hasError={Boolean(errors.quantity)}
              />
            </FormField>

            <FormField
              label="Remarks"
              htmlFor="opening-remarks"
              optional
              hint="Reference count sheet or migration note."
            >
              <Textarea
                id="opening-remarks"
                rows={2}
                placeholder="Initial warehouse stock count…"
                value={remarks}
                onChange={(e) => setRemarks(e.target.value)}
              />
            </FormField>

            {selectedProduct && isPositiveDecimal(quantity) && (
              <div className="sp-preview-box">
                <div className="sp-preview-title">Preview (Estimated)</div>
                <div className="sp-preview-flow">
                  <span>0 {shortUnit}</span>
                  <ArrowRight size={14} aria-hidden="true" />
                  <span className="sp-qty-pos">
                    +{formatQty(quantity)} {shortUnit}
                  </span>
                  <ArrowRight size={14} aria-hidden="true" />
                  <strong>
                    {formatQty(quantity)} {shortUnit}
                  </strong>
                </div>
              </div>
            )}
          </form>
        ) : (
          <div className="sp-preview-box">
            <div className="sp-preview-title">Confirm Opening Stock Entry</div>
            <div className="sp-preview-row">
              <span>Warehouse</span>
              <strong>
                {selectedWarehouse?.name} ({selectedWarehouse?.code})
              </strong>
            </div>
            <div className="sp-preview-row">
              <span>Product</span>
              <strong>
                {selectedProduct?.name} ({selectedProduct?.sku})
              </strong>
            </div>
            <div className="sp-preview-row">
              <span>Opening Quantity</span>
              <strong className="sp-qty-pos">
                +{formatQty(quantity)} {shortUnit}
              </strong>
            </div>
            <div className="sp-preview-row">
              <span>Transaction Date</span>
              <span>{transactionDate}</span>
            </div>
            {remarks.trim() && (
              <div className="sp-preview-row">
                <span>Remarks</span>
                <span>{remarks.trim()}</span>
              </div>
            )}
            <div className="sp-inline-note" style={{ marginTop: "var(--space-1)" }}>
              Opening stock can only be recorded once per product-warehouse pair before any other movement. Future corrections use Stock Adjustment.
            </div>
          </div>
        )}
      </div>
    </Dialog>
  );
}
