import uuid
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field

from app.schemas.auth import UserPermissionsSchema, UserResponse


class CreateInvitationRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    role: str = Field(pattern="^(admin|business_unit_manager|first_line_manager|marketing_manager|rep)$")
    manager_id: str | None = None
    region: str | None = None
    pages: list[str] | None = None
    can_edit_prices: bool | None = None
    can_approve_invoices: bool | None = None
    can_export: bool | None = None
    can_delete_data: bool | None = None


class InvitationResponse(BaseModel):
    id: str
    user_id: str
    email: str
    role: str
    manager_id: str | None = None
    region: str | None = None
    expires_at: datetime
    accepted_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime
    invitation_status: str = "Pending"
    delivery_status: str = "pending"
    last_delivery_attempt_at: datetime | None = None
    delivery_error: str | None = None


class ApproveRegistrationRequest(BaseModel):
    manager_id: str | None = None
    region: str | None = None


class RejectRegistrationRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class PendingRegistrationItem(BaseModel):
    id: str
    email: str
    full_name: str
    phone: str | None = None
    created_at: datetime
    is_email_verified: bool
    approval_status: str


class UpdateEmployeeRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=50)
    role: str | None = Field(default=None, pattern="^(admin|business_unit_manager|first_line_manager|marketing_manager|rep)$")
    manager_id: str | None = None
    region: str | None = None


class UpdatePermissionsRequest(BaseModel):
    pages: list[str] | None = None
    can_edit_prices: bool | None = None
    can_approve_invoices: bool | None = None
    can_export: bool | None = None
    can_delete_data: bool | None = None
    can_transfer_doctor: bool | None = None


class ReassignManagerRequest(BaseModel):
    manager_id: str | None = None


class UserListResponse(BaseModel):
    items: list[UserResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class HierarchyNode(BaseModel):
    id: str
    full_name: str
    email: str
    role: str
    region: str | None = None
    is_active: bool
    manager_id: str | None = None
    subordinates: list["HierarchyNode"] = Field(default_factory=list)


class HierarchyResponse(BaseModel):
    nodes: list[HierarchyNode]


class PermissionDefinitionItem(BaseModel):
    role: str
    defaults: UserPermissionsSchema
    ceilings: dict[str, bool]
    allowed_pages: list[str]


class PermissionDefinitionsResponse(BaseModel):
    all_pages: list[str]
    roles: list[PermissionDefinitionItem]


class RolePermissionConfigItem(BaseModel):
    role_key: str
    label: str
    pages: list[str] = Field(default_factory=list)
    can_edit_prices: bool = False
    can_approve_invoices: bool = False
    can_export: bool = False
    can_delete_data: bool = False
    can_transfer_doctor: bool = False
    allowed_pages: list[str] = Field(default_factory=list)
    ceilings: dict[str, bool] = Field(default_factory=dict)


class RolePermissionConfigListResponse(BaseModel):
    all_pages: list[str]
    configs: list[RolePermissionConfigItem]


class UpdateRolePermissionConfigRequest(BaseModel):
    pages: list[str] | None = None
    can_edit_prices: bool | None = None
    can_approve_invoices: bool | None = None
    can_export: bool | None = None
    can_delete_data: bool | None = None
    can_transfer_doctor: bool | None = None


# ─────────────────────────────────────────────────────────────────────────────
# Admin Dashboard Schemas (Phase 2L / Business Logic Updates)
# ─────────────────────────────────────────────────────────────────────────────

class AdminDashboardRevenueKPI(BaseModel):
    net_revenue_egp: float
    gross_invoiced_egp: float
    credited_amount_egp: float
    eligible_invoices_count: int
    previous_period_net_revenue_egp: float
    growth_pct: float | None = None
    currency: str = "EGP"
    calculation_policy: str = "Net Revenue = Total Eligible Issued Invoices − Approved Returns/Credits"


class AdminDashboardSellOutKPI(BaseModel):
    net_sell_out_egp: float
    gross_sell_out_egp: float
    returned_sell_out_egp: float
    net_sold_quantity: float
    gross_sold_quantity: float
    returned_quantity: float
    previous_period_net_sell_out_egp: float
    growth_pct: float | None = None
    currency: str = "EGP"


class DoctorVisitFrequencyBucket(BaseModel):
    bucket_label: str
    bucket_label_ar: str
    doctor_count: int
    percentage: float


class AdminDashboardDoctorFrequency(BaseModel):
    total_completed_doctor_visits: int
    distinct_doctors_visited: int
    average_visits_per_doctor: float
    buckets: list[DoctorVisitFrequencyBucket]


class AdminDashboardProductPerformance(BaseModel):
    product_id: str
    product_code: str
    product_name: str
    product_name_ar: str | None = None
    business_unit: str
    business_unit_ar: str | None = None
    dosage_form: str | None = None
    strength: str | None = None
    sell_in_quantity: float
    sell_in_value_egp: float
    sell_out_quantity: float
    sell_out_value_egp: float
    net_invoice_revenue_egp: float
    target_value: float | None = None
    target_type: str | None = None
    achievement_pct: float | None = None


class AdminDashboardTopRep(BaseModel):
    id: str
    name: str
    achievement_pct: float | None = None
    sales_egp: float


class AdminDashboardActionCenter(BaseModel):
    pending_users_count: int
    pending_plans_count: int
    expiring_batches_count: int


class AdminDashboardCashCollectionKPI(BaseModel):
    total_collected_egp: float
    total_overdue_egp: float
    previous_period_collected_egp: float
    growth_pct: float | None = None


class AdminDashboardPacingTrendPoint(BaseModel):
    label: str
    revenue_egp: float


class AdminDashboardRecentActivity(BaseModel):
    id: str
    activity_type: str
    title: str
    title_ar: str
    timestamp: str
    actor: str
    badge_text: str
    badge_variant: str
    detail: str | None = None


class AdminDashboardResponse(BaseModel):
    date_range_type: str
    period_start: str
    period_end: str
    previous_period_start: str
    previous_period_end: str
    revenue: AdminDashboardRevenueKPI
    sell_out: AdminDashboardSellOutKPI
    cash_collection: AdminDashboardCashCollectionKPI
    enterprise_quota: dict
    doctor_frequency: AdminDashboardDoctorFrequency
    product_performance: list[AdminDashboardProductPerformance]
    top_reps: list[AdminDashboardTopRep]
    action_center: AdminDashboardActionCenter
    pacing_trend: list[AdminDashboardPacingTrendPoint]
    recent_activities: list[AdminDashboardRecentActivity]

