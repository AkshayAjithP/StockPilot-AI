import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AlertCircle, CheckCircle2, Eye, EyeOff } from "lucide-react";
import { ApiError } from "../api/client";
import { resetPasswordRequest } from "../api/invitations";
import { BrandMark } from "../components/ui/BrandMark";
import { Button } from "../components/ui/Button";

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";

  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSuccess(null);

    if (!token) {
      setError("This password reset link is missing a valid token.");
      return;
    }
    if (newPassword.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    if (!/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      setError("Password must include at least one letter and one number.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("New password and confirmation password do not match.");
      return;
    }

    setIsSubmitting(true);
    try {
      const res = await resetPasswordRequest({
        token,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      setSuccess(res.message);
      setNewPassword("");
      setConfirmPassword("");
    } catch (err: unknown) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Unable to reset your password. Please request a new reset link."
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="sp-login-page">
      <main className="sp-login-main" style={{ width: "100%" }}>
        <div className="sp-login-card" style={{ maxWidth: 440, margin: "0 auto" }}>
          <div style={{ marginBottom: "var(--space-4)" }}>
            <BrandMark />
          </div>
          <h1 className="sp-login-heading">Reset password</h1>
          <p className="sp-login-subtitle">
            Choose a strong password (at least 8 characters with a letter and a number).
          </p>

          {!token && !success ? (
            <div className="sp-alert sp-alert-danger" role="alert">
              <AlertCircle size={18} aria-hidden="true" />
              <span>This password reset link is invalid or incomplete.</span>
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
          ) : (
            <form className="sp-login-form" onSubmit={handleSubmit} noValidate>
              {error && (
                <div className="sp-alert sp-alert-danger" role="alert">
                  <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                  <span>{error}</span>
                </div>
              )}

              <div className="sp-field">
                <label htmlFor="reset-new-password" className="sp-label">
                  New password
                </label>
                <div className="sp-input-wrap">
                  <input
                    id="reset-new-password"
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
                <label htmlFor="reset-confirm-password" className="sp-label">
                  Confirm new password
                </label>
                <div className="sp-input-wrap">
                  <input
                    id="reset-confirm-password"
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
                {isSubmitting ? "Resetting password…" : "Reset password"}
              </Button>
            </form>
          )}

          <p className="sp-login-note" style={{ marginTop: "var(--space-4)" }}>
            <Link to="/login">Back to sign in</Link>
          </p>
        </div>
      </main>
    </div>
  );
}
