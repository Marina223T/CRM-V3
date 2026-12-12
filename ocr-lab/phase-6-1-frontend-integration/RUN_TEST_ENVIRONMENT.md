# Isolated Local Test Environment Setup (Port 8001 + `navigen_test_db`)

## 1. Start Isolated Backend on Port 8001 (`navigen_test_db` ONLY)
```powershell
cd D:\CRM-V3\backend
$env:DATABASE_URL = "postgresql+psycopg://postgres:13102005@localhost:5432/navigen_test_db"
$env:PADDLE_TEST_ENABLED = "true"
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8001
```

## 2. Start Frontend Pointing to Port 8001
```powershell
cd D:\CRM-V3
$env:NEXT_PUBLIC_API_URL = "http://127.0.0.1:8001/api/v1"
npm run dev
```

## 3. Restore
Close both terminals (environment variables are session-only; `.env` is untouched).
