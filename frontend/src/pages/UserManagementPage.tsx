import { useEffect, useState, type FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  ShieldAlert,
  UserPlus,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import {
  createUserRequest,
  listUsersRequest,
  updateUserStatusRequest,
} from "../api/users";
import { Button } from "../components/ui/Button";
import { Spinner } from "../components/ui/Spinner";
import { useAuth } from "../context/AuthContext";
import type { ManagedUser, UserRole } from "../types/users";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function formatRoleLabel(role: string): string {
  if (role === "superadmin") return "Super Admin";
  if (role === "user") return "User";
  return role;
}

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function UserManagementPage() {
  const { user: currentUser } = useAuth();
  const isSuperAdmin = currentUser?.role === "superadmin";

  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingUserId, setPendingUserId] = useState<string | null>(null);

  // Create user form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<UserRole>("user");
  const [showPassword, setShowPassword] = useState(false);
  const [formErrors, setFormErrors] = useState<{
    fullName?: string;
    email?: string;
    password?: string;
  }>({});
  const [createError, setCreateError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);

  useEffect(() => {
    if (!isSuperAdmin) {
      setIsLoading(false);
      return;
    }

    let active = true;
    setIsLoading(true);
    setLoadError(null);

    listUsersRequest()
      .then((data) => {
        if (!active) return;
        setUsers(data);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setLoadError(err.message);
        } else {
          setLoadError("Unable to load users. Please try again.");
        }
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [isSuperAdmin]);

  if (!isSuperAdmin) {
    return (
      <div>
        <div className="sp-page-header">
          <h1 className="sp-page-title">User Management</h1>
          <p className="sp-page-subtitle">Manage user accounts and access permissions.</p>
        </div>

        <section className="sp-card sp-placeholder-card" role="alert">
          <div className="sp-placeholder-icon" aria-hidden="true">
            <ShieldAlert size={24} />
          </div>
          <h2 className="sp-placeholder-title">Super Admin access required</h2>
          <p className="sp-placeholder-desc">
            Only authenticated Super Admins can view or manage user accounts.
          </p>
        </section>
      </div>
    );
  }

  function resetCreateForm() {
    setFullName("");
    setEmail("");
    setPassword("");
    setRole("user");
    setShowPassword(false);
    setFormErrors({});
    setCreateError(null);
  }

  async function handleCreateUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCreateError(null);
    setActionSuccess(null);
    setActionError(null);

    const errors: { fullName?: string; email?: string; password?: string } = {};
    const trimmedName = fullName.trim();
    const trimmedEmail = email.trim().toLowerCase();

    if (!trimmedName) {
      errors.fullName = "Full name is required.";
    }
    if (!trimmedEmail) {
      errors.email = "Email address is required.";
    } else if (!EMAIL_PATTERN.test(trimmedEmail)) {
      errors.email = "Enter a valid email address.";
    }
    if (!password) {
      errors.password = "Initial password is required.";
    } else if (password.length < 8) {
      errors.password = "Password must be at least 8 characters long.";
    } else if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) {
      errors.password = "Password must include at least one letter and one number.";
    }

    setFormErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    setIsCreating(true);
    try {
      const created = await createUserRequest({
        full_name: trimmedName,
        email: trimmedEmail,
        password,
        role,
      });
      setUsers((prev) => [created, ...prev]);
      resetCreateForm();
      setShowCreateForm(false);
      setActionSuccess(`Created user account for ${created.email}.`);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setCreateError(err.message);
      } else {
        setCreateError("Unable to create user. Please try again.");
      }
    } finally {
      setIsCreating(false);
    }
  }

  async function handleToggleStatus(target: ManagedUser) {
    setActionError(null);
    setActionSuccess(null);
    setPendingUserId(target.id);
    const nextActive = !target.is_active;

    try {
      const updated = await updateUserStatusRequest(target.id, { is_active: nextActive });
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setActionSuccess(
        `${updated.full_name} has been ${updated.is_active ? "activated" : "deactivated"}.`
      );
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setActionError(err.message);
      } else {
        setActionError("Unable to update user status. Please try again.");
      }
    } finally {
      setPendingUserId(null);
    }
  }

  return (
    <div>
      <div className="sp-page-header sp-page-header-row">
        <div>
          <h1 className="sp-page-title">User Management</h1>
          <p className="sp-page-subtitle">
            Create and manage accounts for {currentUser?.company.name ?? "your organization"}.
          </p>
        </div>

        <Button
          type="button"
          variant={showCreateForm ? "secondary" : "primary"}
          onClick={() => {
            if (showCreateForm) {
              resetCreateForm();
              setShowCreateForm(false);
            } else {
              setActionSuccess(null);
              setActionError(null);
              setShowCreateForm(true);
            }
          }}
        >
          {showCreateForm ? (
            <>
              <X size={16} aria-hidden="true" /> Cancel
            </>
          ) : (
            <>
              <UserPlus size={16} aria-hidden="true" /> Add User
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

        {showCreateForm && (
          <section className="sp-card" aria-labelledby="create-user-heading">
            <div className="sp-settings-card-header">
              <div className="sp-settings-icon" aria-hidden="true">
                <UserPlus size={18} />
              </div>
              <div>
                <h2 id="create-user-heading" className="sp-settings-card-title">
                  Create New User
                </h2>
                <p className="sp-settings-card-desc">
                  Provision a new account with an initial password and role.
                </p>
              </div>
            </div>

            <form className="sp-login-form sp-create-user-form" onSubmit={handleCreateUser} noValidate>
              {createError && (
                <div className="sp-alert sp-alert-danger" role="alert">
                  <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                  <span>{createError}</span>
                </div>
              )}

              <div className="sp-form-grid">
                <div className="sp-field">
                  <label htmlFor="create-full-name" className="sp-label">
                    Full name
                  </label>
                  <input
                    id="create-full-name"
                    name="full_name"
                    type="text"
                    value={fullName}
                    onChange={(e) => {
                      setFullName(e.target.value);
                      if (formErrors.fullName) setFormErrors((prev) => ({ ...prev, fullName: undefined }));
                    }}
                    placeholder="Alex Morgan"
                    className={`sp-input ${formErrors.fullName ? "sp-input-error" : ""}`}
                    disabled={isCreating}
                  />
                  {formErrors.fullName && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.fullName}
                    </span>
                  )}
                </div>

                <div className="sp-field">
                  <label htmlFor="create-email" className="sp-label">
                    Email address (username)
                  </label>
                  <input
                    id="create-email"
                    name="email"
                    type="email"
                    value={email}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      if (formErrors.email) setFormErrors((prev) => ({ ...prev, email: undefined }));
                    }}
                    placeholder="alex.morgan@company.com"
                    className={`sp-input ${formErrors.email ? "sp-input-error" : ""}`}
                    disabled={isCreating}
                  />
                  {formErrors.email && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.email}
                    </span>
                  )}
                </div>

                <div className="sp-field">
                  <label htmlFor="create-password" className="sp-label">
                    Initial password
                  </label>
                  <div className="sp-input-wrap">
                    <input
                      id="create-password"
                      name="password"
                      type={showPassword ? "text" : "password"}
                      autoComplete="new-password"
                      value={password}
                      onChange={(e) => {
                        setPassword(e.target.value);
                        if (formErrors.password) setFormErrors((prev) => ({ ...prev, password: undefined }));
                      }}
                      placeholder="Min 8 chars, letters and numbers"
                      className={`sp-input sp-input-has-end ${formErrors.password ? "sp-input-error" : ""}`}
                      disabled={isCreating}
                    />
                    <button
                      type="button"
                      className="sp-input-end-btn"
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={showPassword ? "Hide initial password" : "Show initial password"}
                      disabled={isCreating}
                    >
                      {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                    </button>
                  </div>
                  {formErrors.password && (
                    <span className="sp-field-error" role="alert">
                      {formErrors.password}
                    </span>
                  )}
                </div>

                <div className="sp-field">
                  <label htmlFor="create-role" className="sp-label">
                    Role
                  </label>
                  <select
                    id="create-role"
                    name="role"
                    value={role}
                    onChange={(e) => setRole(e.target.value as UserRole)}
                    className="sp-input"
                    disabled={isCreating}
                  >
                    <option value="user">User</option>
                    <option value="superadmin">Super Admin</option>
                  </select>
                </div>
              </div>

              <div className="sp-settings-actions">
                <Button type="submit" isLoading={isCreating}>
                  {isCreating ? "Creating user…" : "Create user"}
                </Button>
              </div>
            </form>
          </section>
        )}

        <section className="sp-card sp-table-card" aria-label="Organization users">
          {isLoading ? (
            <div className="sp-table-state" role="status">
              <Spinner size={20} />
              <span>Loading users…</span>
            </div>
          ) : loadError ? (
            <div className="sp-table-state">
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{loadError}</span>
              </div>
            </div>
          ) : users.length === 0 ? (
            <div className="sp-table-state">
              <span>No users found.</span>
            </div>
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Email / Username</th>
                    <th>Role</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th style={{ textAlign: "right" }}>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((entry) => {
                    const isSelf = entry.id === currentUser?.id;
                    const isBusy = pendingUserId === entry.id;
                    return (
                      <tr key={entry.id}>
                        <td>
                          <div className="sp-table-primary">
                            {entry.full_name}
                            {isSelf && <span className="sp-self-tag">You</span>}
                          </div>
                        </td>
                        <td className="sp-table-secondary">{entry.email}</td>
                        <td>
                          <span
                            className={`sp-badge ${
                              entry.role === "superadmin" ? "sp-badge-primary" : "sp-badge-neutral"
                            }`}
                          >
                            {formatRoleLabel(entry.role)}
                          </span>
                        </td>
                        <td>
                          <span
                            className={`sp-badge ${
                              entry.is_active ? "sp-badge-success" : "sp-badge-danger"
                            }`}
                          >
                            {entry.is_active ? "Active" : "Inactive"}
                          </span>
                        </td>
                        <td className="sp-table-secondary">{formatDate(entry.created_at)}</td>
                        <td style={{ textAlign: "right" }}>
                          <Button
                            type="button"
                            variant="secondary"
                            className="sp-btn-sm"
                            disabled={isSelf || isBusy}
                            title={
                              isSelf
                                ? "You cannot deactivate your own Super Admin account"
                                : undefined
                            }
                            onClick={() => handleToggleStatus(entry)}
                          >
                            {isBusy
                              ? "Saving…"
                              : entry.is_active
                                ? "Deactivate"
                                : "Activate"}
                          </Button>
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
