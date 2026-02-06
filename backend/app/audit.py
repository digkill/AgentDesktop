from fastapi import Request
from sqlalchemy.orm import Session

from .models import AuditLog, User


def write_audit_log(
    db: Session,
    actor: User | None,
    tenant_id: int,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    details: dict | None = None,
    request: Request | None = None,
) -> None:
    row = AuditLog(
        tenant_id=tenant_id,
        actor_id=actor.id if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
        ip_address=request.client.host if request and request.client else None,
        user_agent=request.headers.get("user-agent") if request else None,
    )
    db.add(row)
    db.commit()
