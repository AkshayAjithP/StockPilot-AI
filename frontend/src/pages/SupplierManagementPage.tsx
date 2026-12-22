import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Pencil,
  Plus,
  Search,
  ShieldAlert,
  Truck,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import { listCompaniesRequest } from "../api/companies";
import {
  createSupplierRequest,
  listSuppliersPaginatedRequest,
  updateSupplierRequest,
  updateSupplierStatusRequest,
} from "../api/suppliers";
import { AutocompleteInput, Button, Pagination, StatusBadge } from "../components/ui";
import { Spinner } from "../components/ui/Spinner";
import { COUNTRIES, getCitiesForCountry, getStatesForCountry } from "../config/locations";
import { suggestNextCodes } from "../utils/codeSuggestions";
import { useAuth } from "../context/AuthContext";
import type { ManagedCompany } from "../types/companies";
import type { Supplier } from "../types/suppliers";

const CODE_PATTERN = /^[A-Z0-9][A-Z0-9_-]*$/;
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const URL_PATTERN = /^https?:\/\/[^\s/$.?#].[^\s]*$/i;

export function SupplierManagementPage() {
  const { user: currentUser } = useAuth();
  const isSuperAdmin = currentUser?.role === "superadmin";
  const canManageMasterData =
    isSuperAdmin ||
    currentUser?.role === "company_admin" ||
    currentUser?.role === "warehouse_manager";
  const canWrite = isSuperAdmin || currentUser?.role === "company_admin";

  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [totalItems, setTotalItems] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingSupplierId, setPendingSupplierId] = useState<string | null>(null);

  // Search & filter
  const [searchQuery, setSearchQuery] = useState("");
  const [companyFilter, setCompanyFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");

  // Create / Edit form state
  const [formMode, setFormMode] = useState<"closed" | "create" | "edit">("closed");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [companyId, setCompanyId] = useState("");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [contactPerson, setContactPerson] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [alternatePhone, setAlternatePhone] = useState("");
  const [address, setAddress] = useState("");
  const [city, setCity] = useState("");
  const [stateRegion, setStateRegion] = useState("");
  const [postalCode, setPostalCode] = useState("");
  const [country, setCountry] = useState("");
  const [taxId, setTaxId] = useState("");
  const [website, setWebsite] = useState("");
  const [notes, setNotes] = useState("");
  const [isActive, setIsActive] = useState(true);

  const [formErrors, setFormErrors] = useState<{
    companyId?: string;
    code?: string;
    name?: string;
    email?: string;
    website?: string;
  }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const loadSuppliers = useCallback(async () => {
    setLoadError(null);
    const data = await listSuppliersPaginatedRequest({
      search: searchQuery,
      company_id: isSuperAdmin ? companyFilter : undefined,
      is_active: statusFilter,
      page,
      page_size: pageSize,
    });
    const maxPage = Math.max(1, data.total_pages);
    if (page > maxPage) {
      setPage(maxPage);
      return;
    }
    setSuppliers(data.items);
    setTotalItems(data.total);
  }, [isSuperAdmin, searchQuery, companyFilter, statusFilter, page, pageSize]);

  useEffect(() => {
    if (!isSuperAdmin) return;
    listCompaniesRequest()
      .then(setCompanies)
      .catch(() => {});
  }, [isSuperAdmin]);

  useEffect(() => {
    setPage(1);
  }, [searchQuery, companyFilter, statusFilter]);

  useEffect(() => {
    if (!canManageMasterData) {
      setIsLoading(false);
      return;
    }

    let active = true;
    setIsLoading(true);
    setLoadError(null);

    listSuppliersPaginatedRequest({
      search: searchQuery,
      company_id: isSuperAdmin ? companyFilter : undefined,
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
        setSuppliers(data.items);
        setTotalItems(data.total);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setLoadError(err.message);
        } else {
          setLoadError("Unable to load suppliers. Please try again.");
        }
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [canManageMasterData, isSuperAdmin, searchQuery, companyFilter, statusFilter, page, pageSize]);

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
      <div>
        <div className="sp-page-header">
          <h1 className="sp-page-title">Suppliers</h1>
          <p className="sp-page-subtitle">Manage your company supplier directory.</p>
        </div>

        <section className="sp-card sp-placeholder-card" role="alert">
          <div className="sp-placeholder-icon" aria-hidden="true">
            <ShieldAlert size={24} />
          </div>
          <h2 className="sp-placeholder-title">Administrator access required</h2>
          <p className="sp-placeholder-desc">
            Only authenticated Super Admins or Company Admins can create, edit, or manage suppliers.
          </p>
        </section>
      </div>
    );
  }

  function resetFormFields() {
    setCode("");
    setName("");
    setContactPerson("");
    setEmail("");
    setPhone("");
    setAlternatePhone("");
    setAddress("");
    setCity("");
    setStateRegion("");
    setPostalCode("");
    setCountry("");
    setTaxId("");
    setWebsite("");
    setNotes("");
    setIsActive(true);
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
    setEditingId(null);
    resetFormFields();
    setCompanyId(
      isSuperAdmin
        ? companyFilter !== "all"
          ? companyFilter
          : (activeCompanies[0]?.id ?? "")
        : ""
    );
    setFormMode("create");
  }

  function openEditForm(supplier: Supplier) {
    setActionSuccess(null);
    setActionError(null);
    setEditingId(supplier.id);
    setCompanyId(supplier.company_id ?? "");
    setCode(supplier.code);
    setName(supplier.name);
    setContactPerson(supplier.contact_person ?? "");
    setEmail(supplier.email ?? "");
    setPhone(supplier.phone ?? "");
    setAlternatePhone(supplier.alternate_phone ?? "");
    setAddress(supplier.address ?? "");
    setCity(supplier.city ?? "");
    setStateRegion(supplier.state ?? "");
    setPostalCode(supplier.postal_code ?? "");
    setCountry(supplier.country ?? "");
    setTaxId(supplier.tax_id ?? "");
    setWebsite(supplier.website ?? "");
    setNotes(supplier.notes ?? "");
    setIsActive(supplier.is_active);
    setFormErrors({});
    setFormError(null);
    setFormMode("edit");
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
      companyId?: string;
      code?: string;
      name?: string;
      email?: string;
      website?: string;
    } = {};

    if (isSuperAdmin && formMode === "create" && !companyId) {
      errors.companyId = "Company is required.";
    }
    if (!normalizedCode) {
      errors.code = "Supplier code is required.";
    } else if (normalizedCode.length > 50) {
      errors.code = "Supplier code must be 50 characters or fewer.";
    } else if (!CODE_PATTERN.test(normalizedCode)) {
      errors.code = "Supplier code may contain only letters, numbers, hyphens, and underscores.";
    }
    if (!trimmedName) {
      errors.name = "Supplier name is required.";
    } else if (trimmedName.length > 200) {
      errors.name = "Supplier name must be 200 characters or fewer.";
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
      ...(isSuperAdmin && formMode === "create" ? { company_id: companyId } : {}),
      code: normalizedCode,
      name: trimmedName,
      contact_person: contactPerson.trim() || null,
      email: trimmedEmail || null,
      phone: phone.trim() || null,
      alternate_phone: alternatePhone.trim() || null,
      address: address.trim() || null,
      city: city.trim() || null,
      state: stateRegion.trim() || null,
      postal_code: postalCode.trim() || null,
      country: country.trim() || null,
      tax_id: taxId.trim() || null,
      website: trimmedWebsite || null,
      notes: notes.trim() || null,
      is_active: isActive,
    };

    setIsSaving(true);
    try {
      if (formMode === "edit" && editingId) {
        const updated = await updateSupplierRequest(editingId, payload);
        await loadSuppliers();
        closeForm();
        setActionSuccess(`Updated supplier "${updated.name}".`);
      } else {
        const created = await createSupplierRequest(payload);
        await loadSuppliers();
        closeForm();
        setActionSuccess(`Created supplier "${created.name}" (${created.code}).`);
      }
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setFormError(err.message);
      } else {
        setFormError("Unable to save supplier. Please try again.");
      }
    } finally {
      setIsSaving(false);
    }
  }

  async function handleToggleStatus(supplier: Supplier) {
    setActionError(null);
    setActionSuccess(null);
    setPendingSupplierId(supplier.id);
    const nextActive = !supplier.is_active;

    try {
      const updated = await updateSupplierStatusRequest(supplier.id, nextActive);
      await loadSuppliers();
      setActionSuccess(
        `Supplier "${updated.name}" has been ${updated.is_active ? "activated" : "deactivated"}.`
      );
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setActionError(err.message);
      } else {
        setActionError("Unable to update supplier status. Please try again.");
      }
    } finally {
      setPendingSupplierId(null);
    }
  }

  const hasActiveFilters = Boolean(searchQuery.trim()) || statusFilter !== "all";

  return (
    <div>
      <div className="sp-page-header sp-page-header-row">
        <div>
          <h1 className="sp-page-title" style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
            <span>Suppliers</span>
            {!canWrite && <StatusBadge variant="neutral">Read-only</StatusBadge>}
          </h1>
          <p className="sp-page-subtitle">
            {isSuperAdmin
              ? "Manage vendor directory, contacts, and registration details across all companies."
              : canWrite
                ? `Manage vendor directory, contacts, and registration details for ${currentUser?.company?.name ?? "your organization"}.`
                : `View vendor directory and contacts for ${currentUser?.company?.name ?? "your organization"} (read-only access).`}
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
              <Plus size={16} aria-hidden="true" /> Add Supplier
            </>
          )}
        </Button>
        )}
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

        {canWrite && formMode !== "closed" && (
          <section className="sp-card" aria-labelledby="supplier-form-heading">
            <div className="sp-settings-card-header">
              <div className="sp-settings-icon" aria-hidden="true">
                <Truck size={18} />
              </div>
              <div>
                <h2 id="supplier-form-heading" className="sp-settings-card-title">
                  {formMode === "edit" ? "Edit Supplier" : "Create New Supplier"}
                </h2>
                <p className="sp-settings-card-desc">
                  {formMode === "edit"
                    ? "Update supplier profile, contact details, tax registration, or status."
                    : "Register a vendor profile. Supplier codes must be unique within your company."}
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
                {isSuperAdmin && (
                  <div className="sp-field">
                    <label htmlFor="supplier-company" className="sp-label">
                      Company{" "}
                      <span style={{ color: "var(--color-danger)" }} aria-hidden="true">*</span>
                    </label>
                    <select
                      id="supplier-company"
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
                  <label htmlFor="supplier-code" className="sp-label">
                    Supplier code{" "}
                    <span style={{ color: "var(--color-danger)" }} aria-hidden="true">*</span>
                  </label>
                  <AutocompleteInput
                    id="supplier-code"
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
                        ? suggestNextCodes("SUP", suppliers.map((s) => s.code))
                        : []
                    }
                    placeholder="SUP-001"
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
                  <label htmlFor="supplier-name" className="sp-label">
                    Supplier name{" "}
                    <span style={{ color: "var(--color-danger)" }} aria-hidden="true">*</span>
                  </label>
                  <input
                    id="supplier-name"
                    name="name"
                    type="text"
                    required
                    aria-required="true"
                    value={name}
                    onChange={(e) => {
                      setName(e.target.value);
                      if (formErrors.name) setFormErrors((prev) => ({ ...prev, name: undefined }));
                    }}
                    placeholder="Apex Industrial Supplies"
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
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="supplier-contact" className="sp-label">
                      Contact person
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="supplier-contact"
                    name="contact_person"
                    type="text"
                    value={contactPerson}
                    onChange={(e) => setContactPerson(e.target.value)}
                    placeholder="Priya Nair"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="supplier-email" className="sp-label">
                      Email
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="supplier-email"
                    name="email"
                    type="email"
                    value={email}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      if (formErrors.email) setFormErrors((prev) => ({ ...prev, email: undefined }));
                    }}
                    placeholder="orders@apexsupplies.com"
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
                    <label htmlFor="supplier-phone" className="sp-label">
                      Phone
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="supplier-phone"
                    name="phone"
                    type="text"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+1 555-010-2000"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="supplier-alt-phone" className="sp-label">
                      Alternate phone
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="supplier-alt-phone"
                    name="alternate_phone"
                    type="text"
                    value={alternatePhone}
                    onChange={(e) => setAlternatePhone(e.target.value)}
                    placeholder="+1 555-010-2001"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="supplier-tax-id" className="sp-label">
                      Tax / GST registration number
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="supplier-tax-id"
                    name="tax_id"
                    type="text"
                    value={taxId}
                    onChange={(e) => setTaxId(e.target.value)}
                    placeholder="29ABCDE1234F1Z5"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="supplier-website" className="sp-label">
                      Website
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="supplier-website"
                    name="website"
                    type="url"
                    value={website}
                    onChange={(e) => {
                      setWebsite(e.target.value);
                      if (formErrors.website) {
                        setFormErrors((prev) => ({ ...prev, website: undefined }));
                      }
                    }}
                    placeholder="https://apexsupplies.com"
                    className={`sp-input ${formErrors.website ? "sp-input-error" : ""}`}
                    disabled={isSaving}
                  />
                  {formErrors.website && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.website}
                    </span>
                  )}
                </div>
              </div>

              <div className="sp-field">
                <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <label htmlFor="supplier-address" className="sp-label">
                    Address
                  </label>
                  <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                    Optional
                  </span>
                </div>
                <input
                  id="supplier-address"
                  name="address"
                  type="text"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="100 Commerce Way, Suite 400"
                  className="sp-input"
                  disabled={isSaving}
                />
              </div>

              <div className="sp-form-grid">
                {isSuperAdmin && (
                  <div className="sp-field">
                    <label htmlFor="supplier-company" className="sp-label">
                      Company{" "}
                      <span style={{ color: "var(--color-danger)" }} aria-hidden="true">*</span>
                    </label>
                    <select
                      id="supplier-company"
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
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="supplier-city" className="sp-label">
                      City
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <AutocompleteInput
                    id="supplier-city"
                    name="city"
                    value={city}
                    onChange={setCity}
                    suggestions={getCitiesForCountry(country)}
                    placeholder="Austin"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="supplier-state" className="sp-label">
                      State
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <AutocompleteInput
                    id="supplier-state"
                    name="state"
                    value={stateRegion}
                    onChange={setStateRegion}
                    suggestions={getStatesForCountry(country)}
                    placeholder="TX"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="supplier-postal-code" className="sp-label">
                      Postal code
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <input
                    id="supplier-postal-code"
                    name="postal_code"
                    type="text"
                    value={postalCode}
                    onChange={(e) => setPostalCode(e.target.value)}
                    placeholder="78701"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <label htmlFor="supplier-country" className="sp-label">
                      Country
                    </label>
                    <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                      Optional
                    </span>
                  </div>
                  <AutocompleteInput
                    id="supplier-country"
                    name="country"
                    value={country}
                    onChange={setCountry}
                    suggestions={COUNTRIES}
                    placeholder="United States"
                    className="sp-input"
                    disabled={isSaving}
                  />
                </div>

                <div className="sp-field">
                  <label htmlFor="supplier-status" className="sp-label">
                    Status{" "}
                    <span style={{ color: "var(--color-danger)" }} aria-hidden="true">*</span>
                  </label>
                  <select
                    id="supplier-status"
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
              </div>

              <div className="sp-field">
                <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <label htmlFor="supplier-notes" className="sp-label">
                    Notes
                  </label>
                  <span style={{ fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>
                    Optional
                  </span>
                </div>
                <textarea
                  id="supplier-notes"
                  name="notes"
                  rows={3}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Lead times, payment terms, or delivery instructions"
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
                      : "Create supplier"}
                </Button>
                <Button type="button" variant="secondary" onClick={closeForm} disabled={isSaving}>
                  Cancel
                </Button>
              </div>
            </form>
          </section>
        )}

        {/* Search and status filter toolbar */}
        <section className="sp-card sp-filter-bar" aria-label="Filter suppliers">
          <div className="sp-search-wrap">
            <Search size={16} className="sp-search-icon" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search suppliers"
              placeholder="Search by supplier name, code, email, or phone…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="sp-input sp-search-input"
            />
          </div>

          {isSuperAdmin && (
            <select
              aria-label="Filter by company"
              value={companyFilter}
              onChange={(e) => setCompanyFilter(e.target.value)}
              className="sp-input sp-filter-select"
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

        <section className="sp-card sp-table-card" aria-label="Company suppliers">
          {isLoading ? (
            <div className="sp-table-state" role="status">
              <Spinner size={20} />
              <span>Loading suppliers…</span>
            </div>
          ) : loadError ? (
            <div className="sp-table-state">
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{loadError}</span>
              </div>
            </div>
          ) : suppliers.length === 0 ? (
            <div className="sp-table-state">
              <span>
                {hasActiveFilters
                  ? "No suppliers match your search or status filter."
                  : "No suppliers yet. Click \"Add Supplier\" to register your first vendor."}
              </span>
            </div>
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Supplier</th>
                    {isSuperAdmin && <th>Company</th>}
                    <th>Contact Person</th>
                    <th>Email</th>
                    <th>Phone</th>
                    <th>Status</th>
                    {canWrite && <th style={{ textAlign: "right" }}>Actions</th>}
                  </tr>
                </thead>
                <tbody>
                  {suppliers.map((supplier) => {
                    const isBusy = pendingSupplierId === supplier.id;
                    return (
                      <tr key={supplier.id}>
                        <td>
                          <span className="sp-badge sp-badge-neutral">{supplier.code}</span>
                        </td>
                        <td className="sp-table-primary">{supplier.name}</td>
                        {isSuperAdmin && (
                          <td className="sp-table-secondary">
                            {(supplier.company_id && companyNameById.get(supplier.company_id)) ?? "—"}
                          </td>
                        )}
                        <td className="sp-table-secondary">{supplier.contact_person ?? "—"}</td>
                        <td className="sp-table-secondary">{supplier.email ?? "—"}</td>
                        <td className="sp-table-secondary">{supplier.phone ?? "—"}</td>
                        <td>
                          <span
                            className={`sp-badge ${
                              supplier.is_active ? "sp-badge-success" : "sp-badge-danger"
                            }`}
                          >
                            {supplier.is_active ? "Active" : "Inactive"}
                          </span>
                        </td>
                        {canWrite && (
                        <td style={{ textAlign: "right" }}>
                          <div className="sp-table-actions">
                            <Button
                              type="button"
                              variant="secondary"
                              className="sp-btn-sm"
                              onClick={() => openEditForm(supplier)}
                              disabled={isBusy}
                            >
                              <Pencil size={13} aria-hidden="true" /> Edit
                            </Button>
                            <Button
                              type="button"
                              variant="secondary"
                              className="sp-btn-sm"
                              onClick={() => handleToggleStatus(supplier)}
                              disabled={isBusy}
                            >
                              {isBusy
                                ? "Saving…"
                                : supplier.is_active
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
    </div>
  );
}
