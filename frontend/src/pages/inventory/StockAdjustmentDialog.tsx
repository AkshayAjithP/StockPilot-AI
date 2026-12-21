import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { ArrowRight } from "lucide-react";
import { ApiError } from "../../api/client";
import { createStockAdjustment, getInventoryDetail } from "../../api/inventory";
import {
  Alert,
  Button,
  Dialog,
  FormField,
  Input,
  RadioGroup,
  SearchableSelect,
  Select,
  Textarea,
} from "../../components/ui";
import type { ManagedCompany } from "../../types/companies";
import type {
  AdjustmentReasonCode,
  AdjustmentType,
  InventoryBalanceItem,
} from "../../types/inventory";
import type { Product } from "../../types/products";
import type { Warehouse } from "../../types/warehouses";
import {
  ADJUSTMENT_REASON_OPTIONS,
  formatQty,
  formatReasonCode,
  formatShortUom,
  generateIdempotencyKey,
  isPositiveDecimal,
  isQtyExceeding,
  previewAdjustedBalance,
  todayIsoDate,
} from "../../utils/inventoryFormat";

interface StockAdjustmentDialogProps {
  open: boolean;
  onClose: () => void;
  isSuperAdmin: boolean;
  companies: ManagedCompany[];
  warehouses: Warehouse[];
  products: Product[];
  defaultCompanyId?: string;
  initialItem?: InventoryBalanceItem | null;
  onSuccess: (message: string) => void;
}

interface FormErrors {
  companyId?: string;
  warehouseId?: string;
  productId?: string;
  quantity?: string;
  reasonCode?: string;
  transactionDate?: string;
}

export function StockAdjustmentDialog({
  open,
  onClose,
  isSuperAdmin,
  companies,
  warehouses,
  products,
  defaultCompanyId = "",
  initialItem = null,
  onSuccess,
}: StockAdjustmentDialogProps) {
  const [step, setStep] = useState<"form" | "confirm">("form");
  const [companyId, setCompanyId] = useState(defaultCompanyId);
  const [warehouseId, setWarehouseId] = useState("");
  const [productId, setProductId] = useState("");
  const [adjustmentType, setAdjustmentType] = useState<AdjustmentType>("INCREASE");
  const [quantity, setQuantity] = useState("");
  const [reasonCode, setReasonCode] = useState<AdjustmentReasonCode>("CYCLE_COUNT");
  const [transactionDate, setTransactionDate] = useState(todayIsoDate());
  const [remarks, setRemarks] = useState("");

  const [currentBalance, setCurrentBalance] = useState<{
    onHand: string;
    reserved: string;
    available: string;
  } | null>(null);
  const [isLoadingBalance, setIsLoadingBalance] = useState(false);

  const [errors, setErrors] = useState<FormErrors>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const idempotencyKeyRef = useRef<string | null>(null);
  const inFlightRef = useRef(false);

  useEffect(() => {
    if (!open) return;
    setStep("form");
    setCompanyId(
      initialItem?.company_id ??
        (defaultCompanyId && defaultCompanyId !== "all" ? defaultCompanyId : "")
    );
    setWarehouseId(initialItem?.warehouse_id ?? "");
    setProductId(initialItem?.product_id ?? "");
    setAdjustmentType("INCREASE");
    setQuantity("");
    setReasonCode("CYCLE_COUNT");
    setTransactionDate(todayIsoDate());
    setRemarks("");
    setErrors({});
    setSubmitError(null);
    setIsSubmitting(false);
    setCurrentBalance(
      initialItem
        ? {
            onHand: initialItem.on_hand_qty,
            reserved: initialItem.reserved_qty,
            available: initialItem.available_qty,
          }
        : null
    );
    idempotencyKeyRef.current = generateIdempotencyKey();
  }, [open, initialItem, defaultCompanyId]);

  useEffect(() => {
    if (!open || !warehouseId || !productId) {
      if (!initialItem) setCurrentBalance(null);
      return;
    }

    let active = true;
    setIsLoadingBalance(true);
    getInventoryDetail(warehouseId, productId)
      .then((detail) => {
        if (!active) return;
        setCurrentBalance({
          onHand: detail.on_hand_qty,
          reserved: detail.reserved_qty,
          available: detail.available_qty,
        });
      })
      .catch(() => {
        if (!active) return;
        // New balance pair may not exist yet — treat as 0 preview
        setCurrentBalance({ onHand: "0", reserved: "0", available: "0" });
      })
      .finally(() => {
        if (active) setIsLoadingBalance(false);
      });

    return () => {
      active = false;
    };
  }, [open, warehouseId, productId, initialItem]);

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

  const selectedWarehouse =
    activeWarehouses.find((w) => w.id === warehouseId) ??
    (initialItem && initialItem.warehouse_id === warehouseId
      ? {
          id: initialItem.warehouse.id,
          name: initialItem.warehouse.name,
          code: initialItem.warehouse.code,
        }
      : null);
  const selectedProduct =
    activeProducts.find((p) => p.id === productId) ??
    (initialItem && initialItem.product_id === productId
      ? {
          id: initialItem.product.id,
          name: initialItem.product.name,
          sku: initialItem.product.sku,
          unit_of_measure: initialItem.product.unit_of_measure,
        }
      : null);
  const shortUnit = formatShortUom(selectedProduct?.unit_of_measure);

  const preview = useMemo(() => {
    if (!currentBalance || !isPositiveDecimal(quantity)) return null;
    return previewAdjustedBalance(currentBalance.onHand, quantity, adjustmentType);
  }, [currentBalance, quantity, adjustmentType]);

  const availablePreview = useMemo(() => {
    if (!currentBalance || !isPositiveDecimal(quantity)) return null;
    return previewAdjustedBalance(currentBalance.available, quantity, adjustmentType);
  }, [currentBalance, quantity, adjustmentType]);

  const exceedsAvailable =
    adjustmentType === "DECREASE" &&
    currentBalance !== null &&
    isPositiveDecimal(quantity) &&
    isQtyExceeding(quantity, currentBalance.available);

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
      next.quantity = "Enter an adjustment quantity.";
    } else if (!isPositiveDecimal(quantity)) {
      next.quantity = "Quantity must be greater than 0 with up to 4 decimal places.";
    } else if (exceedsAvailable) {
      next.quantity = `Decrease exceeds available stock (${formatQty(currentBalance?.available)} ${shortUnit}).`;
    }
    if (!reasonCode) {
      next.reasonCode = "Select a reason code.";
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
      await createStockAdjustment(
        {
          company_id: isSuperAdmin ? companyId : undefined,
          warehouse_id: warehouseId,
          product_id: productId,
          adjustment_type: adjustmentType,
          quantity: quantity.trim(),
          reason_code: reasonCode,
          transaction_date: transactionDate,
          remarks: remarks.trim() || null,
        },
        key
      );
      idempotencyKeyRef.current = null;
      const sign = adjustmentType === "INCREASE" ? "+" : "−";
      const msg = `Posted stock adjustment (${sign}${formatQty(quantity)} ${shortUnit}) for ${selectedProduct?.sku ?? "product"} at ${selectedWarehouse?.code ?? "warehouse"}.`;
      onSuccess(msg);
      onClose();
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setSubmitError(err.message);
      } else {
        setSubmitError("Unable to post stock adjustment. Please try again.");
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
      title="Post Stock Adjustment"
      description={
        step === "form"
          ? "Correct an inventory balance due to cycle count, damage, expiry, loss, or surplus."
          : "Review and confirm before posting this immutable adjustment to the stock ledger."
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
              variant={adjustmentType === "DECREASE" ? "danger" : "primary"}
              onClick={handleConfirmSubmit}
              isLoading={isSubmitting}
            >
              Confirm Adjustment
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

            {isSuperAdmin && !initialItem && (
              <FormField
                label="Company"
                htmlFor="adj-company"
                required
                error={errors.companyId}
              >
                <Select
                  id="adj-company"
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
                htmlFor="adj-warehouse"
                required
                error={errors.warehouseId}
              >
                <Select
                  id="adj-warehouse"
                  value={warehouseId}
                  onChange={(e) => setWarehouseId(e.target.value)}
                  disabled={Boolean(initialItem) || (isSuperAdmin && !companyId)}
                  hasError={Boolean(errors.warehouseId)}
                >
                  <option value="">Select active warehouse</option>
                  {activeWarehouses.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.name} ({w.code})
                    </option>
                  ))}
                  {initialItem &&
                    !activeWarehouses.some((w) => w.id === initialItem.warehouse_id) && (
                      <option value={initialItem.warehouse_id}>
                        {initialItem.warehouse.name} ({initialItem.warehouse.code})
                      </option>
                    )}
                </Select>
              </FormField>

              <FormField
                label="Transaction Date"
                htmlFor="adj-date"
                required
                error={errors.transactionDate}
              >
                <Input
                  id="adj-date"
                  type="date"
                  value={transactionDate}
                  onChange={(e) => setTransactionDate(e.target.value)}
                  hasError={Boolean(errors.transactionDate)}
                />
              </FormField>
            </div>

            <FormField
              label="Product"
              htmlFor="adj-product"
              required
              error={errors.productId}
            >
              {initialItem ? (
                <Input
                  id="adj-product"
                  value={`${initialItem.product.name} (${initialItem.product.sku})`}
                  disabled
                />
              ) : (
                <SearchableSelect
                  id="adj-product"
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
              )}
            </FormField>

            <FormField label="Adjustment Direction" required>
              <RadioGroup
                name="adjustment_type"
                value={adjustmentType}
                onChange={(val) => setAdjustmentType(val as AdjustmentType)}
                options={[
                  {
                    value: "INCREASE",
                    label: "Increase (+)",
                    description: "Add stock (surplus, found, count up)",
                  },
                  {
                    value: "DECREASE",
                    label: "Decrease (−)",
                    description: "Deduct stock (damage, expiry, loss)",
                  },
                ]}
              />
            </FormField>

            <div className="sp-form-grid">
              <FormField
                label={selectedProduct ? `Quantity (${shortUnit})` : "Quantity"}
                htmlFor="adj-qty"
                required
                hint="Positive amount (up to 4 decimal places)."
                error={errors.quantity}
              >
                <Input
                  id="adj-qty"
                  type="text"
                  inputMode="decimal"
                  placeholder="e.g. 5 or 2.5"
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  hasError={Boolean(errors.quantity) || exceedsAvailable}
                />
              </FormField>

              <FormField
                label="Reason Code"
                htmlFor="adj-reason"
                required
                error={errors.reasonCode}
              >
                <Select
                  id="adj-reason"
                  value={reasonCode}
                  onChange={(e) =>
                    setReasonCode(e.target.value as AdjustmentReasonCode)
                  }
                  hasError={Boolean(errors.reasonCode)}
                >
                  {ADJUSTMENT_REASON_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </Select>
              </FormField>
            </div>

            <FormField
              label="Remarks"
              htmlFor="adj-remarks"
              optional
              hint="Include count sheet ID, incident note, or justification."
            >
              <Textarea
                id="adj-remarks"
                rows={2}
                placeholder="Reason details for audit trail…"
                value={remarks}
                onChange={(e) => setRemarks(e.target.value)}
              />
            </FormField>

            {(currentBalance || isLoadingBalance) && (
              <div className="sp-preview-box">
                <div className="sp-preview-title">Balance Preview (Estimated)</div>
                {isLoadingBalance ? (
                  <div className="sp-inline-note">Loading current balance…</div>
                ) : currentBalance ? (
                  <>
                    <div className="sp-preview-row">
                      <span>Current On-Hand / Available</span>
                      <span className="sp-num-cell">
                        {formatQty(currentBalance.onHand)} /{" "}
                        {formatQty(currentBalance.available)} {shortUnit}
                      </span>
                    </div>
                    {preview?.result !== null && preview?.result !== undefined && (
                      <div className="sp-preview-flow" style={{ marginTop: "var(--space-1)" }}>
                        <span>
                          {formatQty(currentBalance.onHand)} {shortUnit}
                        </span>
                        <ArrowRight size={14} aria-hidden="true" />
                        <span
                          className={
                            adjustmentType === "INCREASE" ? "sp-qty-pos" : "sp-qty-neg"
                          }
                        >
                          {adjustmentType === "INCREASE" ? "+" : "−"}
                          {formatQty(quantity)} {shortUnit}
                        </span>
                        <ArrowRight size={14} aria-hidden="true" />
                        <strong className={preview.isNegative ? "sp-qty-neg" : ""}>
                          {formatQty(preview.result)} {shortUnit}
                        </strong>
                      </div>
                    )}
                    {availablePreview?.isNegative && (
                      <Alert variant="danger">
                        This decrease exceeds available stock (
                        {formatQty(currentBalance.available)} {shortUnit}). Backend
                        strictly rejects negative available stock.
                      </Alert>
                    )}
                  </>
                ) : null}
              </div>
            )}
          </form>
        ) : (
          <div className="sp-preview-box">
            <div className="sp-preview-title">Confirm Stock Adjustment</div>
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
              <span>Adjustment</span>
              <strong
                className={
                  adjustmentType === "INCREASE" ? "sp-qty-pos" : "sp-qty-neg"
                }
              >
                {adjustmentType === "INCREASE" ? "+" : "−"}
                {formatQty(quantity)} {shortUnit}
              </strong>
            </div>
            {preview?.result !== null && preview?.result !== undefined && currentBalance && (
              <div className="sp-preview-row">
                <span>Resulting On-Hand (Preview)</span>
                <span className="sp-num-cell">
                  {formatQty(currentBalance.onHand)} →{" "}
                  <strong>
                    {formatQty(preview.result)} {shortUnit}
                  </strong>
                </span>
              </div>
            )}
            <div className="sp-preview-row">
              <span>Reason</span>
              <span>{formatReasonCode(reasonCode)}</span>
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
          </div>
        )}
      </div>
    </Dialog>
  );
}
