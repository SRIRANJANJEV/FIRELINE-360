> **Superseded (1.0.0-rc.2).** This early guide describes responses that no longer exist (e.g. `/api/fires` without authentication). Use [PRODUCTION_DEPLOYMENT_GUIDE.md](PRODUCTION_DEPLOYMENT_GUIDE.md#6-verification) and [ADMIN_GUIDE.md](ADMIN_GUIDE.md) instead. Kept unchanged below for history.

# FIRELINE 360 Health Check Guide

## Overview
This document explains the health check endpoints and how to verify that all components of the FIRELINE 360 application are running correctly.

## Health Endpoints

### Backend Service
- URL: `http://localhost:8000/api/health`
- Expected Response: `{ "status": "healthy" }`
- Status Code: `200 OK`

### Frontend Service (Development)
- URL: `http://localhost:5173`
- Expected Response: React application loads in browser
- Status Code: `200 OK`

## API Endpoints (Backend)

### Health Check Endpoint
- URL: `http://localhost:8000/api/health`
- Expected Response: `{ "status": "healthy" }`
- Status Code: `200 OK`

### Test API Routes
- URL: `http://localhost:8000/api/fires`
- Expected Response: `{ "message": "FIRELINE 360 fires endpoint" }`
- Status Code: `200 OK`

## Verification Steps

### Step 1: Check Backend Process
```powershell
# Check if uvicorn is running
Get-Process -Name python -ErrorAction SilentlyContinue
```

### Step 2: Check Frontend Process
```powershell
# Check if vite dev server is running
Get-Process -Name node -ErrorAction SilentlyContinue
```

### Step 3: Verify Health Endpoints
```powershell
# Using curl (if available)
curl http://localhost:8000/api/health

# Or use PowerShell
Invoke-WebRequest -Uri http://localhost:8000/api/health | Select-Object -ExpandProperty Content
```

### Step 4: Test API Access
```powershell
curl http://localhost:8000/api/fires
```

## Expected Output Examples

### Backend Health Check
```json
{
    "status": "healthy"
}
```

### API Health Endpoint
```json
{
    "status": "healthy"
}
```

## Troubleshooting Common Issues

### Issue 1: Backend Process Not Running
**Solution**: Start the backend server:
```powershell
cd backend
.venv\Scripts\activate
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Issue 2: Connection Refused
**Solution**: Verify the backend is running on the correct port:
```powershell
netstat -an | findstr :8000
```

### Issue 3: Database Access Issues
**Solution**: Verify SQLite file is present and writable:
```powershell
Test-Path backend\data\fireline_360.db
```

### Issue 4: Frontend Not Loading
**Solution**: Check that the frontend dev server is running:
```powershell
cd frontend
npm run dev
```

## Monitoring Script (PowerShell)
```powershell
# health_check.ps1
Write-Host "Checking FIRELINE 360 services..."

try {
    $backendHealth = Invoke-WebRequest -Uri http://localhost:8000/api/health -UseBasicParsing
    if ($backendHealth.StatusCode -eq 200) {
        Write-Host "Backend Health: OK" -ForegroundColor Green
    } else {
        Write-Host "Backend Health: FAIL" -ForegroundColor Red
    }
} catch {
    Write-Host "Backend Health: FAIL (Connection error)" -ForegroundColor Red
}

try {
    $frontendHealth = Invoke-WebRequest -Uri http://localhost:5173 -UseBasicParsing
    if ($frontendHealth.StatusCode -eq 200) {
        Write-Host "Frontend Health: OK" -ForegroundColor Green
    } else {
        Write-Host "Frontend Health: FAIL" -ForegroundColor Red
    }
} catch {
    Write-Host "Frontend Health: FAIL (Connection error)" -ForegroundColor Red
}
```

## Automated Monitoring
Add to your monitoring system:
- Check `/api/health` endpoint regularly
- Verify backend process is running
- Monitor logs for error messages
