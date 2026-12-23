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
import { listCompaniesRequest } from "../api/companies";
import {
  createProductRequest,
  generateSkuRequest,
  listProductsPaginatedRequest,
  updateProductRequest,
  updateProductStatusRequest,
} from "../api/products";
import { Button, EmptyState, Pagination, StatusBadge, TableSkeleton } from "../components/ui";
import { UnitSelector } from "../components/ui/UnitSelector";
import { ProductImageUploader } from "../components/products/ProductImageUploader";
import { CUSTOM_UNIT_VALUE, isStandardUnit } from "../config/units";
import { useAuth } from "../context/AuthContext";
import type { Category } from "../types/categories";
import type { ManagedCompany } from "../types/companies";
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
  const canManageMasterData =
    isSuperAdmin ||
    currentUser?.role === "company_admin" ||
    currentUser?.role === "warehouse_manager" ||
    currentUser?.role === "warehouse_staff";
  const canWrite = isSuperAdmin || currentUser?.role === "company_admin";

  const [products, setProducts] = useState<Product[]>([]);
  const [totalItems, setTotalItems] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [categories, setCategories] = useState<Category[]>([]);
  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingProductId, setPendingProductId] = useState<string | null>(null);

  // Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [companyFilter, setCompanyFilter] = useState("all");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");

  // Create / Edit form state
  const [formMode, setFormMode] = useState<"closed" | "create" | "edit">("closed");
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);
  const [companyId, setCompanyId] = useState("");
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
    companyId?: string;
    name?: string;
    sku?: string;
    categoryId?: string;
    unitOfMeasure?: string;
  }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const loadProducts = useCallback(async () => {
    setLoadError(null);
    const data = await listProductsPaginatedRequest({
      search: searchQuery,
      company_id: isSuperAdmin ? companyFilter : undefined,
      category_id: categoryFilter,
      is_active: statusFilter,
      page,
      page_size: pageSize,
    });
    const maxPage = Math.max(1, data.total_pages);
    if (page > maxPage) {
      setPage(maxPage);
      return;
    }
    setProducts(data.items);
    setTotalItems(data.total);
  }, [isSuperAdmin, searchQuery, companyFilter, categoryFilter, statusFilter, page, pageSize]);

  useEffect(() => {
    if (!isSuperAdmin) return;
    listCompaniesRequest()
      .then(setCompanies)
      .catch(() => {});
  }, [isSuperAdmin]);

  useEffect(() => {
    if (!canManageMasterData) {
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
  }, [canManageMasterData]);

  useEffect(() => {
    setPage(1);
  }, [searchQuery, companyFilter, categoryFilter, statusFilter]);

  useEffect(() => {
    if (!canManageMasterData) return;

    let active = true;
    setIsLoading(true);
    setLoadError(null);

    listProductsPaginatedRequest({
      search: searchQuery,
      company_id: isSuperAdmin ? companyFilter : undefined,
      category_id: categoryFilter,
      is_active: statusFilter,
      page,
      page_size: pageSize,
    })
      .then((data) => {
        if (!active) return;
        const maxPage = Math.max(1, data.total_pages);
        if (page > maxPage) {
          setPage(maxPage);
          return;
        }
        setProducts(data.items);
        setTotalItems(data.total);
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
  }, [canManageMasterData, isSuperAdmin, searchQuery, companyFilter, categoryFilter, statusFilter, page, pageSize]);

  const companyNameById = useMemo(
    () => new Map(companies.map((c) => [c.id, c.name])),
    [companies]
  );

  const activeCompanies = useMemo(
    () => companies.filter((c) => c.is_active),
    [companies]
  );

  const selectableCategories = useMemo(() => {
    const activeCats = categories.filter(
      (c) =>
        c.is_active &&
        (!isSuperAdmin || !companyId || !c.company_id || c.company_id === companyId)
    );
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
  }, [categories, formMode, editingProduct, isSuperAdmin, companyId]);

  if (!canManageMasterData) {
    return (
      <div className="sp-inventory-stack">
        <div className="sp-page-header">
          <h1 className="sp-page-title">Products</h1>
          <p className="sp-page-subtitle">Manage your company product catalog.</p>
        </div>

        <section className="sp-card-surface" role="alert">
          <EmptyState
            icon={<ShieldAlert size={22} />}
            title="Administrator access required"
            description="Only authenticated Super Admins or Company Admins can create, edit, or manage products."
          />
        </section>
      </div>
    );
  }

  function closeForm() {
    setFormMode("closed");
    setEditingProduct(null);
    setCompanyId("");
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
    const defaultCompanyId = isSuperAdmin
      ? companyFilter !== "all"
        ? companyFilter
        : (activeCompanies[0]?.id ?? "")
      : "";
    setCompanyId(defaultCompanyId);
    setName("");
    setSku("");
    const firstActive = categories.find(
      (c) =>
        c.is_active &&
        (!isSuperAdmin || !defaultCompanyId || !c.company_id || c.company_id === defaultCompanyId)
    );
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
    setCompanyId(product.company_id ?? "");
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
      const response = await generateSkuRequest(
        categoryId || undefined,
        isSuperAdmin ? companyId || undefined : undefined
      );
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
      companyId?: string;
      name?: string;
      sku?: string;
      categoryId?: string;
      unitOfMeasure?: string;
    } = {};

    if (isSuperAdmin && formMode === "create" && !companyId) {
      errors.companyId = "Company is required.";
    }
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
      ...(isSuperAdmin && formMode === "create" ? { company_id: companyId } : {}),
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
    <div className="sp-inventory-stack">
      <div className="sp-page-header sp-page-header-row">
        <div>
          <h1 className="sp-page-title sp-title-row">
            <span>Products</span>
            {!canWrite && <StatusBadge variant="neutral">Read-only</StatusBadge>}
          </h1>
          <p className="sp-page-subtitle">
            {canWrite
              ? "Manage the company-wide product catalog shared across all warehouses."
              : "View the company product catalog (read-only access)."}
          </p>
        </div>

        {canWrite && (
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
        )}
      </div>

      <div className="sp-inventory-stack">
        {actionSuccess && (
          <div className="sp-alert sp-alert-success" role="status">
            <CheckCircle2 size={18} className="sp-alert-icon" aria-hidden="true" />
            <span>{actionSuccess}</span>
          </div>
        )}

        {actionError && (
          <div className="sp-alert sp-alert-danger" role="alert">
            <AlertCircle size={18} className="sp-alert-icon" aria-hidden="true" />
            <span>{actionError}</span>
          </div>
        )}

        {canWrite && formMode !== "closed" && (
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

            <form className="sp-form-stack sp-record-form" onSubmit={handleSubmit} noValidate>
              {formError && (
                <div className="sp-alert sp-alert-danger" role="alert">
                  <AlertCircle size={18} className="sp-alert-icon" aria-hidden="true" />
                  <span>{formError}</span>
                </div>
              )}

              <div className="sp-form-section">
                <h3 className="sp-form-section-title">Catalogue details</h3>
                <div className="sp-form-grid">
                  {isSuperAdmin && (
                    <div className="sp-field">
                      <label htmlFor="product-company" className="sp-label">
                        Company <span className="sp-field-required">*</span>
                      </label>
                      <select
                        id="product-company"
                        value={companyId}
                        onChange={(e) => {
                          const nextCompId = e.target.value;
                          setCompanyId(nextCompId);
                          const firstCat = categories.find(
                            (c) =>
                              c.is_active &&
                              (!nextCompId || !c.company_id || c.company_id === nextCompId)
                          );
                          setCategoryId(firstCat?.id ?? "");
                          if (formErrors.companyId) {
                            setFormErrors((prev) => ({ ...prev, companyId: undefined }));
                          }
                        }}
                        className={`sp-input sp-select ${formErrors.companyId ? "sp-input-error" : ""}`}
                        disabled={isSaving || formMode === "edit"}
                      >
                        <option value="">Select company...</option>
                        {companies
                          .filter((c) => c.is_active || c.id === companyId)
                          .map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.name}
                            </option>
                          ))}
                      </select>
                      {formErrors.companyId && (
                        <span className="sp-field-error" role="alert">
                          {formErrors.companyId}
                        </span>
                      )}
                    </div>
                  )}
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
                  <div className="sp-field is-wide">
                    <label htmlFor="product-description" className="sp-label">
                      Description <span className="sp-field-optional">(optional)</span>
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
                </div>
              </div>

              <div className="sp-form-section">
                <h3 className="sp-form-section-title">Unit and barcode</h3>
                <div className="sp-form-grid">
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
                      Barcode <span className="sp-field-optional">(optional)</span>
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
                  {formMode === "edit" && editingProduct ? (
                    <div className="sp-field is-wide">
                      <label className="sp-label">Product Image</label>
                      <ProductImageUploader
                        productId={editingProduct.id}
                        hasImage={Boolean(
                          products.find((p) => p.id === editingProduct.id)?.has_image ??
                            editingProduct.has_image,
                        )}
                        canWrite={canWrite}
                        onChanged={() => {
                          void loadProducts();
                        }}
                      />
                    </div>
                  ) : null}
                </div>
              </div>

              <div className="sp-form-actions">
                <Button type="button" variant="secondary" onClick={closeForm} disabled={isSaving}>
                  Cancel
                </Button>
                <Button type="submit" isLoading={isSaving}>
                  {isSaving
                    ? "Saving…"
                    : formMode === "edit"
                      ? "Save changes"
                      : "Create product"}
                </Button>
              </div>
            </form>
          </section>
        )}

        <div className="sp-card sp-table-card sp-list-panel">
          <section className="sp-toolbar" aria-label="Filter products">
            <div className="sp-toolbar-filters">
              <div className="sp-toolbar-search">
                <Search size={16} className="sp-toolbar-search-icon" aria-hidden="true" />
                <input
                  type="search"
                  aria-label="Search products"
                  placeholder="Search by name, SKU, or barcode…"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="sp-input"
                />
              </div>

              {isSuperAdmin && (
                <select
                  aria-label="Filter by company"
                  value={companyFilter}
                  onChange={(e) => setCompanyFilter(e.target.value)}
                  className="sp-input sp-toolbar-select"
                >
                  <option value="all">All Companies</option>
                  {companies.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              )}

              <select
                aria-label="Filter by category"
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                className="sp-input sp-toolbar-select"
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
                className="sp-input sp-toolbar-select"
              >
                <option value="all">All Statuses</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>
            </div>
          </section>

          <section aria-label="Company products">
            {isLoading ? (
              <div role="status">
                <p className="sp-loading-note">Loading products…</p>
                <TableSkeleton />
              </div>
            ) : loadError ? (
              <div className="sp-list-note">
                <div className="sp-alert sp-alert-danger" role="alert">
                  <AlertCircle size={18} className="sp-alert-icon" aria-hidden="true" />
                  <span>{loadError}</span>
                </div>
              </div>
            ) : products.length === 0 ? (
              <EmptyState
                icon={<Package size={22} />}
                title={hasActiveFilters ? "No products match your search or filters." : "No products yet."}
                description={hasActiveFilters ? undefined : 'Click "Add Product" to add your first catalog item.'}
              />
            ) : (
              <>
                <div className="sp-table-wrap">
                  <table className="sp-table sp-ruled-list sp-doc-table sp-master-table" role="table">
                    <thead role="rowgroup">
                      <tr role="row">
                        <th role="columnheader">Product</th>
                        {isSuperAdmin && <th role="columnheader">Company</th>}
                        <th role="columnheader">SKU</th>
                        <th role="columnheader">Category</th>
                        <th role="columnheader">Unit</th>
                        <th role="columnheader">Barcode</th>
                        <th role="columnheader">Status</th>
                        <th role="columnheader">Created</th>
                        {canWrite && <th role="columnheader">Actions</th>}
                      </tr>
                    </thead>
                    <tbody role="rowgroup">
                      {products.map((product) => {
                        const isBusy = pendingProductId === product.id;
                        return (
                          <tr role="row" key={product.id}>
                            <td role="cell" className="sp-rec-lead">
                              <div className="flex items-center gap-2.5">
                                {product.has_image ? (
                                  <img
                                    src={`/api/v1/products/${product.id}/image`}
                                    alt={product.name}
                                    className="w-9 h-9 rounded object-cover border border-slate-200 shrink-0"
                                  />
                                ) : (
                                  <div
                                    className="w-9 h-9 rounded border border-slate-200 bg-slate-50 flex items-center justify-center shrink-0 text-slate-400"
                                    aria-hidden="true"
                                  >
                                    <Package size={15} />
                                  </div>
                                )}
                                <div>
                                  <strong>{product.name}</strong>
                                  {product.description && (
                                    <div className="sp-table-subtext" title={product.description}>
                                      {product.description}
                                    </div>
                                  )}
                                </div>
                              </div>
                            </td>
                            {isSuperAdmin && (
                              <td role="cell" className="sp-table-secondary is-wide" data-label="Company">
                                {(product.company_id && companyNameById.get(product.company_id)) ?? "—"}
                              </td>
                            )}
                            <td role="cell" className="sp-rec-code" data-label="SKU">
                              <span className="sp-mono-code">{product.sku}</span>
                            </td>
                            <td role="cell" className="sp-table-secondary" data-label="Category">
                              {product.category.name}
                              {!product.category.is_active && (
                                <span className="sp-self-tag">
                                  Inactive
                                </span>
                              )}
                            </td>
                            <td role="cell" className="sp-table-secondary" data-label="Unit">{product.unit_of_measure}</td>
                            <td role="cell" className="sp-table-secondary sp-rec-code" data-label="Barcode">{product.barcode ?? "—"}</td>
                            <td role="cell" className="sp-rec-mark">
                              <span
                                className={`sp-badge ${
                                  product.is_active ? "sp-badge-success" : "sp-badge-neutral"
                                }`}
                              >
                                {product.is_active ? "Active" : "Inactive"}
                              </span>
                            </td>
                            <td role="cell" className="sp-table-secondary sp-doc-date" data-label="Created">{formatDate(product.created_at)}</td>
                            {canWrite && (
                            <td role="cell" className="sp-doc-actions">
                              <div>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  className="sp-btn-sm"
                                  onClick={() => openEditForm(product)}
                                  disabled={isBusy}
                                >
                                  <Pencil size={13} aria-hidden="true" /> Edit
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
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
                            )}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <Pagination
                  page={page}
                  pageSize={pageSize}
                  totalItems={totalItems}
                  onPageChange={setPage}
                  onPageSizeChange={(next) => {
                    setPageSize(next);
                    setPage(1);
                  }}
                />
              </>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
