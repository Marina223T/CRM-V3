"""Pydantic schemas for Notifications and Notification Preferences."""

import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    category: str
    priority: str
    title: str
    title_ar: Optional[str] = None
    message: str
    message_ar: Optional[str] = None
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    action_page: Optional[str] = None
    is_read: bool
    read_at: Optional[datetime] = None
    is_dismissed: bool
    created_at: datetime


class NotificationListResponse(BaseModel):
    items: List[NotificationResponse]
    total: int
    unread_count: int
    page: int
    page_size: int


class NotificationUnreadCountResponse(BaseModel):
    unread_count: int


class NotificationPreferenceResponse(BaseModel):
    notify_invoices: bool = True
    notify_collections: bool = True
    notify_warehouses: bool = True
    notify_sell_out: bool = True
    notify_system: bool = True
    toast_notifications: bool = True
    updated_at: Optional[datetime] = None


class NotificationPreferenceUpdate(BaseModel):
    notify_invoices: Optional[bool] = None
    notify_collections: Optional[bool] = None
    notify_warehouses: Optional[bool] = None
    notify_sell_out: Optional[bool] = None
    notify_system: Optional[bool] = None
    toast_notifications: Optional[bool] = None
