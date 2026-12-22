import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { AlertCircle, ArrowLeft, CheckCircle2 } from "lucide-react";
import { ApiError } from "../api/client";
import { forgotPasswordRequest } from "../api/invitations";
import { BrandMark } from "../components/ui/BrandMark";
import { Button } from "../components/ui/Button";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSuccess(null);

    const trimmed = email.trim().toLowerCase();
    if (!trimmed) {
      setError("Email address is required.");
      return;
    }
    if (!EMAIL_PATTERN.test(trimmed)) {
      setError("Enter a valid email address.");
      return;
    }

    setIsSubmitting(true);
    try {
      const res = await forgotPasswordRequest(trimmed);
      setSuccess(res.message);
    } catch (err: unknown) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Unable to process your request right now. Please try again."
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
          <h1 className="sp-login-heading">Forgot password</h1>
          <p className="sp-login-subtitle">
            Enter your account email and we&apos;ll send password reset instructions if an account exists.
          </p>

          <form className="sp-login-form" onSubmit={handleSubmit} noValidate>
            {error && (
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{error}</span>
              </div>
            )}
            {success && (
              <div className="sp-alert sp-alert-success" role="status">
                <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{success}</span>
              </div>
            )}

            <div className="sp-field">
              <label htmlFor="forgot-email" className="sp-label">
                Email address
              </label>
              <input
                id="forgot-email"
                type="email"
                autoComplete="email"
                className="sp-input"
                placeholder="name@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                disabled={isSubmitting}
              />
            </div>

            <Button type="submit" fullWidth isLoading={isSubmitting}>
              {isSubmitting ? "Sending instructions…" : "Send reset instructions"}
            </Button>
          </form>

          <p className="sp-login-note" style={{ marginTop: "var(--space-4)" }}>
            <Link to="/login" style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 500 }}>
              <ArrowLeft size={14} aria-hidden="true" />
              Back to sign in
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
