import uuid
from datetime import datetime, timezone
from typing import Any, Dict

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import relationship

from app.db.base import Base

# Standard and Admin pages from AUTH_USER_MANAGEMENT_DESIGN.md Section 10
ALL_STANDARD_PAGES = [
    "Dashboard",
    "Clients",
    "Invoices",
    "Stock",
    "Sell-in",
    "Sell-out",
    "Distribution Overview",
    "Invoices & Sell-in",
    "Warehouses",
    "Performance Analytics",
    "Cash In",
    "Returns",
    "Targets",
    "Visits",
    "Visit plan",
    "Budgets",
    "Reports",
]

ALL_ADMIN_PAGES = [
    "Admin",
    "Users",
    "Products & Batches",
    "Territories",
    "Audit log",
    "Settings",
]

ALL_PAGES = ALL_STANDARD_PAGES + ALL_ADMIN_PAGES

# Default role permissions (Section 9.3)
DEFAULT_ROLE_PERMISSIONS: Dict[str, Dict[str, Any]] = {
    "admin": {
        "can_edit_prices": True,
        "can_approve_invoices": True,
        "can_export": True,
        "can_delete_data": True,
        "pages": ALL_PAGES,
    },
    "business_unit_manager": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": True,
        "can_delete_data": False,
        "pages": [
            "Dashboard", "Clients", "Visits", "Visit plan", "Sell-out",
            "Performance Analytics", "Targets", "Reports", "Territories",
        ],
    },
    "first_line_manager": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": True,
        "can_delete_data": False,
        "pages": [
            "Dashboard", "Clients", "Visits", "Visit plan", "Sell-out",
            "Performance Analytics", "Targets", "Reports",
        ],
    },
    "marketing_manager": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": True,
        "can_delete_data": False,
        "pages": [
            "Dashboard", "Reports", "Products & Batches", "Performance Analytics",
        ],
    },
    "rep": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": False,
        "can_delete_data": False,
        "pages": [
            "Dashboard", "Clients", "Invoices", "Stock", "Sell-in", "Sell-out",
            "Distribution Overview", "Invoices & Sell-in", "Warehouses",
            "Performance Analytics", "Cash In", "Returns", "Targets",
            "Visits", "Visit plan", "Budgets", "Reports",
        ],
    },
}

# Role permission ceilings (Section 9.4)
# Invoice approval is strictly Admin-only. Rep can_export can be overridden to True by Admin.
ROLE_PERMISSION_CEILINGS: Dict[str, Dict[str, bool]] = {
    "admin": {
        "can_edit_prices": True,
        "can_approve_invoices": True,
        "can_export": True,
        "can_delete_data": True,
    },
    "business_unit_manager": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": True,
        "can_delete_data": False,
    },
    "first_line_manager": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": True,
        "can_delete_data": False,
    },
    "marketing_manager": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": True,
        "can_delete_data": False,
    },
    "rep": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": True,  # Admin override permitted
        "can_delete_data": False,
    },
}


# Role allowed pages mapping
ROLE_ALLOWED_PAGES: Dict[str, list[str]] = {
    role: DEFAULT_ROLE_PERMISSIONS[role]["pages"]
    for role in DEFAULT_ROLE_PERMISSIONS
}


class UserPermission(Base):
    __tablename__ = "user_permissions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    pages = Column(ARRAY(Text), nullable=False, default=list)
    can_edit_prices = Column(Boolean, nullable=False, default=False)
    can_approve_invoices = Column(Boolean, nullable=False, default=False)
    can_export = Column(Boolean, nullable=False, default=False)
    can_delete_data = Column(Boolean, nullable=False, default=False)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    user = relationship("User", back_populates="permissions")

    __table_args__ = (
        UniqueConstraint("user_id", name="uq_user_permissions_user_id"),
    )

    @classmethod
    def get_defaults_for_role(cls, role: str) -> Dict[str, Any]:
        """Returns standard default permissions for a role."""
        return DEFAULT_ROLE_PERMISSIONS.get(role, DEFAULT_ROLE_PERMISSIONS["rep"]).copy()

    @classmethod
    def validate_permission_ceilings(cls, role: str, permissions: Dict[str, Any]) -> bool:
        """Validates that requested permissions do not exceed the role's maximum ceilings."""
        ceilings = ROLE_PERMISSION_CEILINGS.get(role, ROLE_PERMISSION_CEILINGS["rep"])
        for perm, value in permissions.items():
            if perm in ceilings and value is True and ceilings[perm] is False:
                return False
        return True
