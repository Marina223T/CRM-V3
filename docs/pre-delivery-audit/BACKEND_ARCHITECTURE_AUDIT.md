# Backend Architecture Audit
- **Framework**: FastAPI + SQLAlchemy 2.0 + Pydantic v2 + Alembic (`k9e0f1g2h3i4 (head)`).
- **Database**: PostgreSQL 18.3 (`navigen_db`) on `127.0.0.1:5432`.
- **Structure**: Clean separation across `app/api/v1/` (routers), `app/services/` (business logic), `app/models/` (ORM), and `app/schemas/` (Pydantic contracts).
