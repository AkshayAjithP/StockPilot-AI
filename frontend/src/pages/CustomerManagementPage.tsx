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
  Dialog,
  EmailText,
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

      <Card padding="none" className="sp-list-panel">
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
          <div className="sp-table-wrap">
            <table className="sp-table sp-ruled-list sp-doc-table sp-master-table" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  <th role="columnheader">Code</th>
                  <th role="columnheader">Name</th>
                  <th role="columnheader">Contact</th>
                  <th role="columnheader">Email</th>
                  <th role="columnheader">Phone</th>
                  <th role="columnheader">Status</th>
                  <th role="columnheader">Actions</th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {customers.map((c) => (
                  <tr role="row" key={c.id}>
                    <td role="cell" className="sp-rec-code" data-label="Code"><strong className="sp-mono-code">{c.code}</strong></td>
                    <td role="cell" className="sp-rec-lead"><strong>{c.name}</strong></td>
                    <td role="cell" data-label="Contact">{c.contact_person ?? "—"}</td>
                    <td role="cell" className="sp-rec-email is-wide" data-label="Email">{c.email ? <EmailText email={c.email} /> : "—"}</td>
                    <td role="cell" className="sp-rec-phone" data-label="Phone">{c.phone ?? "—"}</td>
                    <td role="cell" className="sp-rec-mark">
                      <StatusBadge variant={c.is_active ? "success" : "neutral"} dot>
                        {c.is_active ? "Active" : "Inactive"}
                      </StatusBadge>
                    </td>
                    <td role="cell" className="sp-doc-actions">
                      <div>
                        <Button variant="ghost" size="sm" onClick={() => setViewing(c)}>
                          <Eye size={14} /> View
                        </Button>
                        {canWrite && (
                          <>
                            <Button variant="ghost" size="sm" onClick={() => openEdit(c)}>
                              <Edit3 size={14} /> Edit
                            </Button>
                            <Button
                              variant="ghost"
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
            <Button variant="secondary" onClick={() => setViewing(null)}>Close</Button>
            {viewing && canWrite && (
              <Button
                variant="primary"
                onClick={() => {
                  const target = viewing;
                  setViewing(null);
                  openEdit(target);
                }}
              >
                <Edit3 size={14} /> Edit Customer
              </Button>
            )}
          </>
        }
      >
        {viewing && (
          <div className="sp-doc">
            <div className="sp-doc-header">
              <div className="sp-doc-bar">
                <div className="sp-doc-facts">
                  <span>Status</span>
                  <StatusBadge variant={viewing.is_active ? "success" : "neutral"} dot>
                    {viewing.is_active ? "Active" : "Inactive"}
                  </StatusBadge>
                </div>
              </div>
            </div>
            <dl className="sp-doc-details">
              <div><dt>Code</dt><dd className="sp-mono-code">{viewing.code}</dd></div>
              <div><dt>Contact Person</dt><dd>{viewing.contact_person ?? "—"}</dd></div>
              <div><dt>Email</dt><dd>{viewing.email ?? "—"}</dd></div>
              <div><dt>Phone</dt><dd>{viewing.phone ?? "—"}</dd></div>
              <div className="is-wide"><dt>Tax / GST Number</dt><dd>{viewing.tax_id ?? "—"}</dd></div>
              <div><dt>Billing Address</dt><dd>{viewing.billing_address ?? "—"}</dd></div>
              <div><dt>Shipping Address</dt><dd>{viewing.shipping_address ?? "—"}</dd></div>
              {viewing.notes && (
                <div className="is-wide"><dt>Notes</dt><dd>{viewing.notes}</dd></div>
              )}
            </dl>
            <p className="sp-doc-note">
              Created: {new Date(viewing.created_at).toLocaleString()} · Updated: {new Date(viewing.updated_at).toLocaleString()}
            </p>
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
        <form id="sp-customer-form" onSubmit={handleSave} className="sp-form-stack" noValidate>
          {formError && <Alert variant="danger">{formError}</Alert>}
          <div className="sp-form-section">
            <h4 className="sp-form-section-title">Customer details</h4>
            <div className="sp-form-grid">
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
          </div>
          <div className="sp-form-section">
            <h4 className="sp-form-section-title">Contact details</h4>
            <div className="sp-form-grid">
              <FormField label="Contact Person">
                <Input value={contactPerson} onChange={(e) => setContactPerson(e.target.value)} />
              </FormField>
              <FormField label="Email">
                <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="contact@company.com" />
              </FormField>
              <FormField label="Phone">
                <Input value={phone} onChange={(e) => setPhone(e.target.value)} />
              </FormField>
            </div>
          </div>
          <div className="sp-form-section">
            <h4 className="sp-form-section-title">Addresses and notes</h4>
            <div className="sp-form-grid">
              <FormField label="Billing Address">
                <Textarea rows={2} value={billingAddress} onChange={(e) => setBillingAddress(e.target.value)} />
              </FormField>
              <FormField label="Shipping Address">
                <Textarea rows={2} value={shippingAddress} onChange={(e) => setShippingAddress(e.target.value)} />
              </FormField>
              <FormField label="Notes">
                <Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
              </FormField>
            </div>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
