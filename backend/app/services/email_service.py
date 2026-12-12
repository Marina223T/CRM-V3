import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from app.core.config import settings

logger = logging.getLogger(__name__)


class EmailDeliveryError(Exception):
    """Raised when email delivery fails or SMTP is unconfigured."""
    pass


class EmailService:
    @staticmethod
    def _mask_email(email: str) -> str:
        if "@" not in email:
            return "***"
        user, domain = email.split("@", 1)
        masked_user = user[0] + "***" + (user[-1] if len(user) > 1 else "")
        return f"{masked_user}@{domain}"

    @classmethod
    def _send_smtp(cls, to_email: str, subject: str, text_body: str, html_body: str) -> None:
        if not settings.SMTP_HOST:
            masked = cls._mask_email(to_email)
            err_msg = (
                f"SMTP_HOST is not configured in environment. "
                f"Cannot deliver email to {masked}. "
                f"Please configure SMTP_HOST, SMTP_PORT, SMTP_USER, and SMTP_PASSWORD in .env."
            )
            logger.warning(err_msg)
            raise EmailDeliveryError(err_msg)

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = settings.EMAIL_FROM
        msg["To"] = to_email

        msg.attach(MIMEText(text_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        try:
            if settings.SMTP_PORT == 465:
                with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
                    if settings.SMTP_USER and settings.SMTP_PASSWORD:
                        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
                    if settings.SMTP_TLS:
                        server.starttls()
                    if settings.SMTP_USER and settings.SMTP_PASSWORD:
                        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                    server.send_message(msg)

            logger.info("Email delivered successfully to %s", cls._mask_email(to_email))
        except Exception as exc:
            masked = cls._mask_email(to_email)
            logger.error("SMTP delivery failed for %s: %s", masked, type(exc).__name__)
            raise EmailDeliveryError(f"SMTP delivery failed to {masked}: {str(exc)}") from exc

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
        cls._send_smtp(to_email, subject, text_body, html_body)
