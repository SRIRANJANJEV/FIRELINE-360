# FIRELINE 360 - Real-World Pilot Deployment Guide

**Project Version:** 1.0.0-rc.2
**Guide Version:** 1.0
**Target Audience:** System Administrators, DevOps Engineers
**Deployment Scope:** Controlled Real-World Pilot

---

## Overview

This guide provides step-by-step instructions for deploying FIRELINE 360 for a controlled real-world pilot. The deployment is designed for a single-organisation environment with trained administrators.

**Deployment Target:**
- Windows: Native deployment (validated)
- Linux: Docker or native deployment (scripts validated, requires testing on target system)

**Database:** SQLite for pilot (simpler), PostgreSQL option available

---

## Pre-Deployment Checklist

### Infrastructure Requirements

**Minimum Hardware:**
- CPU: 2 cores
- RAM: 4 GB
- Storage: 20 GB (includes database, backups, model artifacts)

**Recommended Hardware:**
- CPU: 4 cores
- RAM: 8 GB
- Storage: 50 GB

**Network:**
- Internet connection for data sources (NASA FIRMS, Open-Meteo)
- HTTPS support recommended for production
- Firewall configuration to allow outbound HTTPS

### Software Requirements

**Windows Deployment:**
- Windows 10/11 or Windows Server 2019+
- Python 3.11+ (if running from source)
- Node.js 18+ (if building frontend from source)
- PowerShell 5.1+

**Linux Deployment:**
- Ubuntu 22.04/24.04 (tested target)
- Docker and Docker Compose (if using container deployment)
- Python 3.11+ (if using native deployment)
- Node.js 18+ (if building frontend from source)

### External Services

**Required:**
- NASA FIRMS MAP_KEY (free): https://firms.modaps.eosdis.nasa.gov/api/map_key

**Optional:**
- Ollama for AI assistant (local): https://ollama.com/
- OpenAI API key for AI assistant fallback (paid)

### Configuration Preparation

**Environment Variables:**
- NASA_FIRMS_MAP_KEY (required)
- DATABASE_URL (SQLite default or PostgreSQL)
- ALLOWED_ORIGINS (frontend URL)
- AUTH_COOKIE_SECURE (true behind HTTPS)
- HSTS_ENABLED (true behind HTTPS)

**Secret Management:**
- Store .env file securely
- Restrict file permissions (Windows: use harden_permissions.ps1)
- Never commit .env to version control

---

## Windows Deployment

### Step 1: Obtain Source Code

```powershell
# Clone or extract the FIRELINE 360 repository
cd E:\
# Assume repository is already at E:\FIRELINE-360
cd E:\FIRELINE-360
```

### Step 2: Configure Environment

```powershell
# Copy example configuration
cd backend
copy .env.example .env

# Edit .env with your values
notepad .env
```

**Required Configuration:**
```
NASA_FIRMS_MAP_KEY=your_actual_key_here
DATABASE_URL=sqlite:///./data/fireline_360.db
ALLOWED_ORIGINS=http://localhost:5173,http://localhost:8080
```

### Step 3: Install Python Dependencies

```powershell
cd E:\FIRELINE-360\backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.lock
```

### Step 4: Install Frontend Dependencies

```powershell
cd E:\FIRELINE-360\frontend
npm install
```

### Step 5: Initialize Database

```powershell
cd E:\FIRELINE-360\backend
venv\Scripts\python.exe -m app.platform.cli migrate
```

### Step 6: Create Administrator

```powershell
venv\Scripts\python.exe -m app.platform.cli create-superadmin --email admin@example.org --name "Admin User"
```

You will be prompted for a password.

### Step 7: Harden Permissions

```powershell
# Review first (report-only)
powershell -ExecutionPolicy Bypass -File E:\FIRELINE-360\scripts\harden_permissions.ps1

# Apply after review
powershell -ExecutionPolicy Bypass -File E:\FIRELINE-360\scripts\harden_permissions.ps1 -Apply
```

### Step 8: Start Services

```powershell
# Start both backend and frontend
powershell -ExecutionPolicy Bypass -File E:\FIRELINE-360\scripts\start_fireline.ps1
```

### Step 9: Configure Backup

```powershell
# Register automated backup task
powershell -ExecutionPolicy Bypass -File E:\FIRELINE-360\scripts\register_backup_task.ps1
```

### Step 10: Verify Deployment

```powershell
powershell -ExecutionPolicy Bypass -File E:\FIRELINE-360\scripts\verify_install.ps1
```

Access the application at http://localhost:5173

---

## Linux Deployment (Docker)

### Step 1: Prepare Environment

```bash
# Clone or extract repository
cd /opt
# Assume repository is extracted to /opt/fireline-360
cd /opt/fireline-360/deploy/docker
```

### Step 2: Configure Environment

```bash
# Copy example configuration
cp fireline.env.example fireline.env

# Edit with your values
nano fireline.env
```

**Required Configuration:**
```
NASA_FIRMS_MAP_KEY=your_actual_key_here
DATABASE_URL=sqlite:////app/data/fireline_360.db
FIRELINE_HTTP_PORT=8080
```

### Step 3: Build and Start

```bash
# Build and start services
docker compose --env-file fireline.env up -d --build

# Check status
docker compose ps
docker compose logs -f
```

### Step 4: Initialize Database

```bash
# Run migrations
docker compose exec backend python -m app.platform.cli migrate

# Create administrator
docker compose exec backend python -m app.platform.cli create-superadmin --email admin@example.org --name "Admin User"
```

### Step 5: Configure Backup

```bash
# Backup is handled by volume snapshots
# Configure automated backup via cron or external backup system
```

### Step 6: Verify Deployment

```bash
# Run smoke test
bash ../linux/smoke_test.sh --tls --behind-nginx
```

Access the application at http://localhost:8080

---

## Linux Deployment (Native)

### Step 1: Run Installer

```bash
cd /opt/fireline-360/deploy/linux
sudo bash install.sh
```

The installer will:
- Create system user
- Install Python dependencies
- Configure systemd services
- Configure nginx
- Set up file permissions

### Step 2: Configure Environment

```bash
sudo nano /etc/fireline/backend/.env
```

**Required Configuration:**
```
NASA_FIRMS_MAP_KEY=your_actual_key_here
DATABASE_URL=sqlite:////var/lib/fireline/data/fireline_360.db
ALLOWED_ORIGINS=https://your-domain.com
AUTH_COOKIE_SECURE=true
HSTS_ENABLED=true
```

### Step 3: Initialize Database

```bash
sudo -u fireline python3 -m app.platform.cli migrate
sudo -u fireline python3 -m app.platform.cli create-superadmin --email admin@example.org --name "Admin User"
```

### Step 4: Start Services

```bash
sudo systemctl enable fireline-backend
sudo systemctl start fireline-backend
sudo systemctl enable nginx
sudo systemctl start nginx
```

### Step 5: Configure Backup

```bash
sudo systemctl enable fireline-backup.timer
sudo systemctl start fireline-backup.timer
```

### Step 6: Verify Deployment

```bash
sudo bash smoke_test.sh --tls --behind-nginx
```

Access the application at https://your-domain.com

---

## HTTPS/TLS Configuration

### Certificate Options

**Option 1: Let's Encrypt (Recommended for Linux)**
```bash
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.com
```

**Option 2: Self-Signed (Testing Only)**
```bash
sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout /etc/ssl/private/fireline.key \
  -out /etc/ssl/certs/fireline.crt
```

**Option 3: Commercial Certificate**
- Purchase certificate from CA
- Install certificate and private key
- Configure nginx to use certificate

### Configuration Updates

**Update .env:**
```
AUTH_COOKIE_SECURE=true
HSTS_ENABLED=true
ALLOWED_ORIGINS=https://your-domain.com
```

**Update nginx configuration:**
- Use deploy/nginx/nginx-tls.conf as reference
- Configure SSL certificate paths
- Enable HSTS

---

## PostgreSQL Migration (Optional)

### When to Use PostgreSQL

- Multi-user production deployment
- Higher concurrency requirements
- Advanced database features needed
- Existing PostgreSQL infrastructure

### Migration Steps

**Step 1: Install PostgreSQL**
```bash
sudo apt install postgresql postgresql-contrib
```

**Step 2: Create Database and User**
```bash
sudo -u postgres psql
CREATE DATABASE fireline_360;
CREATE USER fireline WITH PASSWORD 'strong_password';
GRANT ALL PRIVILEGES ON DATABASE fireline_360 TO fireline;
\q
```

**Step 3: Update Configuration**
```
DATABASE_URL=postgresql://fireline:strong_password@localhost/fireline_360
```

**Step 4: Run Migrations**
```bash
# The same CLI command works for PostgreSQL
python -m app.platform.cli migrate
```

**Step 5: Migrate Data (if upgrading from SQLite)**
```bash
# Use the CLI backup/restore functionality
python -m app.platform.cli backup
python -m app.platform.cli restore --from-backup backup_file.zip
```

---

## Monitoring and Logging

### Log Locations

**Windows:**
- Backend logs: stdout/stderr of start_backend.ps1
- Frontend logs: stdout/stderr of start_frontend.ps1

**Linux (Native):**
- Backend logs: journalctl -u fireline-backend
- Nginx logs: /var/log/nginx/fireline-*

**Linux (Docker):**
- Backend logs: docker compose logs backend
- Nginx logs: docker compose logs web

### Structured Logging

Enable JSON logging for production:
```
LOG_FORMAT=json
```

### Health Checks

**Public Health Endpoint:**
```
GET /api/health
```

**Authenticated Health Endpoint:**
```
GET /api/health/ready
GET /api/system/status
```

### Monitoring Recommendations

- Monitor system resources (CPU, RAM, disk)
- Monitor database size and growth
- Monitor backup completion
- Monitor data source availability
- Set up alerts for failed health checks

---

## Backup and Recovery

### Backup Strategy

**Windows:**
- Automated daily backup via scheduled task
- Manual backup: `scripts\backup.ps1`
- Backup location: `backend\data\backups\`

**Linux (Native):**
- Automated daily backup via systemd timer
- Manual backup: `python -m app.platform.cli backup`
- Backup location: `/var/lib/fireline/backups/`

**Linux (Docker):**
- Volume snapshots via docker volume commands
- External backup of named volume

### Recovery Procedure

**Step 1: Stop Application**
```bash
# Linux
sudo systemctl stop fireline-backend

# Docker
docker compose stop backend
```

**Step 2: Restore Backup**
```bash
python -m app.platform.cli restore --from-backup backup_file.zip
```

**Step 3: Verify Restore**
```bash
python -m app.platform.cli verify-backup backup_file.zip
```

**Step 4: Start Application**
```bash
# Linux
sudo systemctl start fireline-backend

# Docker
docker compose start backend
```

---

## Troubleshooting

### Common Issues

**Backend won't start:**
- Check .env configuration
- Verify database file permissions
- Check port availability (default 8000)
- Review logs for errors

**Frontend won't load:**
- Verify backend is running
- Check API_PROXY configuration
- Review browser console for errors
- Verify ALLOWED_ORIGINS matches frontend URL

**FIRMS data not loading:**
- Verify NASA_FIRMS_MAP_KEY is valid
- Check internet connectivity
- Review backend logs for FIRMS errors
- Verify FIRMS service status

**Authentication issues:**
- Verify user is active (not pending/deactivated)
- Check password hash rehashing
- Review session timeout settings
- Verify AUTH_ENGINE_READS_PUBLIC setting

### Getting Help

- Check documentation in docs/ directory
- Review logs for detailed error messages
- Check GitHub issues (if repository is public)
- Contact support (if available)

---

## Post-Deployment Validation

### Functional Validation

1. **Authentication:**
   - Log in as administrator
   - Create test users
   - Verify role permissions

2. **Data Sources:**
   - Verify FIRMS data loads
   - Verify weather data loads
   - Check source status page

3. **ML Engine:**
   - Verify model loads
   - Check model status page
   - Verify predictions generate

4. **BLACKOUT:**
   - Verify BLACKOUT page loads
   - Check simulation results display

5. **Incidents:**
   - Create test incident
   - Verify lifecycle workflow
   - Test field verification

### Performance Validation

1. **Load Testing:**
   - Test with multiple concurrent users
   - Monitor response times
   - Check database performance

2. **Data Freshness:**
   - Verify FIRMS data updates
   - Verify weather data updates
   - Check model prediction freshness

### Security Validation

1. **Access Control:**
   - Verify unauthenticated access blocked
   - Test role-based permissions
   - Verify API documentation can be disabled

2. **Headers:**
   - Verify security headers present
   - Check CSP configuration
   - Verify HSTS (if enabled)

---

## Rollback Procedure

### Windows Rollback

```powershell
# Stop services
# (Manual: stop PowerShell windows)

# Restore backup
cd backend
venv\Scripts\python.exe -m app.platform.cli restore --from-backup backup_file.zip

# Restart services
powershell -ExecutionPolicy Bypass -File scripts\start_fireline.ps1
```

### Linux Rollback

```bash
# Stop services
sudo systemctl stop fireline-backend

# Restore backup
sudo -u fireline python3 -m app.platform.cli restore --from-backup backup_file.zip

# Restart services
sudo systemctl start fireline-backend
```

### Docker Rollback

```bash
# Stop services
docker compose stop backend

# Restore volume (external backup method)
# (Use your volume backup solution)

# Restart services
docker compose start backend
```

---

## Support and Maintenance

### Regular Maintenance Tasks

**Daily:**
- Review health check status
- Monitor backup completion
- Check data source availability

**Weekly:**
- Review audit logs
- Check database size
- Verify backup integrity

**Monthly:**
- Review and prune old backups
- Update documentation
- Review security advisories

### Update Procedure

1. **Backup current deployment**
2. **Stop services**
3. **Update source code**
4. **Update dependencies**
5. **Run migrations**
6. **Restart services**
7. **Validate deployment**

---

## Appendix

### Configuration Reference

See `.env.example` for complete configuration options.

### Port Reference

- Backend API: 8000 (internal)
- Frontend: 5173 (development), 8080 (production)
- Database: SQLite file or PostgreSQL 5432

### File Permissions

**Windows:**
- Use `scripts\harden_permissions.ps1` to restrict ACLs

**Linux:**
- Data directory: fireline:fireline 750
- Configuration: fireline:fireline 640
- Logs: fireline:fireline 640

### Service Status

**Windows:**
```powershell
Get-Process | Where-Object {$_.ProcessName -like "*python*"}
Get-Process | Where-Object {$_.ProcessName -like "*node*"}
```

**Linux:**
```bash
systemctl status fireline-backend
systemctl status nginx
```

**Docker:**
```bash
docker compose ps
docker compose logs
```
