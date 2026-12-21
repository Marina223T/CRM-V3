import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.hco import HCO
from app.models.hcp import HCP
from app.models.territory import Territory
from app.models.user import User
from app.schemas.crm import (
    AffiliationCreate,
    AffiliationResponse,
    ClientUnifiedListResponse,
    HCOCreate,
    HCOListResponse,
    HCOResponse,
    HCOUpdate,
    HCPCreate,
    HCPListResponse,
    HCPResponse,
    HCPTransferRequest,
    HCPUpdate,
    SpecialtyCreate,
    SpecialtyListResponse,
    SpecialtyResponse,
    SpecialtyUpdate,
    RegionCreate,
    RegionListResponse,
    RegionResponse,
    TerritoryCreate,
    TerritoryListResponse,
    TerritoryResponse,
    TerritoryUpdate,
    UserTerritoryAssignmentCreate,
    UserTerritoryAssignmentResponse,
)
from app.services import crm_service

router = APIRouter(prefix="/crm", tags=["CRM Master Data"])


# ─── Territories ─────────────────────────────────────────────────────────────

@router.get("/territories", response_model=TerritoryListResponse)
def get_territories(
    active_only: bool = Query(False),
    governorate_id: Optional[uuid.UUID] = Query(None),
    city_id: Optional[uuid.UUID] = Query(None),
    manager_id: Optional[uuid.UUID] = Query(None),
    unassigned_only: bool = Query(False),
    level: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = crm_service.list_territories(
        db,
        active_only=active_only,
        current_user=current_user,
        governorate_id=governorate_id,
        city_id=city_id,
        manager_id=manager_id,
        unassigned_only=unassigned_only,
        level=level,
    )
    return {"items": items, "total": len(items)}


@router.post("/territories", response_model=TerritoryResponse, status_code=status.HTTP_201_CREATED)
def create_territory(
    payload: TerritoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    terr = crm_service.create_territory(db, payload, current_user)
    db.commit()
    return crm_service.get_territory_by_id(db, terr.id, current_user)


@router.get("/territories/{territory_id}", response_model=TerritoryResponse)
def get_territory(
    territory_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return crm_service.get_territory_by_id(db, territory_id, current_user)


@router.put("/territories/{territory_id}", response_model=TerritoryResponse)
def update_territory(
    territory_id: uuid.UUID,
    payload: TerritoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    terr = crm_service.update_territory(db, territory_id, payload, current_user)
    db.commit()
    return crm_service.get_territory_by_id(db, terr.id, current_user)


@router.delete("/territories/{territory_id}", response_model=TerritoryResponse)
def archive_territory(
    territory_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    terr = crm_service.archive_territory(db, territory_id, current_user)
    db.commit()
    return crm_service.get_territory_by_id(db, terr.id, current_user)


@router.post("/territories/{territory_id}/assign", response_model=UserTerritoryAssignmentResponse)
def assign_user_to_territory(
    territory_id: uuid.UUID,
    payload: UserTerritoryAssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    assignment = crm_service.assign_user_to_territory(
        db,
        territory_id=territory_id,
        user_id=payload.user_id,
        role_in_territory=payload.role_in_territory,
        admin_user=current_user,
        confirm_hierarchy_conflict=payload.confirm_hierarchy_conflict,
    )
    db.commit()
    return UserTerritoryAssignmentResponse(
        id=str(assignment.id),
        user_id=str(assignment.user_id),
        user_name=assignment.user.full_name,
        user_email=assignment.user.email,
        territory_id=str(assignment.territory_id),
        territory_name=assignment.territory.name,
        role_in_territory=assignment.role_in_territory,
        is_active=assignment.is_active,
        assigned_at=assignment.assigned_at,
    )


@router.delete("/territories/{territory_id}/assignments/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def unassign_user_from_territory(
    territory_id: uuid.UUID,
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    crm_service.unassign_user_from_territory(db, territory_id=territory_id, user_id=user_id, admin_user=current_user)
    db.commit()


# ─── Specialties ─────────────────────────────────────────────────────────────

@router.get("/specialties", response_model=SpecialtyListResponse)
def get_specialties(
    active_only: bool = Query(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = crm_service.list_specialties(db, active_only=active_only)
    return {"items": items, "total": len(items)}


@router.post("/specialties", response_model=SpecialtyResponse, status_code=status.HTTP_201_CREATED)
def create_specialty(
    payload: SpecialtyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    spec = crm_service.create_specialty(db, payload, current_user)
    db.commit()
    return SpecialtyResponse(
        id=str(spec.id),
        name=spec.name,
        name_ar=spec.name_ar,
        description=spec.description,
        is_active=spec.is_active,
        hcp_count=0,
        created_at=spec.created_at,
        updated_at=spec.updated_at,
    )


@router.put("/specialties/{specialty_id}", response_model=SpecialtyResponse)
def update_specialty(
    specialty_id: uuid.UUID,
    payload: SpecialtyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    spec = crm_service.update_specialty(db, specialty_id, payload, current_user)
    db.commit()
    items = crm_service.list_specialties(db, active_only=False)
    match = next((item for item in items if item["id"] == str(specialty_id)), None)
    return match


@router.delete("/specialties/{specialty_id}", response_model=SpecialtyResponse)
def archive_specialty(
    specialty_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    spec = crm_service.archive_specialty(db, specialty_id, current_user)
    db.commit()
    items = crm_service.list_specialties(db, active_only=False)
    match = next((item for item in items if item["id"] == str(specialty_id)), None)
    return match


# ─── HCOs ────────────────────────────────────────────────────────────────────

@router.get("/hcos", response_model=HCOListResponse)
def get_hcos(
    status_filter: Optional[str] = Query("active", alias="status"),
    search: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    res = crm_service.get_unified_clients(
        db,
        user=current_user,
        category="hco",
        status_filter=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )
    items = [
        HCOResponse(
            id=item["id"],
            name=item["name"],
            name_ar=item["name_ar"],
            hco_type=item["entity_type"],
            region=item["region"],
            phone=item["phone"],
            email=item["email"],
            address=item["address"],
            assigned_rep_id=item["rep_id"],
            assigned_rep_name=item["rep_name"],
            notes=item["notes"],
            is_active=item["active"],
            associated_hcp_count=len(item["associated_hcp_names"]),
            created_at=item["created_at"],
            updated_at=item["updated_at"],
        )
        for item in res["items"]
    ]
    return {"items": items, "total": res["total"]}


@router.post("/hcos", response_model=HCOResponse, status_code=status.HTTP_201_CREATED)
def create_hco(
    payload: HCOCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hco = crm_service.create_hco(db, payload, current_user)
    db.commit()
    return HCOResponse(
        id=str(hco.id),
        name=hco.name,
        name_ar=hco.name_ar,
        hco_type=hco.hco_type,
        territory_id=str(hco.territory_id) if hco.territory_id else None,
        region=hco.region,
        city=hco.city,
        governorate=hco.governorate,
        address=hco.address,
        phone=hco.phone,
        email=hco.email,
        assigned_rep_id=str(hco.assigned_rep_id) if hco.assigned_rep_id else None,
        assigned_rep_name=hco.assigned_rep.full_name if hco.assigned_rep else None,
        notes=hco.notes,
        is_active=hco.is_active,
        associated_hcp_count=0,
        created_at=hco.created_at,
        updated_at=hco.updated_at,
    )


@router.get("/hcos/{hco_id}", response_model=HCOResponse)
def get_hco_detail(
    hco_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hco = db.get(HCO, hco_id)
    if not hco:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Healthcare Organization not found.")
    return HCOResponse(
        id=str(hco.id),
        name=hco.name,
        name_ar=hco.name_ar,
        hco_type=hco.hco_type,
        territory_id=str(hco.territory_id) if hco.territory_id else None,
        region=hco.region,
        city=hco.city,
        governorate=hco.governorate,
        address=hco.address,
        phone=hco.phone,
        email=hco.email,
        assigned_rep_id=str(hco.assigned_rep_id) if hco.assigned_rep_id else None,
        assigned_rep_name=hco.assigned_rep.full_name if hco.assigned_rep else None,
        notes=hco.notes,
        is_active=hco.is_active,
        associated_hcp_count=len(hco.affiliations),
        created_at=hco.created_at,
        updated_at=hco.updated_at,
    )


@router.put("/hcos/{hco_id}", response_model=HCOResponse)
def update_hco(
    hco_id: uuid.UUID,
    payload: HCOUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hco = crm_service.update_hco(db, hco_id, payload, current_user)
    db.commit()
    return HCOResponse(
        id=str(hco.id),
        name=hco.name,
        name_ar=hco.name_ar,
        hco_type=hco.hco_type,
        territory_id=str(hco.territory_id) if hco.territory_id else None,
        region=hco.region,
        city=hco.city,
        governorate=hco.governorate,
        address=hco.address,
        phone=hco.phone,
        email=hco.email,
        assigned_rep_id=str(hco.assigned_rep_id) if hco.assigned_rep_id else None,
        assigned_rep_name=hco.assigned_rep.full_name if hco.assigned_rep else None,
        notes=hco.notes,
        is_active=hco.is_active,
        associated_hcp_count=len(hco.affiliations),
        created_at=hco.created_at,
        updated_at=hco.updated_at,
    )


@router.delete("/hcos/{hco_id}", response_model=HCOResponse)
def archive_hco(
    hco_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hco = crm_service.archive_hco(db, hco_id, current_user)
    db.commit()
    return HCOResponse(
        id=str(hco.id),
        name=hco.name,
        name_ar=hco.name_ar,
        hco_type=hco.hco_type,
        territory_id=str(hco.territory_id) if hco.territory_id else None,
        region=hco.region,
        city=hco.city,
        governorate=hco.governorate,
        address=hco.address,
        phone=hco.phone,
        email=hco.email,
        assigned_rep_id=str(hco.assigned_rep_id) if hco.assigned_rep_id else None,
        assigned_rep_name=hco.assigned_rep.full_name if hco.assigned_rep else None,
        notes=hco.notes,
        is_active=hco.is_active,
        associated_hcp_count=len(hco.affiliations),
        created_at=hco.created_at,
        updated_at=hco.updated_at,
    )


@router.get("/hcos/{hco_id}/affiliations", response_model=list[AffiliationResponse])
def get_hco_affiliations(
    hco_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return crm_service.list_affiliations_for_hco(db, hco_id)


# ─── HCPs ────────────────────────────────────────────────────────────────────

@router.get("/hcps", response_model=HCPListResponse)
def get_hcps(
    status_filter: Optional[str] = Query("active", alias="status"),
    specialty: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    res = crm_service.get_unified_clients(
        db,
        user=current_user,
        category="hcp",
        specialty=specialty,
        status_filter=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )
    items = [
        HCPResponse(
            id=item["id"],
            full_name=item["name"],
            full_name_ar=item["name_ar"],
            professional_title="Dr.",
            hcp_type=item["entity_type"],
            specialty_name=item["specialty"],
            classification=item["classification"],
            region=item["region"],
            phone=item["phone"],
            email=item["email"],
            address=item["address"],
            assigned_rep_id=item["rep_id"],
            assigned_rep_name=item["rep_name"],
            relationship_status=item["relationship_status"] or "Regular",
            notes=item["notes"],
            is_active=item["active"],
            associated_hco_count=len(item["associated_hco_names"]),
            created_by_id=item.get("created_by_id"),
            created_at=item["created_at"],
            updated_at=item["updated_at"],
        )
        for item in res["items"]
    ]
    return {"items": items, "total": res["total"]}


@router.post("/hcps", response_model=HCPResponse, status_code=status.HTTP_201_CREATED)
def create_hcp(
    payload: HCPCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hcp = crm_service.create_hcp(db, payload, current_user)
    db.commit()
    return HCPResponse(
        id=str(hcp.id),
        full_name=hcp.full_name,
        full_name_ar=hcp.full_name_ar,
        professional_title=hcp.professional_title,
        hcp_type=hcp.hcp_type,
        specialty_id=str(hcp.specialty_id) if hcp.specialty_id else None,
        specialty_name=hcp.specialty.name if hcp.specialty else None,
        sub_specialty=hcp.sub_specialty,
        classification=hcp.classification,
        territory_id=str(hcp.territory_id) if hcp.territory_id else None,
        region=hcp.region,
        city=hcp.city,
        governorate=hcp.governorate,
        address=hcp.address,
        latitude=float(hcp.latitude) if hcp.latitude is not None else None,
        longitude=float(hcp.longitude) if hcp.longitude is not None else None,
        phone=hcp.phone,
        email=hcp.email,
        license_number=hcp.license_number,
        assigned_rep_id=str(hcp.assigned_rep_id) if hcp.assigned_rep_id else None,
        assigned_rep_name=hcp.assigned_rep.full_name if hcp.assigned_rep else None,
        relationship_status=hcp.relationship_status,
        notes=hcp.notes,
        is_active=hcp.is_active,
        associated_hco_count=0,
        created_by_id=str(hcp.created_by_id) if getattr(hcp, "created_by_id", None) else None,
        created_at=hcp.created_at,
        updated_at=hcp.updated_at,
        updated_by_id=str(hcp.updated_by_id) if getattr(hcp, "updated_by_id", None) else None,
    )


@router.get("/hcps/{hcp_id}", response_model=HCPResponse)
def get_hcp_detail(
    hcp_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hcp = db.get(HCP, hcp_id)
    if not hcp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Healthcare Professional not found.")
    visible_reps = crm_service.get_authorized_rep_ids(db, current_user)
    if visible_reps is not None and hcp.assigned_rep_id not in visible_reps:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied: Healthcare Professional outside your scope.")
    return HCPResponse(
        id=str(hcp.id),
        full_name=hcp.full_name,
        full_name_ar=hcp.full_name_ar,
        professional_title=hcp.professional_title,
        hcp_type=hcp.hcp_type,
        specialty_id=str(hcp.specialty_id) if hcp.specialty_id else None,
        specialty_name=hcp.specialty.name if hcp.specialty else None,
        sub_specialty=hcp.sub_specialty,
        classification=hcp.classification,
        territory_id=str(hcp.territory_id) if hcp.territory_id else None,
        region=hcp.region,
        city=hcp.city,
        governorate=hcp.governorate,
        address=hcp.address,
        latitude=float(hcp.latitude) if hcp.latitude is not None else None,
        longitude=float(hcp.longitude) if hcp.longitude is not None else None,
        phone=hcp.phone,
        email=hcp.email,
        license_number=hcp.license_number,
        assigned_rep_id=str(hcp.assigned_rep_id) if hcp.assigned_rep_id else None,
        assigned_rep_name=hcp.assigned_rep.full_name if hcp.assigned_rep else None,
        relationship_status=hcp.relationship_status,
        notes=hcp.notes,
        is_active=hcp.is_active,
        associated_hco_count=len(hcp.affiliations),
        created_by_id=str(hcp.created_by_id) if getattr(hcp, "created_by_id", None) else None,
        created_at=hcp.created_at,
        updated_at=hcp.updated_at,
        updated_by_id=str(hcp.updated_by_id) if getattr(hcp, "updated_by_id", None) else None,
    )


@router.put("/hcps/{hcp_id}", response_model=HCPResponse)
def update_hcp(
    hcp_id: uuid.UUID,
    payload: HCPUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hcp = crm_service.update_hcp(db, hcp_id, payload, current_user)
    db.commit()
    return HCPResponse(
        id=str(hcp.id),
        full_name=hcp.full_name,
        full_name_ar=hcp.full_name_ar,
        professional_title=hcp.professional_title,
        hcp_type=hcp.hcp_type,
        specialty_id=str(hcp.specialty_id) if hcp.specialty_id else None,
        specialty_name=hcp.specialty.name if hcp.specialty else None,
        sub_specialty=hcp.sub_specialty,
        classification=hcp.classification,
        territory_id=str(hcp.territory_id) if hcp.territory_id else None,
        region=hcp.region,
        city=hcp.city,
        governorate=hcp.governorate,
        address=hcp.address,
        latitude=float(hcp.latitude) if hcp.latitude is not None else None,
        longitude=float(hcp.longitude) if hcp.longitude is not None else None,
        phone=hcp.phone,
        email=hcp.email,
        license_number=hcp.license_number,
        assigned_rep_id=str(hcp.assigned_rep_id) if hcp.assigned_rep_id else None,
        assigned_rep_name=hcp.assigned_rep.full_name if hcp.assigned_rep else None,
        relationship_status=hcp.relationship_status,
        notes=hcp.notes,
        is_active=hcp.is_active,
        associated_hco_count=len(hcp.affiliations),
        created_by_id=str(hcp.created_by_id) if getattr(hcp, "created_by_id", None) else None,
        created_at=hcp.created_at,
        updated_at=hcp.updated_at,
        updated_by_id=str(hcp.updated_by_id) if getattr(hcp, "updated_by_id", None) else None,
    )


@router.delete("/hcps/{hcp_id}", response_model=HCPResponse)
def archive_hcp(
    hcp_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hcp = crm_service.archive_hcp(db, hcp_id, current_user)
    db.commit()
    return HCPResponse(
        id=str(hcp.id),
        full_name=hcp.full_name,
        full_name_ar=hcp.full_name_ar,
        professional_title=hcp.professional_title,
        hcp_type=hcp.hcp_type,
        specialty_id=str(hcp.specialty_id) if hcp.specialty_id else None,
        specialty_name=hcp.specialty.name if hcp.specialty else None,
        sub_specialty=hcp.sub_specialty,
        classification=hcp.classification,
        territory_id=str(hcp.territory_id) if hcp.territory_id else None,
        region=hcp.region,
        city=hcp.city,
        governorate=hcp.governorate,
        address=hcp.address,
        latitude=float(hcp.latitude) if hcp.latitude is not None else None,
        longitude=float(hcp.longitude) if hcp.longitude is not None else None,
        phone=hcp.phone,
        email=hcp.email,
        license_number=hcp.license_number,
        assigned_rep_id=str(hcp.assigned_rep_id) if hcp.assigned_rep_id else None,
        assigned_rep_name=hcp.assigned_rep.full_name if hcp.assigned_rep else None,
        relationship_status=hcp.relationship_status,
        notes=hcp.notes,
        is_active=hcp.is_active,
        associated_hco_count=len(hcp.affiliations),
        created_at=hcp.created_at,
        updated_at=hcp.updated_at,
        updated_by_id=str(hcp.updated_by_id) if getattr(hcp, "updated_by_id", None) else None,
    )


@router.post("/hcps/{hcp_id}/transfer", response_model=HCPResponse)
def transfer_hcp(
    hcp_id: uuid.UUID,
    payload: HCPTransferRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hcp = crm_service.transfer_hcp(
        db=db,
        hcp_id=hcp_id,
        new_rep_id=payload.new_rep_id,
        user=current_user,
        reason=payload.reason,
    )
    db.commit()
    return HCPResponse(
        id=str(hcp.id),
        full_name=hcp.full_name,
        full_name_ar=hcp.full_name_ar,
        professional_title=hcp.professional_title,
        hcp_type=hcp.hcp_type,
        specialty_id=str(hcp.specialty_id) if hcp.specialty_id else None,
        specialty_name=hcp.specialty.name if hcp.specialty else None,
        sub_specialty=hcp.sub_specialty,
        classification=hcp.classification,
        territory_id=str(hcp.territory_id) if hcp.territory_id else None,
        region=hcp.region,
        city=hcp.city,
        governorate=hcp.governorate,
        address=hcp.address,
        latitude=float(hcp.latitude) if hcp.latitude is not None else None,
        longitude=float(hcp.longitude) if hcp.longitude is not None else None,
        phone=hcp.phone,
        email=hcp.email,
        license_number=hcp.license_number,
        assigned_rep_id=str(hcp.assigned_rep_id) if hcp.assigned_rep_id else None,
        assigned_rep_name=hcp.assigned_rep.full_name if hcp.assigned_rep else None,
        relationship_status=hcp.relationship_status,
        notes=hcp.notes,
        is_active=hcp.is_active,
        associated_hco_count=len(hcp.affiliations),
        created_by_id=str(hcp.created_by_id) if getattr(hcp, "created_by_id", None) else None,
        created_at=hcp.created_at,
        updated_at=hcp.updated_at,
        updated_by_id=str(hcp.updated_by_id) if getattr(hcp, "updated_by_id", None) else None,
    )


@router.get("/hcps/{hcp_id}/affiliations", response_model=list[AffiliationResponse])
def get_hcp_affiliations(
    hcp_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return crm_service.list_affiliations_for_hcp(db, hcp_id)


# ─── Affiliations ────────────────────────────────────────────────────────────

@router.post("/affiliations", response_model=AffiliationResponse, status_code=status.HTTP_201_CREATED)
def create_affiliation(
    payload: AffiliationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    aff = crm_service.create_affiliation(db, payload, current_user)
    db.commit()
    return AffiliationResponse(
        id=str(aff.id),
        hcp_id=str(aff.hcp_id),
        hcp_name=aff.hcp.full_name,
        hco_id=str(aff.hco_id),
        hco_name=aff.hco.name,
        position=aff.position,
        department=aff.department,
        is_primary=aff.is_primary,
        is_active=aff.is_active,
        start_date=aff.start_date,
        end_date=aff.end_date,
        notes=aff.notes,
        created_at=aff.created_at,
    )


@router.post("/affiliations/{affiliation_id}/terminate", response_model=AffiliationResponse)
def terminate_affiliation(
    affiliation_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    aff = crm_service.terminate_affiliation(db, affiliation_id, current_user)
    db.commit()
    return AffiliationResponse(
        id=str(aff.id),
        hcp_id=str(aff.hcp_id),
        hcp_name=aff.hcp.full_name,
        hco_id=str(aff.hco_id),
        hco_name=aff.hco.name,
        position=aff.position,
        department=aff.department,
        is_primary=aff.is_primary,
        is_active=aff.is_active,
        start_date=aff.start_date,
        end_date=aff.end_date,
        notes=aff.notes,
        created_at=aff.created_at,
    )


# ─── Unified Client Listing (For Frontend Clients Page) ──────────────────────

@router.get("/clients", response_model=ClientUnifiedListResponse)
def get_unified_clients(
    category: Optional[str] = Query("all"),
    specialty: Optional[str] = Query(None),
    classification: Optional[str] = Query(None),
    region: Optional[str] = Query(None),
    assigned_rep_id: Optional[uuid.UUID] = Query(None),
    status_filter: Optional[str] = Query("active", alias="status"),
    search: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return crm_service.get_unified_clients(
        db,
        user=current_user,
        category=category,
        specialty=specialty,
        classification=classification,
        region=region,
        assigned_rep_id=assigned_rep_id,
        status_filter=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )


# ─── Regions ─────────────────────────────────────────────────────────────────

@router.get("/regions", response_model=RegionListResponse)
def list_regions(
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = crm_service.list_regions(db, search=search, active_only=True)
    items = [
        RegionResponse(
            id=str(r.id),
            name=r.name,
            name_ar=r.name_ar,
            is_active=r.is_active,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return {"items": items, "total": len(items)}


@router.post("/regions", response_model=RegionResponse, status_code=status.HTTP_201_CREATED)
def create_region(
    payload: RegionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    reg = crm_service.create_region(db, payload, current_user)
    db.commit()
    return RegionResponse(
        id=str(reg.id),
        name=reg.name,
        name_ar=reg.name_ar,
        is_active=reg.is_active,
        created_at=reg.created_at,
    )
