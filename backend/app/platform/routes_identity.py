"""Identity API: /auth/*, /orgs, /users, /roles, /audit. Every check below is enforced server-side."""
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.platform import rbac
from app.platform import auth as A
from app.platform.middleware import request_id
from app.platform.models import AuditLog, AuthSession, AuthToken, Organisation, User
from app.platform.schemas import (AuditOut, ChangePasswordIn, ForgotIn, LoginIn, OrgCreate, OrgOut, OrgStatusIn, OrgUpdate, ProfileIn,
                                  RefreshIn, RegisterIn, RoleIn, SessionOut, TokenPasswordIn, UserCreate, UserOut, UserStatusIn)
from app.platform.security import PasswordPolicyError, check_password_policy, hash_password, token_digest, verify_password
from app.platform.services import audit, issue_user_token, verify_audit_chain
from app.platform.timeutil import iso_z, utcnow

router = APIRouter()


def _ctx(request: Request) -> dict:
    return {"request_id": request_id(request), "ip": A.client_ip(request)}


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(A.REFRESH_COOKIE, token, httponly=True, secure=settings.auth_cookie_secure, samesite="strict",
                        path=f"{settings.api_prefix}/auth", max_age=settings.auth_refresh_ttl_days * 86400)


def _session_body(user: User, access: str, refresh: str | None, include_refresh: bool) -> dict:
    body = {"access_token": access, "token_type": "bearer", "expires_in": settings.auth_access_ttl_minutes * 60,
            "user": _me(user)}
    if include_refresh:
        body["refresh_token"] = refresh
    return body


def _me(user: User) -> dict:
    return {**UserOut.model_validate(user).model_dump(mode="json"), "permissions": sorted(rbac.ROLE_PERMISSIONS.get(user.role, set()))}


def _policy(password: str, email: str | None) -> None:
    try:
        check_password_policy(password, email)
    except PasswordPolicyError as e:
        raise HTTPException(status_code=422, detail=str(e))


# ---------------------------------------------------------------- authentication -------------------------------------------------
@router.post("/auth/login", tags=["auth"])
@limiter.limit(settings.auth_login_rate_limit)
def login(request: Request, response: Response, body: LoginIn, db: Session = Depends(get_db)):
    try:
        user, _, access, refresh = A.login(db, body.email, body.password, request, request_id(request))
    except A.AuthError as e:
        raise HTTPException(status_code=e.status, detail=e.detail)
    _set_refresh_cookie(response, refresh)
    return _session_body(user, access, refresh, body.include_refresh_in_body)


def _origin_allowed(request: Request) -> bool:
    """CSRF defence in depth for the cookie-authenticated refresh endpoint (the cookie is already SameSite=Strict and
    path-scoped). Browsers send Origin on cross-site POSTs; it must be the API's own host or a configured origin.
    Requests without Origin (non-browser clients) are allowed: they cannot carry a victim's cookie cross-site."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    from urllib.parse import urlparse
    allowed = {o.strip().rstrip("/") for o in settings.allowed_origins.split(",") if o.strip()}
    if origin.rstrip("/") in allowed:
        return True
    host = request.headers.get("host") or ""
    return urlparse(origin).netloc.lower() == host.lower()


@router.post("/auth/refresh", tags=["auth"])
def refresh(request: Request, response: Response, body: RefreshIn | None = None, db: Session = Depends(get_db)):
    if not _origin_allowed(request):
        raise HTTPException(status_code=403, detail="Cross-origin refresh is not allowed")
    token = (body.refresh_token if body else None) or request.cookies.get(A.REFRESH_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="No refresh token")
    try:
        user, _, access, new_refresh = A.refresh(db, token, request, request_id(request))
    except A.AuthError as e:
        response.delete_cookie(A.REFRESH_COOKIE, path=f"{settings.api_prefix}/auth")
        raise HTTPException(status_code=e.status, detail=e.detail)
    _set_refresh_cookie(response, new_refresh)
    return _session_body(user, access, new_refresh, bool(body and body.refresh_token))


@router.post("/auth/logout", tags=["auth"])
def logout(request: Request, response: Response, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    A.revoke_session(db, p.session, "logout")
    audit(db, p.user, "auth.logout", "session", p.session.id, None, **_ctx(request))
    db.commit()
    response.delete_cookie(A.REFRESH_COOKIE, path=f"{settings.api_prefix}/auth")
    return {"ok": True}


@router.post("/auth/register", status_code=202, tags=["auth"])
def register(request: Request, body: RegisterIn, db: Session = Depends(get_db)):
    if not settings.auth_self_registration:
        raise HTTPException(status_code=403, detail="Self-registration is disabled. Ask your organisation administrator for an account.")
    _policy(body.password, body.email)
    org = db.query(Organisation).filter_by(slug=body.organisation_slug, status="active").first()
    exists = db.query(User).filter(func.lower(User.email) == body.email.lower()).first()
    if org and not exists:
        u = User(organisation_id=org.id, email=body.email.lower(), display_name=body.display_name, role=rbac.OBSERVER, status="pending",
                 is_active=0, password_hash=hash_password(body.password), password_changed_at=utcnow())
        db.add(u)
        db.flush()
        audit(db, u, "user.register", "user", u.id, {"organisation": org.slug}, **_ctx(request))
        db.commit()
    # Same response whether or not the organisation/email exists (no account enumeration).
    return {"ok": True, "message": "If the organisation exists, your request was recorded and awaits administrator approval."}


@router.post("/auth/activate", tags=["auth"])
def activate(request: Request, body: TokenPasswordIn, db: Session = Depends(get_db)):
    return _redeem(db, request, body, "activation")


@router.post("/auth/reset", tags=["auth"])
def reset(request: Request, body: TokenPasswordIn, db: Session = Depends(get_db)):
    return _redeem(db, request, body, "reset")


def _redeem(db: Session, request: Request, body: TokenPasswordIn, purpose: str):
    t = db.query(AuthToken).filter_by(token_hash=token_digest(body.token), purpose=purpose).first()
    if t is None or t.used_at is not None or t.expires_at <= utcnow():
        raise HTTPException(status_code=400, detail="Invalid or expired token")
    user = db.get(User, t.user_id)
    if user is None or (purpose == "reset" and user.status == "deactivated"):
        raise HTTPException(status_code=400, detail="Invalid or expired token")
    _policy(body.password, user.email)
    user.password_hash, user.password_changed_at = hash_password(body.password), utcnow()
    user.failed_logins, user.locked_until = 0, None
    if purpose == "activation":
        user.status, user.is_active = "active", 1
    t.used_at = utcnow()
    n = A.revoke_all_sessions(db, user.id, f"password_{purpose}")
    audit(db, user, f"auth.{purpose}", "user", user.id, {"sessions_revoked": n}, **_ctx(request))
    db.commit()
    return {"ok": True}


@router.post("/auth/forgot", status_code=202, tags=["auth"])
def forgot(request: Request, body: ForgotIn, db: Session = Depends(get_db)):
    """No email service is configured: the request is recorded for administrators, who issue a reset token out of band."""
    user = db.query(User).filter(func.lower(User.email) == body.email.strip().lower()).first()
    if user is not None:
        audit(db, user, "auth.reset_requested", "user", user.id, None, **_ctx(request))
        db.commit()
    return {"ok": True, "message": "If the account exists, an administrator has been notified and will issue a reset link."}


# ---------------------------------------------------------------- own account ----------------------------------------------------
@router.get("/auth/me", tags=["account"])
def me(p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    org = db.get(Organisation, p.user.organisation_id)
    return {**_me(p.user), "organisation": OrgOut.model_validate(org).model_dump(mode="json") if org else None,
            "session": {"id": p.session.id, "access_expires_at": iso_z(p.session.access_expires_at)}}


@router.post("/auth/me/profile", tags=["account"])
def update_profile(request: Request, body: ProfileIn, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(p.user, k, v)
    audit(db, p.user, "user.profile", "user", p.user.id, {"fields": sorted(changes)}, **_ctx(request))
    db.commit()
    return _me(p.user)


@router.post("/auth/me/password", tags=["account"])
def change_password(request: Request, body: ChangePasswordIn, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, p.user.password_hash):
        audit(db, p.user, "auth.password_change", "user", p.user.id, {"reason": "bad_current_password"}, **_ctx(request), outcome="failure")
        db.commit()
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    _policy(body.new_password, p.user.email)
    p.user.password_hash, p.user.password_changed_at = hash_password(body.new_password), utcnow()
    n = 0
    for s in db.query(AuthSession).filter(AuthSession.user_id == p.user.id, AuthSession.revoked_at.is_(None), AuthSession.id != p.session.id):
        A.revoke_session(db, s, "password_change")
        n += 1
    audit(db, p.user, "auth.password_change", "user", p.user.id, {"other_sessions_revoked": n}, **_ctx(request))
    db.commit()
    return {"ok": True, "other_sessions_revoked": n}


@router.get("/auth/me/sessions", response_model=list[SessionOut], tags=["account"])
def my_sessions(p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    return db.query(AuthSession).filter(AuthSession.user_id == p.user.id).order_by(AuthSession.id.desc()).limit(50).all()


@router.post("/auth/me/sessions/{session_id}/revoke", tags=["account"])
def revoke_my_session(session_id: int, request: Request, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    s = db.get(AuthSession, session_id)
    if s is None or s.user_id != p.user.id:
        raise HTTPException(status_code=404, detail="Session not found")
    A.revoke_session(db, s, "user_revoked")
    audit(db, p.user, "auth.session_revoke", "session", s.id, None, **_ctx(request))
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- organisations --------------------------------------------------
def _org_or_404(db: Session, p: A.Principal, org_id: int) -> Organisation:
    org = db.get(Organisation, org_id)
    if org is None or (not p.has("orgs.read_all") and org.id != p.user.organisation_id):
        raise HTTPException(status_code=404, detail="Organisation not found")
    return org


@router.get("/orgs", response_model=list[OrgOut], tags=["organisations"])
def list_orgs(p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    q = db.query(Organisation)
    if not p.has("orgs.read_all"):
        q = q.filter(Organisation.id == p.user.organisation_id)
    return q.order_by(Organisation.name).all()


@router.post("/orgs", response_model=OrgOut, status_code=201, tags=["organisations"])
def create_org(request: Request, body: OrgCreate, p: A.Principal = Depends(A.require("orgs.manage")), db: Session = Depends(get_db)):
    if db.query(Organisation).filter_by(slug=body.slug).first():
        raise HTTPException(status_code=409, detail="Organisation identifier already exists")
    org = Organisation(**body.model_dump(), status="active")
    db.add(org)
    db.flush()
    audit(db, p.user, "org.create", "organisation", org.id, {"slug": org.slug}, **_ctx(request), organisation_id=org.id)
    db.commit()
    return org


@router.get("/orgs/{org_id}", tags=["organisations"])
def get_org(org_id: int, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    org = _org_or_404(db, p, org_id)
    counts = dict(db.query(User.status, func.count()).filter(User.organisation_id == org.id).group_by(User.status).all())
    return {**OrgOut.model_validate(org).model_dump(mode="json"), "settings": json.loads(org.settings_json or "{}"), "user_counts": counts}


@router.post("/orgs/{org_id}", response_model=OrgOut, tags=["organisations"])
def update_org(org_id: int, request: Request, body: OrgUpdate, p: A.Principal = Depends(A.require("org.settings")),
               db: Session = Depends(get_db)):
    org = _org_or_404(db, p, org_id)
    if org.id != p.user.organisation_id and p.user.role != rbac.SUPER_ADMIN:
        raise HTTPException(status_code=404, detail="Organisation not found")
    changes = body.model_dump(exclude_none=True)
    if "settings" in changes:
        org.settings_json = json.dumps(changes.pop("settings"), sort_keys=True)
        changes["settings"] = "updated"
    for k, v in changes.items():
        if k != "settings":
            setattr(org, k, v)
    audit(db, p.user, "org.update", "organisation", org.id, {"fields": sorted(changes)}, **_ctx(request), organisation_id=org.id)
    db.commit()
    return org


@router.post("/orgs/{org_id}/status", response_model=OrgOut, tags=["organisations"])
def set_org_status(org_id: int, request: Request, body: OrgStatusIn, p: A.Principal = Depends(A.require("orgs.manage")),
                   db: Session = Depends(get_db)):
    org = _org_or_404(db, p, org_id)
    if org.id == p.user.organisation_id and body.status == "suspended":
        raise HTTPException(status_code=409, detail="You cannot suspend your own organisation")
    frm, org.status = org.status, body.status
    audit(db, p.user, "org.status", "organisation", org.id, {"from": frm, "to": body.status}, **_ctx(request), organisation_id=org.id)
    db.commit()
    return org


# ---------------------------------------------------------------- users ----------------------------------------------------------
def _user_or_404(db: Session, p: A.Principal, user_id: int) -> User:
    u = db.get(User, user_id)
    if u is None or (p.user.role != rbac.SUPER_ADMIN and u.organisation_id != p.user.organisation_id):
        raise HTTPException(status_code=404, detail="User not found")
    return u


def _can_manage(p: A.Principal, target: User) -> None:
    if target.id == p.user.id:
        raise HTTPException(status_code=403, detail="You cannot change your own role or status")
    if p.user.role != rbac.SUPER_ADMIN and rbac.RANK[target.role] >= rbac.RANK[p.user.role]:
        raise HTTPException(status_code=403, detail="You cannot manage a user with an equal or higher role")


@router.get("/users", response_model=list[UserOut], tags=["users"])
def list_users(organisation_id: int | None = None, q: str | None = Query(None, max_length=100), status: str | None = None,
               p: A.Principal = Depends(A.require("users.read")), db: Session = Depends(get_db)):
    query = db.query(User)
    if p.user.role != rbac.SUPER_ADMIN:
        query = query.filter(User.organisation_id == p.user.organisation_id)
    elif organisation_id:
        query = query.filter(User.organisation_id == organisation_id)
    if q:
        like = f"%{q.lower()}%"
        query = query.filter(or_(func.lower(User.email).like(like), func.lower(User.display_name).like(like)))
    if status:
        query = query.filter(User.status == status)
    return query.order_by(User.display_name).limit(500).all()


@router.post("/users", status_code=201, tags=["users"])
def create_user(request: Request, body: UserCreate, p: A.Principal = Depends(A.require("users.manage")), db: Session = Depends(get_db)):
    org_id = body.organisation_id if (p.user.role == rbac.SUPER_ADMIN and body.organisation_id) else p.user.organisation_id
    if db.get(Organisation, org_id) is None:
        raise HTTPException(status_code=404, detail="Organisation not found")
    if not rbac.can_grant(p.user.role, body.role):
        raise HTTPException(status_code=403, detail=f"You cannot grant the role '{body.role}'")
    if db.query(User).filter(func.lower(User.email) == body.email.lower()).first():
        raise HTTPException(status_code=409, detail="A user with this email already exists")
    u = User(organisation_id=org_id, email=body.email.lower(), display_name=body.display_name, role=body.role, job_title=body.job_title,
             status="pending", is_active=0)
    db.add(u)
    db.flush()
    token = issue_user_token(db, u, "activation", p.user, settings.auth_activation_hours)
    audit(db, p.user, "user.create", "user", u.id, {"email": u.email, "role": u.role}, **_ctx(request), organisation_id=org_id)
    db.commit()
    return {"user": UserOut.model_validate(u).model_dump(mode="json"), "activation_token": token,
            "activation_expires_hours": settings.auth_activation_hours,
            "note": "Shown once. Deliver it to the user through a trusted channel; they set their own password at /activate."}


@router.get("/users/{user_id}", tags=["users"])
def get_user(user_id: int, p: A.Principal = Depends(A.current_principal), db: Session = Depends(get_db)):
    if user_id != p.user.id and not p.has("users.read"):
        raise HTTPException(status_code=403, detail="Permission 'users.read' required")
    u = _user_or_404(db, p, user_id)
    activity = (db.query(AuditLog).filter(or_(AuditLog.actor_user_id == u.id, (AuditLog.entity == "user") & (AuditLog.entity_id == str(u.id))))
                .order_by(AuditLog.id.desc()).limit(50).all())
    return {"user": UserOut.model_validate(u).model_dump(mode="json"),
            "permissions": sorted(rbac.ROLE_PERMISSIONS.get(u.role, set())),
            "active_sessions": db.query(AuthSession).filter(AuthSession.user_id == u.id, AuthSession.revoked_at.is_(None),
                                                            AuthSession.refresh_expires_at > utcnow()).count(),
            "activity": [AuditOut.model_validate(a).model_dump(mode="json") for a in activity]}


@router.post("/users/{user_id}/role", response_model=UserOut, tags=["users"])
def set_role(user_id: int, request: Request, body: RoleIn, p: A.Principal = Depends(A.require("users.manage")), db: Session = Depends(get_db)):
    u = _user_or_404(db, p, user_id)
    _can_manage(p, u)
    if not rbac.can_grant(p.user.role, body.role):
        raise HTTPException(status_code=403, detail=f"You cannot grant the role '{body.role}'")
    frm, u.role = u.role, body.role
    A.revoke_all_sessions(db, u.id, "role_change")  # new permissions take effect at next sign-in
    audit(db, p.user, "user.role", "user", u.id, {"from": frm, "to": body.role}, **_ctx(request), organisation_id=u.organisation_id)
    db.commit()
    return u


@router.post("/users/{user_id}/status", response_model=UserOut, tags=["users"])
def set_user_status(user_id: int, request: Request, body: UserStatusIn, p: A.Principal = Depends(A.require("users.manage")),
                    db: Session = Depends(get_db)):
    u = _user_or_404(db, p, user_id)
    _can_manage(p, u)
    if body.status == "active" and not u.password_hash:
        raise HTTPException(status_code=409, detail="User has not set a password yet; issue an activation token instead")
    frm, u.status, u.is_active = u.status, body.status, int(body.status == "active")
    if body.status == "active":
        u.locked_until, u.failed_logins = None, 0
    n = A.revoke_all_sessions(db, u.id, "deactivated") if body.status == "deactivated" else 0
    audit(db, p.user, "user.status", "user", u.id, {"from": frm, "to": body.status, "sessions_revoked": n}, **_ctx(request),
          organisation_id=u.organisation_id)
    db.commit()
    return u


@router.post("/users/{user_id}/reset-token", tags=["users"])
def issue_reset(user_id: int, request: Request, p: A.Principal = Depends(A.require("users.manage")), db: Session = Depends(get_db)):
    u = _user_or_404(db, p, user_id)
    _can_manage(p, u)
    purpose = "activation" if u.status == "pending" or not u.password_hash else "reset"
    if u.status == "deactivated":
        raise HTTPException(status_code=409, detail="Reactivate the user before issuing a reset token")
    hours = settings.auth_activation_hours if purpose == "activation" else settings.auth_reset_hours
    token = issue_user_token(db, u, purpose, p.user, hours)
    audit(db, p.user, f"user.{purpose}_token", "user", u.id, None, **_ctx(request), organisation_id=u.organisation_id)
    db.commit()
    return {"purpose": purpose, "token": token, "expires_hours": hours, "path": "/activate" if purpose == "activation" else "/reset-password",
            "note": "Shown once. Deliver through a trusted channel."}


# ---------------------------------------------------------------- roles & audit --------------------------------------------------
@router.get("/roles", tags=["roles"])
def roles(_: A.Principal = Depends(A.current_principal)):
    return rbac.matrix()


@router.get("/audit", response_model=list[AuditOut], tags=["audit"])
def audit_log(entity: str | None = None, action: str | None = None, organisation_id: int | None = None,
              limit: int = Query(100, ge=1, le=1000), p: A.Principal = Depends(A.require("audit.read")), db: Session = Depends(get_db)):
    q = db.query(AuditLog)
    if p.user.role != rbac.SUPER_ADMIN:
        q = q.filter(AuditLog.organisation_id == p.user.organisation_id)
    elif organisation_id:
        q = q.filter(AuditLog.organisation_id == organisation_id)
    if entity:
        q = q.filter(AuditLog.entity == entity)
    if action:
        q = q.filter(AuditLog.action.like(f"{action}%"))
    return q.order_by(AuditLog.id.desc()).limit(limit).all()


@router.get("/audit/verify", tags=["audit"])
def audit_verify(p: A.Principal = Depends(A.require("audit.verify")), db: Session = Depends(get_db)):
    return verify_audit_chain(db)
