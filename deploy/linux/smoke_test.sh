#!/usr/bin/env bash
# FIRELINE 360 deployment smoke test (read-only: creates nothing, changes nothing).
# Works against any deployment: native Linux, Docker, or a local Windows run (Git Bash).
#   smoke_test.sh <base-url> [--tls] [--behind-nginx] [--api-only]
#     --tls           also require HSTS and HTTP->HTTPS redirect (production)
#     --behind-nginx  also require the static-asset security headers that nginx adds (production)
#     --api-only      the URL is the API process itself (no web frontend): skip the SPA checks
# Exit code = number of failed checks.
set -uo pipefail
BASE="${1:?usage: smoke_test.sh <base-url> [--tls] [--behind-nginx]}"; shift || true
TLS=0; NGINX=0; API_ONLY=0
for a in "$@"; do case "$a" in --tls) TLS=1;; --behind-nginx) NGINX=1;; --api-only) API_ONLY=1;; esac; done
fail=0; pass=0
check() { local name="$1" ok="$2" info="${3:-}"; if [ "$ok" = 1 ]; then pass=$((pass+1)); printf '  PASS  %-52s %s\n' "$name" "$info"; else fail=$((fail+1)); printf '  FAIL  %-52s %s\n' "$name" "$info"; fi; }
code() { curl -sk -o /dev/null -w '%{http_code}' "$@"; }
hdr() { curl -skI "$@" | tr -d '\r'; }

echo "FIRELINE 360 smoke test: $BASE"
h=$(curl -sk "$BASE/api/health"); hc=$(code "$BASE/api/health")
check "liveness /api/health = 200 healthy" "$([ "$hc" = 200 ] && echo "$h" | grep -q '"healthy"' && echo 1 || echo 0)" "$(echo "$h" | grep -o '"version":"[^"]*"')"
r=$(curl -sk "$BASE/api/health/ready"); rc=$(code "$BASE/api/health/ready")
check "readiness /api/health/ready = 200 ready" "$([ "$rc" = 200 ] && echo "$r" | grep -q '"ready":true' && echo 1 || echo 0)" "HTTP $rc"
check "readiness exposes no internal detail" "$(echo "$r" | grep -qiE 'detail|MiB' && echo 0 || echo 1)"
if [ "$API_ONLY" = 0 ]; then
  check "SPA index served at /" "$([ "$(code "$BASE/")" = 200 ] && curl -sk "$BASE/" | grep -qi '<div id="root">' && echo 1 || echo 0)"
  check "SPA deep link /incidents served (history fallback)" "$([ "$(code "$BASE/incidents")" = 200 ] && echo 1 || echo 0)"
fi
check "unauthenticated /api/incidents = 401" "$([ "$(code "$BASE/api/incidents")" = 401 ] && echo 1 || echo 0)"
check "unauthenticated /api/system/status = 401" "$([ "$(code "$BASE/api/system/status")" = 401 ] && echo 1 || echo 0)"
check "unauthenticated /api/status/sources = 401" "$([ "$(code "$BASE/api/status/sources")" = 401 ] && echo 1 || echo 0)"
# On a web origin the SPA answers unknown paths with index.html (200), so judge by content, not status.
docs=$(curl -sk "$BASE/docs"); oapi=$(curl -sk "$BASE/openapi.json")
check "API docs not exposed (no Swagger UI, no OpenAPI schema)" "$(echo "$docs" | grep -qi 'swagger' || echo "$oapi" | grep -q '"openapi"' && echo 0 || echo 1)" \
  "/docs $(code "$BASE/docs"), /openapi.json $(code "$BASE/openapi.json")"
api_docs=$(curl -sk "$BASE/api/docs"); check "no API docs under /api/docs" "$(echo "$api_docs" | grep -qi swagger && echo 0 || echo 1)"
xc=$(code -X POST -H 'Origin: https://evil.example' "$BASE/api/auth/refresh")
check "cross-origin refresh rejected (403)" "$([ "$xc" = 403 ] && echo 1 || echo 0)" "HTTP $xc"
pc=$(curl -sk -o /dev/null -w '%{http_code}' -X OPTIONS -H 'Origin: https://evil.example' -H 'Access-Control-Request-Method: POST' "$BASE/api/auth/login")
pa=$(curl -skI -X OPTIONS -H 'Origin: https://evil.example' -H 'Access-Control-Request-Method: POST' "$BASE/api/auth/login" | tr -d '\r' | grep -i '^access-control-allow-origin' || true)
check "CORS: foreign origin not allowed" "$([ -z "$pa" ] && echo 1 || echo 0)" "preflight HTTP $pc ${pa:-no ACAO}"
ah=$(hdr "$BASE/api/health")
for H in X-Content-Type-Options X-Frame-Options Referrer-Policy Content-Security-Policy X-Request-ID; do
  check "API header $H" "$(echo "$ah" | grep -qi "^$H:" && echo 1 || echo 0)"
done
lc=$(code -X POST -H 'Content-Type: application/json' -d '{"email":"nobody@example.invalid","password":"wrong-password-123"}' "$BASE/api/auth/login")
check "login with bad credentials rejected (401)" "$([ "$lc" = 401 ] && echo 1 || echo 0)" "HTTP $lc"
if [ "$NGINX" = 1 ]; then
  sh=$(hdr "$BASE/"); asset=$(curl -sk "$BASE/" | grep -o '/assets/[^"]*\.js' | head -1)
  ah2=$(hdr "$BASE$asset")
  for H in Content-Security-Policy X-Frame-Options X-Content-Type-Options; do
    check "static / header $H" "$(echo "$sh" | grep -qi "^$H:" && echo 1 || echo 0)"
    check "static asset header $H" "$(echo "$ah2" | grep -qi "^$H:" && echo 1 || echo 0)" "$asset"
  done
fi
if [ "$TLS" = 1 ]; then
  check "HSTS on HTTPS responses" "$(hdr "$BASE/" | grep -qi '^strict-transport-security:' && echo 1 || echo 0)"
  http="${BASE/https:/http:}"; rc2=$(curl -s -o /dev/null -w '%{http_code}' "$http/")
  check "HTTP redirects to HTTPS (301/308)" "$([ "$rc2" = 301 ] || [ "$rc2" = 308 ] && echo 1 || echo 0)" "HTTP $rc2"
  cert=$(echo | openssl s_client -connect "${BASE#https://}:443" -servername "${BASE#https://}" 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null)
  check "TLS certificate readable" "$([ -n "$cert" ] && echo 1 || echo 0)" "$cert"
fi
echo "passed $pass, failed $fail"
exit "$fail"
