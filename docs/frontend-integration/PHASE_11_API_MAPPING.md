# Phase 11 — Verified Frontend-to-Backend API Mapping

| Frontend Page | Frontend Service | Verified Backend Endpoint | Required Role |
|---|---|---|---|
| `admin/products` | `src/lib/products/product-service.ts` | `GET/POST/PUT /api/v1/products/*` | Admin |
| `performance-analytics` | `reports-service.ts`, `sell-in-service.ts`, `sell-out-service.ts` | `GET /api/v1/reports/*`, `/sell-in/analytics/*`, `/sell-out/analytics/*` | Admin, BUM, FLM, Marketing |
| `reports` | `src/lib/reports/reports-service.ts` | `GET /api/v1/reports/*`, `GET /api/v1/reports/export` | Admin, BUM, FLM, Rep, Marketing |
| `sell-in` | `src/lib/sell-in/sell-in-service.ts` | `GET/POST /api/v1/sell-in/*` | Admin, BUM, FLM, Rep |
| `cash-in` | `src/lib/cash-in/cash-in-service.ts` | `GET/POST /api/v1/cash-in/*` | Admin, BUM, FLM, Rep |
| `targets` | `src/lib/targets/targets-service.ts` | `GET/POST/PATCH/DELETE /api/v1/targets/*` | Admin, BUM, FLM |
| `invoices` | `src/lib/invoices/invoice-service.ts` | `GET/POST /api/v1/invoices/*` | Admin, BUM, FLM, Rep |
| `visits` | `src/lib/visits/visit-service.ts` | `GET/POST/PATCH /api/v1/visits/*` | Admin, BUM, FLM, Rep |
| `stock` / `warehouses` | `src/lib/inventory/inventory-service.ts` | `GET/POST /api/v1/inventory/*`, `/warehouses/*` | Admin, BUM, FLM |
| `clients` / `doctor-profile` | `src/lib/crm/crm-service.ts` | `GET/POST/PUT/DELETE /api/v1/crm/*` | Admin, BUM, FLM, Rep |
| `admin/users` / `territories` / `settings` | `src/lib/admin/admin-service.ts` | `GET/POST/PUT /api/v1/admin/*` | Admin |
