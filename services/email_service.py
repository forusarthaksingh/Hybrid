"""
Email delivery service for Hybrid Music Listener.
Dispatches transactional emails (Password Reset and One-Time Magic Login) via SMTP (Gmail).
Includes HTML template rendering, fallback logging, and testing outbox support.
"""

import smtplib
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import parseaddr, formatdate, make_msgid
from typing import Tuple, Optional, Dict, Any, List
from flask import current_app, request, has_request_context

logger = logging.getLogger("hybrid.email")


class EmailService:
    """Handles sending transactional emails via Gmail SMTP."""

    # Outbox list for inspecting sent messages during testing
    outbox: List[Dict[str, Any]] = []

    @classmethod
    def is_configured(cls) -> bool:
        """Check whether valid SMTP credentials are configured in .env."""
        username = current_app.config.get("MAIL_USERNAME", "").strip()
        password = current_app.config.get("MAIL_PASSWORD", "").strip()
        if not username or not password:
            return False
        if "your-" in username.lower() or "your-" in password.lower():
            return False
        return True

    @classmethod
    def send_email(
        cls,
        to_email: str,
        subject: str,
        html_content: str,
        text_content: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Send an email via SMTP.
        Returns (success: bool, error_message: Optional[str]).
        """
        sender = current_app.config.get("MAIL_DEFAULT_SENDER") or current_app.config.get("MAIL_USERNAME")
        if not sender:
            sender = "Hybrid Music <no-reply@hybrid.local>"

        # In testing mode or when suppressed, append to outbox without network call
        if current_app.config.get("TESTING") or current_app.config.get("MAIL_SUPPRESS_SEND"):
            msg_record = {
                "to": to_email,
                "from": sender,
                "subject": subject,
                "html": html_content,
                "text": text_content
            }
            cls.outbox.append(msg_record)
            logger.info(f"[TEST EMAIL RECORDED] Outbox size: {len(cls.outbox)} for {to_email}")
            return True, None

        if not cls.is_configured():
            logger.warning(
                f"[SMTP DEV MODE] SMTP credentials are not configured. Email to '{to_email}' suppressed. "
                f"Please update MAIL_USERNAME and MAIL_PASSWORD in your .env file."
            )
            return True, None

        server_host = current_app.config.get("MAIL_SERVER", "smtp.gmail.com")
        server_port = int(current_app.config.get("MAIL_PORT", 587))
        use_tls = current_app.config.get("MAIL_USE_TLS", True)
        use_ssl = current_app.config.get("MAIL_USE_SSL", False)
        username = current_app.config.get("MAIL_USERNAME")
        password = current_app.config.get("MAIL_PASSWORD")

        # Compose multipart message
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = to_email

        part_text = MIMEText(text_content, "plain", "utf-8")
        part_html = MIMEText(html_content, "html", "utf-8")
        msg.attach(part_text)
        msg.attach(part_html)

        try:
            if use_ssl or server_port == 465:
                server = smtplib.SMTP_SSL(server_host, server_port, timeout=12)
            else:
                server = smtplib.SMTP(server_host, server_port, timeout=12)
                if use_tls:
                    server.starttls()

            server.login(username, password)
            envelope_sender = parseaddr(sender)[1] or username or sender
            server.sendmail(envelope_sender, [to_email], msg.as_string())
            server.quit()

            logger.info(f"Email successfully delivered to {to_email} via {server_host}:{server_port}")
            return True, None

        except smtplib.SMTPAuthenticationError as auth_err:
            err_msg = "SMTP Authentication failed. For Gmail, please use a Google 16-character App Password."
            logger.error(f"{err_msg}: {auth_err}")
            return False, err_msg
        except Exception as exc:
            err_msg = f"Failed to send email through SMTP: {exc}"
            logger.error(err_msg, exc_info=True)
            return False, err_msg

    @classmethod
    def format_email_link(cls, url_or_path: str) -> str:
        """
        Enforce that email links always use the configured public domain
        (e.g. https://pheasant-unique-blowfish.ngrok-free.app) instead of localhost.
        """
        base = "https://pheasant-unique-blowfish.ngrok-free.app"
        try:
            if current_app:
                base = current_app.config.get("APP_BASE_URL", base).strip().rstrip("/") or base
        except Exception:
            pass

        if not url_or_path:
            return base

        # Relative paths
        if url_or_path.startswith("/"):
            return f"{base}{url_or_path}"

        from urllib.parse import urlparse
        try:
            parsed = urlparse(url_or_path)
            hostname = (parsed.hostname or "").lower()
            if hostname in ("localhost", "127.0.0.1", "0.0.0.0", "testserver") or not hostname:
                path_and_query = parsed.path
                if parsed.query:
                    path_and_query += f"?{parsed.query}"
                if parsed.fragment:
                    path_and_query += f"#{parsed.fragment}"
                return f"{base}{path_and_query}"
        except Exception:
            pass

        return url_or_path

    @classmethod
    def send_password_reset_and_magic_login_email(
        cls,
        user: Dict[str, Any],
        reset_url: str,
        magic_login_url: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Compose and send the combined Password Reset & One-Time Magic Login email.
        Both links expire in strictly 15 minutes.
        """
        # Always enforce the public domain for email links (prevents localhost errors)
        reset_url = cls.format_email_link(reset_url)
        magic_login_url = cls.format_email_link(magic_login_url)

        user_email = user["email"]
        user_name = user.get("name") or user["username"]
        username = user["username"]
        uid = user.get("uid") or "N/A"

        subject = "🔐 Access Your Hybrid Account (Password Reset & Quick Login)"

        # Plain Text Fallback
        text_content = f"""Hello {user_name},

We received a request to access your Hybrid account (Username: {username}, UID: {uid}).

Choose one of the two options below:

1. ONE-TIME DIRECT LOGIN (No Password Needed):
Click the link below to instantly sign in without entering a password.
NOTE: This link works ONE TIME only and expires in 15 minutes.
{magic_login_url}

2. RESET YOUR PASSWORD:
Click the link below to set a new permanent password for your account.
NOTE: This link expires in 15 minutes.
{reset_url}

If you did not request this email, please ignore it. Your account and password remain completely secure.

Regards,
Hybrid Music Team
"""

        # High-end Obsidian & Neon-Cyan Styled HTML Email
        html_content = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Hybrid Account Access</title>
</head>
<body style="margin: 0; padding: 0; background-color: #07080c; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #f8fafc;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #07080c; padding: 40px 15px;">
        <tr>
            <td align="center">
                <table role="presentation" width="100%" style="max-width: 580px; background: #0f1320; border: 1px solid rgba(255, 255, 255, 0.1); border-radius: 18px; overflow: hidden; box-shadow: 0 16px 40px rgba(0,0,0,0.6);">
                    
                    <!-- Header Banner -->
                    <tr>
                        <td style="padding: 32px 36px; background: linear-gradient(135deg, rgba(0, 240, 255, 0.12) 0%, rgba(112, 0, 255, 0.15) 100%); border-bottom: 1px solid rgba(255, 255, 255, 0.08); text-align: left;">
                            <div style="display: inline-block; font-size: 24px; font-weight: 800; color: #ffffff; letter-spacing: -0.02em;">
                                <span style="color: #00f0ff;">HYBRID</span> MUSIC
                            </div>
                            <div style="font-size: 11px; font-weight: 700; color: #00f0ff; letter-spacing: 0.15em; text-transform: uppercase; margin-top: 4px;">
                                ACCOUNT SECURITY &amp; RECOVERY
                            </div>
                        </td>
                    </tr>

                    <!-- Body Content -->
                    <tr>
                        <td style="padding: 36px 36px 20px 36px;">
                            <h2 style="font-size: 20px; font-weight: 700; color: #ffffff; margin: 0 0 12px 0;">
                                Hello, {user_name}!
                            </h2>
                            <p style="font-size: 14px; line-height: 1.6; color: #94a3b8; margin: 0 0 20px 0;">
                                We received a request to access your Hybrid account associated with username <strong style="color: #ffffff;">{username}</strong> (UID: <code style="color: #00f0ff; background: rgba(0,240,255,0.1); padding: 2px 6px; border-radius: 4px; font-family: monospace;">{uid}</code>).
                            </p>

                            <!-- Expiration Alert Box -->
                            <div style="background: rgba(255, 184, 0, 0.08); border: 1px solid rgba(255, 184, 0, 0.3); border-radius: 10px; padding: 12px 16px; margin-bottom: 28px;">
                                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                                    <tr>
                                        <td width="24" valign="top" style="font-size: 16px; line-height: 1;">⏱️</td>
                                        <td style="font-size: 13px; color: #ffcf40; font-weight: 600; padding-left: 10px;">
                                            Both links below expire in <strong>15 minutes</strong> for security reasons.
                                        </td>
                                    </tr>
                                </table>
                            </div>

                            <!-- Option 1: One-Time Direct Login Card -->
                            <div style="background: rgba(255, 255, 255, 0.03); border: 1px solid rgba(0, 240, 255, 0.25); border-radius: 14px; padding: 22px; margin-bottom: 22px; text-align: center;">
                                <div style="font-size: 12px; font-weight: 800; color: #00f0ff; letter-spacing: 0.12em; text-transform: uppercase; margin-bottom: 6px;">
                                    OPTION 1 &bull; INSTANT ACCESS
                                </div>
                                <h3 style="font-size: 17px; font-weight: 700; color: #ffffff; margin: 0 0 8px 0;">
                                    One-Time Direct Sign-In
                                </h3>
                                <p style="font-size: 13px; color: #94a3b8; margin: 0 0 16px 0;">
                                    Log in instantly without typing a password. This link works <strong>exactly once</strong> and expires immediately upon login.
                                </p>
                                <a href="{magic_login_url}" target="_blank" style="display: inline-block; background: linear-gradient(135deg, #00f0ff 0%, #00b4d8 100%); color: #07080c; font-size: 14px; font-weight: 800; padding: 13px 28px; border-radius: 10px; text-decoration: none; box-shadow: 0 6px 20px rgba(0, 240, 255, 0.35);">
                                    ⚡ Sign In Directly Without Password
                                </a>
                            </div>

                            <!-- Option 2: Reset Password Card -->
                            <div style="background: rgba(255, 255, 255, 0.03); border: 1px solid rgba(112, 0, 255, 0.25); border-radius: 14px; padding: 22px; margin-bottom: 24px; text-align: center;">
                                <div style="font-size: 12px; font-weight: 800; color: #a855f7; letter-spacing: 0.12em; text-transform: uppercase; margin-bottom: 6px;">
                                    OPTION 2 &bull; PERMANENT RECOVERY
                                </div>
                                <h3 style="font-size: 17px; font-weight: 700; color: #ffffff; margin: 0 0 8px 0;">
                                    Set a New Password
                                </h3>
                                <p style="font-size: 13px; color: #94a3b8; margin: 0 0 16px 0;">
                                    Change your password to a new one if you forgot it or want to update your security credentials.
                                </p>
                                <a href="{reset_url}" target="_blank" style="display: inline-block; background: linear-gradient(135deg, #7000ff 0%, #a855f7 100%); color: #ffffff; font-size: 14px; font-weight: 700; padding: 13px 28px; border-radius: 10px; text-decoration: none; box-shadow: 0 6px 20px rgba(112, 0, 255, 0.35);">
                                    🔒 Reset Your Password
                                </a>
                            </div>

                            <p style="font-size: 12px; line-height: 1.5; color: #64748b; margin: 0 0 12px 0;">
                                If you did not request this email, no action is needed. Your account remains completely safe and your password has not been changed.
                            </p>
                        </td>
                    </tr>

                    <!-- Footer -->
                    <tr>
                        <td style="padding: 20px 36px 30px 36px; background: rgba(0, 0, 0, 0.2); border-top: 1px solid rgba(255, 255, 255, 0.05); text-align: center;">
                            <p style="font-size: 11px; color: #475569; margin: 0;">
                                Hybrid Music Listener &bull; End-to-End Secure Streaming
                            </p>
                        </td>
                    </tr>

                </table>
            </td>
        </tr>
    </table>
</body>
</html>
"""
        return cls.send_email(user_email, subject, html_content, text_content)

    @classmethod
    def send_password_reset_email(
        cls,
        to_email: str,
        username: str,
        reset_url: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Convenience wrapper to dispatch a password reset email for API consumers and the mobile client.
        """
        user_dict = {
            "email": to_email,
            "username": username,
            "name": username
        }
        return cls.send_password_reset_and_magic_login_email(
            user=user_dict,
            reset_url=reset_url,
            magic_login_url=reset_url
        )
