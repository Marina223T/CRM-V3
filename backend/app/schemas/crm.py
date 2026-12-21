import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, EmailStr, model_validator


# ─── Territory Schemas ────────────────────────────────────────────────────────

TERRITORY_LEVELS = ("country", "governorate", "city", "district", "area")


class TerritoryCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    name_ar: Optional[str] = Field(None, max_length=150)
    level: Literal["country", "governorate", "city", "district", "area"] = "city"
    parent_id: Optional[uuid.UUID] = None
    primary_manager_id: Optional[uuid.UUID] = None
    region: Optional[str] = Field(None, max_length=100)
    target: Decimal = Field(default=Decimal("0.00"), ge=0)
    target_currency: str = Field(default="EGP", max_length=10)


class TerritoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    name_ar: Optional[str] = Field(None, max_length=150)
    level: Optional[Literal["country", "governorate", "city", "district", "area"]] = None
    parent_id: Optional[uuid.UUID] = None
    clear_parent: bool = False
    primary_manager_id: Optional[uuid.UUID] = None
    clear_primary_manager: bool = False
    region: Optional[str] = Field(None, max_length=100)
    target: Optional[Decimal] = Field(None, ge=0)
    target_currency: Optional[str] = Field(None, max_length=10)
    is_active: Optional[bool] = None


class UserTerritoryAssignmentCreate(BaseModel):
    user_id: uuid.UUID
    role_in_territory: str = Field(default="assigned_rep")
    confirm_hierarchy_conflict: bool = False


class TerritoryAssignedUserItem(BaseModel):
    id: str
    full_name: str
    email: str
    role: str
    role_in_territory: str
    manager_id: Optional[str] = None


class UserTerritoryAssignmentResponse(BaseModel):
    id: str
    user_id: str
    user_name: str
    user_email: str
    territory_id: str
    territory_name: str
    role_in_territory: str
    is_active: bool
    assigned_at: datetime


class TerritoryResponse(BaseModel):
    id: str
    name: str
    name_ar: Optional[str] = None
    level: str = "city"
    parent_id: Optional[str] = None
    parent_name: Optional[str] = None
    primary_manager_id: Optional[str] = None
    primary_manager_name: Optional[str] = None
    primary_manager_role: Optional[str] = None
    effective_manager_id: Optional[str] = None
    effective_manager_name: Optional[str] = None
    effective_manager_role: Optional[str] = None
    is_inherited_manager: bool = False
    inherited_from_id: Optional[str] = None
    inherited_from_name: Optional[str] = None
    region: Optional[str] = None
    target: Decimal
    target_currency: str
    is_active: bool
    lead_rep: Optional[str] = None
    assigned_reps_count: int = 0
    assigned_users: list[TerritoryAssignedUserItem] = Field(default_factory=list)
    accounts_count: int = 0
    created_at: datetime
    updated_at: datetime
    updated_by_id: Optional[str] = None


class TerritoryListResponse(BaseModel):
    items: list[TerritoryResponse]
    total: int


# ─── Specialty Schemas ────────────────────────────────────────────────────────

class SpecialtyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    name_ar: Optional[str] = Field(None, max_length=150)
    description: Optional[str] = None


class SpecialtyUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    name_ar: Optional[str] = Field(None, max_length=150)
    description: Optional[str] = None
    is_active: Optional[bool] = None


class SpecialtyResponse(BaseModel):
    id: str
    name: str
    name_ar: Optional[str] = None
    description: Optional[str] = None
    is_active: bool
    hcp_count: int = 0
    created_at: datetime
    updated_at: datetime
    updated_by_id: Optional[str] = None


class SpecialtyListResponse(BaseModel):
    items: list[SpecialtyResponse]
    total: int


# ─── HCO Schemas ──────────────────────────────────────────────────────────────

class HCOCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    name_ar: Optional[str] = Field(None, max_length=255)
    hco_type: Literal["hospital", "clinic", "pharmacy", "medical_center", "laboratory", "other"] = "clinic"
    territory_id: Optional[uuid.UUID] = None
    region: Optional[str] = Field(None, max_length=100)
    city: Optional[str] = Field(None, max_length=100)
    governorate: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = None
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    phone: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=255)
    assigned_rep_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def reject_hcp_specialty_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for forbidden in ("specialty", "specialty_id", "sub_specialty"):
                if forbidden in data and data[forbidden] not in (None, ""):
                    raise ValueError(f"Field '{forbidden}' is not applicable to HCO organization records.")
        return data


class HCOUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=255)
    name_ar: Optional[str] = Field(None, max_length=255)
    hco_type: Optional[Literal["hospital", "clinic", "pharmacy", "medical_center", "laboratory", "other"]] = None
    territory_id: Optional[uuid.UUID] = None
    region: Optional[str] = Field(None, max_length=100)
    city: Optional[str] = Field(None, max_length=100)
    governorate: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = None
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    phone: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=255)
    assigned_rep_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None

    @model_validator(mode="before")
    @classmethod
    def reject_hcp_specialty_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for forbidden in ("specialty", "specialty_id", "sub_specialty"):
                if forbidden in data and data[forbidden] not in (None, ""):
                    raise ValueError(f"Field '{forbidden}' is not applicable to HCO organization records.")
        return data


class HCOResponse(BaseModel):
    id: str
    name: str
    name_ar: Optional[str] = None
    hco_type: str
    territory_id: Optional[str] = None
    territory_name: Optional[str] = None
    region: Optional[str] = None
    city: Optional[str] = None
    governorate: Optional[str] = None
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    assigned_rep_id: Optional[str] = None
    assigned_rep_name: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    associated_hcp_count: int = 0
    created_at: datetime
    updated_at: datetime
    updated_by_id: Optional[str] = None


class HCOListResponse(BaseModel):
    items: list[HCOResponse]
    total: int


# ─── HCP Schemas ──────────────────────────────────────────────────────────────

class HCPCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=255)
    full_name_ar: Optional[str] = Field(None, max_length=255)
    professional_title: str = Field(default="Dr.", max_length=50)
    hcp_type: Literal["doctor", "pharmacist", "other"] = "doctor"
    specialty_id: Optional[uuid.UUID] = None
    sub_specialty: Optional[str] = Field(None, max_length=100)
    classification: Literal["Class A", "Class B", "Class C"] = "Class A"
    territory_id: Optional[uuid.UUID] = None
    region: Optional[str] = Field(None, max_length=100)
    city: Optional[str] = Field(None, max_length=100)
    governorate: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = None
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    phone: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=255)
    license_number: Optional[str] = Field(None, max_length=100)
    assigned_rep_id: Optional[uuid.UUID] = None
    relationship_status: Literal["Regular", "Key Opinion Leader", "Target", "VIP"] = "Regular"
    notes: Optional[str] = None


class HCPUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=255)
    full_name_ar: Optional[str] = Field(None, max_length=255)
    professional_title: Optional[str] = Field(None, max_length=50)
    hcp_type: Optional[Literal["doctor", "pharmacist", "other"]] = None
    specialty_id: Optional[uuid.UUID] = None
    sub_specialty: Optional[str] = Field(None, max_length=100)
    classification: Optional[Literal["Class A", "Class B", "Class C"]] = None
    territory_id: Optional[uuid.UUID] = None
    region: Optional[str] = Field(None, max_length=100)
    city: Optional[str] = Field(None, max_length=100)
    governorate: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = None
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    phone: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=255)
    license_number: Optional[str] = Field(None, max_length=100)
    assigned_rep_id: Optional[uuid.UUID] = None
    relationship_status: Optional[Literal["Regular", "Key Opinion Leader", "Target", "VIP"]] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None


class HCPResponse(BaseModel):
    id: str
    full_name: str
    full_name_ar: Optional[str] = None
    professional_title: str
    hcp_type: str
    specialty_id: Optional[str] = None
    specialty_name: Optional[str] = None
    sub_specialty: Optional[str] = None
    classification: str
    territory_id: Optional[str] = None
    territory_name: Optional[str] = None
    region: Optional[str] = None
    city: Optional[str] = None
    governorate: Optional[str] = None
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    license_number: Optional[str] = None
    assigned_rep_id: Optional[str] = None
    assigned_rep_name: Optional[str] = None
    relationship_status: str
    notes: Optional[str] = None
    is_active: bool
    associated_hco_count: int = 0
    created_by_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    updated_by_id: Optional[str] = None


class HCPTransferRequest(BaseModel):
    new_rep_id: uuid.UUID
    reason: Optional[str] = Field(None, max_length=500)


class HCPListResponse(BaseModel):
    items: list[HCPResponse]
    total: int


# ─── Affiliation Schemas ──────────────────────────────────────────────────────

class AffiliationCreate(BaseModel):
    hcp_id: uuid.UUID
    hco_id: uuid.UUID
    position: Optional[str] = Field(None, max_length=150)
    department: Optional[str] = Field(None, max_length=150)
    is_primary: bool = False
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    notes: Optional[str] = None


class AffiliationResponse(BaseModel):
    id: str
    hcp_id: str
    hcp_name: str
    hco_id: str
    hco_name: str
    position: Optional[str] = None
    department: Optional[str] = None
    is_primary: bool
    is_active: bool
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    notes: Optional[str] = None
    created_at: datetime


# ─── Unified Client Schema (For Frontend Clients Page) ────────────────────────

class ClientUnifiedRecord(BaseModel):
    id: str
    name: str
    name_ar: Optional[str] = None
    client_category: Literal["hcp", "hco"]
    entity_type: str  # doctor, pharmacist, hospital, clinic, pharmacy, etc.
    meta: str
    status: str
    active: bool
    specialty: str
    classification: Optional[str] = None
    region: str
    rep_id: Optional[str] = None
    rep_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    notes: Optional[str] = None
    relationship_status: Optional[str] = None
    associated_hco_ids: list[str] = []
    associated_hco_names: list[str] = []
    associated_hcp_ids: list[str] = []
    associated_hcp_names: list[str] = []
    created_at: datetime
    updated_at: datetime
    updated_by_id: Optional[str] = None


class ClientUnifiedListResponse(BaseModel):
    items: list[ClientUnifiedRecord]
    total: int


# ─── Regions ─────────────────────────────────────────────────────────────────

class RegionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    name_ar: Optional[str] = Field(None, max_length=150)


class RegionResponse(BaseModel):
    id: str
    name: str
    name_ar: Optional[str] = None
    is_active: bool = True
    created_at: datetime

    model_config = {"from_attributes": True}


class RegionListResponse(BaseModel):
    items: list[RegionResponse]
    total: int
