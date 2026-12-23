"""FIRELINE 360 administrative CLI (run from backend/). No credentials are hard-coded; passwords are prompted.

  venv\\Scripts\\python.exe -m app.platform.cli create-superadmin --email you@example.org --name "Your Name"
  venv\\Scripts\\python.exe -m app.platform.cli migrate
  venv\\Scripts\\python.exe -m app.platform.cli backup [--label nightly]
  venv\\Scripts\\python.exe -m app.platform.cli verify-backup <file>
  venv\\Scripts\\python.exe -m app.platform.cli restore <file> --yes        (stop the API first)
  venv\\Scripts\\python.exe -m app.platform.cli integrity
  venv\\Scripts\\python.exe -m app.platform.cli prune-backups [--keep-days 30 --keep-min 7]
  venv\\Scripts\\python.exe -m app.platform.cli retention [--apply]       (dry run by default)
  venv\\Scripts\\python.exe -m app.platform.cli pull {nasa_firms_nrt|open_meteo_current}
  venv\\Scripts\\python.exe -m app.platform.cli refresh-alerts
  venv\\Scripts\\python.exe -m app.platform.cli verify-audit
Exit status is non-zero when a check fails, so schedulers can alert on it.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.orm import Session


def _print(obj) -> None:
    print(json.dumps(obj, indent=1, default=str))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="app.platform.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-superadmin", help="Create a super admin in the default organisation")
    c.add_argument("--email", required=True)
    c.add_argument("--name", required=True)
    sub.add_parser("migrate", help="Apply pending schema migrations (backs up first)")
    b = sub.add_parser("backup", help="Online backup + verification manifest")
    b.add_argument("--label", default="manual")
    v = sub.add_parser("verify-backup")
    v.add_argument("file")
    r = sub.add_parser("restore", help="Restore a verified backup (API must be stopped)")
    r.add_argument("file")
    r.add_argument("--yes", action="store_true", help="confirm replacing the live database")
    r.add_argument("--port", type=int, default=8000)
    sub.add_parser("integrity", help="integrity_check, foreign keys, schema version, audit chain")
    bs = sub.add_parser("backup-status", help="Latest verified backup and its age (exit 3 if none newer than --max-age-hours)")
    bs.add_argument("--max-age-hours", type=float, default=26.0)
    pb = sub.add_parser("prune-backups")
    pb.add_argument("--keep-days", type=int, default=None)
    pb.add_argument("--keep-min", type=int, default=None)
    rt = sub.add_parser("retention", help="Apply the data-retention policy (dry run unless --apply)")
    rt.add_argument("--apply", action="store_true")
    pl = sub.add_parser("pull", help="Pull a live provider with retry")
    pl.add_argument("source", choices=["nasa_firms_nrt", "open_meteo_current"])
    sub.add_parser("refresh-alerts")
    sub.add_parser("verify-audit")
    args = ap.parse_args(argv)

    from app.core.config import settings
    from app.platform import maintenance as M

    if args.cmd == "backup":
        m = M.backup(label=args.label)
        _print(m)
        return 0 if m["verified"] else 2
    if args.cmd == "verify-backup":
        r_ = M.verify_backup(Path(args.file))
        _print(r_)
        return 0 if r_["ok"] else 2
    if args.cmd == "restore":
        if not args.yes:
            print("Refusing to restore without --yes (this replaces the live database; a safety backup is taken first).", file=sys.stderr)
            return 1
        try:
            _print(M.restore(Path(args.file), port=args.port))
        except RuntimeError as e:
            print(f"Restore refused: {e}", file=sys.stderr)
            return 2
        return 0
    if args.cmd == "prune-backups":
        _print(M.prune_backups(args.keep_days or settings.backup_keep_days, args.keep_min or settings.backup_keep_min))
        return 0

    from app.core.database import engine, init_db
    init_db()  # applies pending migrations (with a pre-migration backup)
    if args.cmd == "migrate":
        from app.platform.migrations import LATEST, applied_versions
        _print({"schema": sorted(applied_versions(engine)), "latest": LATEST})
        return 0
    if args.cmd == "backup-status":
        st = M.backup_status(args.max_age_hours)
        _print(st)
        return 0 if st["ok"] else 3
    if args.cmd == "integrity":
        r_ = M.integrity()
        _print({k: v for k, v in r_.items() if k != "row_counts"})
        return 0 if r_["ok"] else 2
    if args.cmd == "retention":
        _print(M.retention(apply=args.apply))
        return 0
    with Session(engine) as db:
        from app.platform.services import audit, default_org, verify_audit_chain
        if args.cmd == "verify-audit":
            r_ = verify_audit_chain(db)
            _print(r_)
            return 0 if r_["valid"] else 2
        if args.cmd == "pull":
            from app.intelligence.ingestion import run_source
            r_ = run_source(db, args.source)
            audit(db, "cli", "data.pull", "source", args.source, {"ok": r_["ok"]}, outcome="success" if r_["ok"] else "failure")
            db.commit()
            _print({k: v for k, v in r_.items() if k != "result"})
            return 0 if r_["ok"] else 2
        if args.cmd == "refresh-alerts":
            from app.operations.alerts import refresh_system_alerts
            r_ = refresh_system_alerts(db)
            db.commit()
            _print(r_)
            return 0
        from app.platform.models import User
        from app.platform.security import PasswordPolicyError, check_password_policy, hash_password
        from app.platform.timeutil import utcnow

        email = args.email.strip().lower()
        if db.query(User).filter(func.lower(User.email) == email).first():
            print("A user with this email already exists.", file=sys.stderr)
            return 1
        # FIRELINE_BOOTSTRAP_PASSWORD allows non-interactive provisioning; it is read once and never stored or printed.
        pw = os.environ.get("FIRELINE_BOOTSTRAP_PASSWORD") or getpass.getpass("New password: ")
        if not os.environ.get("FIRELINE_BOOTSTRAP_PASSWORD") and pw != getpass.getpass("Repeat password: "):
            print("Passwords do not match.", file=sys.stderr)
            return 1
        try:
            check_password_policy(pw, email)
        except PasswordPolicyError as e:
            print(str(e), file=sys.stderr)
            return 1
        org = default_org(db)
        u = User(organisation_id=org.id, email=email, display_name=args.name, role="super_admin", status="active", is_active=1,
                 password_hash=hash_password(pw), password_changed_at=utcnow())
        db.add(u)
        db.flush()
        audit(db, "cli", "user.bootstrap_superadmin", "user", u.id, {"email": email}, organisation_id=org.id)
        db.commit()
        print(f"Created super admin {email} (id {u.id}) in organisation '{org.slug}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
