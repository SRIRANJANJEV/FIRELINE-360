"""Read-only self-check of who can access the database, backups and secrets file.

Never changes permissions on Windows (ACL changes are a system-level decision for the owner: see
scripts/harden_permissions.ps1). On POSIX the app only restricts files it creates itself (backups, manifests).
Results are cached because the Windows check runs `icacls`."""
from __future__ import annotations

import os
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

_BROAD_WIN = ("Everyone", "Authenticated Users", "BUILTIN\\Users", "NT AUTHORITY\\Authenticated Users")
_WRITE_RIGHTS = ("(F)", "(M)", "(W)", "(WD)", "(AD)")
_cache: dict = {}
_lock = threading.Lock()
TTL_SECONDS = 600


def _targets() -> list[Path]:
    from app.core.config import BACKEND_DIR, settings
    out = [BACKEND_DIR / ".env"]
    url = settings.resolved_database_url
    if url.startswith("sqlite:///"):
        db = Path(url.replace("sqlite:///", "", 1))
        out += [db, db.parent]
        from app.platform.maintenance import backup_dir
        out.append(backup_dir())
    return [p for p in out if p.exists()]


def _check_windows(p: Path) -> dict:
    try:
        r = subprocess.run(["icacls", str(p)], capture_output=True, text=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        return {"path": str(p), "checked": False, "reason": type(e).__name__}
    broad = []
    for line in r.stdout.splitlines():
        for g in _BROAD_WIN:
            if g in line:
                rights = line.split(":", 1)[-1] if ":" in line else line
                broad.append({"principal": g.split("\\")[-1], "write": any(w in rights for w in _WRITE_RIGHTS)})
                break
    uniq = {(b["principal"], b["write"]) for b in broad}
    return {"path": str(p), "checked": True, "broad_access": [{"principal": a, "write": w} for a, w in sorted(uniq)],
            "ok": not uniq}


def _check_posix(p: Path) -> dict:
    m = p.stat().st_mode
    group_other = m & (stat.S_IRWXG | stat.S_IRWXO)
    return {"path": str(p), "checked": True, "mode": oct(stat.S_IMODE(m)), "ok": group_other == 0,
            "broad_access": [] if group_other == 0 else [{"principal": "group/other", "write": bool(m & (stat.S_IWGRP | stat.S_IWOTH))}]}


def check(force: bool = False) -> dict:
    """{'ok': bool, 'items': [...], 'remediation': str, 'checked_at': epoch}. Cached for TTL_SECONDS."""
    with _lock:
        if not force and _cache and time.time() - _cache["checked_at"] < TTL_SECONDS:
            return _cache["result"]
    items = []
    for p in _targets():
        try:
            items.append(_check_windows(p) if sys.platform == "win32" else _check_posix(p))
        except OSError as e:
            items.append({"path": str(p), "checked": False, "reason": type(e).__name__})
    ok = all(i.get("ok", False) for i in items if i.get("checked"))
    remediation = ("Windows: review and run scripts\\harden_permissions.ps1 -Apply (restricts access to the service account, "
                   "SYSTEM and Administrators)." if sys.platform == "win32" else
                   "Linux: chmod 600 backend/.env; chmod 700 backend/data backend/data/backups; files owned by the service user.")
    res = {"ok": ok, "items": items, "remediation": None if ok else remediation, "checked_at": time.time()}
    with _lock:
        _cache.update(result=res, checked_at=res["checked_at"])
    return res


def restrict_owner_only(p: Path, directory: bool = False) -> None:
    """POSIX: make a file the app created readable only by its owner (600 / 700 for directories). No-op on Windows."""
    if sys.platform == "win32":
        return
    try:
        os.chmod(p, 0o700 if directory else 0o600)
    except OSError:
        pass
