import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Pencil,
  Plus,
  ShieldAlert,
  Warehouse as WarehouseIcon,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import { listCompaniesRequest } from "../api/companies";
import {
  createWarehouseRequest,
  listWarehousesPaginatedRequest,
  updateWarehouseRequest,
  updateWarehouseStatusRequest,
} from "../api/warehouses";
import { AutocompleteInput, Button, EmptyState, Pagination, StatusBadge, TableSkeleton } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import type { ManagedCompany } from "../types/companies";
import type { Warehouse } from "../types/warehouses";
import { suggestNextCodes } from "../utils/codeSuggestions";

const CODE_PATTERN = /^[A-Z0-9][A-Z0-9_-]*$/;

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function WarehouseManagementPage() {
  const { user: currentUser } = useAuth();
  const isSuperAdmin = currentUser?.role === "superadmin";
  const canManageMasterData =
    isSuperAdmin ||
    currentUser?.role === "company_admin" ||
    currentUser?.role === "warehouse_manager" ||
    currentUser?.role === "warehouse_staff";
  const canWrite = isSuperAdmin || currentUser?.role === "company_admin";

  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [totalItems, setTotalItems] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [companyFilter, setCompanyFilter] = useState<string>("all");
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingWarehouseId, setPendingWarehouseId] = useState<string | null>(null);

  // Create / Edit form state
  const [formMode, setFormMode] = useState<"closed" | "create" | "edit">("closed");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [companyId, setCompanyId] = useState("");
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [address, setAddress] = useState("");
  const [description, setDescription] = useState("");
  const [formErrors, setFormErrors] = useState<{
    companyId?: string;
    name?: string;
    code?: string;
  }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    if (!isSuperAdmin) return;
    listCompaniesRequest()
      .then(setCompanies)
      .catch(() => {});
  }, [isSuperAdmin]);

  useEffect(() => {
    setPage(1);
  }, [companyFilter]);

  useEffect(() => {
    if (!canManageMasterData) {
      setIsLoading(false);
      return;
    }

    let active = true;
    setIsLoading(true);
    setLoadError(null);

    listWarehousesPaginatedRequest({
      company_id: isSuperAdmin ? companyFilter : undefined,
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
        setWarehouses(data.items);
        setTotalItems(data.total);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setLoadError(err.message);
        } else {
          setLoadError("Unable to load warehouses. Please try again.");
        }
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [canManageMasterData, isSuperAdmin, companyFilter, page, pageSize]);

  const companyNameById = useMemo(
    () => new Map(companies.map((c) => [c.id, c.name])),
    [companies]
  );

  const activeCompanies = useMemo(
    () => companies.filter((c) => c.is_active),
    [companies]
  );

  if (!canManageMasterData) {
    return (
      <div className="sp-inventory-stack">
        <div className="sp-page-header">
          <h1 className="sp-page-title">Warehouses</h1>
          <p className="sp-page-subtitle">Manage warehouse sites and locations.</p>
        </div>

        <section className="sp-card-surface" role="alert">
          <EmptyState
            icon={<ShieldAlert size={22} />}
            title="Administrator access required"
            description="Only authenticated Super Admins or Company Admins can create, edit, or manage warehouses."
          />
        </section>
      </div>
    );
  }

  function closeForm() {
    setFormMode("closed");
    setEditingId(null);
    setCompanyId("");
    setName("");
    setCode("");
    setAddress("");
    setDescription("");
    setFormErrors({});
    setFormError(null);
  }

  function openCreateForm() {
    setActionSuccess(null);
    setActionError(null);
    setEditingId(null);
    setCompanyId(
      isSuperAdmin
        ? companyFilter !== "all"
          ? companyFilter
          : (activeCompanies[0]?.id ?? "")
        : ""
    );
    setName("");
    setCode("");
    setAddress("");
    setDescription("");
    setFormErrors({});
    setFormError(null);
    setFormMode("create");
  }

  function openEditForm(warehouse: Warehouse) {
    setActionSuccess(null);
    setActionError(null);
    setEditingId(warehouse.id);
    setCompanyId(warehouse.company_id ?? "");
    setName(warehouse.name);
    setCode(warehouse.code);
    setAddress(warehouse.address ?? "");
    setDescription(warehouse.description ?? "");
    setFormErrors({});
    setFormError(null);
    setFormMode("edit");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setActionSuccess(null);
    setActionError(null);

    const trimmedName = name.trim();
    const normalizedCode = code.trim().toUpperCase();
    const errors: { companyId?: string; name?: string; code?: string } = {};

    if (isSuperAdmin && formMode === "create" && !companyId) {
      errors.companyId = "Company is required.";
    }
    if (!trimmedName) {
      errors.name = "Warehouse name is required.";
    }
    if (!normalizedCode) {
      errors.code = "Warehouse code is required.";
    } else if (!CODE_PATTERN.test(normalizedCode)) {
      errors.code = "Use only letters, numbers, hyphens, and underscores.";
    }

    setFormErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    const payload = {
      ...(isSuperAdmin && formMode === "create" ? { company_id: companyId } : {}),
      name: trimmedName,
      code: normalizedCode,
      address: address.trim() || null,
      description: description.trim() || null,
    };

    setIsSaving(true);
    try {
      if (formMode === "edit" && editingId) {
        const updated = await updateWarehouseRequest(editingId, payload);
        setWarehouses((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
        closeForm();
        setActionSuccess(`Updated warehouse "${updated.name}".`);
      } else {
        const created = await createWarehouseRequest(payload);
        setWarehouses((prev) => [created, ...prev]);
        closeForm();
        setActionSuccess(`Created warehouse "${created.name}" (${created.code}).`);
      }
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setFormError(err.message);
      } else {
        setFormError("Unable to save warehouse. Please try again.");
      }
    } finally {
      setIsSaving(false);
    }
  }

  async function handleToggleStatus(warehouse: Warehouse) {
    setActionError(null);
    setActionSuccess(null);
    setPendingWarehouseId(warehouse.id);
    const nextActive = !warehouse.is_active;

    try {
      const updated = await updateWarehouseStatusRequest(warehouse.id, nextActive);
      setWarehouses((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
      setActionSuccess(
        `Warehouse "${updated.name}" has been ${updated.is_active ? "activated" : "deactivated"}.`
      );
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setActionError(err.message);
      } else {
        setActionError("Unable to update warehouse status. Please try again.");
      }
    } finally {
      setPendingWarehouseId(null);
    }
  }

  return (
    <div className="sp-inventory-stack">
      <div className="sp-page-header sp-page-header-row">
        <div>
          <h1 className="sp-page-title sp-title-row">
            <span>Warehouses</span>
            {!canWrite && <StatusBadge variant="neutral">Read-only</StatusBadge>}
          </h1>
          <p className="sp-page-subtitle">
            {isSuperAdmin
              ? "Create and manage warehouse locations across all companies."
              : canWrite
                ? `Create and manage warehouse locations for ${currentUser?.company?.name ?? "your organization"}.`
                : "View warehouses assigned to your account."}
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
              <Plus size={16} aria-hidden="true" /> Add Warehouse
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
          <section className="sp-card" aria-labelledby="warehouse-form-heading">
            <div className="sp-settings-card-header">
              <div className="sp-settings-icon" aria-hidden="true">
                <WarehouseIcon size={18} />
              </div>
              <div>
                <h2 id="warehouse-form-heading" className="sp-settings-card-title">
                  {formMode === "edit" ? "Edit Warehouse" : "Create New Warehouse"}
                </h2>
                <p className="sp-settings-card-desc">
                  {formMode === "edit"
                    ? "Update warehouse name, code, location, or description."
                    : "Register a new warehouse site. Warehouse codes must be unique within your company."}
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

              <div className="sp-form-grid">
                {isSuperAdmin && (
                  <div className="sp-field">
                    <label htmlFor="warehouse-company" className="sp-label">
                      Company <span className="sp-field-required">*</span>
                    </label>
                    <select
                      id="warehouse-company"
                      value={companyId}
                      onChange={(e) => {
                        setCompanyId(e.target.value);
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
                  <label htmlFor="warehouse-name" className="sp-label">
                    Warehouse name
                  </label>
                  <input
                    id="warehouse-name"
                    name="name"
                    type="text"
                    value={name}
                    onChange={(e) => {
                      setName(e.target.value);
                      if (formErrors.name) setFormErrors((prev) => ({ ...prev, name: undefined }));
                    }}
                    placeholder="Central Distribution Hub"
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
                  <label htmlFor="warehouse-code" className="sp-label">
                    Warehouse code
                  </label>
                  <AutocompleteInput
                    id="warehouse-code"
                    name="code"
                    value={code}
                    onChange={(nextVal) => {
                      setCode(nextVal);
                      if (formErrors.code) setFormErrors((prev) => ({ ...prev, code: undefined }));
                    }}
                    suggestions={
                      formMode === "create"
                        ? suggestNextCodes("WH", warehouses.map((w) => w.code))
                        : []
                    }
                    placeholder="WH-CENTRAL-01"
                    className={`sp-input ${formErrors.code ? "sp-input-error" : ""}`}
                    disabled={isSaving}
                  />
                  {formErrors.code && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.code}
                    </span>
                  )}
                </div>
              </div>

              <div className="sp-field">
                <label htmlFor="warehouse-address" className="sp-label">
                  Location / Address
                </label>
                <input
                  id="warehouse-address"
                  name="address"
                  type="text"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="450 Industrial Pkwy, Austin, TX"
                  className="sp-input"
                  disabled={isSaving}
                />
              </div>

              <div className="sp-field">
                <label htmlFor="warehouse-description" className="sp-label">
                  Description <span className="sp-field-optional">(optional)</span>
                </label>
                <textarea
                  id="warehouse-description"
                  name="description"
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Notes on storage capacity, zones, or operational focus"
                  className="sp-input sp-textarea"
                  disabled={isSaving}
                />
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
                      : "Create warehouse"}
                </Button>
              </div>
            </form>
          </section>
        )}

        <section className="sp-card sp-table-card sp-list-panel" aria-label="Company warehouses">
          {isSuperAdmin && (
            <div className="sp-toolbar">
              <div className="sp-toolbar-filters">
                <select
                  aria-label="Filter by company"
                  className="sp-input sp-select sp-toolbar-select"
                  value={companyFilter}
                  onChange={(e) => setCompanyFilter(e.target.value)}
                >
                  <option value="all">All Companies</option>
                  {companies.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}
          {isLoading ? (
            <div role="status">
              <p className="sp-loading-note">Loading warehouses…</p>
              <TableSkeleton />
            </div>
          ) : loadError ? (
            <div className="sp-list-note">
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} className="sp-alert-icon" aria-hidden="true" />
                <span>{loadError}</span>
              </div>
            </div>
          ) : warehouses.length === 0 ? (
            <EmptyState
              icon={<WarehouseIcon size={22} />}
              title="No warehouses yet."
              description="Click “Add Warehouse” to create your first location."
            />
          ) : (
            <>
              <div className="sp-table-wrap">
                <table className="sp-table sp-ruled-list sp-doc-table sp-master-table" role="table">
                  <thead role="rowgroup">
                    <tr role="row">
                      <th role="columnheader">Warehouse</th>
                      {isSuperAdmin && <th role="columnheader">Company</th>}
                      <th role="columnheader">Code</th>
                      <th role="columnheader">Location</th>
                      <th role="columnheader">Description</th>
                      <th role="columnheader">Status</th>
                      <th role="columnheader">Created</th>
                      {canWrite && <th role="columnheader">Actions</th>}
                    </tr>
                  </thead>
                  <tbody role="rowgroup">
                    {warehouses.map((warehouse) => {
                      const isBusy = pendingWarehouseId === warehouse.id;
                      return (
                        <tr role="row" key={warehouse.id}>
                          <td role="cell" className="sp-rec-lead"><strong>{warehouse.name}</strong></td>
                          {isSuperAdmin && (
                            <td role="cell" className="sp-table-secondary is-wide" data-label="Company">
                              {(warehouse.company_id && companyNameById.get(warehouse.company_id)) ?? "—"}
                            </td>
                          )}
                          <td role="cell" className="sp-rec-code" data-label="Code">
                            <span className="sp-mono-code">{warehouse.code}</span>
                          </td>
                          <td role="cell" className="sp-table-secondary is-wide" data-label="Location">{warehouse.address ?? "—"}</td>
                          <td role="cell" className="sp-table-secondary sp-table-desc is-wide" data-label="Description" title={warehouse.description ?? undefined}>
                            {warehouse.description ?? "—"}
                          </td>
                          <td role="cell" className="sp-rec-mark">
                            <span
                              className={`sp-badge ${
                                warehouse.is_active ? "sp-badge-success" : "sp-badge-neutral"
                              }`}
                            >
                              {warehouse.is_active ? "Active" : "Inactive"}
                            </span>
                          </td>
                          <td role="cell" className="sp-table-secondary sp-doc-date" data-label="Created">{formatDate(warehouse.created_at)}</td>
                          {canWrite && (
                          <td role="cell" className="sp-doc-actions">
                            <div>
                              <Button
                                type="button"
                                variant="ghost"
                                className="sp-btn-sm"
                                onClick={() => openEditForm(warehouse)}
                                disabled={isBusy}
                              >
                                <Pencil size={13} aria-hidden="true" /> Edit
                              </Button>
                              <Button
                                type="button"
                                variant="ghost"
                                className="sp-btn-sm"
                                onClick={() => handleToggleStatus(warehouse)}
                                disabled={isBusy}
                              >
                                {isBusy
                                  ? "Saving…"
                                  : warehouse.is_active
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
  );
}
