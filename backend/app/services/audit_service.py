import ipaddress
import uuid
from typing import Any
from sqlalchemy.orm import Session
from app.models.audit_log import AuditLog


def sanitize_ip(ip: str | None) -> str | None:
    if not ip:
        return None
    try:
        ipaddress.ip_address(ip)
        return ip
    except ValueError:
        return None


def log_action(
    db: Session,
    action: str,
    actor_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    old_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    """Record an append-only audit log entry."""
    valid_ip = sanitize_ip(ip_address)
    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        old_value=old_value,
        new_value=new_value,
        ip_address=valid_ip,
        user_agent=user_agent[:500] if user_agent else None,
    )
    db.add(entry)
    db.flush()
    return entry
