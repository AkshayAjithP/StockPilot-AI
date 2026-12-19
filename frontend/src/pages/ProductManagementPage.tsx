import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Package,
  Pencil,
  Plus,
  Search,
  ShieldAlert,
  X,
} from "lucide-react";
import { listCategoriesRequest } from "../api/categories";
import { ApiError } from "../api/client";
import {
  createProductRequest,
  generateSkuRequest,
  listProductsRequest,
  updateProductRequest,
  updateProductStatusRequest,
} from "../api/products";
import { Button } from "../components/ui/Button";
import { Spinner } from "../components/ui/Spinner";
import { UnitSelector } from "../components/ui/UnitSelector";
import { CUSTOM_UNIT_VALUE, isStandardUnit } from "../config/units";
import { useAuth } from "../context/AuthContext";
import type { Category } from "../types/categories";
import type { Product } from "../types/products";

const SKU_PATTERN = /^[A-Z0-9][A-Z0-9_-]*$/;
const DEFAULT_UNIT = "Piece (pcs)";

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function ProductManagementPage() {
  const { user: currentUser } = useAuth();
  const isSuperAdmin = currentUser?.role === "superadmin";

  const [products, setProducts] = useState<Product[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingProductId, setPendingProductId] = useState<string | null>(null);

  // Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");

  // Create / Edit form state
  const [formMode, setFormMode] = useState<"closed" | "create" | "edit">("closed");
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);
  const [name, setName] = useState("");
  const [sku, setSku] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [unitSelection, setUnitSelection] = useState(DEFAULT_UNIT);
  const [customUnit, setCustomUnit] = useState("");
  const [barcode, setBarcode] = useState("");
  const [description, setDescription] = useState("");
  const [isGeneratingSku, setIsGeneratingSku] = useState(false);
  const [skuError, setSkuError] = useState<string | null>(null);
  const [formErrors, setFormErrors] = useState<{
    name?: string;
    sku?: string;
    categoryId?: string;
    unitOfMeasure?: string;
  }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const loadProducts = useCallback(async () => {
    setLoadError(null);
    const data = await listProductsRequest({
      search: searchQuery,
      category_id: categoryFilter,
      is_active: statusFilter,
    });
    setProducts(data);
  }, [searchQuery, categoryFilter, statusFilter]);

  useEffect(() => {
    if (!isSuperAdmin) {
      setIsLoading(false);
      return;
    }

    let active = true;
    listCategoriesRequest()
      .then((cats) => {
        if (!active) return;
        setCategories(cats);
      })
      .catch(() => {
        // Product fetch error banner covers connectivity issues
      });

    return () => {
      active = false;
    };
  }, [isSuperAdmin]);

  useEffect(() => {
    if (!isSuperAdmin) return;

    let active = true;
    setIsLoading(true);
    setLoadError(null);

    listProductsRequest({
      search: searchQuery,
      category_id: categoryFilter,
      is_active: statusFilter,
    })
      .then((data) => {
        if (!active) return;
        setProducts(data);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setLoadError(err.message);
        } else {
          setLoadError("Unable to load products. Please try again.");
        }
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [isSuperAdmin, searchQuery, categoryFilter, statusFilter]);

  const selectableCategories = useMemo(() => {
    const activeCats = categories.filter((c) => c.is_active);
    if (
      formMode === "edit" &&
      editingProduct &&
      !activeCats.some((c) => c.id === editingProduct.category_id)
    ) {
      return [
        {
          id: editingProduct.category.id,
          name: editingProduct.category.name,
          code: editingProduct.category.code,
          description: null,
          is_active: false,
          created_at: "",
          updated_at: "",
        },
        ...activeCats,
      ];
    }
    return activeCats;
  }, [categories, formMode, editingProduct]);

  if (!isSuperAdmin) {
    return (
      <div>
        <div className="sp-page-header">
          <h1 className="sp-page-title">Products</h1>
          <p className="sp-page-subtitle">Manage your company product catalog.</p>
        </div>

        <section className="sp-card sp-placeholder-card" role="alert">
          <div className="sp-placeholder-icon" aria-hidden="true">
            <ShieldAlert size={24} />
          </div>
          <h2 className="sp-placeholder-title">Super Admin access required</h2>
          <p className="sp-placeholder-desc">
            Only authenticated Super Admins can create, edit, or manage products.
          </p>
        </section>
      </div>
    );
  }

  function closeForm() {
    setFormMode("closed");
    setEditingProduct(null);
    setName("");
    setSku("");
    setCategoryId("");
    setUnitSelection(DEFAULT_UNIT);
    setCustomUnit("");
    setBarcode("");
    setDescription("");
    setSkuError(null);
    setFormErrors({});
    setFormError(null);
  }

  function openCreateForm() {
    setActionSuccess(null);
    setActionError(null);
    setEditingProduct(null);
    setName("");
    setSku("");
    const firstActive = categories.find((c) => c.is_active);
    setCategoryId(firstActive?.id ?? "");
    setUnitSelection(DEFAULT_UNIT);
    setCustomUnit("");
    setBarcode("");
    setDescription("");
    setSkuError(null);
    setFormErrors({});
    setFormError(null);
    setFormMode("create");
  }

  function openEditForm(product: Product) {
    setActionSuccess(null);
    setActionError(null);
    setEditingProduct(product);
    setName(product.name);
    setSku(product.sku);
    setCategoryId(product.category_id);
    if (isStandardUnit(product.unit_of_measure)) {
      setUnitSelection(product.unit_of_measure);
      setCustomUnit("");
    } else {
      // Preserve legacy/custom unit values exactly without overwriting them
      setUnitSelection(CUSTOM_UNIT_VALUE);
      setCustomUnit(product.unit_of_measure);
    }
    setBarcode(product.barcode ?? "");
    setDescription(product.description ?? "");
    setSkuError(null);
    setFormErrors({});
    setFormError(null);
    setFormMode("edit");
  }

  async function handleGenerateSku() {
    setSkuError(null);
    setFormError(null);
    setIsGeneratingSku(true);
    try {
      const response = await generateSkuRequest(categoryId || undefined);
      setSku(response.sku);
      if (formErrors.sku) {
        setFormErrors((prev) => ({ ...prev, sku: undefined }));
      }
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setSkuError(err.message);
      } else {
        setSkuError("Unable to generate SKU. Please try again.");
      }
    } finally {
      setIsGeneratingSku(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setActionSuccess(null);
    setActionError(null);

    const trimmedName = name.trim();
    const normalizedSku = sku.trim().toUpperCase();
    const resolvedUnit =
      unitSelection === CUSTOM_UNIT_VALUE ? customUnit.trim() : unitSelection;
    const errors: {
      name?: string;
      sku?: string;
      categoryId?: string;
      unitOfMeasure?: string;
    } = {};

    if (!trimmedName) {
      errors.name = "Product name is required.";
    }
    if (!normalizedSku) {
      errors.sku = "SKU / product code is required.";
    } else if (!SKU_PATTERN.test(normalizedSku)) {
      errors.sku = "Use only letters, numbers, hyphens, and underscores.";
    }
    if (!categoryId) {
      errors.categoryId = "Please select a category.";
    }
    if (!resolvedUnit) {
      errors.unitOfMeasure =
        unitSelection === CUSTOM_UNIT_VALUE
          ? "Enter a custom unit of measurement."
          : "Unit of measurement is required.";
    }

    setFormErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    const payload = {
      name: trimmedName,
      sku: normalizedSku,
      category_id: categoryId,
      unit_of_measure: resolvedUnit,
      barcode: barcode.trim() || null,
      description: description.trim() || null,
    };

    setIsSaving(true);
    try {
      if (formMode === "edit" && editingProduct) {
        const updated = await updateProductRequest(editingProduct.id, payload);
        await loadProducts();
        closeForm();
        setActionSuccess(`Updated product "${updated.name}".`);
      } else {
        const created = await createProductRequest(payload);
        await loadProducts();
        closeForm();
        setActionSuccess(`Created product "${created.name}" (${created.sku}).`);
      }
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setFormError(err.message);
      } else {
        setFormError("Unable to save product. Please try again.");
      }
    } finally {
      setIsSaving(false);
    }
  }

  async function handleToggleStatus(product: Product) {
    setActionError(null);
    setActionSuccess(null);
    setPendingProductId(product.id);
    const nextActive = !product.is_active;

    try {
      const updated = await updateProductStatusRequest(product.id, nextActive);
      await loadProducts();
      setActionSuccess(
        `Product "${updated.name}" has been ${updated.is_active ? "activated" : "deactivated"}.`
      );
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setActionError(err.message);
      } else {
        setActionError("Unable to update product status. Please try again.");
      }
    } finally {
      setPendingProductId(null);
    }
  }

  const hasActiveFilters =
    Boolean(searchQuery.trim()) || categoryFilter !== "all" || statusFilter !== "all";

  return (
    <div>
      <div className="sp-page-header sp-page-header-row">
        <div>
          <h1 className="sp-page-title">Products</h1>
          <p className="sp-page-subtitle">
            Manage the company-wide product catalog shared across all warehouses.
          </p>
        </div>

        <Button
          type="button"
          variant={formMode !== "closed" ? "secondary" : "primary"}
          onClick={() => (formMode !== "closed" ? closeForm() : openCreateForm())}
        >
          {formMode !== "closed" ? (
            <>
              <X size={16} aria-hidden="true" /> Cancel
            </>
          ) : (
            <>
              <Plus size={16} aria-hidden="true" /> Add Product
            </>
          )}
        </Button>
      </div>

      <div className="sp-settings-stack">
        {actionSuccess && (
          <div className="sp-alert sp-alert-success" role="status">
            <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
            <span>{actionSuccess}</span>
          </div>
        )}

        {actionError && (
          <div className="sp-alert sp-alert-danger" role="alert">
            <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
            <span>{actionError}</span>
          </div>
        )}

        {formMode !== "closed" && (
          <section className="sp-card" aria-labelledby="product-form-heading">
            <div className="sp-settings-card-header">
              <div className="sp-settings-icon" aria-hidden="true">
                <Package size={18} />
              </div>
              <div>
                <h2 id="product-form-heading" className="sp-settings-card-title">
                  {formMode === "edit" ? "Edit Product" : "Create New Product"}
                </h2>
                <p className="sp-settings-card-desc">
                  {formMode === "edit"
                    ? "Update product details, SKU, category, unit of measurement, barcode, or description."
                    : "Register a catalog product. SKU and optional barcode must be unique within your company."}
                </p>
              </div>
            </div>

            <form className="sp-login-form sp-create-user-form" onSubmit={handleSubmit} noValidate>
              {formError && (
                <div className="sp-alert sp-alert-danger" role="alert">
                  <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                  <span>{formError}</span>
                </div>
              )}

              <div className="sp-form-grid">
                <div className="sp-field">
                  <label htmlFor="product-name" className="sp-label">
                    Product name
                  </label>
                  <input
                    id="product-name"
                    name="name"
                    type="text"
                    value={name}
                    onChange={(e) => {
                      setName(e.target.value);
                      if (formErrors.name) setFormErrors((prev) => ({ ...prev, name: undefined }));
                    }}
                    placeholder="Industrial Barcode Scanner"
                    className={`sp-input ${formErrors.name ? "sp-input-error" : ""}`}
                    disabled={isSaving}
                  />
                  {formErrors.name && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.name}
                    </span>
                  )}
                </div>

                <div className="sp-field">
                  <label htmlFor="product-sku" className="sp-label">
                    SKU / Product code
                  </label>
                  <div className="sp-sku-row">
                    <input
                      id="product-sku"
                      name="sku"
                      type="text"
                      value={sku}
                      onChange={(e) => {
                        setSku(e.target.value);
                        if (formErrors.sku) setFormErrors((prev) => ({ ...prev, sku: undefined }));
                        if (skuError) setSkuError(null);
                      }}
                      placeholder="SP-CAT-XXXXXX"
                      className={`sp-input ${formErrors.sku || skuError ? "sp-input-error" : ""}`}
                      disabled={isSaving || isGeneratingSku}
                    />
                    <Button
                      type="button"
                      variant="secondary"
                      className="sp-sku-btn"
                      onClick={handleGenerateSku}
                      isLoading={isGeneratingSku}
                      disabled={isSaving}
                    >
                      Generate SKU
                    </Button>
                  </div>
                  {formErrors.sku && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.sku}
                    </span>
                  )}
                  {skuError && !formErrors.sku && (
                    <span className="sp-field-error" role="alert">
                      {skuError}
                    </span>
                  )}
                </div>

                <div className="sp-field">
                  <label htmlFor="product-category" className="sp-label">
                    Category
                  </label>
                  <select
                    id="product-category"
                    name="category_id"
                    value={categoryId}
                    onChange={(e) => {
                      setCategoryId(e.target.value);
                      if (formErrors.categoryId) {
                        setFormErrors((prev) => ({ ...prev, categoryId: undefined }));
                      }
                    }}
                    className={`sp-input ${formErrors.categoryId ? "sp-input-error" : ""}`}
                    disabled={isSaving}
                  >
                    <option value="">Select a category</option>
                    {selectableCategories.map((cat) => (
                      <option key={cat.id} value={cat.id}>
                        {cat.name}
                        {!cat.is_active ? " (Inactive)" : ""}
                      </option>
                    ))}
                  </select>
                  {formErrors.categoryId && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.categoryId}
                    </span>
                  )}
                </div>

                <div className="sp-field">
                  <label htmlFor="product-unit" className="sp-label">
                    Unit of measurement
                  </label>
                  <UnitSelector
                    id="product-unit"
                    value={unitSelection}
                    customValue={customUnit}
                    onChange={(nextSelection) => {
                      setUnitSelection(nextSelection);
                      if (formErrors.unitOfMeasure) {
                        setFormErrors((prev) => ({ ...prev, unitOfMeasure: undefined }));
                      }
                    }}
                    onCustomChange={(nextCustom) => {
                      setCustomUnit(nextCustom);
                      if (formErrors.unitOfMeasure) {
                        setFormErrors((prev) => ({ ...prev, unitOfMeasure: undefined }));
                      }
                    }}
                    hasError={Boolean(formErrors.unitOfMeasure)}
                    disabled={isSaving}
                  />
                  {formErrors.unitOfMeasure && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.unitOfMeasure}
                    </span>
                  )}
                </div>

                <div className="sp-field">
                  <label htmlFor="product-barcode" className="sp-label">
                    Barcode <span style={{ color: "var(--color-text-muted)", fontWeight: 400 }}>(optional)</span>
                  </label>
                  <input
                    id="product-barcode"
                    name="barcode"
                    type="text"
                    value={barcode}
                    onChange={(e) => setBarcode(e.target.value)}
                    placeholder="0123456789012"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>
              </div>

              <div className="sp-field">
                <label htmlFor="product-description" className="sp-label">
                  Description <span style={{ color: "var(--color-text-muted)", fontWeight: 400 }}>(optional)</span>
                </label>
                <textarea
                  id="product-description"
                  name="description"
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Optional specifications or handling notes"
                  className="sp-input sp-textarea"
                  disabled={isSaving}
                />
              </div>

              <div className="sp-settings-actions sp-actions-row">
                <Button type="submit" isLoading={isSaving}>
                  {isSaving
                    ? "Saving…"
                    : formMode === "edit"
                      ? "Save changes"
                      : "Create product"}
                </Button>
                <Button type="button" variant="secondary" onClick={closeForm} disabled={isSaving}>
                  Cancel
                </Button>
              </div>
            </form>
          </section>
        )}

        {/* Search and filter toolbar */}
        <section className="sp-card sp-filter-bar" aria-label="Filter products">
          <div className="sp-search-wrap">
            <Search size={16} className="sp-search-icon" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search products"
              placeholder="Search by name, SKU, or barcode…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="sp-input sp-search-input"
            />
          </div>

          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="sp-input sp-filter-select"
          >
            <option value="all">All Categories</option>
            {categories.map((cat) => (
              <option key={cat.id} value={cat.id}>
                {cat.name}
                {!cat.is_active ? " (Inactive)" : ""}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) =>
              setStatusFilter(e.target.value as "all" | "active" | "inactive")
            }
            className="sp-input sp-filter-select"
          >
            <option value="all">All Statuses</option>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
        </section>

        <section className="sp-card sp-table-card" aria-label="Company products">
          {isLoading ? (
            <div className="sp-table-state" role="status">
              <Spinner size={20} />
              <span>Loading products…</span>
            </div>
          ) : loadError ? (
            <div className="sp-table-state">
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{loadError}</span>
              </div>
            </div>
          ) : products.length === 0 ? (
            <div className="sp-table-state">
              <span>
                {hasActiveFilters
                  ? "No products match your search or filters."
                  : "No products yet. Click \"Add Product\" to add your first catalog item."}
              </span>
            </div>
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table">
                <thead>
                  <tr>
                    <th>Product</th>
                    <th>SKU</th>
                    <th>Category</th>
                    <th>Unit</th>
                    <th>Barcode</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th style={{ textAlign: "right" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {products.map((product) => {
                    const isBusy = pendingProductId === product.id;
                    return (
                      <tr key={product.id}>
                        <td>
                          <div className="sp-table-primary">{product.name}</div>
                          {product.description && (
                            <div className="sp-table-subtext" title={product.description}>
                              {product.description}
                            </div>
                          )}
                        </td>
                        <td>
                          <span className="sp-badge sp-badge-neutral">{product.sku}</span>
                        </td>
                        <td className="sp-table-secondary">
                          {product.category.name}
                          {!product.category.is_active && (
                            <span className="sp-self-tag" style={{ marginLeft: 6 }}>
                              Inactive
                            </span>
                          )}
                        </td>
                        <td className="sp-table-secondary">{product.unit_of_measure}</td>
                        <td className="sp-table-secondary">{product.barcode ?? "—"}</td>
                        <td>
                          <span
                            className={`sp-badge ${
                              product.is_active ? "sp-badge-success" : "sp-badge-danger"
                            }`}
                          >
                            {product.is_active ? "Active" : "Inactive"}
                          </span>
                        </td>
                        <td className="sp-table-secondary">{formatDate(product.created_at)}</td>
                        <td style={{ textAlign: "right" }}>
                          <div className="sp-table-actions">
                            <Button
                              type="button"
                              variant="secondary"
                              className="sp-btn-sm"
                              onClick={() => openEditForm(product)}
                              disabled={isBusy}
                            >
                              <Pencil size={13} aria-hidden="true" /> Edit
                            </Button>
                            <Button
                              type="button"
                              variant="secondary"
                              className="sp-btn-sm"
                              onClick={() => handleToggleStatus(product)}
                              disabled={isBusy}
                            >
                              {isBusy
                                ? "Saving…"
                                : product.is_active
                                  ? "Deactivate"
                                  : "Activate"}
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
