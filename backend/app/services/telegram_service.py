"""
Phase 2K — Official Telegram Bot Integration Service

Features:
- Secure expiring single-use token verification for account linking (/link <token>)
- Rejection of unlinked/unauthorized users
- Document & photo intake with file validation
- Extraction status notifications with web review links
- Webhook signature verification and duplicate update prevention
- Bilingual Arabic and English responses
"""

from __future__ import annotations

import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Optional, Tuple

import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.models.ocr_document import InvoiceDocument, TelegramAccountLink
from app.models.user import User

logger = logging.getLogger("navigen.telegram")

TELEGRAM_API_BASE = "https://api.telegram.org/bot"
LINK_TOKEN_LIFETIME_MINUTES = 15

# In-memory processed update ID cache to prevent duplicate update processing
_PROCESSED_UPDATES = set()


class TelegramService:
    """Manages Telegram bot webhooks, authentication, and document ingestion."""

    @classmethod
    def get_bot_token(cls) -> Optional[str]:
        return os.getenv("TELEGRAM_BOT_TOKEN")

    @classmethod
    def get_webhook_secret(cls) -> Optional[str]:
        return os.getenv("TELEGRAM_WEBHOOK_SECRET")

    # ── 1. Secure Account Linking ─────────────────────────────────────────────

    @classmethod
    def generate_linking_token(cls, db: Session, user: User) -> Tuple[str, datetime]:
        """Generates a secure, 15-minute expiring single-use verification token."""
        token = secrets.token_hex(16).upper()  # 32-character hex token
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=LINK_TOKEN_LIFETIME_MINUTES)

        link = db.query(TelegramAccountLink).filter(TelegramAccountLink.user_id == user.id).first()
        if not link:
            link = TelegramAccountLink(user_id=user.id)
            db.add(link)

        link.linking_token = token
        link.token_expires_at = expires_at
        db.commit()

        return token, expires_at

    @classmethod
    def verify_and_link_account(
        cls,
        db: Session,
        telegram_user_id: int,
        telegram_username: Optional[str],
        token: str,
    ) -> Tuple[bool, str]:
        """Validates the single-use token and links the Telegram ID to the Navigen account."""
        clean_token = token.strip().upper()
        link = (
            db.query(TelegramAccountLink)
            .filter(TelegramAccountLink.linking_token == clean_token)
            .first()
        )

        if not link:
            return False, "رمز التفعيل غير صالح / Invalid or expired linking token."

        now = datetime.now(timezone.utc)
        if not link.token_expires_at or link.token_expires_at < now:
            return False, "انتهت صلاحية رمز التفعيل / Linking token has expired. Please generate a new token."

        # Check if this telegram user ID is already linked to another account
        existing_tg = (
            db.query(TelegramAccountLink)
            .filter(TelegramAccountLink.telegram_user_id == telegram_user_id, TelegramAccountLink.id != link.id)
            .first()
        )
        if existing_tg:
            existing_tg.telegram_user_id = None
            existing_tg.is_verified = False

        # Complete linking and invalidate token
        link.telegram_user_id = telegram_user_id
        link.telegram_username = telegram_username
        link.is_verified = True
        link.linked_at = now
        link.linking_token = None
        link.token_expires_at = None
        db.commit()

        user = db.query(User).filter(User.id == link.user_id).first()
        user_name = user.full_name if user else "Navigen User"

        return True, (
            f"✅ تم ربط الحساب بنجاح!\n"
            f"Account linked successfully to: {user_name} ({user.email if user else ''})\n\n"
            f"يمكنك الآن إرسال صور أو ملفات الفواتير (PDF/JPEG/PNG) للمراجعة.\n"
            f"You may now submit invoice documents for OCR intake."
        )

    # ── 2. Authenticate Telegram User ─────────────────────────────────────────

    @classmethod
    def get_authenticated_user_by_telegram_id(cls, db: Session, telegram_user_id: int) -> Optional[User]:
        link = (
            db.query(TelegramAccountLink)
            .filter(
                TelegramAccountLink.telegram_user_id == telegram_user_id,
                TelegramAccountLink.is_verified == True,
            )
            .first()
        )
        if not link:
            return None

        user = db.query(User).filter(User.id == link.user_id, User.is_active == True).first()
        return user

    # ── 3. Handle Telegram Updates ────────────────────────────────────────────

    @classmethod
    async def process_telegram_update(cls, db: Session, update: Dict[str, Any]) -> Dict[str, Any]:
        """Processes incoming Telegram bot webhook updates."""
        update_id = update.get("update_id")
        if update_id in _PROCESSED_UPDATES:
            return {"status": "duplicate_ignored"}
        if update_id:
            _PROCESSED_UPDATES.add(update_id)

        message = update.get("message") or update.get("channel_post")
        if not message:
            return {"status": "no_message"}

        chat_id = message.get("chat", {}).get("id")
        from_user = message.get("from", {})
        telegram_user_id = from_user.get("id")
        username = from_user.get("username")
        text = (message.get("text") or "").strip()

        if not chat_id or not telegram_user_id:
            return {"status": "invalid_chat"}

        # 1. Handle Commands: /start, /link <token>, /help
        if text.startswith("/start") or text.startswith("/help"):
            msg = (
                "👋 مرحبًا بك في بوت فواتير Navigen OCR!\n"
                "Welcome to Navigen OCR Invoice Bot.\n\n"
                "لربط حسابك، يرجى الحصول على رمز التفعيل من موقع Navigen وإرساله كالتالي:\n"
                "To link your account, obtain a code from the Navigen website and send:\n"
                "/link <TOKEN>\n\n"
                "بعد الربط، يمكنك إرسال صور أو ملفات PDF مباشرة."
            )
            await cls._send_message(chat_id, msg)
            return {"status": "start_sent"}

        if text.startswith("/link"):
            parts = text.split()
            if len(parts) < 2:
                await cls._send_message(chat_id, "يرجى كتابة رمز التفعيل: /link <TOKEN>\nPlease provide token: /link <TOKEN>")
                return {"status": "token_missing"}
            token = parts[1]
            success, reply = cls.verify_and_link_account(db, telegram_user_id, username, token)
            await cls._send_message(chat_id, reply)
            return {"status": "linking_processed", "success": success}

        # 2. Authenticate User for Document Intake
        authenticated_user = cls.get_authenticated_user_by_telegram_id(db, telegram_user_id)
        if not authenticated_user:
            await cls._send_message(
                chat_id,
                "⚠️ هذا الحساب غير مربوط بأي مستخدم مصرح له في Navigen.\n"
                "This Telegram account is not linked to an authorized Navigen user.\n"
                "يرجى استخدام الأمر /link <TOKEN> لربط الحساب أولاً."
            )
            return {"status": "unauthenticated"}

        # Check role permission
        if authenticated_user.role == "marketing_manager":
            await cls._send_message(chat_id, "⛔ ليس لديك صلاحية رفع الفواتير.\nYou do not have permission to submit invoice documents.")
            return {"status": "forbidden"}

        # 3. Document or Photo Intake
        file_id = None
        filename = "invoice.jpg"
        mime_type = "image/jpeg"

        is_compressed_photo = False
        if message.get("photo"):
            # Select highest resolution photo
            photos = message["photo"]
            best_photo = photos[-1]
            file_id = best_photo["file_id"]
            filename = f"tg_photo_{file_id[:8]}.jpg"
            mime_type = "image/jpeg"
            pw = int(best_photo.get("width") or 0)
            ph = int(best_photo.get("height") or 0)
            if max(pw, ph) <= 1600:
                is_compressed_photo = True

        elif message.get("document"):
            doc_meta = message["document"]
            file_id = doc_meta["file_id"]
            filename = doc_meta.get("file_name", "invoice_document")
            mime_type = doc_meta.get("mime_type", "application/octet-stream")
            ext = os.path.splitext(filename)[1].lower()
            allowed_doc_mimes = ("application/pdf", "image/jpeg", "image/jpg", "image/png")
            allowed_doc_exts = (".pdf", ".jpg", ".jpeg", ".jfif", ".jpe", ".png")
            if mime_type not in allowed_doc_mimes and not (
                mime_type == "application/octet-stream" and ext in allowed_doc_exts
            ):
                await cls._send_message(
                    chat_id,
                    "⚠️ نوع الملف غير مدعوم. يرجى إرسال صورة (JPEG/PNG) أو ملف PDF.\nUnsupported file type. Please send a JPEG/PNG image or PDF.",
                )
                return {"status": "unsupported_mime"}

        if not file_id:
            await cls._send_message(chat_id, "يرجى إرسال صورة أو ملف PDF للفاتورة.\nPlease send a photo or PDF file of the invoice.")
            return {"status": "no_document"}

        await cls._send_message(chat_id, "⏳ جاري استلام الملف ومعالجته عبر OCR...\nReceiving document and processing OCR...")

        # Download file bytes from Telegram API
        file_bytes = await cls._download_telegram_file(file_id)
        if not file_bytes:
            await cls._send_message(chat_id, "❌ فشل تحميل الملف من خوادم تيليجرام. يرجى المحاولة مرة أخرى.\nFailed to download file from Telegram.")
            return {"status": "download_failed"}

        # Ingest document (run CPU-heavy OCR in threadpool so we never block the async event loop)
        try:
            from app.services.document_intake_service import DocumentIntakeService
            doc_record = await run_in_threadpool(
                DocumentIntakeService.save_uploaded_document,
                db=db,
                file_bytes=file_bytes,
                filename=filename,
                mime_type=mime_type,
                user_id=authenticated_user.id,
                source="telegram",
                telegram_chat_id=chat_id,
                telegram_message_id=message.get("message_id"),
                auto_process=True,
            )

            # Build concise summary for user (never expose sensitive line/raw details)
            total_str = f"{doc_record.total_amount} {doc_record.currency}" if doc_record.total_amount else "—"
            inv_no_str = doc_record.extracted_invoice_number or "غير محدد / Undetected"
            lines_count = len(doc_record.lines)
            web_url = settings.FRONTEND_URL.rstrip("/")
            review_url = f"{web_url}/ocr-invoices/{doc_record.id}"
            needs_review = bool((doc_record.extra_fields or {}).get("needs_review")) or doc_record.status == "needs_review"
            review_notice = (
                "⚠️ **تتطلب مراجعة يدوية (Needs Review)**: الفاتورة تحتاج إلى مراجعة بشرية قبل الاعتماد."
                if needs_review
                else "⚠️ *ملاحظة*: الفاتورة لن يتم اعتمادها ماليًا تلقائيًا وتتطلب مراجعة بشرية."
            )

            low_res = is_compressed_photo or bool((doc_record.extra_fields or {}).get("low_resolution"))
            low_res_tip = (
                "\n\n📷 *تنبيه دقة الصورة (Low Resolution)*: تم استلام الصورة مضغوطة. "
                "لأعلى دقة، يرجى إعادة إرسالها كـ **ملف (File / Document)** بدون ضغط (اضغط أيقونة المشبك 📎 ← ملف File)."
                if low_res
                else ""
            )

            reply_text = (
                f"📄 **تم استخراج بيانات الفاتورة بنجاح**\n"
                f"**Invoice Extracted Successfully**\n\n"
                f"• مرجع المستند (Ref): `{doc_record.document_number}`\n"
                f"• رقم الفاتورة (Inv #): `{inv_no_str}`\n"
                f"• الإجمالي (Total): `{total_str}`\n"
                f"• عدد البنود (Items): `{lines_count}`\n"
                f"• الحالة (Status): `{doc_record.status}`\n\n"
                f"🔗 للمراجعة والاعتماد (Review & Approve):\n"
                f"{review_url}\n\n"
                f"{review_notice}{low_res_tip}"
            )
            await cls._send_message(chat_id, reply_text)
            return {"status": "success", "document_id": str(doc_record.id)}

        except Exception as e:
            logger.error(f"Telegram document ingestion error: {e}", exc_info=True)
            await cls._send_message(chat_id, f"❌ حدث خطأ أثناء المعالجة: {str(e)}\nProcessing error. Please try again.")
            return {"status": "ingestion_failed", "error": str(e)}

    # ── Telegram Network Helpers ──────────────────────────────────────────────

    @classmethod
    async def _send_message(cls, chat_id: int, text: str) -> None:
        token = cls.get_bot_token()
        if not token:
            logger.warning("TELEGRAM_BOT_TOKEN not configured; cannot send telegram message.")
            return

        url = f"{TELEGRAM_API_BASE}{token}/sendMessage"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(url, json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"})
        except Exception as e:
            logger.warning(f"Failed to send Telegram message: {e}")

    @classmethod
    async def _download_telegram_file(cls, file_id: str) -> Optional[bytes]:
        token = cls.get_bot_token()
        if not token:
            return None

        async with httpx.AsyncClient(timeout=30.0) as client:
            # 1. getFile
            get_file_url = f"{TELEGRAM_API_BASE}{token}/getFile?file_id={file_id}"
            r = await client.get(get_file_url)
            if r.status_code != 200:
                return None
            f_path = r.json().get("result", {}).get("file_path")
            if not f_path:
                return None

            # 2. Download bytes
            download_url = f"https://api.telegram.org/file/bot{token}/{f_path}"
            r_down = await client.get(download_url)
            if r_down.status_code == 200:
                return r_down.content
            return None
