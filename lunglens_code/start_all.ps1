# LungLens — Start Unified 3-Service Architecture (Windows PowerShell)
# Ports:
#   L1 Backend (+ Unified /api/v1/l2/*): http://localhost:8000
#   L2 Backend (Standalone Diagnostics):  http://localhost:8001
#   Unified Frontend (All Portals + L2):  http://localhost:5000

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting LungLens 3-Service Architecture..." -ForegroundColor Cyan

Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend'; python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\L2-TbDetection\backend'; python -m uvicorn app:app --host 0.0.0.0 --port 8001"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npm run dev -- --port 5000"

Write-Host "Launched:" -ForegroundColor Green
Write-Host "  L1 Backend       -> http://localhost:8000 (docs: /api/v1/docs)"
Write-Host "  L2 Backend       -> http://localhost:8001 (docs: /docs)"
Write-Host "  Unified Frontend -> http://localhost:5000 (L2 Detection: /patient/l2-detection)"
