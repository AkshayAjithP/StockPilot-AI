"""Reusable SMTP email delivery service with responsive HTML + plain-text templates.

Never logs plaintext tokens, links containing tokens, or SMTP credentials.
Always constructs links from configured `settings.frontend_base_url` — never
from an untrusted request Host header.
"""

from dataclasses import dataclass
from email.message import EmailMessage
import html
import logging
import smtplib
from urllib.parse import quote, urlparse

from app.core.config import Settings

logger = logging.getLogger(__name__)


class EmailDeliveryError(Exception):
    """Raised when an email cannot be dispatched via the configured provider."""


@dataclass(frozen=True)
class EmailResult:
    sent: bool
    error: str | None = None


def build_frontend_link(settings: Settings, path: str, *, token: str) -> str:
    """Build an absolute frontend action link using the trusted configured base URL."""
    base = (settings.frontend_base_url or "").strip().rstrip("/")
    parsed = urlparse(base)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise EmailDeliveryError("FRONTEND_BASE_URL is invalid or not configured.")
    if settings.environment == "production" and parsed.scheme != "https":
        raise EmailDeliveryError("FRONTEND_BASE_URL must use HTTPS in production.")
    clean_path = path if path.startswith("/") else f"/{path}"
    return f"{base}{clean_path}?token={quote(token, safe='')}"


def _send_smtp_message(settings: Settings, message: EmailMessage) -> None:
    if not settings.smtp_enabled or not settings.smtp_host.strip():
        raise EmailDeliveryError("SMTP delivery is not configured.")

    host = settings.smtp_host.strip()
    port = settings.smtp_port
    if settings.smtp_use_ssl:
        with smtplib.SMTP_SSL(host, port, timeout=10) as server:
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
        return

    with smtplib.SMTP(host, port, timeout=10) as server:
        server.ehlo()
        if settings.smtp_use_tls:
            server.starttls()
            server.ehlo()
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(message)


def _deliver(
    settings: Settings,
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> EmailResult:
    msg = EmailMessage()
    sender_name = settings.smtp_from_name.strip() or "StockPilot AI"
    sender_addr = settings.smtp_from_email.strip()
    msg["From"] = f"{sender_name} <{sender_addr}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        _send_smtp_message(settings, msg)
        return EmailResult(sent=True)
    except EmailDeliveryError as exc:
        logger.warning("Email delivery skipped/failed: %s", str(exc))
        return EmailResult(sent=False, error=str(exc))
    except Exception as exc:
        logger.error("SMTP delivery error: %s", exc.__class__.__name__)
        return EmailResult(sent=False, error="Unable to deliver email right now.")


def send_invitation_email(
    settings: Settings,
    *,
    to_email: str,
    company_name: str,
    role_label: str,
    inviter_name: str,
    raw_token: str,
    expires_hours: int,
) -> EmailResult:
    link = build_frontend_link(settings, "/accept-invitation", token=raw_token)
    safe_company = html.escape(company_name)
    safe_role = html.escape(role_label)
    safe_inviter = html.escape(inviter_name)
    safe_link = html.escape(link, quote=True)

    subject = f"You're invited to join {company_name} on StockPilot AI"
    text_body = (
        f"Hello,\n\n"
        f"{inviter_name} invited you to join {company_name} on StockPilot AI as a {role_label}.\n\n"
        f"Accept your invitation and set your password (expires in {expires_hours} hours):\n"
        f"{link}\n\n"
        f"If you did not expect this invitation, you can safely ignore this email.\n"
    )
    html_body = f"""<!doctype html>
<html>
  <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background:#f8fafc; padding:24px; color:#0f172a;">
    <div style="max-width:560px; margin:0 auto; background:#ffffff; border:1px solid #e2e8f0; border-radius:12px; padding:28px;">
      <h1 style="font-size:20px; margin:0 0 12px;">Join {safe_company} on StockPilot AI</h1>
      <p style="font-size:14px; line-height:1.6; color:#334155;">
        <strong>{safe_inviter}</strong> has invited you to join <strong>{safe_company}</strong> as a <strong>{safe_role}</strong>.
      </p>
      <p style="margin:24px 0;">
        <a href="{safe_link}" style="display:inline-block; background:#2563eb; color:#ffffff; text-decoration:none; padding:12px 20px; border-radius:8px; font-weight:600; font-size:14px;">
          Accept Invitation &amp; Set Password
        </a>
      </p>
      <p style="font-size:12px; color:#64748b; line-height:1.5;">
        This single-use link expires in {expires_hours} hours. If you did not expect this invitation, you can ignore this email.
      </p>
    </div>
  </body>
</html>"""
    return _deliver(settings, to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


def send_password_reset_email(
    settings: Settings,
    *,
    to_email: str,
    full_name: str,
    raw_token: str,
    expires_minutes: int,
) -> EmailResult:
    link = build_frontend_link(settings, "/reset-password", token=raw_token)
    safe_name = html.escape(full_name or "there")
    safe_link = html.escape(link, quote=True)

    subject = "Reset your StockPilot AI password"
    text_body = (
        f"Hello {full_name or 'there'},\n\n"
        f"We received a request to reset your StockPilot AI password.\n\n"
        f"Set a new password (expires in {expires_minutes} minutes):\n"
        f"{link}\n\n"
        f"If you did not request a password reset, you can safely ignore this email.\n"
    )
    html_body = f"""<!doctype html>
<html>
  <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background:#f8fafc; padding:24px; color:#0f172a;">
    <div style="max-width:560px; margin:0 auto; background:#ffffff; border:1px solid #e2e8f0; border-radius:12px; padding:28px;">
      <h1 style="font-size:20px; margin:0 0 12px;">Password reset request</h1>
      <p style="font-size:14px; line-height:1.6; color:#334155;">
        Hello {safe_name}, we received a request to reset the password for your StockPilot AI account.
      </p>
      <p style="margin:24px 0;">
        <a href="{safe_link}" style="display:inline-block; background:#2563eb; color:#ffffff; text-decoration:none; padding:12px 20px; border-radius:8px; font-weight:600; font-size:14px;">
          Reset Password
        </a>
      </p>
      <p style="font-size:12px; color:#64748b; line-height:1.5;">
        This single-use link expires in {expires_minutes} minutes. If you did not request a password reset, you can ignore this email.
      </p>
    </div>
  </body>
</html>"""
    return _deliver(settings, to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)
