import logging
import smtplib
import ssl
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import make_msgid
from typing import Dict
from app.core.config import settings

logger = logging.getLogger(__name__)


class EmailDeliveryError(Exception):
    """Raised when email delivery fails or SMTP is unconfigured."""
    pass


class EmailService:
    @staticmethod
    def is_configured() -> bool:
        return bool(settings.SMTP_HOST and settings.SMTP_USER and settings.SMTP_PASSWORD)

    @staticmethod
    def _mask_email(email: str) -> str:
        if "@" not in email:
            return "***"
        user, domain = email.split("@", 1)
        masked_user = user[0] + "***" + (user[-1] if len(user) > 1 else "")
        return f"{masked_user}@{domain}"

    @classmethod
    def _send_smtp(cls, to_email: str, subject: str, text_body: str, html_body: str) -> Dict[str, str]:
        if not settings.SMTP_HOST:
            masked = cls._mask_email(to_email)
            err_msg = (
                f"SMTP_HOST is not configured in environment. "
                f"Cannot deliver email to {masked}."
            )
            logger.warning(err_msg)
            raise EmailDeliveryError(err_msg)

        msg_id = make_msgid(domain=settings.EMAIL_FROM.split("@")[-1] if "@" in settings.EMAIL_FROM else "navigenpharma.net")
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = settings.EMAIL_FROM
        msg["To"] = to_email
        msg["Message-ID"] = msg_id

        msg.attach(MIMEText(text_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        masked = cls._mask_email(to_email)
        backoffs = (0.5, 1.5)
        last_exc: Exception | None = None

        for attempt in range(len(backoffs) + 1):
            server: smtplib.SMTP | None = None
            try:
                tls_ctx = ssl.create_default_context()
                if settings.SMTP_PORT == 465:
                    server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15, context=tls_ctx)
                    server.ehlo()
                else:
                    server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15)
                    server.ehlo()
                    if settings.SMTP_TLS:
                        server.starttls(context=tls_ctx)
                        server.ehlo()

                if settings.SMTP_USER and settings.SMTP_PASSWORD:
                    auth_mechs = (server.esmtp_features.get("auth") or "").upper().split()
                    if "PLAIN" in auth_mechs and hasattr(server, "auth_plain"):
                        server.user = settings.SMTP_USER
                        server.password = settings.SMTP_PASSWORD
                        server.auth("PLAIN", server.auth_plain)
                    else:
                        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                elif settings.SMTP_PASSWORD and not settings.SMTP_USER:
                    raise EmailDeliveryError("SMTP_PASSWORD is set but SMTP_USER is empty.")

                server.send_message(msg)

                logger.info("Email delivered successfully to %s (message_id=%s)", masked, msg_id)
                return {
                    "status": "sent",
                    "provider": settings.EMAIL_PROVIDER,
                    "message_id": msg_id,
                    "recipient": masked,
                }
            except EmailDeliveryError:
                raise
            except smtplib.SMTPAuthenticationError as exc:
                raw_err = exc.smtp_error.decode("utf-8", errors="replace") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error or "")
                safe_err = raw_err.replace(settings.SMTP_PASSWORD, "***") if settings.SMTP_PASSWORD else raw_err
                logger.error("SMTP authentication failed (%s) for %s: %s", exc.smtp_code, masked, safe_err)
                raise EmailDeliveryError(
                    f"SMTP authentication failed ({exc.smtp_code}) for {masked}: {safe_err.strip()}"
                ) from exc
            except smtplib.SMTPResponseException as exc:
                raw_err = exc.smtp_error.decode("utf-8", errors="replace") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error or "")
                safe_err = raw_err.replace(settings.SMTP_PASSWORD, "***") if settings.SMTP_PASSWORD else raw_err
                if 500 <= exc.smtp_code < 600:
                    logger.error("Permanent SMTP error (%s) for %s: %s", exc.smtp_code, masked, safe_err)
                    raise EmailDeliveryError(
                        f"Permanent SMTP error ({exc.smtp_code}) for {masked}: {safe_err.strip()}"
                    ) from exc
                last_exc = exc
            except (smtplib.SMTPException, TimeoutError, OSError) as exc:
                last_exc = exc
            finally:
                if server is not None:
                    try:
                        server.quit()
                    except Exception:
                        try:
                            server.close()
                        except Exception:
                            pass

            if attempt < len(backoffs):
                time.sleep(backoffs[attempt])

        logger.error("SMTP delivery failed after retries for %s: %s", masked, type(last_exc).__name__)
        raise EmailDeliveryError(f"SMTP delivery failed to {masked}: {last_exc}") from last_exc

    @classmethod
    def send_verification_otp(cls, to_email: str, full_name: str, otp_code: str) -> None:
        subject = "Navigen — Verify Your Email / تأكيد بريدك الإلكتروني"
        text_body = (
            f"Hello {full_name},\n\n"
            f"Your verification code is: {otp_code}\n"
            f"This code will expire in {settings.OTP_EXPIRY_MINUTES} minutes.\n\n"
            f"مرحباً {full_name}،\n"
            f"رمز التحقق الخاص بك هو: {otp_code}\n"
            f"صلاحية هذا الرمز تنتهي خلال {settings.OTP_EXPIRY_MINUTES} دقيقة.\n\n"
            f"— Navigen Distribution Suite"
        )
        html_body = f"""
        <div style="font-family: Arial, sans-serif; max-width: 540px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 12px; background: #ffffff;">
            <div style="text-align: center; margin-bottom: 24px;">
                <h2 style="color: #1e293b; margin: 0;">Navigen Distribution Suite</h2>
                <p style="color: #64748b; font-size: 14px; margin: 4px 0 0;">Email Verification / تأكيد الحساب</p>
            </div>
            <p style="color: #334155; font-size: 15px;">Hello <strong>{full_name}</strong>,</p>
            <p style="color: #475569; font-size: 14px;">Use the verification code below to verify your email address:</p>
            <div style="text-align: center; margin: 28px 0;">
                <span style="display: inline-block; font-size: 32px; font-weight: bold; letter-spacing: 6px; padding: 12px 28px; background: #f1f5f9; color: #0f172a; border-radius: 8px; border: 1px solid #cbd5e1;">
                    {otp_code}
                </span>
            </div>
            <p style="color: #64748b; font-size: 13px; text-align: center;">
                This code expires in <strong>{settings.OTP_EXPIRY_MINUTES} minutes</strong>. Maximum 5 attempts allowed.
            </p>
            <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 24px 0;" />
            <div dir="rtl" style="text-align: right; color: #475569; font-size: 14px;">
                <p>مرحباً <strong>{full_name}</strong>،</p>
                <p>استخدم رمز التحقق أعلاه لتأكيد بريدك الإلكتروني في منصة نافيجين.</p>
                <p style="color: #64748b; font-size: 12px;">صلاحية هذا الرمز تنتهي خلال {settings.OTP_EXPIRY_MINUTES} دقيقة.</p>
            </div>
        </div>
        """
        cls._send_smtp(to_email, subject, text_body, html_body)

    @classmethod
    def send_invitation(cls, to_email: str, full_name: str, raw_token: str, role_display: str) -> None:
        activation_url = f"{settings.FRONTEND_URL}/invite?token={raw_token}"
        subject = "Navigen — Invitation to Join / دعوة للانضمام إلى منصة نافيجين"
        text_body = (
            f"Hello {full_name},\n\n"
            f"You have been invited to join Navigen Distribution Suite as {role_display}.\n"
            f"Please accept your invitation and set your password by visiting:\n"
            f"{activation_url}\n\n"
            f"This invitation link expires in {settings.INVITATION_EXPIRY_HOURS} hours.\n\n"
            f"— Navigen Distribution Suite"
        )
        html_body = f"""
        <div style="font-family: Arial, sans-serif; max-width: 540px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 12px; background: #ffffff;">
            <div style="text-align: center; margin-bottom: 24px;">
                <h2 style="color: #1e293b; margin: 0;">Navigen Distribution Suite</h2>
                <p style="color: #64748b; font-size: 14px; margin: 4px 0 0;">Employee Invitation / دعوة موظف جديد</p>
            </div>
            <p style="color: #334155; font-size: 15px;">Hello <strong>{full_name}</strong>,</p>
            <p style="color: #475569; font-size: 14px;">
                You have been invited by an Administrator to join Navigen Distribution Suite with the role of <strong>{role_display}</strong>.
            </p>
            <div style="text-align: center; margin: 28px 0;">
                <a href="{activation_url}" style="display: inline-block; font-size: 15px; font-weight: bold; text-decoration: none; padding: 12px 28px; background: #2563eb; color: #ffffff; border-radius: 8px;">
                    Accept Invitation & Set Password
                </a>
            </div>
            <p style="color: #64748b; font-size: 12px; text-align: center;">
                If the button above does not work, copy and paste this link into your browser:<br />
                <a href="{activation_url}" style="color: #2563eb; word-break: break-all;">{activation_url}</a>
            </p>
            <p style="color: #94a3b8; font-size: 12px; text-align: center;">
                This invitation link will expire in {settings.INVITATION_EXPIRY_HOURS} hours.
            </p>
        </div>
        """
        cls._send_smtp(to_email, subject, text_body, html_body)

    @classmethod
    def send_password_reset(cls, to_email: str, full_name: str, raw_token: str) -> None:
        reset_url = f"{settings.FRONTEND_URL}/reset-password?token={raw_token}"
        subject = "Navigen — Password Reset Request / إعادة تعيين كلمة المرور"
        text_body = (
            f"Hello {full_name},\n\n"
            f"We received a request to reset your Navigen account password.\n"
            f"Click the link below to set a new password:\n"
            f"{reset_url}\n\n"
            f"This link expires in {settings.PASSWORD_RESET_EXPIRY_HOURS} hour. If you did not make this request, you can safely ignore this email.\n\n"
            f"— Navigen Distribution Suite"
        )
        html_body = f"""
        <div style="font-family: Arial, sans-serif; max-width: 540px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 12px; background: #ffffff;">
            <div style="text-align: center; margin-bottom: 24px;">
                <h2 style="color: #1e293b; margin: 0;">Navigen Distribution Suite</h2>
                <p style="color: #64748b; font-size: 14px; margin: 4px 0 0;">Password Reset / إعادة تعيين كلمة المرور</p>
            </div>
            <p style="color: #334155; font-size: 15px;">Hello <strong>{full_name}</strong>,</p>
            <p style="color: #475569; font-size: 14px;">
                A password reset request was initiated for your account. Click the button below to choose a new password:
            </p>
            <div style="text-align: center; margin: 28px 0;">
                <a href="{reset_url}" style="display: inline-block; font-size: 15px; font-weight: bold; text-decoration: none; padding: 12px 28px; background: #0f172a; color: #ffffff; border-radius: 8px;">
                    Reset Password
                </a>
            </div>
            <p style="color: #64748b; font-size: 12px; text-align: center;">
                This link expires in {settings.PASSWORD_RESET_EXPIRY_HOURS} hour.<br />
                If you did not request this, please disregard this email.
            </p>
        </div>
        """
        return cls._send_smtp(to_email, subject, text_body, html_body)

    @classmethod
    def send_test_email(cls, to_email: str) -> Dict[str, str]:
        subject = "Navigen — SMTP Test Email"
        text_body = (
            "This is a test email from Navigen Distribution Suite.\n"
            f"Frontend URL: {settings.FRONTEND_URL}\n"
        )
        html_body = (
            "<p>This is a test email from <strong>Navigen Distribution Suite</strong>.</p>"
            f"<p>Frontend URL: {settings.FRONTEND_URL}</p>"
        )
        return cls._send_smtp(to_email, subject, text_body, html_body)

    @classmethod
    def send_invoice_review_notification(
        cls,
        to_email: str,
        manager_name: str,
        rep_name: str,
        document_ref: str,
        document_id: str,
        amount_display: str,
        review_url: str,
    ) -> None:
        subject = f"Navigen — Invoice Pending Review ({document_ref}) / فاتورة بانتظار المراجعة"
        text_body = (
            f"Hello {manager_name},\n\n"
            f"A sales/purchase invoice submitted by {rep_name} requires your review.\n"
            f"• Order / Document: {document_ref} (ID: {document_id})\n"
            f"• Representative: {rep_name}\n"
            f"• Amount: {amount_display}\n"
            f"• Review here: {review_url}\n\n"
            f"مرحباً {manager_name}،\n"
            f"قام المندوب {rep_name} برفع فاتورة بانتظار المراجعة والاعتماد:\n"
            f"• رقم الطلب / المستند: {document_ref}\n"
            f"• المبلغ: {amount_display}\n"
            f"• رابط المراجعة: {review_url}\n\n"
            f"— Navigen Distribution Suite"
        )
        html_body = f"""
        <div style="font-family: Arial, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 12px; background: #ffffff;">
            <div style="text-align: center; margin-bottom: 20px;">
                <h2 style="color: #1e293b; margin: 0;">Navigen Distribution Suite</h2>
                <p style="color: #64748b; font-size: 14px; margin: 4px 0 0;">Invoice Pending Manager Review / فاتورة بانتظار المراجعة</p>
            </div>
            <p style="color: #334155; font-size: 15px;">Hello <strong>{manager_name}</strong>,</p>
            <p style="color: #475569; font-size: 14px;">
                An invoice submitted by <strong>{rep_name}</strong> has entered <code>needs_review</code> and requires your approval.
            </p>
            <table style="width: 100%; border-collapse: collapse; margin: 16px 0; font-size: 14px;">
                <tr><td style="padding: 6px 0; color: #64748b;">Order / Document:</td><td style="padding: 6px 0; font-weight: bold; color: #0f172a;">{document_ref}</td></tr>
                <tr><td style="padding: 6px 0; color: #64748b;">Document ID:</td><td style="padding: 6px 0; color: #334155;">{document_id}</td></tr>
                <tr><td style="padding: 6px 0; color: #64748b;">Representative:</td><td style="padding: 6px 0; color: #0f172a;">{rep_name}</td></tr>
                <tr><td style="padding: 6px 0; color: #64748b;">Amount:</td><td style="padding: 6px 0; font-weight: bold; color: #0f172a;">{amount_display}</td></tr>
            </table>
            <div style="text-align: center; margin: 24px 0;">
                <a href="{review_url}" style="display: inline-block; font-size: 15px; font-weight: bold; text-decoration: none; padding: 12px 28px; background: #2563eb; color: #ffffff; border-radius: 8px;">
                    Review &amp; Approve Invoice
                </a>
            </div>
            <p style="color: #64748b; font-size: 12px; text-align: center;">
                Direct link: <a href="{review_url}" style="color: #2563eb; word-break: break-all;">{review_url}</a>
            </p>
        </div>
        """
        cls._send_smtp(to_email, subject, text_body, html_body)
