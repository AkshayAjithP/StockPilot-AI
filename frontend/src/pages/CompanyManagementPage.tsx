import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  Eye,
  Pencil,
  Plus,
  Search,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import {
  createCompanyRequest,
  deleteCompanyRequest,
  getCompanyDetailsRequest,
  listCompaniesPaginatedRequest,
  updateCompanyRequest,
  updateCompanyStatusRequest,
} from "../api/companies";
import { AutocompleteInput } from "../components/ui/AutocompleteInput";
import { Button } from "../components/ui/Button";
import { Pagination } from "../components/ui/DataDisplay";
import { Dialog } from "../components/ui/Overlay";
import { Spinner } from "../components/ui/Spinner";
import { COUNTRIES, getCitiesForCountry, getStatesForCountry } from "../config/locations";
import { suggestNextCodes } from "../utils/codeSuggestions";
import { useAuth } from "../context/AuthContext";
import type { ManagedCompany } from "../types/companies";

const CODE_PATTERN = /^[A-Z0-9][A-Z0-9_-]*$/;
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const URL_PATTERN = /^https?:\/\/[^\s/$.?#].[^\s]*$/i;

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function CompanyManagementPage() {
  const { user: currentUser } = useAuth();
  const isSuperAdmin = currentUser?.role === "superadmin";

  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [totalItems, setTotalItems] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingCompanyId, setPendingCompanyId] = useState<string | null>(null);

  // Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");

  // Details view
  const [selectedCompany, setSelectedCompany] = useState<ManagedCompany | null>(null);
  const [isLoadingDetails, setIsLoadingDetails] = useState(false);

  // Permanent deletion confirmation dialog
  const [deleteTarget, setDeleteTarget] = useState<ManagedCompany | null>(null);
  const [deleteConfirmName, setDeleteConfirmName] = useState("");
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  // Create / Edit form
  const [formMode, setFormMode] = useState<"closed" | "create" | "edit">("closed");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [website, setWebsite] = useState("");
  const [taxId, setTaxId] = useState("");
  const [address, setAddress] = useState("");
  const [city, setCity] = useState("");
  const [stateRegion, setStateRegion] = useState("");
  const [postalCode, setPostalCode] = useState("");
  const [country, setCountry] = useState("");
  const [description, setDescription] = useState("");

  const [formErrors, setFormErrors] = useState<{
    code?: string;
    name?: string;
    email?: string;
    website?: string;
  }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const loadCompanies = useCallback(async () => {
    setLoadError(null);
    const data = await listCompaniesPaginatedRequest({
      search: searchQuery,
      is_active: statusFilter,
      page,
      page_size: pageSize,
    });
    const maxPage = Math.max(1, data.total_pages);
    if (page > maxPage) {
      setPage(maxPage);
      return;
    }
    setCompanies(data.items);
    setTotalItems(data.total);
  }, [searchQuery, statusFilter, page, pageSize]);

  useEffect(() => {
    setPage(1);
  }, [searchQuery, statusFilter]);

  useEffect(() => {
    if (!isSuperAdmin) {
      setIsLoading(false);
      return;
    }

    let active = true;
    setIsLoading(true);
    setLoadError(null);

    listCompaniesPaginatedRequest({
      search: searchQuery,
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
        setCompanies(data.items);
        setTotalItems(data.total);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setLoadError(err.message);
        } else {
          setLoadError("Unable to load companies. Please try again.");
        }
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [isSuperAdmin, searchQuery, statusFilter, page, pageSize]);

  if (!isSuperAdmin) {
    return (
      <div>
        <div className="sp-page-header">
          <h1 className="sp-page-title">Companies</h1>
          <p className="sp-page-subtitle">Manage tenant organizations and company profiles.</p>
        </div>

        <section className="sp-card sp-placeholder-card" role="alert">
          <div className="sp-placeholder-icon" aria-hidden="true">
            <ShieldAlert size={24} />
          </div>
          <h2 className="sp-placeholder-title">Super Admin access required</h2>
          <p className="sp-placeholder-desc">
            Only authenticated Super Admins can view, create, edit, or manage companies.
          </p>
        </section>
      </div>
    );
  }

  function resetFormFields() {
    setCode("");
    setName("");
    setIsActive(true);
    setEmail("");
    setPhone("");
    setWebsite("");
    setTaxId("");
    setAddress("");
    setCity("");
    setStateRegion("");
    setPostalCode("");
    setCountry("");
    setDescription("");
    setFormErrors({});
    setFormError(null);
  }

  function closeForm() {
    setFormMode("closed");
    setEditingId(null);
    resetFormFields();
  }

  function openCreateForm() {
    setActionSuccess(null);
    setActionError(null);
    setSelectedCompany(null);
    setEditingId(null);
    resetFormFields();
    setFormMode("create");
  }

  function openEditForm(company: ManagedCompany) {
    setActionSuccess(null);
    setActionError(null);
    setSelectedCompany(null);
    setEditingId(company.id);
    setCode(company.code);
    setName(company.name);
    setIsActive(company.is_active);
    setEmail(company.email ?? "");
    setPhone(company.phone ?? "");
    setWebsite(company.website ?? "");
    setTaxId(company.tax_id ?? "");
    setAddress(company.address ?? "");
    setCity(company.city ?? "");
    setStateRegion(company.state ?? "");
    setPostalCode(company.postal_code ?? "");
    setCountry(company.country ?? "");
    setDescription(company.description ?? "");
    setFormErrors({});
    setFormError(null);
    setFormMode("edit");
  }

  async function handleViewDetails(company: ManagedCompany) {
    setActionError(null);
    setIsLoadingDetails(true);
    try {
      const details = await getCompanyDetailsRequest(company.id);
      setSelectedCompany(details);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setActionError(err.message);
      } else {
        setActionError("Unable to load company details.");
      }
    } finally {
      setIsLoadingDetails(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setActionSuccess(null);
    setActionError(null);

    const normalizedCode = code.trim().toUpperCase();
    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    const trimmedWebsite = website.trim();

    const errors: {
      code?: string;
      name?: string;
      email?: string;
      website?: string;
    } = {};

    if (!normalizedCode) {
      errors.code = "Company code is required.";
    } else if (normalizedCode.length > 50) {
      errors.code = "Company code must be 50 characters or fewer.";
    } else if (!CODE_PATTERN.test(normalizedCode)) {
      errors.code = "Company code may contain only letters, numbers, hyphens, and underscores.";
    }
    if (!trimmedName) {
      errors.name = "Company name is required.";
    } else if (trimmedName.length > 200) {
      errors.name = "Company name must be 200 characters or fewer.";
    }
    if (trimmedEmail && !EMAIL_PATTERN.test(trimmedEmail)) {
      errors.email = "Enter a valid email address.";
    }
    if (trimmedWebsite && !URL_PATTERN.test(trimmedWebsite)) {
      errors.website = "Website must be a valid URL starting with http:// or https://.";
    }

    setFormErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    const payload = {
      code: normalizedCode,
      name: trimmedName,
      is_active: isActive,
      email: trimmedEmail || null,
      phone: phone.trim() || null,
      website: trimmedWebsite || null,
      tax_id: taxId.trim() || null,
      address: address.trim() || null,
      city: city.trim() || null,
      state: stateRegion.trim() || null,
      postal_code: postalCode.trim() || null,
      country: country.trim() || null,
      description: description.trim() || null,
    };

    setIsSaving(true);
    try {
      if (formMode === "edit" && editingId) {
        const updated = await updateCompanyRequest(editingId, payload);
        await loadCompanies();
        if (selectedCompany?.id === updated.id) {
          setSelectedCompany(updated);
        }
        closeForm();
        setActionSuccess(`Updated company "${updated.name}".`);
      } else {
        const created = await createCompanyRequest(payload);
        await loadCompanies();
        closeForm();
        setActionSuccess(`Created company "${created.name}" (${created.code}).`);
      }
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setFormError(err.message);
      } else {
        setFormError("Unable to save company. Please try again.");
      }
    } finally {
      setIsSaving(false);
    }
  }

  async function handleToggleStatus(company: ManagedCompany) {
    setActionError(null);
    setActionSuccess(null);
    setPendingCompanyId(company.id);
    const nextActive = !company.is_active;

    try {
      const updated = await updateCompanyStatusRequest(company.id, nextActive);
      await loadCompanies();
      if (selectedCompany?.id === updated.id) {
        setSelectedCompany(updated);
      }
      setActionSuccess(
        `Company "${updated.name}" has been ${updated.is_active ? "activated" : "deactivated"}.`
      );
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setActionError(err.message);
      } else {
        setActionError("Unable to update company status. Please try again.");
      }
    } finally {
      setPendingCompanyId(null);
    }
  }

  function openDeleteDialog(company: ManagedCompany) {
    setActionError(null);
    setActionSuccess(null);
    setDeleteError(null);
    setDeleteConfirmName("");
    setDeleteTarget(company);
  }

  function closeDeleteDialog() {
    if (isDeleting) return;
    setDeleteTarget(null);
    setDeleteConfirmName("");
    setDeleteError(null);
  }

  async function handleConfirmDelete() {
    if (!deleteTarget || deleteConfirmName !== deleteTarget.name) return;
    setIsDeleting(true);
    setDeleteError(null);
    setActionError(null);
    setActionSuccess(null);
    try {
      const result = await deleteCompanyRequest(deleteTarget.id, deleteConfirmName);
      await loadCompanies();
      if (selectedCompany?.id === deleteTarget.id) {
        setSelectedCompany(null);
      }
      if (editingId === deleteTarget.id) {
        closeForm();
      }
      setDeleteTarget(null);
      setDeleteConfirmName("");
      setActionSuccess(
        `Permanently deleted company "${result.deleted_company_name}" (${result.deleted_company_code}) and all associated records.`
      );
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setDeleteError(err.message);
      } else {
        setDeleteError("Unable to delete company. No data was modified.");
      }
    } finally {
      setIsDeleting(false);
    }
  }

  const hasActiveFilters = Boolean(searchQuery.trim()) || statusFilter !== "all";

  return (
    <div>
      <div className="sp-page-header sp-page-header-row">
        <div>
          <h1 className="sp-page-title">Companies</h1>
          <p className="sp-page-subtitle">
            Manage tenant organizations, registration details, and operational status.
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
              <Plus size={16} aria-hidden="true" /> Add Company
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
          <section className="sp-card" aria-labelledby="company-form-heading">
            <div className="sp-settings-card-header">
              <div className="sp-settings-icon" aria-hidden="true">
                <Building2 size={18} />
              </div>
              <div>
                <h2 id="company-form-heading" className="sp-settings-card-title">
                  {formMode === "edit" ? "Edit Company" : "Create New Company"}
                </h2>
                <p className="sp-settings-card-desc">
                  {formMode === "edit"
                    ? "Update company profile, contact information, tax registration, or status."
                    : "Register a new organization. Company codes must be unique across the platform."}
                </p>
              </div>
            </div>

            <form className="sp-login-form sp-create-user-form" onSubmit={handleSubmit} noValidate>
              <p style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)", margin: 0 }}>
                <span style={{ color: "var(--color-danger)", fontWeight: 600 }} aria-hidden="true">*</span>{" "}
                Required fields. All other fields are optional.
              </p>

              {formError && (
                <div className="sp-alert sp-alert-danger" role="alert">
                  <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                  <span>{formError}</span>
                </div>
              )}

              <div className="sp-form-grid">
                <div className="sp-field">
                  <label htmlFor="company-code" className="sp-label">
                    Company code{" "}
                    <span style={{ color: "var(--color-danger)" }} aria-hidden="true">*</span>
                  </label>
                  <AutocompleteInput
                    id="company-code"
                    name="code"
                    required
                    aria-required="true"
                    value={code}
                    onChange={(nextVal) => {
                      setCode(nextVal);
                      if (formErrors.code) setFormErrors((prev) => ({ ...prev, code: undefined }));
                    }}
                    suggestions={
                      formMode === "create"
                        ? suggestNextCodes("COMP", companies.map((c) => c.code))
                        : []
                    }
                    placeholder="COMP-001"
                    className={`sp-input ${formErrors.code ? "sp-input-error" : ""}`}
                    disabled={isSaving}
                  />
                  {formErrors.code && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.code}
                    </span>
                  )}
                </div>

                <div className="sp-field">
                  <label htmlFor="company-name" className="sp-label">
                    Company name{" "}
                    <span style={{ color: "var(--color-danger)" }} aria-hidden="true">*</span>
                  </label>
                  <input
                    id="company-name"
                    name="name"
                    type="text"
                    required
                    aria-required="true"
                    value={name}
                    onChange={(e) => {
                      setName(e.target.value);
                      if (formErrors.name) setFormErrors((prev) => ({ ...prev, name: undefined }));
                    }}
                    placeholder="Pacific Freight Corp"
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
                  <label htmlFor="company-status" className="sp-label">
                    Status{" "}
                    <span style={{ color: "var(--color-danger)" }} aria-hidden="true">*</span>
                  </label>
                  <select
                    id="company-status"
                    name="is_active"
                    required
                    aria-required="true"
                    value={isActive ? "active" : "inactive"}
                    onChange={(e) => setIsActive(e.target.value === "active")}
                    className="sp-input"
                    disabled={isSaving}
                  >
                    <option value="active">Active</option>
                    <option value="inactive">Inactive</option>
                  </select>
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="company-email" className="sp-label">
                      Email
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="company-email"
                    name="email"
                    type="email"
                    value={email}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      if (formErrors.email) setFormErrors((prev) => ({ ...prev, email: undefined }));
                    }}
                    placeholder="ops@pacificfreight.com"
                    className={`sp-input ${formErrors.email ? "sp-input-error" : ""}`}
                    disabled={isSaving}
                  />
                  {formErrors.email && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.email}
                    </span>
                  )}
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="company-phone" className="sp-label">
                      Phone
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="company-phone"
                    name="phone"
                    type="text"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+1 555-014-3000"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="company-website" className="sp-label">
                      Website
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="company-website"
                    name="website"
                    type="url"
                    value={website}
                    onChange={(e) => {
                      setWebsite(e.target.value);
                      if (formErrors.website) {
                        setFormErrors((prev) => ({ ...prev, website: undefined }));
                      }
                    }}
                    placeholder="https://pacificfreight.com"
                    className={`sp-input ${formErrors.website ? "sp-input-error" : ""}`}
                    disabled={isSaving}
                  />
                  {formErrors.website && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.website}
                    </span>
                  )}
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="company-tax-id" className="sp-label">
                      Tax / GST registration number
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="company-tax-id"
                    name="tax_id"
                    type="text"
                    value={taxId}
                    onChange={(e) => setTaxId(e.target.value)}
                    placeholder="GST-88291044"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>
              </div>

              <div className="sp-field">
                <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <label htmlFor="company-address" className="sp-label">
                    Address
                  </label>
                  <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                    Optional
                  </span>
                </div>
                <input
                  id="company-address"
                  name="address"
                  type="text"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="750 Harbor Blvd"
                  className="sp-input"
                  disabled={isSaving}
                />
              </div>

              <div className="sp-form-grid">
                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="company-city" className="sp-label">
                      City
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <AutocompleteInput
                    id="company-city"
                    name="city"
                    value={city}
                    onChange={setCity}
                    suggestions={getCitiesForCountry(country)}
                    placeholder="Seattle"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="company-state" className="sp-label">
                      State
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <AutocompleteInput
                    id="company-state"
                    name="state"
                    value={stateRegion}
                    onChange={setStateRegion}
                    suggestions={getStatesForCountry(country)}
                    placeholder="WA"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="company-postal-code" className="sp-label">
                      Postal code
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="company-postal-code"
                    name="postal_code"
                    type="text"
                    value={postalCode}
                    onChange={(e) => setPostalCode(e.target.value)}
                    placeholder="98101"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="company-country" className="sp-label">
                      Country
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <AutocompleteInput
                    id="company-country"
                    name="country"
                    value={country}
                    onChange={setCountry}
                    suggestions={COUNTRIES}
                    placeholder="United States"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>
              </div>

              <div className="sp-field">
                <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <label htmlFor="company-description" className="sp-label">
                    Description
                  </label>
                  <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                    Optional
                  </span>
                </div>
                <textarea
                  id="company-description"
                  name="description"
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Optional overview of business operations or notes"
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
                      : "Create company"}
                </Button>
                <Button type="button" variant="secondary" onClick={closeForm} disabled={isSaving}>
                  Cancel
                </Button>
              </div>
            </form>
          </section>
        )}

        {/* Company details view */}
        {(isLoadingDetails || selectedCompany) && (
          <section className="sp-card" aria-label="Company details">
            {isLoadingDetails ? (
              <div className="sp-table-state" role="status">
                <Spinner size={20} />
                <span>Loading company details…</span>
              </div>
            ) : (
              selectedCompany && (
                <div>
                  <div className="sp-settings-card-header" style={{ justifyContent: "space-between" }}>
                    <div style={{ display: "flex", alignItems: "flex-start", gap: 14 }}>
                      <div className="sp-settings-icon" aria-hidden="true">
                        <Building2 size={18} />
                      </div>
                      <div>
                        <h2 className="sp-settings-card-title">{selectedCompany.name}</h2>
                        <p className="sp-settings-card-desc">
                          Code: <strong>{selectedCompany.code}</strong> &middot; Created{" "}
                          {formatDate(selectedCompany.created_at)}
                        </p>
                      </div>
                    </div>
                    <div className="sp-table-actions">
                      <Button
                        type="button"
                        variant="secondary"
                        className="sp-btn-sm"
                        onClick={() => openEditForm(selectedCompany)}
                      >
                        <Pencil size={13} aria-hidden="true" /> Edit
                      </Button>
                      <Button
                        type="button"
                        variant="danger"
                        className="sp-btn-sm"
                        onClick={() => openDeleteDialog(selectedCompany)}
                        disabled={selectedCompany.id === currentUser?.company?.id}
                        title={
                          selectedCompany.id === currentUser?.company?.id
                            ? "You cannot delete your currently active company"
                            : "Permanently delete company"
                        }
                      >
                        <Trash2 size={13} aria-hidden="true" /> Delete
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        className="sp-btn-sm"
                        onClick={() => setSelectedCompany(null)}
                      >
                        <X size={13} aria-hidden="true" /> Close
                      </Button>
                    </div>
                  </div>

                  <div className="sp-info-grid">
                    <div className="sp-info-tile">
                      <div className="sp-info-tile-label">Status</div>
                      <div className="sp-info-tile-value">
                        {selectedCompany.is_active ? "Active" : "Inactive"}
                      </div>
                    </div>
                    <div className="sp-info-tile">
                      <div className="sp-info-tile-label">Email</div>
                      <div className="sp-info-tile-value">{selectedCompany.email ?? "—"}</div>
                    </div>
                    <div className="sp-info-tile">
                      <div className="sp-info-tile-label">Phone</div>
                      <div className="sp-info-tile-value">{selectedCompany.phone ?? "—"}</div>
                    </div>
                    <div className="sp-info-tile">
                      <div className="sp-info-tile-label">Website</div>
                      <div className="sp-info-tile-value">{selectedCompany.website ?? "—"}</div>
                    </div>
                    <div className="sp-info-tile">
                      <div className="sp-info-tile-label">Tax / GST Registration</div>
                      <div className="sp-info-tile-value">{selectedCompany.tax_id ?? "—"}</div>
                    </div>
                    <div className="sp-info-tile">
                      <div className="sp-info-tile-label">Location</div>
                      <div className="sp-info-tile-value">
                        {[
                          selectedCompany.address,
                          selectedCompany.city,
                          selectedCompany.state,
                          selectedCompany.postal_code,
                          selectedCompany.country,
                        ]
                          .filter(Boolean)
                          .join(", ") || "—"}
                      </div>
                    </div>
                  </div>

                  {selectedCompany.description && (
                    <div className="sp-info-tile" style={{ marginTop: "var(--space-4)" }}>
                      <div className="sp-info-tile-label">Description</div>
                      <div className="sp-info-tile-value" style={{ fontWeight: 400 }}>
                        {selectedCompany.description}
                      </div>
                    </div>
                  )}
                </div>
              )
            )}
          </section>
        )}

        {/* Search and status filter toolbar */}
        <section className="sp-card sp-filter-bar" aria-label="Filter companies">
          <div className="sp-search-wrap">
            <Search size={16} className="sp-search-icon" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search companies"
              placeholder="Search by company name, code, email, or city…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="sp-input sp-search-input"
            />
          </div>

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

        <section className="sp-card sp-table-card" aria-label="Organizations">
          {isLoading ? (
            <div className="sp-table-state" role="status">
              <Spinner size={20} />
              <span>Loading companies…</span>
            </div>
          ) : loadError ? (
            <div className="sp-table-state">
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{loadError}</span>
              </div>
            </div>
          ) : companies.length === 0 ? (
            <div className="sp-table-state">
              <span>
                {hasActiveFilters
                  ? "No companies match your search or status filter."
                  : "No companies found."}
              </span>
            </div>
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Company</th>
                    <th>Email</th>
                    <th>Phone</th>
                    <th>Location</th>
                    <th>Status</th>
                    <th style={{ textAlign: "right" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {companies.map((company) => {
                    const isBusy = pendingCompanyId === company.id;
                    const isCurrent = company.id === currentUser?.company?.id;
                    const location = [company.city, company.country].filter(Boolean).join(", ");
                    return (
                      <tr key={company.id}>
                        <td>
                          <span className="sp-badge sp-badge-neutral">{company.code}</span>
                        </td>
                        <td>
                          <div className="sp-table-primary">
                            {company.name}
                            {isCurrent && <span className="sp-self-tag">Current</span>}
                          </div>
                        </td>
                        <td className="sp-table-secondary">{company.email ?? "—"}</td>
                        <td className="sp-table-secondary">{company.phone ?? "—"}</td>
                        <td className="sp-table-secondary">{location || "—"}</td>
                        <td>
                          <span
                            className={`sp-badge ${
                              company.is_active ? "sp-badge-success" : "sp-badge-danger"
                            }`}
                          >
                            {company.is_active ? "Active" : "Inactive"}
                          </span>
                        </td>
                        <td style={{ textAlign: "right" }}>
                          <div className="sp-table-actions">
                            <Button
                              type="button"
                              variant="secondary"
                              className="sp-btn-sm"
                              onClick={() => handleViewDetails(company)}
                              disabled={isBusy}
                            >
                              <Eye size={13} aria-hidden="true" /> View
                            </Button>
                            <Button
                              type="button"
                              variant="secondary"
                              className="sp-btn-sm"
                              onClick={() => openEditForm(company)}
                              disabled={isBusy}
                            >
                              <Pencil size={13} aria-hidden="true" /> Edit
                            </Button>
                            <Button
                              type="button"
                              variant="secondary"
                              className="sp-btn-sm"
                              onClick={() => handleToggleStatus(company)}
                              disabled={isBusy || (isCurrent && company.is_active)}
                              title={
                                isCurrent && company.is_active
                                  ? "You cannot deactivate your currently active company"
                                  : undefined
                              }
                            >
                              {isBusy
                                ? "Saving…"
                                : company.is_active
                                  ? "Deactivate"
                                  : "Activate"}
                            </Button>
                            <Button
                              type="button"
                              variant="danger"
                              className="sp-btn-sm"
                              onClick={() => openDeleteDialog(company)}
                              disabled={isBusy || isCurrent}
                              title={
                                isCurrent
                                  ? "You cannot delete your currently active company"
                                  : "Permanently delete company"
                              }
                            >
                              <Trash2 size={13} aria-hidden="true" /> Delete
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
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
            </div>
          )}
        </section>
      </div>

      <Dialog
        open={deleteTarget !== null}
        onClose={closeDeleteDialog}
        title="Permanently Delete Company"
        description={
          deleteTarget
            ? `This action cannot be undone. All data belonging to ${deleteTarget.name} (${deleteTarget.code}) will be permanently removed.`
            : undefined
        }
        footer={
          <div style={{ display: "flex", gap: "var(--space-2)", justifyContent: "flex-end" }}>
            <Button type="button" variant="secondary" onClick={closeDeleteDialog} disabled={isDeleting}>
              Cancel
            </Button>
            <Button
              type="button"
              variant="danger"
              onClick={() => void handleConfirmDelete()}
              disabled={!deleteTarget || deleteConfirmName !== deleteTarget.name || isDeleting}
              isLoading={isDeleting}
            >
              {isDeleting ? "Deleting…" : "Permanently Delete Company"}
            </Button>
          </div>
        }
      >
        {deleteTarget && (
          <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
            <div className="sp-alert sp-alert-danger" role="alert">
              <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
              <div>
                <strong>Permanent Deletion Warning:</strong> Deleting{" "}
                <strong>{deleteTarget.name}</strong> ({deleteTarget.code}, ID:{" "}
                <code>{deleteTarget.id}</code>) will permanently delete:
                <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                  <li>All Company Admin, Warehouse Manager, and Warehouse Staff accounts and sessions</li>
                  <li>All warehouses, products, categories, suppliers, and customers</li>
                  <li>All inventory balances, immutable stock ledger entries, and adjustments</li>
                  <li>All purchase orders, goods receipts, sales orders, and goods issues</li>
                  <li>All stock transfers, dispatches, receipts, history, and numbering sequences</li>
                </ul>
              </div>
            </div>

            {deleteError && (
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{deleteError}</span>
              </div>
            )}

            <div className="sp-field">
              <label htmlFor="delete-company-confirm" className="sp-label">
                Type <strong>{deleteTarget.name}</strong> to confirm permanent deletion
              </label>
              <input
                id="delete-company-confirm"
                type="text"
                autoComplete="off"
                className="sp-input"
                value={deleteConfirmName}
                onChange={(e) => setDeleteConfirmName(e.target.value)}
                placeholder={deleteTarget.name}
                disabled={isDeleting}
              />
            </div>
          </div>
        )}
      </Dialog>
    </div>
  );
}
