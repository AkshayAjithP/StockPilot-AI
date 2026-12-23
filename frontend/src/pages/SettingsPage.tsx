import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  Boxes,
  Building2,
  CheckCircle2,
  FileText,
  Info,
  Lock,
  ShieldCheck,
} from "lucide-react";
import { ApiError } from "../api/client";
import { listCompaniesRequest } from "../api/companies";
import {
  getCompanySettingsRequest,
  updateCompanySettingsRequest,
} from "../api/settings";
import { listWarehousesRequest } from "../api/warehouses";
import { Button, Skeleton, StatusBadge, Tabs } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import type { ManagedCompany } from "../types/companies";
import type { CompanySettings } from "../types/settings";
import type { Warehouse } from "../types/warehouses";

type SettingsTabId = "company" | "inventory" | "documents" | "security";

const COMMON_CURRENCIES = [
  "INR", "USD", "EUR", "GBP", "AED", "SAR", "SGD", "AUD", "CAD", "JPY",
  "CNY", "CHF", "NZD", "HKD", "MYR", "THB", "IDR", "PHP", "VND", "ZAR",
  "BRL", "MXN", "QAR", "OMR", "KWD", "BHD", "EGP", "NGN", "KES", "KRW",
  "TWD", "SEK", "NOK", "DKK", "PLN", "TRY", "ILS",
];

const COMMON_TIMEZONES = [
  "UTC",
  "Asia/Kolkata",
  "Asia/Singapore",
  "Asia/Dubai",
  "Asia/Tokyo",
  "Asia/Hong_Kong",
  "Asia/Kuala_Lumpur",
  "Asia/Bangkok",
  "Europe/London",
  "Europe/Berlin",
  "Europe/Paris",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "Australia/Sydney",
  "Pacific/Auckland",
];

const MONTHS = [
  { value: 1, label: "January" },
  { value: 2, label: "February" },
  { value: 3, label: "March" },
  { value: 4, label: "April" },
  { value: 5, label: "May" },
  { value: 6, label: "June" },
  { value: 7, label: "July" },
  { value: 8, label: "August" },
  { value: 9, label: "September" },
  { value: 10, label: "October" },
  { value: 11, label: "November" },
  { value: 12, label: "December" },
];

const PREFIX_RE = /^[A-Z0-9]{2,10}$/;

interface FormState {
  base_currency: string;
  timezone: string;
  fiscal_year_start_month: number;
  default_warehouse_id: string;
  negative_stock_policy: string;
  purchase_order_prefix: string;
  sales_order_prefix: string;
  stock_transfer_prefix: string;
}

function toFormState(data: CompanySettings): FormState {
  return {
    base_currency: data.base_currency,
    timezone: data.timezone,
    fiscal_year_start_month: data.fiscal_year_start_month,
    default_warehouse_id: data.default_warehouse_id ?? "",
    negative_stock_policy: data.negative_stock_policy,
    purchase_order_prefix: data.purchase_order_prefix,
    sales_order_prefix: data.sales_order_prefix,
    stock_transfer_prefix: data.stock_transfer_prefix,
  };
}

export function SettingsPage() {
  const { user } = useAuth();
  const isSuperAdmin = user?.role === "superadmin";
  const isCompanyAdmin = user?.role === "company_admin";
  const canManageSettings = isSuperAdmin || isCompanyAdmin;

  const [activeTab, setActiveTab] = useState<SettingsTabId>("company");
  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [selectedCompanyId, setSelectedCompanyId] = useState<string>("");
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);

  const [settings, setSettings] = useState<CompanySettings | null>(null);
  const [form, setForm] = useState<FormState | null>(null);

  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null);

  // Super Admin loads company list to pick a company
  useEffect(() => {
    if (!isSuperAdmin) return;
    let active = true;
    listCompaniesRequest()
      .then((list) => {
        if (!active) return;
        const safe = Array.isArray(list) ? list : [];
        setCompanies(safe);
        if (safe.length > 0 && !selectedCompanyId) {
          setSelectedCompanyId(safe[0].id);
        }
      })
      .catch(() => {
        if (active) setLoadError("Unable to load companies.");
      });
    return () => {
      active = false;
    };
  }, [isSuperAdmin, selectedCompanyId]);

  const effectiveCompanyId = isSuperAdmin
    ? selectedCompanyId
    : (user?.company?.id ?? "");

  const loadSettings = useCallback(async () => {
    if (!canManageSettings || !effectiveCompanyId) {
      setSettings(null);
      setForm(null);
      return;
    }
    setIsLoading(true);
    setLoadError(null);
    setSaveError(null);
    setSaveSuccess(null);

    try {
      const [data, whList] = await Promise.all([
        getCompanySettingsRequest(isSuperAdmin ? effectiveCompanyId : undefined),
        listWarehousesRequest(isSuperAdmin ? effectiveCompanyId : undefined).catch(() => []),
      ]);
      setSettings(data);
      setForm(toFormState(data));
      setWarehouses(Array.isArray(whList) ? whList.filter((w) => w.is_active !== false) : []);
    } catch (err: unknown) {
      setSettings(null);
      setForm(null);
      setLoadError(
        err instanceof ApiError ? err.message : "Unable to load company settings."
      );
    } finally {
      setIsLoading(false);
    }
  }, [canManageSettings, effectiveCompanyId, isSuperAdmin]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const isDirty = useMemo(() => {
    if (!settings || !form) return false;
    const orig = toFormState(settings);
    return JSON.stringify(orig) !== JSON.stringify(form);
  }, [settings, form]);

  const timezoneOptions = useMemo(() => {
    const set = new Set(COMMON_TIMEZONES);
    if (form?.timezone) set.add(form.timezone);
    return Array.from(set);
  }, [form?.timezone]);

  function validateForm(current: FormState): string | null {
    const po = current.purchase_order_prefix.trim().toUpperCase();
    const so = current.sales_order_prefix.trim().toUpperCase();
    const tr = current.stock_transfer_prefix.trim().toUpperCase();
    if (!PREFIX_RE.test(po) || !PREFIX_RE.test(so) || !PREFIX_RE.test(tr)) {
      return "Document prefixes must be 2 to 10 uppercase letters or digits with no spaces or symbols.";
    }
    if (new Set([po, so, tr]).size !== 3) {
      return "Purchase Order, Sales Order, and Stock Transfer prefixes must be distinct.";
    }
    if (current.fiscal_year_start_month < 1 || current.fiscal_year_start_month > 12) {
      return "Fiscal year start month must be between 1 and 12.";
    }
    return null;
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!form || !effectiveCompanyId) return;
    setSaveError(null);
    setSaveSuccess(null);

    const validationError = validateForm(form);
    if (validationError) {
      setSaveError(validationError);
      return;
    }

    setIsSaving(true);
    try {
      const updated = await updateCompanySettingsRequest({
        company_id: isSuperAdmin ? effectiveCompanyId : undefined,
        base_currency: form.base_currency.trim().toUpperCase(),
        timezone: form.timezone.trim(),
        fiscal_year_start_month: form.fiscal_year_start_month,
        default_warehouse_id: form.default_warehouse_id || null,
        negative_stock_policy: form.negative_stock_policy,
        purchase_order_prefix: form.purchase_order_prefix.trim().toUpperCase(),
        sales_order_prefix: form.sales_order_prefix.trim().toUpperCase(),
        stock_transfer_prefix: form.stock_transfer_prefix.trim().toUpperCase(),
      });
      setSettings(updated);
      setForm(toFormState(updated));
      setSaveSuccess("Settings saved successfully.");
    } catch (err: unknown) {
      setSaveError(
        err instanceof ApiError ? err.message : "Failed to save settings. Please try again."
      );
    } finally {
      setIsSaving(false);
    }
  }

  function handleReset() {
    if (!settings) return;
    setForm(toFormState(settings));
    setSaveError(null);
    setSaveSuccess(null);
  }

  if (!canManageSettings) {
    return (
      <div className="sp-inventory-stack">
        <div className="sp-page-header">
          <h1 className="sp-page-title">Settings</h1>
          <p className="sp-page-subtitle">Workspace configuration and account preferences</p>
        </div>
        <div className="sp-alert sp-alert-info" role="note">
          <Lock size={18} className="sp-alert-icon" aria-hidden="true" />
          <div>
            Company-wide settings can only be managed by a Company Admin or Super Admin.
            You can still manage your own username and password in{" "}
            <Link to="/dashboard/account-settings" className="sp-inline-link">
              Account Settings
            </Link>
            .
          </div>
        </div>
      </div>
    );
  }

  const tabs = [
    { id: "company", label: "Company", icon: <Building2 size={15} /> },
    { id: "inventory", label: "Inventory", icon: <Boxes size={15} /> },
    { id: "documents", label: "Documents", icon: <FileText size={15} /> },
    { id: "security", label: "Security", icon: <ShieldCheck size={15} /> },
  ];

  return (
    <div className="sp-inventory-stack">
      <div className="sp-page-header sp-page-header-row">
        <div>
          <h1 className="sp-page-title">Settings</h1>
          <p className="sp-page-subtitle">
            Manage company defaults, inventory policies, document numbering, and active security controls.
          </p>
        </div>
        <Link to="/dashboard/account-settings" className="sp-btn sp-btn-secondary">
          Account Settings
        </Link>
      </div>

      {isSuperAdmin && (
        <section className="sp-card-surface sp-settings-company">
          <div className="sp-field">
            <label htmlFor="settings-company-select" className="sp-label">
              Target company
            </label>
            <select
              id="settings-company-select"
              className="sp-input"
              value={selectedCompanyId}
              onChange={(e) => setSelectedCompanyId(e.target.value)}
            >
              {companies.length === 0 && <option value="">No companies available</option>}
              {companies.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.code})
                </option>
              ))}
            </select>
          </div>
          {settings && (
            <span className="sp-doc-meta">
              <span>
                Editing settings for <strong>{settings.company_name}</strong> ({settings.company_code})
              </span>
            </span>
          )}
        </section>
      )}

      <Tabs
        className="sp-tabs-joined"
        items={tabs}
        activeId={activeTab}
        onChange={(id) => {
          setActiveTab(id as SettingsTabId);
          setSaveSuccess(null);
          setSaveError(null);
        }}
      />

      {loadError && (
        <div className="sp-alert sp-alert-danger sp-alert-row" role="alert">
          <div className="sp-title-row">
            <AlertCircle size={18} aria-hidden="true" />
            <span>{loadError}</span>
          </div>
          <Button variant="secondary" onClick={() => void loadSettings()}>
            Retry
          </Button>
        </div>
      )}

      {isLoading || (!form && !loadError && effectiveCompanyId) ? (
        <div className="sp-card-surface sp-list-panel sp-settings-panel sp-settings-body">
          <Skeleton height="24px" width="35%" />
          <Skeleton height="40px" width="100%" />
          <Skeleton height="40px" width="100%" />
        </div>
      ) : form && settings ? (
        <form onSubmit={handleSave} className="sp-card-surface sp-list-panel sp-settings-panel">
          <div className="sp-settings-body">
            {activeTab === "company" && (
              <div className="sp-form-grid">
                <div className="sp-field">
                  <label htmlFor="settings-currency" className="sp-label">
                    Base currency (ISO 4217)
                  </label>
                  <select
                    id="settings-currency"
                    className="sp-input"
                    value={form.base_currency}
                    onChange={(e) => setForm({ ...form, base_currency: e.target.value })}
                    disabled={isSaving}
                  >
                    {COMMON_CURRENCIES.map((code) => (
                      <option key={code} value={code}>
                        {code}
                      </option>
                    ))}
                  </select>
                  <span className="sp-field-hint">
                    Applied to new Purchase Orders and Sales Orders when no currency is specified.
                  </span>
                </div>

                <div className="sp-field">
                  <label htmlFor="settings-timezone" className="sp-label">
                    Timezone (IANA)
                  </label>
                  <select
                    id="settings-timezone"
                    className="sp-input"
                    value={form.timezone}
                    onChange={(e) => setForm({ ...form, timezone: e.target.value })}
                    disabled={isSaving}
                  >
                    {timezoneOptions.map((tz) => (
                      <option key={tz} value={tz}>
                        {tz}
                      </option>
                    ))}
                  </select>
                  <span className="sp-field-hint">
                    Organization reference timezone for operational reporting.
                  </span>
                </div>

                <div className="sp-field">
                  <label htmlFor="settings-fiscal-month" className="sp-label">
                    Fiscal year start month
                  </label>
                  <select
                    id="settings-fiscal-month"
                    className="sp-input"
                    value={form.fiscal_year_start_month}
                    onChange={(e) =>
                      setForm({ ...form, fiscal_year_start_month: Number(e.target.value) })
                    }
                    disabled={isSaving}
                  >
                    {MONTHS.map((m) => (
                      <option key={m.value} value={m.value}>
                        {m.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="sp-field">
                  <label htmlFor="settings-default-warehouse" className="sp-label">
                    Default warehouse
                  </label>
                  <select
                    id="settings-default-warehouse"
                    className="sp-input"
                    value={form.default_warehouse_id}
                    onChange={(e) => setForm({ ...form, default_warehouse_id: e.target.value })}
                    disabled={isSaving}
                  >
                    <option value="">None selected</option>
                    {warehouses.map((w) => (
                      <option key={w.id} value={w.id}>
                        {w.name} ({w.code})
                      </option>
                    ))}
                  </select>
                  <span className="sp-field-hint">
                    Must be an active warehouse belonging to this company.
                  </span>
                </div>
              </div>
            )}

            {activeTab === "inventory" && (
              <>
                <div className="sp-field sp-settings-single">
                  <label htmlFor="settings-negative-stock" className="sp-label">
                    Negative stock policy
                  </label>
                  <select
                    id="settings-negative-stock"
                    className="sp-input"
                    value={form.negative_stock_policy}
                    onChange={(e) => setForm({ ...form, negative_stock_policy: e.target.value })}
                    disabled
                  >
                    <option value="BLOCK">Block negative stock (enforced by database)</option>
                  </select>
                  <span className="sp-field-hint">
                    PostgreSQL constraints prohibit negative on-hand quantities and over-reservation.
                  </span>
                </div>

                <div className="sp-alert sp-alert-info" role="note">
                  <Info size={18} className="sp-alert-icon" aria-hidden="true" />
                  <div>
                    <strong>Perpetual Inventory Costing (FIFO / Weighted Average):</strong>{" "}
                    {settings.costing_note}
                  </div>
                </div>
              </>
            )}

            {activeTab === "documents" && (
              <>
                <p className="sp-settings-intro">
                  Prefix updates apply only to newly created documents. Existing order numbers and
                  sequential counters remain unchanged.
                </p>

                <div className="sp-form-grid is-thirds">
                  <div className="sp-field">
                    <label htmlFor="settings-po-prefix" className="sp-label">
                      Purchase Order prefix
                    </label>
                    <input
                      id="settings-po-prefix"
                      className="sp-input"
                      value={form.purchase_order_prefix}
                      maxLength={10}
                      onChange={(e) =>
                        setForm({ ...form, purchase_order_prefix: e.target.value.toUpperCase() })
                      }
                      disabled={isSaving}
                    />
                    <span className="sp-field-hint">
                      Preview: {form.purchase_order_prefix || "PO"}-000001
                    </span>
                  </div>

                  <div className="sp-field">
                    <label htmlFor="settings-so-prefix" className="sp-label">
                      Sales Order prefix
                    </label>
                    <input
                      id="settings-so-prefix"
                      className="sp-input"
                      value={form.sales_order_prefix}
                      maxLength={10}
                      onChange={(e) =>
                        setForm({ ...form, sales_order_prefix: e.target.value.toUpperCase() })
                      }
                      disabled={isSaving}
                    />
                    <span className="sp-field-hint">
                      Preview: {form.sales_order_prefix || "SO"}-000001
                    </span>
                  </div>

                  <div className="sp-field">
                    <label htmlFor="settings-tr-prefix" className="sp-label">
                      Stock Transfer prefix
                    </label>
                    <input
                      id="settings-tr-prefix"
                      className="sp-input"
                      value={form.stock_transfer_prefix}
                      maxLength={10}
                      onChange={(e) =>
                        setForm({ ...form, stock_transfer_prefix: e.target.value.toUpperCase() })
                      }
                      disabled={isSaving}
                    />
                    <span className="sp-field-hint">
                      Preview: {form.stock_transfer_prefix || "TR"}-000001
                    </span>
                  </div>
                </div>
              </>
            )}

            {activeTab === "security" && (
              <>
                <p className="sp-settings-intro">
                  Platform-wide authentication and session policies are managed via deployment
                  configuration and enforced across all companies. This view is read-only.
                </p>

                <dl className="sp-settings-facts">
                  <div>
                    <dt>Password hashing</dt>
                    <dd>{settings.security_policy.password_hashing}</dd>
                  </div>
                  <div>
                    <dt>CSRF protection</dt>
                    <dd>
                      <StatusBadge variant="success" dot>
                        {settings.security_policy.csrf_protection_enabled ? "Enforced" : "Disabled"}
                      </StatusBadge>
                    </dd>
                  </div>
                  <div>
                    <dt>Session lifetime</dt>
                    <dd>
                      {settings.security_policy.session_ttl_hours}h (Remember me: {settings.security_policy.remember_me_ttl_days}d)
                    </dd>
                  </div>
                  <div>
                    <dt>Account lockout</dt>
                    <dd>
                      {settings.security_policy.login_max_failed_attempts} attempts / {settings.security_policy.login_account_lockout_minutes} min
                    </dd>
                  </div>
                  <div>
                    <dt>IP throttling</dt>
                    <dd>
                      {settings.security_policy.login_ip_max_failed_attempts} attempts / {settings.security_policy.login_ip_window_minutes} min
                    </dd>
                  </div>
                </dl>
              </>
            )}
          </div>

          {saveError && (
            <div className="sp-alert sp-alert-danger sp-settings-message" role="alert">
              <AlertCircle size={18} className="sp-alert-icon" aria-hidden="true" />
              <span>{saveError}</span>
            </div>
          )}
          {saveSuccess && (
            <div className="sp-alert sp-alert-success sp-settings-message" role="status">
              <CheckCircle2 size={18} className="sp-alert-icon" aria-hidden="true" />
              <span>{saveSuccess}</span>
            </div>
          )}

          {activeTab !== "security" && (
            <div className="sp-settings-save">
              <span className={`sp-settings-state ${isDirty ? "is-unsaved" : ""}`}>
                {isDirty ? "You have unsaved changes." : "All changes saved."}
              </span>
              <div className="sp-settings-buttons">
                <Button
                  type="button"
                  variant="secondary"
                  onClick={handleReset}
                  disabled={!isDirty || isSaving}
                >
                  Cancel
                </Button>
                <Button type="submit" isLoading={isSaving} disabled={!isDirty || isSaving}>
                  Save settings
                </Button>
              </div>
            </div>
          )}
        </form>
      ) : null}
    </div>
  );
}
