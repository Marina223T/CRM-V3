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
    "Daily Report",
    "Budgets",
    "Reports",
]

ALL_OPERATIONAL_PAGES = ALL_STANDARD_PAGES + [
    "Home",
    "Territories",
    "Products & Batches",
]

ALL_ADMIN_ONLY_PAGES = [
    "Admin",
    "Organization Management",
    "Users",
    "Audit log",
    "Settings",
]

ALL_ADMIN_PAGES = [
    "Admin",
    "Organization Management",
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
        "can_transfer_doctor": True,
        "pages": ALL_PAGES,
    },
    "business_unit_manager": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": True,
        "can_delete_data": False,
        "can_transfer_doctor": True,
        "pages": [
            "Dashboard", "Clients", "Stock", "Visits", "Visit plan", "Daily Report",
            "Sell-out", "Performance Analytics", "Targets", "Budgets",
            "Reports", "Territories",
        ],
    },
    "first_line_manager": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": True,
        "can_delete_data": False,
        "can_transfer_doctor": True,
        "pages": [
            "Dashboard", "Clients", "Stock", "Visits", "Visit plan", "Daily Report",
            "Sell-out", "Performance Analytics", "Targets", "Budgets",
            "Reports", "Territories",
        ],
    },
    "marketing_manager": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": True,
        "can_delete_data": False,
        "can_transfer_doctor": False,
        "pages": [
            "Dashboard", "Reports", "Products & Batches", "Performance Analytics",
        ],
    },
    "rep": {
        "can_edit_prices": False,
        "can_approve_invoices": False,
        "can_export": False,
        "can_delete_data": False,
        "can_transfer_doctor": False,
        "pages": [
            "Dashboard", "Clients", "Invoices", "Stock", "Sell-in", "Sell-out",
            "Distribution Overview", "Invoices & Sell-in", "Warehouses",
            "Performance Analytics", "Cash In", "Returns", "Targets",
            "Visits", "Visit plan", "Daily Report", "Budgets", "Reports",
        ],
    },
}

# Role permission ceilings removed: Administrator has full authority to grant or revoke
# any supported operational action permission for any employee regardless of role.
_UNRESTRICTED_OPERATIONAL_CEILINGS: Dict[str, bool] = {
    "can_edit_prices": True,
    "can_approve_invoices": True,
    "can_export": True,
    "can_delete_data": True,
    "can_transfer_doctor": True,
}

ROLE_PERMISSION_CEILINGS: Dict[str, Dict[str, bool]] = {
    "admin": dict(_UNRESTRICTED_OPERATIONAL_CEILINGS),
    "business_unit_manager": dict(_UNRESTRICTED_OPERATIONAL_CEILINGS),
    "first_line_manager": dict(_UNRESTRICTED_OPERATIONAL_CEILINGS),
    "marketing_manager": dict(_UNRESTRICTED_OPERATIONAL_CEILINGS),
    "rep": dict(_UNRESTRICTED_OPERATIONAL_CEILINGS),
}


# Role allowed pages mapping (all operational pages are grantable by Admin)
ROLE_ALLOWED_PAGES: Dict[str, list[str]] = {
    "admin": ALL_PAGES,
    "business_unit_manager": ALL_OPERATIONAL_PAGES,
    "first_line_manager": ALL_OPERATIONAL_PAGES,
    "marketing_manager": ALL_OPERATIONAL_PAGES,
    "rep": ALL_OPERATIONAL_PAGES,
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
    can_transfer_doctor = Column(Boolean, nullable=False, default=False, server_default="false")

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
        """Admin has full authority to grant operational permissions regardless of role."""
        return True
