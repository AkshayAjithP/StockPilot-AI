import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AlertCircle, CheckCircle2, Eye, EyeOff } from "lucide-react";
import { ApiError } from "../api/client";
import {
  acceptInvitationRequest,
  validateInvitationTokenRequest,
  type InvitationValidateResponse,
} from "../api/invitations";
import { BrandMark } from "../components/ui/BrandMark";
import { Button } from "../components/ui/Button";
import { Spinner } from "../components/ui/Spinner";

function formatRole(role: string): string {
  return role
    .split("_")
    .map((p) => p.charAt(0).toUpperCase() + p.slice(1))
    .join(" ");
}

export function AcceptInvitationPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";

  const [details, setDetails] = useState<InvitationValidateResponse | null>(null);
  const [isValidating, setIsValidating] = useState(true);
  const [validateError, setValidateError] = useState<string | null>(null);

  const [fullName, setFullName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (!token) {
      setValidateError("This invitation link is missing a valid token.");
      setIsValidating(false);
      return;
    }
    let active = true;
    validateInvitationTokenRequest(token)
      .then((res) => {
        if (active) setDetails(res);
      })
      .catch((err: unknown) => {
        if (active) {
          setValidateError(
            err instanceof ApiError
              ? err.message
              : "This invitation link is invalid or has expired."
          );
        }
      })
      .finally(() => {
        if (active) setIsValidating(false);
      });
    return () => {
      active = false;
    };
  }, [token]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);

    if (!fullName.trim()) {
      setFormError("Full name is required.");
      return;
    }
    if (newPassword.length < 8) {
      setFormError("Password must be at least 8 characters long.");
      return;
    }
    if (!/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      setFormError("Password must include at least one letter and one number.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setFormError("New password and confirmation password do not match.");
      return;
    }

    setIsSubmitting(true);
    try {
      const res = await acceptInvitationRequest({
        token,
        full_name: fullName.trim(),
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      setSuccess(res.message);
    } catch (err: unknown) {
      setFormError(
        err instanceof ApiError ? err.message : "Unable to activate your account."
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="sp-login-page">
      <main className="sp-login-main" style={{ width: "100%" }}>
        <div className="sp-login-card" style={{ maxWidth: 460, margin: "0 auto" }}>
          <div style={{ marginBottom: "var(--space-4)" }}>
            <BrandMark />
          </div>
          <h1 className="sp-login-heading">Accept invitation</h1>

          {isValidating ? (
            <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "var(--space-4) 0" }}>
              <Spinner size={20} />
              <span>Validating invitation…</span>
            </div>
          ) : validateError ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} aria-hidden="true" />
                <span>{validateError}</span>
              </div>
              <Link to="/login" className="sp-btn sp-btn-secondary" style={{ textAlign: "center" }}>
                Go to sign in
              </Link>
            </div>
          ) : success ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
              <div className="sp-alert sp-alert-success" role="status">
                <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{success}</span>
              </div>
              <Link to="/login" className="sp-btn sp-btn-primary" style={{ textAlign: "center" }}>
                Sign in
              </Link>
            </div>
          ) : details ? (
            <form className="sp-login-form" onSubmit={handleSubmit} noValidate>
              <p className="sp-login-subtitle">
                You&apos;ve been invited to join <strong>{details.company_name}</strong> as{" "}
                <strong>{formatRole(details.role)}</strong> ({details.email}).
              </p>

              {formError && (
                <div className="sp-alert sp-alert-danger" role="alert">
                  <AlertCircle size={18} aria-hidden="true" />
                  <span>{formError}</span>
                </div>
              )}

              <div className="sp-field">
                <label htmlFor="invite-full-name" className="sp-label">
                  Full name
                </label>
                <input
                  id="invite-full-name"
                  type="text"
                  className="sp-input"
                  placeholder="Enter your full name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  disabled={isSubmitting}
                />
              </div>

              <div className="sp-field">
                <label htmlFor="invite-new-password" className="sp-label">
                  New password
                </label>
                <div className="sp-input-wrap">
                  <input
                    id="invite-new-password"
                    type={showNew ? "text" : "password"}
                    autoComplete="new-password"
                    className="sp-input sp-input-has-end"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    disabled={isSubmitting}
                  />
                  <button
                    type="button"
                    className="sp-input-end-btn"
                    onClick={() => setShowNew((p) => !p)}
                    aria-label={showNew ? "Hide new password" : "Show new password"}
                  >
                    {showNew ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
              </div>

              <div className="sp-field">
                <label htmlFor="invite-confirm-password" className="sp-label">
                  Confirm password
                </label>
                <div className="sp-input-wrap">
                  <input
                    id="invite-confirm-password"
                    type={showConfirm ? "text" : "password"}
                    autoComplete="new-password"
                    className="sp-input sp-input-has-end"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    disabled={isSubmitting}
                  />
                  <button
                    type="button"
                    className="sp-input-end-btn"
                    onClick={() => setShowConfirm((p) => !p)}
                    aria-label={showConfirm ? "Hide confirm password" : "Show confirm password"}
                  >
                    {showConfirm ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
              </div>

              <Button type="submit" fullWidth isLoading={isSubmitting}>
                {isSubmitting ? "Activating account…" : "Activate account"}
              </Button>
            </form>
          ) : null}
        </div>
      </main>
    </div>
  );
}
