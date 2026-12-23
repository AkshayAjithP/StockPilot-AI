import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  Building2,
  Eye,
  Pencil,
  Plus,
  Shield,
  ShieldAlert,
  UserCheck,
  Users,
  UserX,
  Warehouse,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import {
  createUserRequest,
  getUserManagementMetadataRequest,
  listUsersPaginatedRequest,
  updateUserRequest,
  updateUserStatusRequest,
} from "../api/users";
import {
  Alert,
  Button,
  Card,
  CardHeader,
  CheckboxCard,
  Dialog,
  EmailText,
  EmptyState,
  FilterBar,
  FormField,
  Input,
  PageHeader,
  Pagination,
  PasswordInput,
  Select,
  StatusBadge,
  TableSkeleton,
} from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { InvitationsPanel } from "./users/InvitationsPanel";
import {
  ROLE_METADATA,
  formatRoleLabel,
  type ManagedUser,
  type UserManagementMetadata,
  type UserRole,
} from "../types/users";

const USER_MANAGER_ROLES = new Set([
  "superadmin",
  "company_admin",
  "warehouse_manager",
]);

const PASSWORD_POLICY_HINT =
  "At least 8 characters with uppercase, lowercase, and a number.";


interface FormErrors {
  fullName?: string;
  email?: string;
  password?: string;
  companyId?: string;
  warehouseIds?: string;
}

function getRoleBadgeVariant(
  role: string
): "neutral" {
  switch (role) {
    case "superadmin":
      return "neutral";
    case "company_admin":
      return "neutral";
    case "warehouse_manager":
      return "neutral";
    default:
      return "neutral";
  }
}

export function UserManagementPage() {
  const { user: currentUser } = useAuth();
  const canManageUsers = USER_MANAGER_ROLES.has(currentUser?.role ?? "");

  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [metadata, setMetadata] = useState<UserManagementMetadata | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Filters & Pagination
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("all");
  const [companyFilter, setCompanyFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [totalItems, setTotalItems] = useState(0);

  // Form state (create or edit)
  const [showForm, setShowForm] = useState(false);
  const [editingUser, setEditingUser] = useState<ManagedUser | null>(null);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<UserRole>("warehouse_staff");
  const [companyId, setCompanyId] = useState("");
  const [selectedWarehouseIds, setSelectedWarehouseIds] = useState<string[]>([]);
  const [isActive, setIsActive] = useState(true);

  const [formErrors, setFormErrors] = useState<FormErrors>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [togglingUserId, setTogglingUserId] = useState<string | null>(null);
  const [selectedUser, setSelectedUser] = useState<ManagedUser | null>(null);

  useEffect(() => {
    setPage(1);
  }, [search, roleFilter, companyFilter, statusFilter]);

  const loadData = useCallback(async () => {
    if (!canManageUsers) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setLoadError(null);
    try {
      const [metaData, userPage] = await Promise.all([
        getUserManagementMetadataRequest(),
        listUsersPaginatedRequest({
          search,
          role: roleFilter,
          company_id: companyFilter,
          is_active: statusFilter,
          page,
          page_size: pageSize,
        }),
      ]);
      setMetadata(metaData);
      const maxPage = Math.max(1, userPage.total_pages);
      if (page > maxPage) {
        setPage(maxPage);
        return;
      }
      setUsers(userPage.items);
      setTotalItems(userPage.total);
    } catch (err) {
      setLoadError(
        err instanceof ApiError ? err.message : "Unable to load users and permissions."
      );
    } finally {
      setLoading(false);
    }
  }, [canManageUsers, search, roleFilter, companyFilter, statusFilter, page, pageSize]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const activeCompanies = useMemo(
    () => (metadata?.companies ?? []).filter((c) => c.is_active),
    [metadata]
  );

  const availableWarehousesForForm = useMemo(() => {
    if (!companyId) return [];
    const all = metadata?.warehouses ?? [];
    const existingSet = new Set(editingUser?.assigned_warehouse_ids ?? []);
    return all.filter(
      (w) =>
        w.company_id === companyId &&
        (w.is_active ||
          (editingUser !== null &&
            editingUser.company_id === companyId &&
            existingSet.has(w.id)))
    );
  }, [metadata, companyId, editingUser]);

  const companyActiveWarehouses = useMemo(() => {
    if (!companyId) return [];
    return (metadata?.warehouses ?? []).filter(
      (w) => w.company_id === companyId && w.is_active
    );
  }, [metadata, companyId]);

  const pagedUsers = users;

  const creatableRoles = metadata?.creatable_roles ?? [];
  const roleMeta = ROLE_METADATA[role];

  function openCreateForm() {
    const defaultRole: UserRole = creatableRoles.includes("warehouse_staff")
      ? "warehouse_staff"
      : (creatableRoles[0] ?? "warehouse_staff");
    const defaultCompany =
      defaultRole === "superadmin"
        ? ""
        : (currentUser?.company?.id ?? activeCompanies[0]?.id ?? "");

    setEditingUser(null);
    setFullName("");
    setEmail("");
    setPassword("");
    setRole(defaultRole);
    setCompanyId(defaultCompany);
    setSelectedWarehouseIds([]);
    setIsActive(true);
    setFormErrors({});
    setSubmitError(null);
    setShowForm(true);
    void getUserManagementMetadataRequest()
      .then(setMetadata)
      .catch(() => {});
  }

  function openEditForm(target: ManagedUser) {
    const targetRole: UserRole =
      target.role in ROLE_METADATA
        ? (target.role as UserRole)
        : (creatableRoles[0] ?? "warehouse_staff");

    setEditingUser(target);
    setFullName(target.full_name);
    setEmail(target.email);
    setPassword("");
    setRole(targetRole);
    setCompanyId(target.company_id ?? "");
    setSelectedWarehouseIds(target.assigned_warehouse_ids);
    setIsActive(target.is_active);
    setFormErrors({});
    setSubmitError(null);
    setShowForm(true);
    void getUserManagementMetadataRequest()
      .then(setMetadata)
      .catch(() => {});
  }

  function closeForm() {
    setShowForm(false);
    setEditingUser(null);
    setFormErrors({});
    setSubmitError(null);
  }

  function handleRoleChange(nextRole: UserRole) {
    setRole(nextRole);
    setFormErrors((prev) => ({ ...prev, warehouseIds: undefined }));
    if (nextRole === "superadmin" || nextRole === "company_admin") {
      setSelectedWarehouseIds([]);
    } else if (nextRole === "warehouse_staff" && selectedWarehouseIds.length > 1) {
      setSelectedWarehouseIds([selectedWarehouseIds[0]]);
    }
    if (nextRole === "superadmin") {
      setCompanyId("");
      setFormErrors((prev) => ({ ...prev, companyId: undefined }));
    } else if (!companyId) {
      setCompanyId(currentUser?.company?.id ?? activeCompanies[0]?.id ?? "");
    }
  }

  function handleCompanyChange(nextCompanyId: string) {
    setCompanyId(nextCompanyId);
    setSelectedWarehouseIds([]);
    setFormErrors((prev) => ({ ...prev, companyId: undefined, warehouseIds: undefined }));
  }

  function toggleWarehouse(warehouseId: string, checked: boolean) {
    setSelectedWarehouseIds((prev) =>
      checked
        ? Array.from(new Set([...prev, warehouseId]))
        : prev.filter((id) => id !== warehouseId)
    );
    setFormErrors((prev) => ({ ...prev, warehouseIds: undefined }));
  }

  function validateForm(): FormErrors {
    const errors: FormErrors = {};
    if (!fullName.trim()) {
      errors.fullName = "Full name is required.";
    }
    const cleanedEmail = email.trim();
    if (!cleanedEmail) {
      errors.email = "Email address is required.";
    } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanedEmail)) {
      errors.email = "Please enter a valid email address.";
    }

    if (!editingUser) {
      if (!password) {
        errors.password = "Initial password is required.";
      } else if (
        password.length < 8 ||
        !/[A-Z]/.test(password) ||
        !/[a-z]/.test(password) ||
        !/\d/.test(password)
      ) {
        errors.password = PASSWORD_POLICY_HINT;
      }
    }

    if (role !== "superadmin" && !companyId) {
      errors.companyId = "Company is required.";
    }

    const validWarehouseIds = new Set(availableWarehousesForForm.map((w) => w.id));
    const hasInvalidWarehouse = selectedWarehouseIds.some(
      (id) => !validWarehouseIds.has(id)
    );

    if (hasInvalidWarehouse && (role === "warehouse_manager" || role === "warehouse_staff")) {
      errors.warehouseIds = "Selected warehouses must belong to the selected company.";
    } else if (role === "warehouse_manager" && selectedWarehouseIds.length < 1) {
      errors.warehouseIds =
        "Warehouse Managers must be assigned to at least one warehouse.";
    } else if (role === "warehouse_staff" && selectedWarehouseIds.length !== 1) {
      errors.warehouseIds =
        "Warehouse Staff must be assigned to exactly one warehouse.";
    }

    return errors;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSubmitError(null);
    setActionMessage(null);
    setActionError(null);

    const errors = validateForm();
    setFormErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    const effectiveWarehouseIds =
      role === "superadmin" || role === "company_admin" ? [] : selectedWarehouseIds;

    setSubmitting(true);
    try {
      if (editingUser) {
        const updated = await updateUserRequest(editingUser.id, {
          full_name: fullName.trim(),
          email: email.trim(),
          role,
          company_id: role === "superadmin" ? null : companyId || null,
          warehouse_ids: effectiveWarehouseIds,
          is_active: isActive,
        });
        closeForm();
        setActionMessage(`Updated user ${updated.full_name} (${updated.email}).`);
        if (selectedUser?.id === updated.id) {
          setSelectedUser(updated);
        }
      } else {
        const created = await createUserRequest({
          full_name: fullName.trim(),
          email: email.trim(),
          password,
          role,
          company_id: role === "superadmin" ? null : companyId || null,
          warehouse_ids: effectiveWarehouseIds,
          is_active: isActive,
        });
        closeForm();
        setActionMessage(`Created user ${created.full_name} (${created.email}).`);
      }
      await loadData();
    } catch (err) {
      setSubmitError(
        err instanceof ApiError ? err.message : "Unable to save user account."
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleToggleStatus(target: ManagedUser) {
    setActionMessage(null);
    setActionError(null);
    setTogglingUserId(target.id);
    try {
      const updated = await updateUserStatusRequest(target.id, {
        is_active: !target.is_active,
      });
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      if (selectedUser?.id === updated.id) {
        setSelectedUser(updated);
      }
      setActionMessage(
        `${updated.full_name} has been ${updated.is_active ? "activated" : "deactivated"}.`
      );
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Unable to update user status."
      );
    } finally {
      setTogglingUserId(null);
    }
  }

  function renderWarehouseAccessSummary(target: ManagedUser) {
    if (target.role === "superadmin") {
      return <span className="sp-table-secondary">Platform-wide</span>;
    }
    if (target.role === "company_admin") {
      return <span className="sp-table-secondary">All company warehouses</span>;
    }
    if (target.assigned_warehouses.length === 0) {
      return <span className="sp-table-secondary">None assigned</span>;
    }
    return (
      <div className="sp-badge-row">
        {target.assigned_warehouses.map((wh) => (
          <StatusBadge key={wh.id} variant="neutral">
            {wh.code} · {wh.name}
          </StatusBadge>
        ))}
      </div>
    );
  }

  if (!canManageUsers) {
    return (
      <div className="sp-inventory-stack">
        <PageHeader
          title="User & Role Management"
          subtitle="Manage platform and warehouse access across roles, companies, and warehouse assignments."
        />
        <Card padding="none">
          <EmptyState
            icon={<ShieldAlert size={22} />}
            title="Access restricted"
            description="You do not have permission to access User Management. Contact a Super Admin, Company Admin, or Warehouse Manager."
          />
        </Card>
      </div>
    );
  }

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="User & Role Management"
        subtitle="Manage platform and warehouse access across roles, companies, and warehouse assignments."
        actions={
          !showForm && creatableRoles.length > 0 ? (
            <Button variant="primary" onClick={openCreateForm}>
              <Plus size={16} />
              <span>Add User</span>
            </Button>
          ) : undefined
        }
      />

      {actionMessage && (
        <Alert variant="success" onDismiss={() => setActionMessage(null)}>
          {actionMessage}
        </Alert>
      )}
      {actionError && (
        <Alert variant="danger" onDismiss={() => setActionError(null)}>
          {actionError}
        </Alert>
      )}

      {showForm && (
        <Card
          ariaLabel={editingUser ? "Edit user" : "Create user"}
        >
          <CardHeader
            title={
              editingUser
                ? `Edit User — ${editingUser.full_name}`
                : "Create New User"
            }
            description="Fields marked with * are required. Role and warehouse changes take effect immediately."
            action={
              <Button variant="ghost" size="sm" onClick={closeForm}>
                <X size={16} />
                <span>Cancel</span>
              </Button>
            }
          />

          {submitError && (
            <div className="sp-form-alert">
              <Alert variant="danger">{submitError}</Alert>
            </div>
          )}

          <form onSubmit={handleSubmit} className="sp-form-stack sp-record-form" noValidate>
            <div className="sp-form-section">
              <div className="sp-form-section-head">
                <h4 className="sp-form-section-title">Account Identity</h4>
                <p className="sp-form-section-desc">
                  Basic profile details and sign-in credentials.
                </p>
              </div>
              <div className="sp-form-grid">
                <FormField
                  label="Full Name"
                  htmlFor="user-full-name"
                  required
                  error={formErrors.fullName}
                >
                  <Input
                    id="user-full-name"
                    type="text"
                    value={fullName}
                    hasError={Boolean(formErrors.fullName)}
                    onChange={(e) => {
                      setFullName(e.target.value);
                      setFormErrors((prev) => ({ ...prev, fullName: undefined }));
                    }}
                    placeholder="e.g. Jordan Rivera"
                  />
                </FormField>

                <FormField
                  label="Email Address"
                  htmlFor="user-email"
                  required
                  error={formErrors.email}
                >
                  <Input
                    id="user-email"
                    type="email"
                    value={email}
                    hasError={Boolean(formErrors.email)}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      setFormErrors((prev) => ({ ...prev, email: undefined }));
                    }}
                    placeholder="e.g. jordan.rivera@company.com"
                  />
                </FormField>

                {!editingUser && (
                  <FormField
                    label="Initial Password"
                    htmlFor="user-password"
                    required
                    hint={PASSWORD_POLICY_HINT}
                    error={formErrors.password}
                  >
                    <PasswordInput
                      id="user-password"
                      value={password}
                      hasError={Boolean(formErrors.password)}
                      onChange={(e) => {
                        setPassword(e.target.value);
                        setFormErrors((prev) => ({ ...prev, password: undefined }));
                      }}
                      placeholder="Set initial password"
                    />
                  </FormField>
                )}
              </div>
            </div>

            <div className="sp-form-section">
              <div className="sp-form-section-head">
                <h4 className="sp-form-section-title">Role & Organization</h4>
                <p className="sp-form-section-desc">
                  Assign access level, tenant company, and account status.
                </p>
              </div>
              <div className="sp-form-grid">
                <FormField label="Role" htmlFor="user-role" required>
                  <Select
                    id="user-role"
                    value={role}
                    onChange={(e) => handleRoleChange(e.target.value as UserRole)}
                    disabled={editingUser?.id === currentUser?.id}
                  >
                    {creatableRoles.map((r) => (
                      <option key={r} value={r}>
                        {ROLE_METADATA[r].label}
                      </option>
                    ))}
                  </Select>
                </FormField>

                <FormField
                  label="Company"
                  htmlFor="user-company"
                  required={role !== "superadmin"}
                  error={formErrors.companyId}
                >
                  <Select
                    id="user-company"
                    value={role === "superadmin" ? "" : companyId}
                    hasError={Boolean(formErrors.companyId)}
                    onChange={(e) => handleCompanyChange(e.target.value)}
                    disabled={currentUser?.role !== "superadmin" || role === "superadmin"}
                  >
                    <option value="">
                      {role === "superadmin"
                        ? "Platform-wide (No company)"
                        : "Select company..."}
                    </option>
                    {(metadata?.companies ?? [])
                      .filter((c) => c.is_active || c.id === editingUser?.company_id)
                      .map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                          {c.code ? ` (${c.code})` : ""}
                          {!c.is_active ? " [Inactive]" : ""}
                        </option>
                      ))}
                  </Select>
                </FormField>

                <FormField label="Status" htmlFor="user-status" required>
                  <Select
                    id="user-status"
                    value={isActive ? "active" : "inactive"}
                    onChange={(e) => setIsActive(e.target.value === "active")}
                    disabled={editingUser?.id === currentUser?.id}
                  >
                    <option value="active">Active</option>
                    <option value="inactive">Inactive</option>
                  </Select>
                </FormField>
              </div>

              {roleMeta && (
                <div className="sp-role-hint-box">
                  <Shield size={16} className="sp-alert-icon" aria-hidden="true" />
                  <span>
                    <strong>{roleMeta.label}:</strong> {roleMeta.description}
                  </span>
                </div>
              )}
            </div>

            <div className="sp-form-section">
              <div className="sp-form-section-head">
                <h4 className="sp-form-section-title">Warehouse Access</h4>
                <p className="sp-form-section-desc">
                  Scope warehouse permissions based on the selected role.
                </p>
              </div>

              <FormField
                label="Warehouse Assignment"
                htmlFor={role === "warehouse_staff" ? "user-warehouse-single" : undefined}
                required={role === "warehouse_manager" || role === "warehouse_staff"}
                error={formErrors.warehouseIds}
              >
                {role === "superadmin" && (
                  <div className="sp-role-hint-box">
                    <Building2 size={16} className="sp-alert-icon" aria-hidden="true" />
                    <span>
                      Super Admins have platform-wide access across all companies and
                      warehouses without individual warehouse assignments.
                    </span>
                  </div>
                )}

                {role === "company_admin" && (
                  <div className="sp-role-hint-box is-stacked">
                    <div className="sp-role-hint-line">
                      <Building2 size={16} className="sp-alert-icon" aria-hidden="true" />
                      <span>
                        Company Admins automatically have access to all active warehouses in their
                        assigned company.
                      </span>
                    </div>
                    {companyId && (
                      <div className="sp-badge-row">
                        {companyActiveWarehouses.length === 0 ? (
                          <span>No active warehouses in the selected company yet.</span>
                        ) : (
                          companyActiveWarehouses.map((wh) => (
                            <StatusBadge key={wh.id} variant="neutral">
                              {wh.code} · {wh.name}
                            </StatusBadge>
                          ))
                        )}
                      </div>
                    )}
                  </div>
                )}

                {role === "warehouse_manager" && (
                  <>
                    {!companyId ? (
                      <div className="sp-role-hint-box">
                        <Warehouse size={16} className="sp-alert-icon" aria-hidden="true" />
                        <span>Select a company first to view its warehouses.</span>
                      </div>
                    ) : availableWarehousesForForm.length === 0 ? (
                      <div className="sp-role-hint-box">
                        <Warehouse size={16} className="sp-alert-icon" aria-hidden="true" />
                        <span>No active warehouses available for the selected company.</span>
                      </div>
                    ) : (
                      <div className="sp-check-grid">
                        {availableWarehousesForForm.map((wh) => (
                          <CheckboxCard
                            key={wh.id}
                            label={`${wh.code} · ${wh.name}`}
                            description={wh.is_active ? "Active warehouse" : "Inactive"}
                            checked={selectedWarehouseIds.includes(wh.id)}
                            onChange={(checked) => toggleWarehouse(wh.id, checked)}
                          />
                        ))}
                      </div>
                    )}
                  </>
                )}

                {role === "warehouse_staff" && (
                  <>
                    <Select
                      id="user-warehouse-single"
                      aria-label="Assigned Warehouse"
                      value={selectedWarehouseIds[0] ?? ""}
                      disabled={!companyId || availableWarehousesForForm.length === 0}
                      hasError={Boolean(formErrors.warehouseIds)}
                      onChange={(e) => {
                        const val = e.target.value;
                        setSelectedWarehouseIds(val ? [val] : []);
                        setFormErrors((prev) => ({ ...prev, warehouseIds: undefined }));
                      }}
                    >
                      <option value="">
                        {!companyId
                          ? "Select a company first..."
                          : availableWarehousesForForm.length === 0
                            ? "No active warehouses available"
                            : "Select a warehouse..."}
                      </option>
                      {availableWarehousesForForm.map((wh) => (
                        <option key={wh.id} value={wh.id}>
                          {wh.code} · {wh.name}
                          {!wh.is_active ? " (Inactive)" : ""}
                        </option>
                      ))}
                    </Select>
                    {companyId && availableWarehousesForForm.length === 0 && (
                      <div className="sp-role-hint-box">
                        <Warehouse size={16} className="sp-alert-icon" aria-hidden="true" />
                        <span>No active warehouses available for the selected company.</span>
                      </div>
                    )}
                  </>
                )}
              </FormField>
            </div>

            <div className="sp-form-actions">
              <Button type="button" variant="secondary" onClick={closeForm}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" isLoading={submitting}>
                {editingUser ? "Save Changes" : "Create User"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      <Card padding="none" className="sp-list-panel">
        <FilterBar
          searchValue={search}
          onSearchChange={setSearch}
          searchPlaceholder="Search name or email..."
          searchAriaLabel="Search users"
        >
          <Select
            className="sp-toolbar-select"
            aria-label="Filter by role"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
          >
            <option value="all">All Roles</option>
            <option value="superadmin">Super Admin</option>
            <option value="company_admin">Company Admin</option>
            <option value="warehouse_manager">Warehouse Manager</option>
            <option value="warehouse_staff">Warehouse Staff</option>
          </Select>

          {currentUser?.role === "superadmin" && (
            <Select
              className="sp-toolbar-select"
              aria-label="Filter by company"
              value={companyFilter}
              onChange={(e) => setCompanyFilter(e.target.value)}
            >
              <option value="all">All Companies</option>
              {(metadata?.companies ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          )}

          <Select
            className="sp-toolbar-select"
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="all">All Statuses</option>
            <option value="true">Active</option>
            <option value="false">Inactive</option>
          </Select>
        </FilterBar>

        {loading && <TableSkeleton rows={4} columns={6} />}

        {!loading && loadError && (
          <div className="sp-list-note">
            <Alert variant="danger">{loadError}</Alert>
          </div>
        )}

        {!loading && !loadError && users.length === 0 && (
          <EmptyState
            icon={<Users size={22} />}
            title="No users found"
            description="No user accounts matched the current search or filter criteria."
            action={
              creatableRoles.length > 0 && !showForm ? (
                <Button variant="secondary" size="sm" onClick={openCreateForm}>
                  <Plus size={14} />
                  <span>Add User</span>
                </Button>
              ) : undefined
            }
          />
        )}

        {!loading && !loadError && users.length > 0 && (
          <>
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-doc-table sp-master-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">User</th>
                    <th role="columnheader">Role</th>
                    <th role="columnheader">Company</th>
                    <th role="columnheader">Assigned Warehouses</th>
                    <th role="columnheader">Status</th>
                    <th role="columnheader">Created</th>
                    <th role="columnheader">Actions</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {pagedUsers.map((u) => {
                    const isSelf = u.id === currentUser?.id;
                    return (
                      <tr role="row" key={u.id}>
                        <td role="cell" className="sp-rec-lead">
                          <div className="sp-rec-name">
                            <strong>{u.full_name}</strong>
                            {isSelf && <span className="sp-self-tag">You</span>}
                          </div>
                          <div className="sp-table-subtext"><EmailText email={u.email} /></div>
                        </td>
                        <td role="cell" data-label="Role">
                          <StatusBadge variant={getRoleBadgeVariant(u.role)}>
                            {formatRoleLabel(u.role)}
                          </StatusBadge>
                        </td>
                        <td role="cell" className="sp-table-secondary is-wide" data-label="Company">
                          {u.company?.name ?? "—"}
                        </td>
                        <td role="cell" className="is-wide" data-label="Assigned Warehouses">{renderWarehouseAccessSummary(u)}</td>
                        <td role="cell" className="sp-rec-mark">
                          <StatusBadge
                            variant={u.is_active ? "success" : "neutral"}
                            dot
                          >
                            {u.is_active ? "Active" : "Inactive"}
                          </StatusBadge>
                        </td>
                        <td role="cell" className="sp-table-secondary sp-doc-date" data-label="Created">
                          {new Date(u.created_at).toLocaleDateString()}
                        </td>
                        <td role="cell" className="sp-doc-actions">
                          <div>
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => setSelectedUser(u)}
                            >
                              <Eye size={14} />
                              <span>Details</span>
                            </Button>
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => openEditForm(u)}
                            >
                              <Pencil size={14} />
                              <span>Edit</span>
                            </Button>
                            <Button
                              variant="ghost"
                              size="sm"
                              disabled={isSelf || togglingUserId === u.id}
                              isLoading={togglingUserId === u.id}
                              title={
                                isSelf
                                  ? "You cannot deactivate your own account"
                                  : undefined
                              }
                              onClick={() => handleToggleStatus(u)}
                            >
                              {u.is_active ? (
                                <>
                                  <UserX size={14} />
                                  <span>Deactivate</span>
                                </>
                              ) : (
                                <>
                                  <UserCheck size={14} />
                                  <span>Activate</span>
                                </>
                              )}
                            </Button>
                          </div>
                        </td>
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
      </Card>

      <Dialog
        open={selectedUser !== null}
        onClose={() => setSelectedUser(null)}
        title={selectedUser ? `User Details — ${selectedUser.full_name}` : "User Details"}
        description={selectedUser?.email}
        footer={
          selectedUser ? (
            <>
              <Button variant="secondary" onClick={() => setSelectedUser(null)}>
                Close
              </Button>
              <Button
                variant="primary"
                onClick={() => {
                  const target = selectedUser;
                  setSelectedUser(null);
                  openEditForm(target);
                }}
              >
                <Pencil size={14} />
                <span>Edit User</span>
              </Button>
            </>
          ) : undefined
        }
      >
        {selectedUser && (
          <div className="sp-detail-grid">
            <div className="sp-detail-item">
              <span className="sp-detail-label">Role</span>
              <span className="sp-detail-value">
                <StatusBadge variant={getRoleBadgeVariant(selectedUser.role)}>
                  {formatRoleLabel(selectedUser.role)}
                </StatusBadge>
              </span>
            </div>
            <div className="sp-detail-item">
              <span className="sp-detail-label">Status</span>
              <span className="sp-detail-value">
                <StatusBadge variant={selectedUser.is_active ? "success" : "neutral"} dot>
                  {selectedUser.is_active ? "Active" : "Inactive"}
                </StatusBadge>
              </span>
            </div>
            <div className="sp-detail-item">
              <span className="sp-detail-label">Company</span>
              <span className="sp-detail-value">
                {selectedUser.company?.name ?? "—"}
              </span>
            </div>
            <div className="sp-detail-item">
              <span className="sp-detail-label">Created</span>
              <span className="sp-detail-value">
                {new Date(selectedUser.created_at).toLocaleDateString()}
              </span>
            </div>
            <div className="sp-detail-item is-wide">
              <span className="sp-detail-label">Warehouse Access</span>
              <div className="sp-detail-value">
                {renderWarehouseAccessSummary(selectedUser)}
              </div>
            </div>
          </div>
        )}
      </Dialog>

      <InvitationsPanel metadata={metadata} />
    </div>
  );
}
