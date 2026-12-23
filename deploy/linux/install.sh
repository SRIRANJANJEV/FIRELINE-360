#!/usr/bin/env bash
# FIRELINE 360 native Linux installer (Ubuntu 22.04 / 24.04 LTS, x86-64).  STATUS: written, syntax-checked, NOT yet run
# on a real host. Run on a disposable staging VM first and follow docs/RC3_DEPLOYMENT_VERIFICATION.md section 5.
#
# Usage (as root, from an unpacked release or checkout):
#   sudo DOMAIN=fireline.example.org ./deploy/linux/install.sh
# It is idempotent: re-running upgrades code and dependencies, keeps data/ and .env, and takes a backup first.
# It never creates the first administrator, never writes secrets and never obtains certificates for you.
set -euo pipefail

DOMAIN="${DOMAIN:?set DOMAIN, e.g. DOMAIN=fireline.example.org}"
PREFIX="${PREFIX:-/opt/fireline360}"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SVC_USER=fireline
PY="${PYTHON:-python3.13}"

log() { printf '\n== %s\n' "$*"; }
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
command -v "$PY" >/dev/null || { echo "$PY not found (Ubuntu: add the deadsnakes PPA or build Python 3.13)"; exit 1; }
command -v node >/dev/null && node -e 'const [a,b]=process.versions.node.split(".").map(Number);process.exit(a>22||(a===22&&b>=12)||(a===20&&b>=19)?0:1)' \
  || { echo "Node.js 20.19+ or 22.12+ required to build the frontend"; exit 1; }
command -v nginx >/dev/null || { echo "nginx not installed (apt install nginx)"; exit 1; }

log "service account"
id "$SVC_USER" >/dev/null 2>&1 || useradd --system --create-home --home-dir "$PREFIX" --shell /usr/sbin/nologin "$SVC_USER"
install -d -o "$SVC_USER" -g "$SVC_USER" -m 750 "$PREFIX" "$PREFIX/backend" "$PREFIX/frontend"

if [ -f "$PREFIX/backend/data/fireline_360.db" ]; then
  log "pre-upgrade backup"
  sudo -u "$SVC_USER" -H bash -c "cd '$PREFIX/backend' && venv/bin/python -m app.platform.cli backup --label pre-upgrade"
fi

log "copy release (data/, .env, venv and node_modules are preserved)"
rsync -a --delete \
  --exclude 'backend/data/' --exclude 'backend/.env' --exclude 'backend/venv/' --exclude 'frontend/node_modules/' \
  --exclude '.git/' --exclude '__pycache__/' --exclude '.claude/' \
  "$SRC/backend" "$SRC/frontend" "$SRC/deploy" "$SRC/scripts" "$PREFIX/"
# Model and competition artifacts must be present (they are git-ignored); fail early if not.
for d in backend/ml_models backend/competition_models/blackout backend/competition_outputs; do
  [ -d "$PREFIX/$d" ] || { echo "missing $PREFIX/$d: copy it from a verified installation"; exit 1; }
done
[ -d "$SRC/backend/data/competition" ] && rsync -a "$SRC/backend/data/competition" "$PREFIX/backend/data/"
chown -R "$SVC_USER:$SVC_USER" "$PREFIX"

log "python environment"
sudo -u "$SVC_USER" -H bash -c "cd '$PREFIX/backend' && { [ -d venv ] || $PY -m venv venv; } && venv/bin/pip install -q -r requirements.lock"

log "configuration"
if [ ! -f "$PREFIX/backend/.env" ]; then
  sed -e "s#https://fireline.example.org#https://$DOMAIN#" -e "s#/opt/fireline360#$PREFIX#" "$PREFIX/backend/.env.production.example" > "$PREFIX/backend/.env"
  echo "created $PREFIX/backend/.env from the production template: add NASA_FIRMS_MAP_KEY from your secret store"
fi
chown "$SVC_USER:$SVC_USER" "$PREFIX/backend/.env"; chmod 600 "$PREFIX/backend/.env"
install -d -o "$SVC_USER" -g "$SVC_USER" -m 700 "$PREFIX/backend/data"

log "frontend build"
sudo -u "$SVC_USER" -H bash -c "cd '$PREFIX/frontend' && npm ci --no-audit --no-fund && npm run build"

log "database migrations (each takes its own backup)"
sudo -u "$SVC_USER" -H bash -c "cd '$PREFIX/backend' && venv/bin/python -m app.platform.cli migrate"

log "systemd units"
for u in fireline-backend.service fireline-backup.service fireline-backup.timer fireline-ingest.service fireline-ingest.timer; do
  sed "s#/opt/fireline360#$PREFIX#g" "$PREFIX/deploy/linux/$u" > "/etc/systemd/system/$u"
done
systemctl daemon-reload
systemctl enable --now fireline-backend.service fireline-backup.timer
systemctl restart fireline-backend.service

log "nginx (TLS certificate must already exist; see the guide)"
install -D -m 644 "$PREFIX/deploy/nginx/fireline-security-headers.conf" /etc/nginx/snippets/fireline-security-headers.conf
sed -e "s#fireline.example.org#$DOMAIN#g" -e "s#/opt/fireline360#$PREFIX#g" "$PREFIX/deploy/linux/nginx-fireline.conf" > /etc/nginx/sites-available/fireline
ln -sf /etc/nginx/sites-available/fireline /etc/nginx/sites-enabled/fireline
nginx -t && systemctl reload nginx

log "waiting for readiness"
for i in $(seq 1 30); do curl -fsS http://127.0.0.1:8000/api/health/ready >/dev/null 2>&1 && break; sleep 2; done
curl -fsS http://127.0.0.1:8000/api/health/ready || { echo; echo "API not ready: journalctl -u fireline-backend -n 100"; exit 1; }
echo
echo "Installed. Next: create the first administrator, then run the smoke test:"
echo "  sudo -u $SVC_USER -H bash -c 'cd $PREFIX/backend && venv/bin/python -m app.platform.cli create-superadmin --email admin@$DOMAIN --name Admin'"
echo "  $PREFIX/deploy/linux/smoke_test.sh https://$DOMAIN --tls"
