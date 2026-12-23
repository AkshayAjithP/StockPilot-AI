import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { AlertCircle, CheckCircle2, MailPlus, RefreshCw, RotateCcw, XCircle } from "lucide-react";
import { ApiError } from "../../api/client";
import {
  createInvitationRequest,
  listInvitationsRequest,
  resendInvitationRequest,
  revokeInvitationRequest,
  type Invitation,
} from "../../api/invitations";
import { Button, Dialog, EmailText, EmptyState, StatusBadge, TableSkeleton } from "../../components/ui";
import { useAuth } from "../../context/AuthContext";
import type { UserManagementMetadata } from "../../types/users";

interface InvitationsPanelProps {
  metadata: UserManagementMetadata | null;
}

const ROLE_LABELS: Record<string, string> = {
  company_admin: "Company Admin",
  warehouse_manager: "Warehouse Manager",
  warehouse_staff: "Warehouse Staff",
};

function allowedInviteRoles(actorRole: string | undefined): string[] {
  if (actorRole === "superadmin") return ["company_admin"];
  if (actorRole === "company_admin") return ["warehouse_manager", "warehouse_staff"];
  if (actorRole === "warehouse_manager") return ["warehouse_staff"];
  return [];
}

function statusVariant(status: string): "primary" | "success" | "warning" | "danger" | "neutral" {
  if (status === "PENDING") return "primary";
  if (status === "ACCEPTED") return "success";
  if (status === "REVOKED") return "danger";
  if (status === "EXPIRED") return "warning";
  return "neutral";
}

function deliveryVariant(status: string): "success" | "danger" | "neutral" {
  if (status === "SENT") return "success";
  if (status === "FAILED") return "danger";
  return "neutral";
}

export function InvitationsPanel({ metadata }: InvitationsPanelProps) {
  const { user } = useAuth();
  const roles = useMemo(() => allowedInviteRoles(user?.role), [user?.role]);
  const isSuperAdmin = user?.role === "superadmin";

  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState(roles[0] ?? "warehouse_staff");
  const [companyId, setCompanyId] = useState("");
  const [warehouseIds, setWarehouseIds] = useState<string[]>([]);
  const [formError, setFormError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const loadInvitations = useCallback(async () => {
    if (roles.length === 0) return;
    setIsLoading(true);
    setError(null);
    try {
      const rows = await listInvitationsRequest();
      setInvitations(Array.isArray(rows) ? rows : []);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Unable to load invitations.");
    } finally {
      setIsLoading(false);
    }
  }, [roles.length]);

  useEffect(() => {
    void loadInvitations();
  }, [loadInvitations]);

  useEffect(() => {
    if (roles.length > 0 && !roles.includes(role)) {
      setRole(roles[0]);
    }
  }, [roles, role]);

  const activeCompanies = useMemo(
    () => (metadata?.companies ?? []).filter((c) => c.is_active !== false),
    [metadata?.companies]
  );

  const targetCompanyId = isSuperAdmin ? companyId : (user?.company?.id ?? "");
  const availableWarehouses = useMemo(
    () =>
      (metadata?.warehouses ?? []).filter(
        (w) => w.is_active !== false && (!targetCompanyId || w.company_id === targetCompanyId)
      ),
    [metadata?.warehouses, targetCompanyId]
  );

  function openModal() {
    setEmail("");
    setRole(roles[0] ?? "warehouse_staff");
    setCompanyId(activeCompanies[0]?.id ?? "");
    setWarehouseIds([]);
    setFormError(null);
    setModalOpen(true);
  }

  function toggleWarehouse(id: string) {
    if (role === "warehouse_staff") {
      setWarehouseIds([id]);
      return;
    }
    setWarehouseIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  }

  async function handleInviteSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setNotice(null);

    if (!email.trim()) {
      setFormError("Email address is required.");
      return;
    }
    if (isSuperAdmin && !companyId) {
      setFormError("Please select an active company.");
      return;
    }
    if (role === "warehouse_staff" && warehouseIds.length !== 1) {
      setFormError("Select exactly one active warehouse for Warehouse Staff.");
      return;
    }
    if (role === "warehouse_manager" && warehouseIds.length < 1) {
      setFormError("Select at least one active warehouse for Warehouse Manager.");
      return;
    }

    setIsSubmitting(true);
    try {
      const created = await createInvitationRequest({
        email: email.trim().toLowerCase(),
        role,
        company_id: isSuperAdmin ? companyId : undefined,
        assigned_warehouse_ids: role === "company_admin" ? [] : warehouseIds,
      });
      setModalOpen(false);
      setNotice(
        created.delivery_status === "SENT"
          ? `Invitation sent to ${created.email}.`
          : `Invitation created for ${created.email}, but email delivery failed: ${created.delivery_error ?? "check SMTP settings"}.`
      );
      await loadInvitations();
    } catch (err: unknown) {
      setFormError(err instanceof ApiError ? err.message : "Unable to create invitation.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleResend(id: string) {
    setBusyId(id);
    setError(null);
    setNotice(null);
    try {
      const updated = await resendInvitationRequest(id);
      setNotice(
        updated.delivery_status === "SENT"
          ? `Invitation resent to ${updated.email} (previous link invalidated).`
          : `Invitation regenerated for ${updated.email}, but email delivery failed.`
      );
      await loadInvitations();
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Unable to resend invitation.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleRevoke(id: string) {
    setBusyId(id);
    setError(null);
    setNotice(null);
    try {
      const updated = await revokeInvitationRequest(id);
      setNotice(`Invitation for ${updated.email} has been revoked.`);
      await loadInvitations();
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Unable to revoke invitation.");
    } finally {
      setBusyId(null);
    }
  }

  if (roles.length === 0) return null;

  return (
    <section
      className="sp-card sp-table-card sp-list-panel"
      aria-label="User invitations"
    >
      <div className="sp-card-header">
        <div>
          <h2 className="sp-card-title">
            Invitations
          </h2>
          <p className="sp-card-desc">
            Send single-use activation links (expire after 72 hours)
          </p>
        </div>
        <div className="sp-doc-buttons">
          <Button variant="secondary" onClick={() => void loadInvitations()} disabled={isLoading}>
            <RefreshCw size={14} aria-hidden="true" />
            <span>Refresh</span>
          </Button>
          <Button onClick={openModal}>
            <MailPlus size={15} aria-hidden="true" />
            <span>Invite User</span>
          </Button>
        </div>
      </div>

      {(error || notice) && (
        <div className="sp-list-note sp-inventory-stack">
          {error && (
            <div className="sp-alert sp-alert-danger" role="alert">
              <AlertCircle size={16} aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}
          {notice && (
            <div className="sp-alert sp-alert-success" role="status">
              <CheckCircle2 size={16} aria-hidden="true" />
              <span>{notice}</span>
            </div>
          )}
        </div>
      )}

      {invitations.length === 0 ? (
        isLoading ? (
          <div>
            <p className="sp-loading-note">Loading invitations…</p>
            <TableSkeleton />
          </div>
        ) : (
          <EmptyState icon={<MailPlus size={22} />} title="No invitations yet." />
        )
      ) : (
        <div className="sp-table-wrap">
          <table className="sp-table sp-ruled-list sp-doc-table sp-master-table" role="table">
            <thead role="rowgroup">
              <tr role="row">
                <th role="columnheader">Email</th>
                <th role="columnheader">Role</th>
                {isSuperAdmin && <th role="columnheader">Company</th>}
                <th role="columnheader">Status</th>
                <th role="columnheader">Delivery</th>
                <th role="columnheader">Expires</th>
                <th role="columnheader">Actions</th>
              </tr>
            </thead>
            <tbody role="rowgroup">
              {invitations.map((inv) => (
                <tr role="row" key={inv.id}>
                  <td role="cell" className="sp-rec-lead"><strong><EmailText email={inv.email} /></strong></td>
                  <td role="cell" data-label="Role">{ROLE_LABELS[inv.role] ?? inv.role}</td>
                  {isSuperAdmin && <td role="cell" className="is-wide" data-label="Company">{inv.company_name ?? "—"}</td>}
                  <td role="cell" className="sp-rec-mark">
                    <StatusBadge variant={statusVariant(inv.status)} dot>
                      {inv.status}
                    </StatusBadge>
                  </td>
                  <td role="cell" data-label="Delivery">
                    <StatusBadge variant={deliveryVariant(inv.delivery_status)}>
                      {inv.delivery_status}
                    </StatusBadge>
                    {inv.delivery_error && (
                      <div className="sp-delivery-error">
                        {inv.delivery_error}
                      </div>
                    )}
                  </td>
                  <td role="cell" className="sp-doc-date" data-label="Expires">{new Date(inv.expires_at).toLocaleString()}</td>
                  <td role="cell" className="sp-doc-actions">
                    {inv.status === "PENDING" ? (
                      <div>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleResend(inv.id)}
                          disabled={busyId === inv.id}
                        >
                          <RotateCcw size={13} aria-hidden="true" />
                          <span>Resend</span>
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleRevoke(inv.id)}
                          disabled={busyId === inv.id}
                        >
                          <XCircle size={13} aria-hidden="true" />
                          <span>Revoke</span>
                        </Button>
                      </div>
                    ) : (
                      <span className="sp-doc-meta">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Dialog
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Invite User"
        description="Send a secure single-use invitation link to activate a new account."
      >
        <form onSubmit={handleInviteSubmit} className="sp-form-stack">
          {formError && (
            <div className="sp-alert sp-alert-danger" role="alert">
              <AlertCircle size={16} aria-hidden="true" />
              <span>{formError}</span>
            </div>
          )}

          <div className="sp-field">
            <label htmlFor="invite-email" className="sp-label">Email address</label>
            <input
              id="invite-email"
              type="email"
              className="sp-input"
              placeholder="name@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={isSubmitting}
              required
            />
          </div>

          <div className="sp-field">
            <label htmlFor="invite-role" className="sp-label">Role</label>
            <select
              id="invite-role"
              className="sp-input"
              value={role}
              onChange={(e) => {
                setRole(e.target.value);
                setWarehouseIds([]);
              }}
              disabled={isSubmitting}
            >
              {roles.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABELS[r] ?? r}
                </option>
              ))}
            </select>
          </div>

          {isSuperAdmin && (
            <div className="sp-field">
              <label htmlFor="invite-company" className="sp-label">Company</label>
              <select
                id="invite-company"
                className="sp-input"
                value={companyId}
                onChange={(e) => {
                  setCompanyId(e.target.value);
                  setWarehouseIds([]);
                }}
                disabled={isSubmitting}
              >
                {activeCompanies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.code})
                  </option>
                ))}
              </select>
            </div>
          )}

          {role !== "company_admin" && (
            <div className="sp-field">
              <span className="sp-label">
                {role === "warehouse_staff" ? "Assigned warehouse (select 1)" : "Assigned warehouses (select 1+)"}
              </span>
              {availableWarehouses.length === 0 ? (
                <span className="sp-field-hint">
                  No active warehouses available in your scope.
                </span>
              ) : (
                <div className="sp-choice-list">
                  {availableWarehouses.map((w) => (
                    <label key={w.id} className="sp-checkbox-label">
                      <input
                        type={role === "warehouse_staff" ? "radio" : "checkbox"}
                        name="invite-warehouse"
                        checked={warehouseIds.includes(w.id)}
                        onChange={() => toggleWarehouse(w.id)}
                        disabled={isSubmitting}
                      />
                      <span>{w.name} ({w.code})</span>
                    </label>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className="sp-form-actions">
            <Button type="button" variant="secondary" onClick={() => setModalOpen(false)} disabled={isSubmitting}>
              Cancel
            </Button>
            <Button type="submit" isLoading={isSubmitting}>
              Send invitation
            </Button>
          </div>
        </form>
      </Dialog>
    </section>
  );
}
