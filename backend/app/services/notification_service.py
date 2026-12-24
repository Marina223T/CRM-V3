"""Persistent Notifications and User Notification Preferences service."""

import logging
import uuid
from datetime import datetime, timezone
from typing import Iterable, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.notification import Notification, NotificationPreference
from app.models.user import User
from app.schemas.notification import NotificationPreferenceUpdate

logger = logging.getLogger("navigen.notifications")

CATEGORY_PREF_MAP = {
    "invoices": "notify_invoices",
    "visit_plans": "notify_invoices",
    "returns": "notify_invoices",
    "budgets": "notify_invoices",
    "targets": "notify_invoices",
    "collections": "notify_collections",
    "warehouses": "notify_warehouses",
    "samples": "notify_warehouses",
    "sell_out": "notify_sell_out",
    "system": "notify_system",
    "visits": "notify_system",
}


class NotificationService:
    @staticmethod
    def get_preferences(db: Session, user_id: uuid.UUID) -> NotificationPreference:
        pref = (
            db.query(NotificationPreference)
            .filter(NotificationPreference.user_id == user_id)
            .first()
        )
        if pref is None:
            return NotificationPreference(
                user_id=user_id,
                notify_invoices=True,
                notify_collections=True,
                notify_warehouses=True,
                notify_sell_out=True,
                notify_system=True,
                toast_notifications=True,
            )
        return pref

    @staticmethod
    def update_preferences(
        db: Session,
        user_id: uuid.UUID,
        payload: NotificationPreferenceUpdate,
    ) -> NotificationPreference:
        pref = (
            db.query(NotificationPreference)
            .filter(NotificationPreference.user_id == user_id)
            .first()
        )
        now = datetime.now(timezone.utc)
        if pref is None:
            pref = NotificationPreference(
                user_id=user_id,
                notify_invoices=True,
                notify_collections=True,
                notify_warehouses=True,
                notify_sell_out=True,
                notify_system=True,
                toast_notifications=True,
                updated_at=now,
            )
            db.add(pref)

        for field in (
            "notify_invoices",
            "notify_collections",
            "notify_warehouses",
            "notify_sell_out",
            "notify_system",
            "toast_notifications",
        ):
            val = getattr(payload, field)
            if val is not None:
                setattr(pref, field, val)
        pref.updated_at = now
        db.commit()
        db.refresh(pref)
        return pref

    @staticmethod
    def is_category_enabled(db: Session, user_id: uuid.UUID, category: str) -> bool:
        pref = NotificationService.get_preferences(db, user_id)
        attr = CATEGORY_PREF_MAP.get(category, "notify_system")
        return bool(getattr(pref, attr, True))

    @staticmethod
    def create_notification(
        db: Session,
        user_id: uuid.UUID,
        category: str,
        title: str,
        message: str,
        *,
        title_ar: Optional[str] = None,
        message_ar: Optional[str] = None,
        priority: str = "medium",
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
        action_page: Optional[str] = None,
        event_key: Optional[str] = None,
    ) -> Optional[Notification]:
        if not NotificationService.is_category_enabled(db, user_id, category):
            return None

        if event_key:
            existing = (
                db.query(Notification)
                .filter(Notification.user_id == user_id, Notification.event_key == event_key)
                .first()
            )
            if existing:
                return existing

        notif = Notification(
            user_id=user_id,
            category=category,
            priority=priority,
            title=title[:255],
            title_ar=title_ar[:255] if title_ar else None,
            message=message,
            message_ar=message_ar,
            entity_type=entity_type,
            entity_id=entity_id,
            action_page=action_page,
            event_key=event_key[:180] if event_key else None,
            is_read=False,
            is_dismissed=False,
            created_at=datetime.now(timezone.utc),
        )
        try:
            with db.begin_nested():
                db.add(notif)
                db.flush()
            return notif
        except IntegrityError:
            # Concurrent duplicate event_key — safe idempotent skip
            return None
        except Exception as exc:
            logger.warning("Failed to create notification for user %s: %s", user_id, exc)
            return None

    @staticmethod
    def notify_users(
        db: Session,
        user_ids: Iterable[Optional[uuid.UUID]],
        category: str,
        title: str,
        message: str,
        **kwargs,
    ) -> None:
        unique_ids = []
        seen = set()
        for uid in user_ids:
            if uid and uid not in seen:
                seen.add(uid)
                unique_ids.append(uid)
        for uid in unique_ids:
            NotificationService.create_notification(
                db=db,
                user_id=uid,
                category=category,
                title=title,
                message=message,
                **kwargs,
            )

    @staticmethod
    def get_active_admin_ids(db: Session) -> List[uuid.UUID]:
        rows = (
            db.query(User.id)
            .filter(User.role == "admin", User.is_active.is_(True))
            .all()
        )
        return [r[0] for r in rows]

    @staticmethod
    def list_notifications(
        db: Session,
        current_user: User,
        unread_only: bool = False,
        category: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Notification], int, int]:
        base_q = db.query(Notification).filter(
            Notification.user_id == current_user.id,
            Notification.is_dismissed.is_(False),
        )
        unread_count = (
            base_q.filter(Notification.is_read.is_(False)).count()
        )
        q = base_q
        if unread_only:
            q = q.filter(Notification.is_read.is_(False))
        if category and category != "all":
            q = q.filter(Notification.category == category)

        total = q.count()
        items = (
            q.order_by(Notification.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return items, total, unread_count

    @staticmethod
    def get_unread_count(db: Session, current_user: User) -> int:
        return (
            db.query(Notification)
            .filter(
                Notification.user_id == current_user.id,
                Notification.is_dismissed.is_(False),
                Notification.is_read.is_(False),
            )
            .count()
        )

    @staticmethod
    def mark_read(db: Session, notification_id: uuid.UUID, current_user: User) -> Notification:
        notif = (
            db.query(Notification)
            .filter(
                Notification.id == notification_id,
                Notification.user_id == current_user.id,
                Notification.is_dismissed.is_(False),
            )
            .first()
        )
        if not notif:
            raise HTTPException(status_code=404, detail="Notification not found.")
        if not notif.is_read:
            notif.is_read = True
            notif.read_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(notif)
        return notif

    @staticmethod
    def mark_all_read(db: Session, current_user: User) -> int:
        now = datetime.now(timezone.utc)
        updated = (
            db.query(Notification)
            .filter(
                Notification.user_id == current_user.id,
                Notification.is_dismissed.is_(False),
                Notification.is_read.is_(False),
            )
            .update({"is_read": True, "read_at": now}, synchronize_session="fetch")
        )
        db.commit()
        return int(updated or 0)

    @staticmethod
    def dismiss_notification(db: Session, notification_id: uuid.UUID, current_user: User) -> None:
        notif = (
            db.query(Notification)
            .filter(
                Notification.id == notification_id,
                Notification.user_id == current_user.id,
            )
            .first()
        )
        if not notif:
            raise HTTPException(status_code=404, detail="Notification not found.")
        notif.is_dismissed = True
        db.commit()
