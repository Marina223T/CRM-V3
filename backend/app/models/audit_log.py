from datetime import datetime, timezone

from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    actor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action = Column(Text, nullable=False)
    target_type = Column(Text, nullable=True)
    target_id = Column(Text, nullable=True)
    old_value = Column(JSONB, nullable=True)
    new_value = Column(JSONB, nullable=True)
    ip_address = Column(INET, nullable=True)
    user_agent = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    actor = relationship("User", foreign_keys=[actor_id], lazy="select")

    __table_args__ = (
        Index("idx_audit_logs_actor_id", "actor_id"),
        Index("idx_audit_logs_target", "target_type", "target_id"),
        Index("idx_audit_logs_created_at", created_at.desc()),
    )


# Attach DDL trigger on table creation to enforce immutability
from sqlalchemy import event, text

@event.listens_for(AuditLog.__table__, "after_create")
def create_audit_log_protection_trigger(target, connection, **kw):
    connection.execute(text("""
        CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Audit log entries are immutable and cannot be updated or deleted.';
            END IF;
            IF TG_OP = 'UPDATE' THEN
                IF OLD.actor_id IS NOT NULL AND NEW.actor_id IS NULL
                   AND OLD.action = NEW.action
                   AND OLD.target_type IS NOT DISTINCT FROM NEW.target_type
                   AND OLD.target_id IS NOT DISTINCT FROM NEW.target_id
                   AND OLD.old_value IS NOT DISTINCT FROM NEW.old_value
                   AND OLD.new_value IS NOT DISTINCT FROM NEW.new_value
                   AND OLD.ip_address IS NOT DISTINCT FROM NEW.ip_address
                   AND OLD.user_agent IS NOT DISTINCT FROM NEW.user_agent
                   AND OLD.created_at = NEW.created_at THEN
                    RETURN NEW;
                END IF;
                RAISE EXCEPTION 'Audit log entries are immutable and cannot be updated or deleted.';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    connection.execute(text("""
        DROP TRIGGER IF EXISTS trg_protect_audit_logs ON audit_logs;
        CREATE TRIGGER trg_protect_audit_logs
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW
        EXECUTE FUNCTION prevent_audit_log_mutation();
    """))

