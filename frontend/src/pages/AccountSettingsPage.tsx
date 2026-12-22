import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { AlertCircle, CheckCircle2, Eye, EyeOff, KeyRound, UserCheck } from "lucide-react";
import { changePasswordRequest, updateUsernameRequest } from "../api/auth";
import { ApiError } from "../api/client";
import { ActiveSessionsSection } from "../components/account/ActiveSessionsSection";
import { Button } from "../components/ui/Button";
import { useAuth } from "../context/AuthContext";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function AccountSettingsPage() {
  const { user, setAuthenticatedUser, clearSession } = useAuth();
  const navigate = useNavigate();

  // Profile Information (username / email)
  const [newEmail, setNewEmail] = useState(user?.email ?? "");
  const [emailError, setEmailError] = useState<string | null>(null);
  const [emailSuccess, setEmailSuccess] = useState<string | null>(null);
  const [isSavingEmail, setIsSavingEmail] = useState(false);

  // Change Password
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showCurrentPassword, setShowCurrentPassword] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [passwordErrors, setPasswordErrors] = useState<{
    current?: string;
    next?: string;
    confirm?: string;
  }>({});
  const [passwordFormError, setPasswordFormError] = useState<string | null>(null);
  const [passwordSuccess, setPasswordSuccess] = useState<string | null>(null);
  const [isSavingPassword, setIsSavingPassword] = useState(false);

  async function handleUsernameSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setEmailError(null);
    setEmailSuccess(null);

    const trimmed = newEmail.trim().toLowerCase();
    if (!trimmed) {
      setEmailError("Username (email address) is required.");
      return;
    }
    if (!EMAIL_PATTERN.test(trimmed)) {
      setEmailError("Enter a valid email address.");
      return;
    }

    setIsSavingEmail(true);
    try {
      const response = await updateUsernameRequest({ email: trimmed });
      setAuthenticatedUser(response.user, response.csrf_token);
      setNewEmail(response.user.email);
      setEmailSuccess("Username updated successfully.");
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setEmailError(err.message);
      } else {
        setEmailError("Unable to update username. Please try again.");
      }
    } finally {
      setIsSavingEmail(false);
    }
  }

  async function handlePasswordSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPasswordFormError(null);
    setPasswordSuccess(null);

    const errors: { current?: string; next?: string; confirm?: string } = {};
    if (!currentPassword) {
      errors.current = "Current password is required.";
    }
    if (!newPassword) {
      errors.next = "New password is required.";
    } else if (newPassword.length < 8) {
      errors.next = "New password must be at least 8 characters long.";
    } else if (!/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      errors.next = "New password must include at least one letter and one number.";
    } else if (currentPassword && newPassword === currentPassword) {
      errors.next = "New password must be different from your current password.";
    }
    if (!confirmPassword) {
      errors.confirm = "Please confirm your new password.";
    } else if (newPassword && confirmPassword !== newPassword) {
      errors.confirm = "New password and confirmation password do not match.";
    }

    setPasswordErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    setIsSavingPassword(true);
    try {
      const response = await changePasswordRequest({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      setPasswordSuccess(response.message);
      clearSession();
      navigate("/login", {
        replace: true,
        state: {
          notice: "Password updated successfully. All active sessions have been revoked. Please sign in again.",
        },
      });
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setPasswordFormError(err.message);
      } else {
        setPasswordFormError("Unable to update password. Please try again.");
      }
    } finally {
      setIsSavingPassword(false);
    }
  }

  return (
    <div>
      <div className="sp-page-header">
        <h1 className="sp-page-title">Account Settings</h1>
        <p className="sp-page-subtitle">
          Manage your login username and password for {user?.company?.name ?? "StockPilot AI"}.
        </p>
      </div>

      <div className="sp-settings-stack">
        {/* Profile Information */}
        <section className="sp-card" aria-labelledby="profile-info-heading">
          <div className="sp-settings-card-header">
            <div className="sp-settings-icon" aria-hidden="true">
              <UserCheck size={18} />
            </div>
            <div>
              <h2 id="profile-info-heading" className="sp-settings-card-title">
                Profile Information
              </h2>
              <p className="sp-settings-card-desc">
                Your current login username is <strong>{user?.email ?? "—"}</strong>.
              </p>
            </div>
          </div>

          <form className="sp-login-form sp-settings-form" onSubmit={handleUsernameSubmit} noValidate>
            {emailSuccess && (
              <div className="sp-alert sp-alert-success" role="status">
                <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{emailSuccess}</span>
              </div>
            )}

            {emailError && (
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{emailError}</span>
              </div>
            )}

            <div className="sp-field">
              <label htmlFor="account-email" className="sp-label">
                New username (email address)
              </label>
              <input
                id="account-email"
                name="email"
                type="email"
                autoComplete="email"
                value={newEmail}
                onChange={(e) => {
                  setNewEmail(e.target.value);
                  if (emailError) setEmailError(null);
                  if (emailSuccess) setEmailSuccess(null);
                }}
                aria-invalid={Boolean(emailError)}
                className={`sp-input ${emailError ? "sp-input-error" : ""}`}
                disabled={isSavingEmail}
                placeholder="name@company.com"
              />
            </div>

            <div className="sp-settings-actions">
              <Button type="submit" isLoading={isSavingEmail}>
                {isSavingEmail ? "Saving…" : "Save username"}
              </Button>
            </div>
          </form>
        </section>

        {/* Change Password */}
        <section className="sp-card" aria-labelledby="change-password-heading">
          <div className="sp-settings-card-header">
            <div className="sp-settings-icon" aria-hidden="true">
              <KeyRound size={18} />
            </div>
            <div>
              <h2 id="change-password-heading" className="sp-settings-card-title">
                Change Password
              </h2>
              <p className="sp-settings-card-desc">
                Changing your password will revoke all active sessions and require you to sign in again.
              </p>
            </div>
          </div>

          <form className="sp-login-form sp-settings-form" onSubmit={handlePasswordSubmit} noValidate>
            {passwordSuccess && (
              <div className="sp-alert sp-alert-success" role="status">
                <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{passwordSuccess}</span>
              </div>
            )}

            {passwordFormError && (
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{passwordFormError}</span>
              </div>
            )}

            <div className="sp-field">
              <label htmlFor="current-password" className="sp-label">
                Current password
              </label>
              <div className="sp-input-wrap">
                <input
                  id="current-password"
                  name="current_password"
                  type={showCurrentPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(e) => {
                    setCurrentPassword(e.target.value);
                    if (passwordErrors.current) {
                      setPasswordErrors((prev) => ({ ...prev, current: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(passwordErrors.current)}
                  className={`sp-input sp-input-has-end ${passwordErrors.current ? "sp-input-error" : ""}`}
                  disabled={isSavingPassword}
                  placeholder="Enter your current password"
                />
                <button
                  type="button"
                  className="sp-input-end-btn"
                  onClick={() => setShowCurrentPassword((prev) => !prev)}
                  aria-label={showCurrentPassword ? "Hide current password" : "Show current password"}
                  disabled={isSavingPassword}
                >
                  {showCurrentPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
              {passwordErrors.current && (
                <span className="sp-field-error" role="alert">
                  {passwordErrors.current}
                </span>
              )}
            </div>

            <div className="sp-field">
              <label htmlFor="new-password" className="sp-label">
                New password
              </label>
              <div className="sp-input-wrap">
                <input
                  id="new-password"
                  name="new_password"
                  type={showNewPassword ? "text" : "password"}
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={(e) => {
                    setNewPassword(e.target.value);
                    if (passwordErrors.next) {
                      setPasswordErrors((prev) => ({ ...prev, next: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(passwordErrors.next)}
                  className={`sp-input sp-input-has-end ${passwordErrors.next ? "sp-input-error" : ""}`}
                  disabled={isSavingPassword}
                  placeholder="Minimum 8 characters with letters and numbers"
                />
                <button
                  type="button"
                  className="sp-input-end-btn"
                  onClick={() => setShowNewPassword((prev) => !prev)}
                  aria-label={showNewPassword ? "Hide new password" : "Show new password"}
                  disabled={isSavingPassword}
                >
                  {showNewPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
              {passwordErrors.next && (
                <span className="sp-field-error" role="alert">
                  {passwordErrors.next}
                </span>
              )}
            </div>

            <div className="sp-field">
              <label htmlFor="confirm-password" className="sp-label">
                Confirm new password
              </label>
              <div className="sp-input-wrap">
                <input
                  id="confirm-password"
                  name="confirm_password"
                  type={showConfirmPassword ? "text" : "password"}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => {
                    setConfirmPassword(e.target.value);
                    if (passwordErrors.confirm) {
                      setPasswordErrors((prev) => ({ ...prev, confirm: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(passwordErrors.confirm)}
                  className={`sp-input sp-input-has-end ${passwordErrors.confirm ? "sp-input-error" : ""}`}
                  disabled={isSavingPassword}
                  placeholder="Re-enter your new password"
                />
                <button
                  type="button"
                  className="sp-input-end-btn"
                  onClick={() => setShowConfirmPassword((prev) => !prev)}
                  aria-label={showConfirmPassword ? "Hide confirm password" : "Show confirm password"}
                  disabled={isSavingPassword}
                >
                  {showConfirmPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
              {passwordErrors.confirm && (
                <span className="sp-field-error" role="alert">
                  {passwordErrors.confirm}
                </span>
              )}
            </div>

            <div className="sp-settings-actions">
              <Button type="submit" isLoading={isSavingPassword}>
                {isSavingPassword ? "Updating password…" : "Update password"}
              </Button>
            </div>
          </form>
        </section>

        {/* Active Sessions */}
        <ActiveSessionsSection />
      </div>
    </div>
  );
}
