"""Production-like deployment test on Windows (no Docker/Linux available).

Runs the real API with the container's uvicorn flags and production settings on a DISPOSABLE database, serves the
production frontend build on the same origin (vite preview + proxy), and exercises: readiness, smoke test, persistence
across restarts, graceful shutdown under load, structured logs, backup/tamper/restore, and migration of a historical
database copy. Never touches backend/data/fireline_360.db except to copy an old backup read-only."""
import http.cookiejar, json, os, re, secrets, shutil, signal, sqlite3, subprocess, sys, threading, time, urllib.request
from contextlib import closing
from pathlib import Path

ROOT = Path(r"E:\FIRELINE-360"); BE = ROOT / "backend"; FE = ROOT / "frontend"
PY = str(BE / "venv" / "Scripts" / "python.exe")
SP = Path(r"C:\Users\SRI RANJAN\AppData\Local\Temp\claude\s\720307748386\scratchpad\prodlike")
PORT, WEB = 8020, 4173
RESULTS: list[dict] = []
shutil.rmtree(SP, ignore_errors=True); (SP / "data").mkdir(parents=True); (SP / "logs").mkdir()
DB = SP / "data" / "fireline_360.db"
ADMIN_PW = "Pl-" + secrets.token_urlsafe(18) + "9a!"  # in memory only, never printed
FIRMS_KEY = next((l.split("=", 1)[1].strip() for l in (BE / ".env").read_text().splitlines() if l.startswith("NASA_FIRMS_MAP_KEY=")), "")

ENV = {**os.environ, "DATABASE_URL": f"sqlite:///{DB.as_posix()}", "LOG_FORMAT": "json", "LOG_LEVEL": "INFO",
       "EXPOSE_API_DOCS": "false", "HSTS_ENABLED": "false", "AUTH_COOKIE_SECURE": "false", "AUTH_SELF_REGISTRATION": "false",
       "ALLOWED_ORIGINS": f"http://127.0.0.1:{WEB}", "RATE_LIMIT_PER_MINUTE": "600", "PYTHONUNBUFFERED": "1"}
NEWGRP = subprocess.CREATE_NEW_PROCESS_GROUP


def rec(step, ok, **info):
    RESULTS.append({"step": step, "ok": bool(ok), **info})
    print(("PASS " if ok else "FAIL ") + step + ("  " + json.dumps(info, default=str)[:300] if info else ""), flush=True)


def cli(*args, env=None, ok_codes=(0,)):
    p = subprocess.run([PY, "-m", "app.platform.cli", *args], cwd=BE, env=env or ENV, capture_output=True, text=True, timeout=600)
    out = p.stdout.strip()
    data = None
    m = re.search(r"\{.*\}\s*$", out, re.S)
    if m:
        try: data = json.loads(m.group(0))
        except ValueError: pass
    return p.returncode, data, out


class Api:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.tok = None

    def req(self, method, path, body=None, headers=None, timeout=30):
        h = {"Content-Type": "application/json", **(headers or {})}
        if self.tok: h["Authorization"] = f"Bearer {self.tok}"
        r = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers=h)
        try:
            with self.op.open(r, timeout=timeout) as resp:
                raw = resp.read(); return resp.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw.decode(errors="replace")), dict(resp.headers)
        except urllib.error.HTTPError as e:
            raw = e.read(); return e.code, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw.decode(errors="replace")), dict(e.headers)

    def login(self, email, pw):
        s, b, _ = self.req("POST", "/api/auth/login", {"email": email, "password": pw}); self.tok = b.get("access_token") if s == 200 else None; return s


def wait_ready(base, t=120):
    end = time.time() + t
    while time.time() < end:
        try:
            with urllib.request.urlopen(base + "/api/health/ready", timeout=3) as r:
                if r.status == 200: return True
        except Exception: pass
        time.sleep(1)
    return False


def start_backend(tag, env=None, port=PORT):
    log = open(SP / "logs" / f"backend-{tag}.log", "w", encoding="utf-8")
    p = subprocess.Popen([PY, "-m", "uvicorn", "app.main:app", "--app-dir", str(BE), "--host", "127.0.0.1", "--port", str(port), "--workers", "1",
                          "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1", "--timeout-graceful-shutdown", "20"],
                         cwd=BE, env=env or ENV, stdout=log, stderr=subprocess.STDOUT, creationflags=NEWGRP)
    t0 = time.time(); ok = wait_ready(f"http://127.0.0.1:{port}")
    return p, log, ok, round(time.time() - t0, 1)


def stop_backend(p, log):
    t0 = time.time(); method = "CTRL_BREAK (graceful)"
    try:
        os.kill(p.pid, signal.CTRL_BREAK_EVENT)
    except OSError as e:
        method = f"terminate (CTRL_BREAK unavailable: {e})"; p.terminate()
    try:
        code = p.wait(45)
    except subprocess.TimeoutExpired:
        p.kill(); code = "killed after 45 s"; method += " -> forced kill"
    log.close()
    return code, round(time.time() - t0, 1), method


def counts(db):
    with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True)) as c:
        tabs = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
        return {t: c.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tabs if not t.startswith("sqlite_")}


# ------------------------------------------------------------------ 1. clean install on a disposable database
base = f"http://127.0.0.1:{PORT}"
p, log, ok, secs = start_backend("1-first-start")
rec("first start on empty disposable DB: migrations applied, readiness 200", ok, seconds_to_ready=secs)
code, data, out = cli("create-superadmin", "--email", "dr-admin@pilot.test", "--name", "DR Admin", env={**ENV, "FIRELINE_BOOTSTRAP_PASSWORD": ADMIN_PW})
rec("create first super admin via CLI (non-interactive)", code == 0)
a = Api(base)
rec("admin login", a.login("dr-admin@pilot.test", ADMIN_PW) == 200)
s, inc, _ = a.req("POST", "/api/incidents", {"title": "[DR] Baseline incident", "status": "reported", "severity": "moderate", "latitude": 11.4, "longitude": 76.7, "source": "manual"})
s2, res, _ = a.req("POST", "/api/resources", {"name": "[DR] Engine A", "kind": "engine", "latitude": 11.41, "longitude": 76.7, "speed_kmh": 40})
s3, _, _ = a.req("POST", f"/api/incidents/{inc['id']}/notes", {"note": "[DR] note before backup", "kind": "note"})
rec("seed records through the API (incident, resource, note)", s == 201 and s2 in (200, 201) and s3 in (200, 201))
s, st, _ = a.req("GET", "/api/system/status")
rec("system status (authenticated) reports ready + backups section", s == 200 and st.get("ready") and "backups" in st, backups_ok=st.get("backups", {}).get("ok"))

# ------------------------------------------------------------------ 2. production frontend build on the same origin
b = subprocess.run("npm run build", cwd=FE, shell=True, capture_output=True, text=True, timeout=600)
rec("production frontend build", b.returncode == 0, tail=b.stdout.strip().splitlines()[-1:] if b.stdout else b.stderr[-200:])
web_log = open(SP / "logs" / "web-preview.log", "w", encoding="utf-8")
web = subprocess.Popen(f"npx vite preview --host 127.0.0.1 --port {WEB} --strictPort", cwd=FE, shell=True, env={**os.environ, "FIRELINE_API_PROXY": base},
                       stdout=web_log, stderr=subprocess.STDOUT, creationflags=NEWGRP)
web_ok = wait_ready(f"http://127.0.0.1:{WEB}", 60)
rec("serve production build with same-origin /api proxy (vite preview, stands in for nginx)", web_ok)
w = Api(f"http://127.0.0.1:{WEB}")
rec("login through the production build origin", w.login("dr-admin@pilot.test", ADMIN_PW) == 200)
s, body, hd = w.req("POST", "/api/auth/refresh", headers={"Origin": f"http://127.0.0.1:{WEB}"})
rec("session refresh via httpOnly cookie through the same origin", s == 200 and bool(body.get("access_token")))
for name, target, extra in [("smoke test: production build origin", f"http://127.0.0.1:{WEB}", []), ("smoke test: API directly", base, ["--api-only"])]:
    sm = subprocess.run(["bash", str(ROOT / "deploy" / "linux" / "smoke_test.sh"), target, *extra], capture_output=True, text=True, timeout=300)
    (SP / "logs" / f"{name.split(':')[1].strip().replace(' ', '-')}-smoke.txt").write_text(sm.stdout + sm.stderr)
    rec(name, sm.returncode == 0, failed_checks=sm.returncode, summary=sm.stdout.strip().splitlines()[-1] if sm.stdout else sm.stderr[-200:])

# ------------------------------------------------------------------ 3. graceful shutdown under load, then persistence across restart
results, stop_flag = [], threading.Event()
def hammer():
    while not stop_flag.is_set():
        try:
            with urllib.request.urlopen(base + "/api/blackout/BLIND01/42?version=v2", timeout=10) as r:
                r.read(); results.append(("ok", r.status))
        except urllib.error.HTTPError as e: results.append(("http", e.code))
        except Exception as e: results.append(("conn", type(e).__name__))
ths = [threading.Thread(target=hammer) for _ in range(6)]
# the BLACKOUT checkpoint route needs auth: use the admin token
urllib.request.install_opener(urllib.request.build_opener())
def hammer_auth():
    while not stop_flag.is_set():
        r = urllib.request.Request(base + "/api/blackout/BLIND01/42?version=v2", headers={"Authorization": f"Bearer {a.tok}"})
        try:
            with urllib.request.urlopen(r, timeout=10) as resp: resp.read(); results.append(("ok", resp.status))
        except urllib.error.HTTPError as e: results.append(("http", e.code))
        except Exception as e: results.append(("conn", type(e).__name__))
ths = [threading.Thread(target=hammer_auth) for _ in range(6)]
for t in ths: t.start()
time.sleep(2.0)
code, secs, method = stop_backend(p, log)
stop_flag.set()
for t in ths: t.join(15)
ok_n = sum(1 for r in results if r[0] == "ok"); http_err = [r for r in results if r[0] == "http"]; conn = [r for r in results if r[0] == "conn"]
logtxt = (SP / "logs" / "backend-1-first-start.log").read_text(encoding="utf-8", errors="replace")
rec("graceful shutdown under concurrent load", "CTRL_BREAK" in method and "shut down cleanly" in logtxt and not http_err,
    method=method, exit_code=code, seconds=secs, completed_200=ok_n, http_errors=len(http_err), refused_after_stop=len(conn))

p, log, ok, secs = start_backend("2-restart")
rec("restart: readiness 200", ok, seconds_to_ready=secs)
s, body, _ = a.req("POST", "/api/auth/refresh", headers={"Origin": base})
a.tok = body.get("access_token") if s == 200 else a.tok
rec("restart: existing session refreshes (sessions persisted)", s == 200)
s, lst, _ = a.req("GET", "/api/incidents")
s2, d, _ = a.req("GET", f"/api/incidents/{inc['id']}")
rec("restart: data persisted (incident, note, resource)", s == 200 and any(i["title"] == "[DR] Baseline incident" for i in lst)
    and any(e.get("note") == "[DR] note before backup" for e in d["events"]) and any(r["name"] == "[DR] Engine A" for r in a.req("GET", "/api/resources")[1]))

# ------------------------------------------------------------------ 3b. concurrent users, idempotency, verification conflicts, latency
from concurrent.futures import ThreadPoolExecutor
def post_note(i):
    ref = f"cc-{i % 150}"  # 200 requests, 150 distinct client_refs: 50 deliberate duplicate retries
    r = urllib.request.Request(base + f"/api/incidents/{inc['id']}/notes", method="POST",
                               data=json.dumps({"note": f"[DR] concurrent note {i % 150}", "kind": "note", "client_ref": ref}).encode(),
                               headers={"Content-Type": "application/json", "Authorization": f"Bearer {a.tok}"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp: return resp.status
    except urllib.error.HTTPError as e: return e.code
    except Exception as e: return type(e).__name__
t1 = time.time()
with ThreadPoolExecutor(20) as ex: codes = list(ex.map(post_note, range(200)))
dur = round(time.time() - t1, 2)
d = a.req("GET", f"/api/incidents/{inc['id']}")[1]
stored = [e for e in d["events"] if (e.get("client_ref") or "").startswith("cc-")]
rec("20 concurrent clients, 200 writes with 50 duplicate retries: no errors, each client_ref stored once",
    all(c in (200, 201) for c in codes) and len(stored) == 150 and len({e["client_ref"] for e in stored}) == 150,
    seconds=dur, statuses=sorted(set(map(str, codes))), stored=len(stored))
v = a.req("POST", "/api/incidents", {"title": "[DR] Verification race", "status": "reported", "source": "manual"})[1]
a.req("POST", f"/api/incidents/{v['id']}/notes", {"note": "[DR] field team observed flames", "kind": "field_observation"})
a.req("POST", f"/api/incidents/{v['id']}/verification", {"status": "under_review"})
def verdict(st):
    r = urllib.request.Request(base + f"/api/incidents/{v['id']}/verification", method="POST",
                               data=json.dumps({"status": st, "note": f"[DR] basis for {st}", "expected_status": "under_review"}).encode(),
                               headers={"Content-Type": "application/json", "Authorization": f"Bearer {a.tok}"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp: return resp.status
    except urllib.error.HTTPError as e: return e.code
with ThreadPoolExecutor(2) as ex: vc = list(ex.map(verdict, ["field_verified", "not_verified"]))
final = a.req("GET", f"/api/incidents/{v['id']}")[1]
vev = [e for e in final["events"] if e["kind"] == "verification" and e["from_status"] == "under_review"]
rec("simultaneous verification verdicts: exactly one wins, the other gets a 409 conflict", sorted(vc) == [200, 409] and len(vev) == 1,
    statuses=vc, final=final["incident"]["verification_status"])
lat = {}
for path in ["/api/incidents", "/api/system/status", "/api/intel/observations/thermal?hours=72", "/api/alerts", f"/api/incidents/{inc['id']}"]:
    def one(_):
        r = urllib.request.Request(base + path, headers={"Authorization": f"Bearer {a.tok}"}); t = time.perf_counter()
        with urllib.request.urlopen(r, timeout=30) as resp: resp.read(); return (time.perf_counter() - t) * 1000, resp.status
    with ThreadPoolExecutor(10) as ex: res = list(ex.map(one, range(100)))
    ms = sorted(x[0] for x in res)
    lat[path.split("?")[0]] = {"p50_ms": round(ms[49], 1), "p95_ms": round(ms[94], 1), "errors": sum(1 for x in res if x[1] != 200)}
rec("latency under 10 concurrent clients (100 requests per endpoint, Windows, loopback)", all(v["errors"] == 0 for v in lat.values()), **lat)

# ------------------------------------------------------------------ 4. backup, tamper detection, restore, restart
code, man, out = cli("backup", "--label", "drtest")
rec("online backup while serving", code == 0 and man and man.get("verified"), file=man and man.get("file"), sha256=man and man.get("sha256", "")[:12])
bk = SP / "data" / "backups" / man["file"]
code, ver, out = cli("verify-backup", str(bk))
rec("verify backup (checksum, integrity, FK, audit chain)", code == 0 and ver and ver.get("ok"))
code, bs, _ = cli("backup-status")
rec("cli backup-status reports a recent verified backup", code == 0 and bs and bs.get("ok"), age_hours=bs and bs["latest_verified"]["age_hours"])
tam = bk.with_name("tampered.db"); shutil.copy(bk, tam); shutil.copy(bk.with_suffix(".db.json"), tam.with_suffix(".db.json"))
with closing(sqlite3.connect(tam)) as c:
    c.execute("update incidents set title='tampered' where id=?", (inc["id"],)); c.commit()
code, ver, out = cli("verify-backup", str(tam))
rec("tampered backup is rejected", code != 0, exit_code=code)
s, inc2, _ = a.req("POST", "/api/incidents", {"title": "[DR] Created after backup", "status": "draft", "source": "manual"})
code, _, out = cli("restore", str(bk), "--yes", "--port", str(PORT))
rec("restore refuses while the API is running", code != 0, exit_code=code)
code, secs, method = stop_backend(p, log)
code, rr, out = cli("restore", str(bk), "--yes", "--port", str(PORT))
rec("restore with API stopped (safety backup + re-migrate)", code == 0, detail=(rr or {}).get("integrity") if rr else out[-200:])
safety = [f.name for f in (SP / "data" / "backups").glob("*pre-restore*.db")]
rec("pre-restore safety backup exists", bool(safety), files=safety)
p, log, ok, secs = start_backend("3-after-restore")
rec("application restart after restore: readiness 200", ok, seconds_to_ready=secs)
a2 = Api(base); a2.login("dr-admin@pilot.test", ADMIN_PW)
titles = [i["title"] for i in a2.req("GET", "/api/incidents")[1]]
rec("data after restore = state at backup time", "[DR] Baseline incident" in titles and "[DR] Created after backup" not in titles, titles=titles)
code, integ, _ = cli("integrity")
rec("integrity after restore (integrity, FK, schema, audit chain)", code == 0 and integ and integ.get("ok"))
code, secs, method = stop_backend(p, log)

# ------------------------------------------------------------------ 5. migration of a historical database copy (oldest stored backup)
src = sorted((BE / "data" / "backups").glob("*pre-platform.db"))[0]
mdir = SP / "migration" / "data"; mdir.mkdir(parents=True); mdb = mdir / "fireline_360.db"
with closing(sqlite3.connect(f"file:{src}?mode=ro", uri=True)) as s_, closing(sqlite3.connect(mdb)) as d_:
    s_.backup(d_)
before = counts(mdb)
menv = {**ENV, "DATABASE_URL": f"sqlite:///{mdb.as_posix()}"}
code, mig, out = cli("migrate", env=menv)
after = counts(mdb)
preserved = {t: (before[t], after.get(t)) for t in before if t != "schema_migrations"}
lost = {t: v for t, v in preserved.items() if v[1] is None or v[1] < v[0]}
rec("migrate historical copy (pre-platform backup) to the current schema", code == 0 and mig and mig.get("schema") and max(mig["schema"]) == mig.get("latest"),
    schema=mig, source=src.name)
rec("migration preserved all existing rows", not lost, fire_events=preserved.get("fire_events"), lost=lost, new_tables=sorted(set(after) - set(before))[:12])
code, integ, _ = cli("integrity", env=menv)
rec("integrity of migrated copy", code == 0 and integ and integ.get("ok"))
p, log, ok, secs = start_backend("4-migrated", env=menv)
rec("application starts on the migrated copy: readiness 200", ok, seconds_to_ready=secs)
code, secs, method = stop_backend(p, log)

# ------------------------------------------------------------------ 6. logs: JSON, request IDs, no secrets
lines, bad, rid = 0, 0, 0
leaks = {"admin password": 0, "FIRMS key": 0, "bearer token": 0}
for f in (SP / "logs").glob("backend-*.log"):
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip(): continue
        try:
            j = json.loads(line); lines += 1
            if j.get("request_id"): rid += 1
        except ValueError:
            bad += 1
        if ADMIN_PW in line: leaks["admin password"] += 1
        if FIRMS_KEY and FIRMS_KEY in line: leaks["FIRMS key"] += 1
        if "Bearer " in line: leaks["bearer token"] += 1
rec("logs are JSON lines only, with request IDs", lines > 0 and rid > 0 and bad == 0, json_lines=lines, non_json_lines=bad, lines_with_request_id=rid)
rec("no secrets in logs", not any(leaks.values()), **leaks)

web_log.close()
subprocess.run(f"taskkill /PID {web.pid} /T /F", shell=True, capture_output=True)
(SP / "results.json").write_text(json.dumps(RESULTS, indent=1, default=str))
print(f"\n{sum(r['ok'] for r in RESULTS)}/{len(RESULTS)} steps passed")
