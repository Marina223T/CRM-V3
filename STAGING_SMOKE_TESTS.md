# Navigen CRM — Staging Smoke Tests

Run these checks on the **Staging** environment (`staging.yourdomain.com` + `staging-api.yourdomain.com` + `navigen_staging`) after Phase 7 deployment. Do NOT run against `navigen_db`.

| # | Smoke Check | Expected Result | Actual Result | Evidence |
|---|---|---|---|---|
| 1 | Frontend loads (`https://staging.yourdomain.com`) | HTTP 200, login screen renders, 0 console errors | *Pending Staging* | — |
| 2 | Backend health (`https://staging-api.yourdomain.com/api/v1/health`) | HTTP 200, `status: "healthy"`, `database: "ok"` | *Pending Staging* | — |
| 3 | Swagger/OpenAPI disabled in `production` mode | `/docs`, `/redoc`, `/openapi.json` return 404 | *Pending Staging* | — |
| 4 | Admin login & logout | Session cookie set (`Secure`, `HttpOnly`), CSRF works, logout revokes session | *Pending Staging* | — |
| 5 | Session persistence across page refresh | Reloading keeps Admin authenticated | *Pending Staging* | — |
| 6 | Unauthorized access rejected | Unauthenticated `GET /api/v1/products` returns 401 | *Pending Staging* | — |
| 7 | Admin authorization works | Admin can access `/admin/users` and create records | *Pending Staging* | — |
| 8 | Product listing & details | Products load, create/edit persists in PostgreSQL | *Pending Staging* | — |
| 9 | Warehouse listing | Warehouses load and persist | *Pending Staging* | — |
| 10 | Stock balances & batch details | `StockDetailSheet` displays real On Hand / Available / Batch | *Pending Staging* | — |
| 11 | Inventory ledger reconciliation | `Reconcile Ledger` reports 0 discrepancies | *Pending Staging* | — |
| 12 | One safe approved business transaction | Create `STG-PRD-001` + `STG-WH-001` + Stock Receipt, verify DB & `audit_logs` | *Pending Staging* | — |
| 13 | File upload/download persistence | Uploaded file stored in `/var/lib/navigen/uploads`, survives container restart | *Pending Staging* | — |
| 14 | Email/SMTP check (if configured) | `/api/v1/health/email` reflects config; test email succeeds if enabled | *Pending Staging* | — |
| 15 | Application logs | No unhandled stack traces or leaked secrets in container/Caddy logs | *Pending Staging* | — |
| 16 | Persistence after backend restart | Restarting `navigen-api` container preserves DB & upload data | *Pending Staging* | — |
| 17 | Persistence after VPS reboot | Rebooting VPS brings PostgreSQL, Caddy, and `navigen-api` back healthy | *Pending Staging* | — |
| 18 | Backup & restore drill | `backup_navigen.sh` + isolated `pg_restore` succeeds with matching row counts | *Pending Staging* | — |
