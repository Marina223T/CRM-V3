"""
Tests for GET /api/v1/reports/export-logs organizational scope visibility:
- admin sees all rows
- BUM sees own rows + BU FLMs' and reps' rows, nothing from another BU
- FLM sees own rows + team reps' rows, nothing from another team
- rep sees only own rows
- user with no resolvable scope (e.g. unattached manager) sees only own rows
(navigen_test_db only)
"""

from __future__ import annotations

import os
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.v1.reports import get_export_logs
from app.db.session import SessionLocal
from app.models.report import ReportExportLog
from app.models.user import User


def _mk_user(db, role: str, manager_id=None) -> User:
    u = User(
        email=f"expscope_{role}_{uuid.uuid4().hex[:8]}@test.local",
        full_name=f"ExpScope {role}",
        password_hash="x",
        role=role,
        manager_id=manager_id,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _mk_log(db, user: User, report_type: str = "financial") -> ReportExportLog:
    lg = ReportExportLog(
        report_type=report_type,
        export_format="csv",
        row_count=10,
        filters_applied={"tag": str(user.id)},
        exported_by_id=user.id,
    )
    db.add(lg)
    db.commit()
    db.refresh(lg)
    return lg


def test_export_logs_scoping_hierarchy():
    db = SessionLocal()
    user_ids: list = []
    log_ids: list = []
    try:
        admin = _mk_user(db, "admin")
        bum1 = _mk_user(db, "business_unit_manager")
        bum2 = _mk_user(db, "business_unit_manager")
        flm1 = _mk_user(db, "first_line_manager", manager_id=bum1.id)
        flm2 = _mk_user(db, "first_line_manager", manager_id=bum2.id)
        rep1 = _mk_user(db, "rep", manager_id=flm1.id)
        rep2 = _mk_user(db, "rep", manager_id=flm2.id)
        isolated_flm = _mk_user(db, "first_line_manager")
        user_ids.extend([admin.id, bum1.id, bum2.id, flm1.id, flm2.id, rep1.id, rep2.id, isolated_flm.id])

        l_admin = _mk_log(db, admin)
        l_bum1 = _mk_log(db, bum1)
        l_bum2 = _mk_log(db, bum2)
        l_flm1 = _mk_log(db, flm1)
        l_flm2 = _mk_log(db, flm2)
        l_rep1 = _mk_log(db, rep1)
        l_rep2 = _mk_log(db, rep2)
        l_isolated = _mk_log(db, isolated_flm)
        log_ids.extend([l.id for l in (l_admin, l_bum1, l_bum2, l_flm1, l_flm2, l_rep1, l_rep2, l_isolated)])

        all_test_ids = set(log_ids)

        def _seen_ids(actor: User) -> set:
            rows = get_export_logs(limit=200, db=db, current_user=actor)
            return {r.id for r in rows} & all_test_ids

        # 1. Admin sees all
        assert _seen_ids(admin) == all_test_ids

        # 2. BUM1 sees own + FLM1 + Rep1, nothing from BUM2's unit
        assert _seen_ids(bum1) == {l_bum1.id, l_flm1.id, l_rep1.id}

        # 3. FLM1 sees own + Rep1, nothing from FLM2/BUM1/BUM2
        assert _seen_ids(flm1) == {l_flm1.id, l_rep1.id}

        # 4. Rep1 sees only own
        assert _seen_ids(rep1) == {l_rep1.id}

        # 5. User with no subordinates / unresolvable scope sees only own
        assert _seen_ids(isolated_flm) == {l_isolated.id}
    finally:
        db.rollback()
        if log_ids:
            db.query(ReportExportLog).filter(ReportExportLog.id.in_(log_ids)).delete(synchronize_session=False)
        if user_ids:
            db.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()
