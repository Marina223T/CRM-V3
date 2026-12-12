"""protect_audit_logs_immutability

Revision ID: e4a1b2c3d4e5
Revises: 8d9dd25c5b2c
Create Date: 2026-11-28 17:30:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'e4a1b2c3d4e5'
down_revision: Union[str, Sequence[str], None] = '8d9dd25c5b2c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add database trigger to enforce audit log immutability (blocks UPDATE and DELETE)."""
    op.execute(sa.text(r"""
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

    op.execute(sa.text("""
        DROP TRIGGER IF EXISTS trg_protect_audit_logs ON audit_logs;
        CREATE TRIGGER trg_protect_audit_logs
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW
        EXECUTE FUNCTION prevent_audit_log_mutation();
    """))


def downgrade() -> None:
    """Drop audit log mutation protection trigger."""
    op.execute(sa.text("DROP TRIGGER IF EXISTS trg_protect_audit_logs ON audit_logs;"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS prevent_audit_log_mutation();"))
