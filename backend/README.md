---
title: Navigen Distribution Suite API
emoji: 💊
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# Navigen Distribution Suite API (Test Deployment)

FastAPI backend for the Navigen CRM & Distribution Suite, configured for Hugging Face Spaces (Docker SDK, port 7860) with Neon PostgreSQL.

- Liveness check: `GET /health`
- Full readiness check: `GET /api/v1/health`
- See `DEPLOY_TEST.md` in the repository root for setup and Space Secrets instructions.
