# Security Audit
- Password hashing, JWT/cookie session management, CSRF double-submit protection, rate limiting, and RBAC are verified in `test_auth_api.py` and `test_phase1d_security.py`.
- `LoginForm.tsx` / `auth-service.ts` safely normalize FastAPI error responses without `[object Object]` coercion.
- Note: Pydantic `EmailStr` rejects `.local` reserved domains (e.g. `admin.test@navigen.local`).
