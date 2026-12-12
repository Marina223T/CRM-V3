# Navigen Distribution Suite — Backend

FastAPI & SQLAlchemy backend powering the Navigen Distribution Suite with PostgreSQL.

---

## 1. Environment Setup

Copy `.env.example` to `.env` inside `backend/`:
```bash
cp .env.example .env
```

Configure your PostgreSQL credentials and secrets in `.env`:
- `DATABASE_URL`: Connection string (`postgresql+psycopg://<user>:<password>@localhost:5432/navigen_db`).
- `SECRET_KEY`: Minimum 32-character secret for HMAC tokens and session signing.
- `BOOTSTRAP_SECRET`: Dedicated authorization secret for creating the first Admin.
- `FRONTEND_URL` / `CORS_ORIGINS`: Allowed web clients.
- `SMTP_*`: Credentials for production email delivery (optional in development; logs warnings and skips delivery safely if omitted).

---

## 2. Dependencies & Installation

Create and activate a virtual environment, then install requirements:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## 3. Database Migrations

Apply Alembic migrations to bring PostgreSQL up to the latest revision:
```powershell
alembic upgrade head
```

---

## 4. Bootstrapping the First Administrator

Because public registration strictly creates unapproved `rep` accounts, the initial Administrator account must be initialized via the dedicated CLI bootstrap command:

```powershell
$env:PYTHONPATH="."
python -m app.cli.bootstrap_admin --email admin@navigen.com --name "System Administrator" --password "AdminSecure123!" --secret "YOUR_BOOTSTRAP_SECRET"
```

Safety rules enforced by the CLI:
- Requires exact matching `BOOTSTRAP_SECRET`.
- Acquires PostgreSQL transaction-level advisory lock (`42424242`) preventing concurrent execution.
- Refuses if an active Administrator already exists in the system.

---

## 5. Running the Application

Run the development server with hot-reload enabled:
```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Interactive OpenAPI documentation is available at `http://localhost:8000/docs`.

---

## 6. Automated Testing

Run the full test suite (Database constraints, model mappings, and Phase 1B API endpoints):
```powershell
$env:PYTHONPATH="."
python -m unittest discover -s tests -v
```
