import { Edit3, Eye, Plus, Power } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { listCompaniesRequest } from "../api/companies";
import {
  createCustomerRequest,
  listCustomersPaginatedRequest,
  updateCustomerRequest,
  updateCustomerStatusRequest,
} from "../api/customers";
import { useAuth } from "../context/AuthContext";
import type { ManagedCompany } from "../types/companies";
import type { Customer } from "../types/customers";
import {
  Alert,
  Button,
  Card,
  DataTable,
  Dialog,
  EmptyState,
  FilterBar,
  FormField,
  Input,
  PageHeader,
  Pagination,
  Select,
  StatusBadge,
  TableSkeleton,
  Textarea,
} from "../components/ui";

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function CustomerManagementPage() {
  const { user } = useAuth();
  const isSuperAdmin = user?.role === "superadmin";
  const canWrite = user?.role === "superadmin" || user?.role === "company_admin";

  const [customers, setCustomers] = useState<Customer[]>([]);
  const [totalItems, setTotalItems] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [companyFilter, setCompanyFilter] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [isLoading, setIsLoading] = useState(false);
  const [pageError, setPageError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<Customer | null>(null);
  const [viewing, setViewing] = useState<Customer | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [togglingId, setTogglingId] = useState<string | null>(null);
  const inFlightRef = useRef(false);

  const [formCompanyId, setFormCompanyId] = useState("");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [contactPerson, setContactPerson] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [billingAddress, setBillingAddress] = useState("");
  const [shippingAddress, setShippingAddress] = useState("");
  const [taxId, setTaxId] = useState("");
  const [notes, setNotes] = useState("");
  const [isActive, setIsActive] = useState(true);

  useEffect(() => {
    if (isSuperAdmin) {
      listCompaniesRequest().then(setCompanies).catch(() => {});
    }
  }, [isSuperAdmin]);

  useEffect(() => {
    setPage(1);
  }, [companyFilter, search, statusFilter]);

  const loadCustomers = useCallback(async () => {
    setIsLoading(true);
    setPageError(null);
    try {
      const data = await listCustomersPaginatedRequest({
        company_id: isSuperAdmin && companyFilter ? companyFilter : undefined,
        search: search || undefined,
        is_active: statusFilter === "all" ? undefined : statusFilter === "active",
        page,
        page_size: pageSize,
      });
      const maxPage = Math.max(1, data.total_pages);
      if (page > maxPage) {
        setPage(maxPage);
        return;
      }
      setCustomers(data.items);
      setTotalItems(data.total);
    } catch (err) {
      setPageError(err instanceof ApiError ? err.message : "Failed to load customers.");
    } finally {
      setIsLoading(false);
    }
  }, [isSuperAdmin, companyFilter, search, statusFilter, page, pageSize]);

  useEffect(() => {
    loadCustomers();
  }, [loadCustomers]);

  const openCreate = () => {
    setEditing(null);
    setFormCompanyId(companyFilter);
    setCode("");
    setName("");
    setContactPerson("");
    setEmail("");
    setPhone("");
    setBillingAddress("");
    setShippingAddress("");
    setTaxId("");
    setNotes("");
    setIsActive(true);
    setFormError(null);
    setDialogOpen(true);
  };

  const openEdit = (c: Customer) => {
    setEditing(c);
    setFormCompanyId(c.company_id);
    setCode(c.code);
    setName(c.name);
    setContactPerson(c.contact_person ?? "");
    setEmail(c.email ?? "");
    setPhone(c.phone ?? "");
    setBillingAddress(c.billing_address ?? "");
    setShippingAddress(c.shipping_address ?? "");
    setTaxId(c.tax_id ?? "");
    setNotes(c.notes ?? "");
    setIsActive(c.is_active);
    setFormError(null);
    setDialogOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;
    setFormError(null);

    if (isSuperAdmin && !editing && !formCompanyId) {
      setFormError("Please select a company.");
      return;
    }
    const trimmedCode = code.trim().toUpperCase();
    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    if (!trimmedCode) {
      setFormError("Customer code is required.");
      return;
    }
    if (!trimmedName) {
      setFormError("Customer name is required.");
      return;
    }
    if (trimmedEmail && !EMAIL_RE.test(trimmedEmail)) {
      setFormError("Please enter a valid email address.");
      return;
    }

    inFlightRef.current = true;
    setIsSaving(true);
    try {
      if (editing) {
        const updated = await updateCustomerRequest(editing.id, {
          code: trimmedCode,
          name: trimmedName,
          contact_person: contactPerson.trim() || null,
          email: trimmedEmail || null,
          phone: phone.trim() || null,
          billing_address: billingAddress.trim() || null,
          shipping_address: shippingAddress.trim() || null,
          tax_id: taxId.trim() || null,
          notes: notes.trim() || null,
        });
        setNotice(`Updated customer ${updated.name}.`);
      } else {
        const created = await createCustomerRequest({
          company_id: isSuperAdmin ? formCompanyId : undefined,
          code: trimmedCode,
          name: trimmedName,
          contact_person: contactPerson.trim() || null,
          email: trimmedEmail || null,
          phone: phone.trim() || null,
          billing_address: billingAddress.trim() || null,
          shipping_address: shippingAddress.trim() || null,
          tax_id: taxId.trim() || null,
          notes: notes.trim() || null,
          is_active: isActive,
        });
        setNotice(`Created customer ${created.name}.`);
      }
      setDialogOpen(false);
      await loadCustomers();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Failed to save customer.");
    } finally {
      inFlightRef.current = false;
      setIsSaving(false);
    }
  };

  const toggleStatus = async (c: Customer) => {
    if (togglingId) return;
    setPageError(null);
    setTogglingId(c.id);
    try {
      await updateCustomerStatusRequest(c.id, !c.is_active);
      setNotice(`${c.name} marked as ${!c.is_active ? "Active" : "Inactive"}.`);
      await loadCustomers();
    } catch (err) {
      setPageError(err instanceof ApiError ? err.message : "Failed to update status.");
    } finally {
      setTogglingId(null);
    }
  };

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="Customers"
        subtitle="Manage customer accounts, contacts, and addresses for Sales Orders."
        actions={
          canWrite ? (
            <Button onClick={openCreate}>
              <Plus size={16} /> New Customer
            </Button>
          ) : undefined
        }
      />

      {notice && (
        <Alert variant="success" onDismiss={() => setNotice(null)}>
          {notice}
        </Alert>
      )}
      {pageError && (
        <Alert variant="danger" onDismiss={() => setPageError(null)}>
          {pageError}
        </Alert>
      )}

      <FilterBar
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search name, code, email, or phone..."
      >
        {isSuperAdmin && (
          <Select value={companyFilter} onChange={(e) => setCompanyFilter(e.target.value)}>
            <option value="">All companies</option>
            {companies.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} ({c.code})
              </option>
            ))}
          </Select>
        )}
        <Select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as "all" | "active" | "inactive")}
        >
          <option value="all">All statuses</option>
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
        </Select>
      </FilterBar>

      <Card>
        {isLoading ? (
          <TableSkeleton rows={5} columns={7} />
        ) : customers.length === 0 ? (
          <EmptyState
            title="No customers found"
            description="Add your first customer to start creating Sales Orders."
            action={
              canWrite ? (
                <Button onClick={openCreate}>
                  <Plus size={16} /> New Customer
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
          <DataTable>
            <thead>
              <tr>
                <th>Code</th>
                <th>Name</th>
                <th>Contact</th>
                <th>Email</th>
                <th>Phone</th>
                <th>Status</th>
                <th style={{ textAlign: "right" }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {customers.map((c) => (
                <tr key={c.id}>
                  <td><strong className="sp-mono-code">{c.code}</strong></td>
                  <td>{c.name}</td>
                  <td>{c.contact_person ?? "—"}</td>
                  <td>{c.email ?? "—"}</td>
                  <td>{c.phone ?? "—"}</td>
                  <td>
                    <StatusBadge variant={c.is_active ? "success" : "neutral"} dot>
                      {c.is_active ? "Active" : "Inactive"}
                    </StatusBadge>
                  </td>
                  <td>
                    <div style={{ display: "flex", gap: "var(--space-1)", justifyContent: "flex-end", flexWrap: "nowrap" }}>
                      <Button variant="ghost" size="sm" onClick={() => setViewing(c)}>
                        <Eye size={14} /> View
                      </Button>
                      {canWrite && (
                        <>
                          <Button variant="ghost" size="sm" onClick={() => openEdit(c)}>
                            <Edit3 size={14} /> Edit
                          </Button>
                          <Button
                            variant="secondary"
                            size="sm"
                            isLoading={togglingId === c.id}
                            disabled={togglingId !== null && togglingId !== c.id}
                            onClick={() => toggleStatus(c)}
                          >
                            <Power size={14} /> {c.is_active ? "Deactivate" : "Activate"}
                          </Button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </DataTable>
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
      </Card>

      {/* Customer Details Dialog */}
      <Dialog
        open={viewing !== null}
        onClose={() => setViewing(null)}
        title={viewing ? `${viewing.name} (${viewing.code})` : "Customer Details"}
        description="Read-only customer master record."
        size="md"
        footer={
          <>
            {viewing && canWrite && (
              <Button
                variant="secondary"
                onClick={() => {
                  const target = viewing;
                  setViewing(null);
                  openEdit(target);
                }}
              >
                <Edit3 size={14} /> Edit Customer
              </Button>
            )}
            <Button onClick={() => setViewing(null)}>Close</Button>
          </>
        }
      >
        {viewing && (
          <div className="sp-inventory-stack">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span className="sp-muted">Status</span>
              <StatusBadge variant={viewing.is_active ? "success" : "neutral"} dot>
                {viewing.is_active ? "Active" : "Inactive"}
              </StatusBadge>
            </div>
            <div className="sp-po-summary-box">
              <div className="sp-po-summary-row"><span>Code</span><strong className="sp-mono-code">{viewing.code}</strong></div>
              <div className="sp-po-summary-row"><span>Contact Person</span><span>{viewing.contact_person ?? "—"}</span></div>
              <div className="sp-po-summary-row"><span>Email</span><span>{viewing.email ?? "—"}</span></div>
              <div className="sp-po-summary-row"><span>Phone</span><span>{viewing.phone ?? "—"}</span></div>
              <div className="sp-po-summary-row"><span>Tax / GST Number</span><span>{viewing.tax_id ?? "—"}</span></div>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "var(--space-3)" }}>
              <div>
                <div className="sp-muted" style={{ fontSize: "var(--text-xs)", marginBottom: 4 }}>Billing Address</div>
                <div>{viewing.billing_address ?? "—"}</div>
              </div>
              <div>
                <div className="sp-muted" style={{ fontSize: "var(--text-xs)", marginBottom: 4 }}>Shipping Address</div>
                <div>{viewing.shipping_address ?? "—"}</div>
              </div>
            </div>
            {viewing.notes && (
              <div>
                <div className="sp-muted" style={{ fontSize: "var(--text-xs)", marginBottom: 4 }}>Notes</div>
                <div>{viewing.notes}</div>
              </div>
            )}
            <div className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>
              Created: {new Date(viewing.created_at).toLocaleString()} · Updated: {new Date(viewing.updated_at).toLocaleString()}
            </div>
          </div>
        )}
      </Dialog>

      {/* Create / Edit Customer Dialog */}
      <Dialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        title={editing ? `Edit Customer — ${editing.code}` : "New Customer"}
        description="Customer records are scoped to a single company."
        size="lg"
        footer={
          <>
            <Button type="button" variant="secondary" onClick={() => setDialogOpen(false)} disabled={isSaving}>
              Cancel
            </Button>
            <Button type="submit" form="sp-customer-form" isLoading={isSaving}>
              {editing ? "Save Changes" : "Create Customer"}
            </Button>
          </>
        }
      >
        <form id="sp-customer-form" onSubmit={handleSave} className="sp-inventory-stack" noValidate>
          {formError && <Alert variant="danger">{formError}</Alert>}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "var(--space-3)" }}>
            {isSuperAdmin && !editing && (
              <FormField label="Company" required>
                <Select value={formCompanyId} onChange={(e) => setFormCompanyId(e.target.value)} required>
                  <option value="">Select company...</option>
                  {companies.filter((c) => c.is_active).map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.code})
                    </option>
                  ))}
                </Select>
              </FormField>
            )}
            <FormField label="Customer Code" required>
              <Input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="CUST-001" required />
            </FormField>
            <FormField label="Customer Name" required>
              <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Acme Retail Pvt Ltd" required />
            </FormField>
            <FormField label="Contact Person">
              <Input value={contactPerson} onChange={(e) => setContactPerson(e.target.value)} />
            </FormField>
            <FormField label="Email">
              <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="contact@company.com" />
            </FormField>
            <FormField label="Phone">
              <Input value={phone} onChange={(e) => setPhone(e.target.value)} />
            </FormField>
            <FormField label="Tax / GST Number">
              <Input value={taxId} onChange={(e) => setTaxId(e.target.value)} />
            </FormField>
            {!editing && (
              <FormField label="Status">
                <Select value={isActive ? "active" : "inactive"} onChange={(e) => setIsActive(e.target.value === "active")}>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </Select>
              </FormField>
            )}
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "var(--space-3)" }}>
            <FormField label="Billing Address">
              <Textarea rows={2} value={billingAddress} onChange={(e) => setBillingAddress(e.target.value)} />
            </FormField>
            <FormField label="Shipping Address">
              <Textarea rows={2} value={shippingAddress} onChange={(e) => setShippingAddress(e.target.value)} />
            </FormField>
          </div>
          <FormField label="Notes">
            <Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </FormField>
        </form>
      </Dialog>
    </div>
  );
}
