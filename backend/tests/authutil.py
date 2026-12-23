"""Test helpers: real users created through the real data model, real logins through the real /api/auth/login endpoint."""
from __future__ import annotations

PW = "Wildfire-Test-2026!"


def h(token: str | None, rid: str | None = None) -> dict:
    d = {"Authorization": f"Bearer {token}"} if token else {}
    if rid:
        d["X-Request-ID"] = rid
    return d


def make_user(org_id: int, email: str, role: str, status: str = "active", password: str = PW) -> int:
    from app.core.database import SessionLocal
    from app.platform.models import User
    from app.platform.security import hash_password
    with SessionLocal() as db:
        u = User(organisation_id=org_id, email=email.lower(), display_name=email.split("@")[0], role=role, status=status,
                 is_active=int(status == "active"), password_hash=hash_password(password) if password else None)
        db.add(u)
        db.commit()
        return u.id


def make_org(slug: str) -> int:
    from app.core.database import SessionLocal
    from app.platform.models import Organisation
    with SessionLocal() as db:
        o = Organisation(slug=slug, name=slug.title(), kind="forestry", status="active")
        db.add(o)
        db.commit()
        return o.id


def login(client, email: str, password: str = PW) -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


class World:
    """Two organisations, one user per role in each, plus a super admin. Prefix keeps test modules independent."""

    ROLES = ["org_admin", "analyst", "field_operator", "observer"]

    def __init__(self, client, prefix: str):
        self.c = client
        self.org = make_org(f"{prefix}-alpha")
        self.org_b = make_org(f"{prefix}-beta")
        self.users, self.users_b, self.tok, self.tok_b = {}, {}, {}, {}
        for role in self.ROLES:
            e = f"{role}.{prefix}@alpha.test"
            self.users[role] = make_user(self.org, e, role)
            self.tok[role] = login(client, e)
            eb = f"{role}.{prefix}@beta.test"
            self.users_b[role] = make_user(self.org_b, eb, role)
            self.tok_b[role] = login(client, eb)
        self.super_email = f"super.{prefix}@platform.test"
        self.super_id = make_user(self.org, self.super_email, "super_admin")
        self.tok_super = login(client, self.super_email)
