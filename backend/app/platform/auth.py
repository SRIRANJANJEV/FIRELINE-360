"""Authentication: login with lockout, opaque access/refresh tokens with rotation and reuse detection, logout, and the
FastAPI dependencies that enforce authentication and permissions on the backend."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.platform import rbac
from app.platform.models import AuthSession, Organisation, User
from app.platform.security import hash_password, needs_rehash, new_token, token_digest, verify_password
from app.platform.services import audit
from app.platform.timeutil import utcnow

GENERIC_LOGIN_ERROR = "Invalid email or password, or the account is not active."
REFRESH_COOKIE = "fireline_refresh"


class AuthError(Exception):
    def __init__(self, status: int, detail: str):
        self.status, self.detail = status, detail


def client_ip(request: Request | None) -> str | None:
    return request.client.host if request is not None and request.client else None


def _new_session(db: Session, user: User, request: Request | None) -> tuple[AuthSession, str, str]:
    access, refresh = new_token(), new_token()
    now = utcnow()
    s = AuthSession(user_id=user.id, access_hash=token_digest(access), refresh_hash=token_digest(refresh),
                    access_expires_at=now + timedelta(minutes=settings.auth_access_ttl_minutes),
                    refresh_expires_at=now + timedelta(days=settings.auth_refresh_ttl_days), last_used_at=now, ip=client_ip(request),
                    user_agent=(request.headers.get("user-agent", "")[:200] if request is not None else None))
    db.add(s)
    db.flush()
    return s, access, refresh


def _org_active(db: Session, user: User) -> bool:
    org = db.get(Organisation, user.organisation_id)
    return org is not None and (org.status or "active") == "active"


def login(db: Session, email: str, password: str, request: Request | None, request_id: str | None) -> tuple[User, AuthSession, str, str]:
    email_n = (email or "").strip().lower()
    user = db.query(User).filter(func.lower(User.email) == email_n).first()
    ip = client_ip(request)
    now = utcnow()
    if user is None:
        verify_password(password, None)  # equalise timing
        audit(db, f"unknown:{email_n[:80]}", "auth.login", "user", None, {"reason": "unknown_account"}, request_id, None, ip, "failure")
        db.commit()
        raise AuthError(401, GENERIC_LOGIN_ERROR)
    if user.locked_until and user.locked_until > now:
        audit(db, user, "auth.login", "user", user.id, {"reason": "locked"}, request_id, ip=ip, outcome="failure")
        db.commit()
        raise AuthError(423, "Account temporarily locked after repeated failed sign-ins. Try again later or contact an administrator.")
    if not verify_password(password, user.password_hash):
        user.failed_logins = (user.failed_logins or 0) + 1
        detail = {"reason": "bad_password", "failed_logins": user.failed_logins}
        if user.failed_logins >= settings.auth_max_failed_logins:
            user.locked_until = now + timedelta(minutes=settings.auth_lockout_minutes)
            user.failed_logins = 0
            detail["locked_minutes"] = settings.auth_lockout_minutes
            audit(db, user, "auth.lockout", "user", user.id, detail, request_id, ip=ip, outcome="failure")
        audit(db, user, "auth.login", "user", user.id, detail, request_id, ip=ip, outcome="failure")
        db.commit()
        raise AuthError(401, GENERIC_LOGIN_ERROR)
    if user.status != "active" or not _org_active(db, user):
        audit(db, user, "auth.login", "user", user.id, {"reason": f"status:{user.status}"}, request_id, ip=ip, outcome="failure")
        db.commit()
        raise AuthError(401, GENERIC_LOGIN_ERROR)
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, now
    if needs_rehash(user.password_hash):  # transparent upgrade to the current work factor
        user.password_hash = hash_password(password)
    s, access, refresh = _new_session(db, user, request)
    audit(db, user, "auth.login", "user", user.id, {"session_id": s.id}, request_id, ip=ip)
    db.commit()
    return user, s, access, refresh


def refresh(db: Session, refresh_token: str, request: Request | None, request_id: str | None) -> tuple[User, AuthSession, str, str]:
    digest = token_digest(refresh_token or "")
    now = utcnow()
    s = db.query(AuthSession).filter(AuthSession.refresh_hash == digest).first()
    if s is None:
        reused = db.query(AuthSession).filter(AuthSession.prev_refresh_hash == digest).first()
        if reused is not None and reused.revoked_at is None:
            reused.revoked_at, reused.revoked_reason = now, "refresh_token_reuse"
            audit(db, db.get(User, reused.user_id), "auth.refresh_reuse", "session", reused.id, None, request_id, ip=client_ip(request),
                  outcome="denied")
            db.commit()
        raise AuthError(401, "Invalid or expired session")
    user = db.get(User, s.user_id)
    if s.revoked_at or s.refresh_expires_at <= now or user is None or user.status != "active" or not _org_active(db, user):
        raise AuthError(401, "Invalid or expired session")
    access, new_refresh = new_token(), new_token()
    s.prev_refresh_hash, s.refresh_hash, s.access_hash = s.refresh_hash, token_digest(new_refresh), token_digest(access)
    s.access_expires_at = now + timedelta(minutes=settings.auth_access_ttl_minutes)
    s.last_used_at = now
    audit(db, user, "auth.refresh", "session", s.id, None, request_id, ip=client_ip(request))
    db.commit()
    return user, s, access, new_refresh


def revoke_session(db: Session, s: AuthSession, reason: str) -> None:
    if s.revoked_at is None:
        s.revoked_at, s.revoked_reason = utcnow(), reason


def revoke_all_sessions(db: Session, user_id: int, reason: str) -> int:
    n = 0
    for s in db.query(AuthSession).filter(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)).all():
        revoke_session(db, s, reason)
        n += 1
    return n


# ---------------------------------------------------------------- dependencies ------------------------------------------------
@dataclass
class Principal:
    user: User
    session: AuthSession

    def has(self, perm: str) -> bool:
        return rbac.has(self.user.role, perm)


def _bearer(request: Request) -> str | None:
    h = request.headers.get("authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else None


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def current_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    token = _bearer(request)
    if not token:
        raise _unauthorized("Authentication required")
    s = db.query(AuthSession).filter(AuthSession.access_hash == token_digest(token)).first()
    now = utcnow()
    if s is None or s.revoked_at is not None:
        raise _unauthorized("Invalid or revoked token")
    if s.access_expires_at <= now:
        raise _unauthorized("Access token expired")
    user = db.get(User, s.user_id)
    if user is None or user.status != "active" or not _org_active(db, user):
        raise _unauthorized("Account or organisation is not active")
    if s.last_used_at is None or (now - s.last_used_at).total_seconds() > 60:
        s.last_used_at = now
        db.commit()
    request.state.user_id = user.id
    return Principal(user=user, session=s)


def require(permission: str):
    def dep(request: Request, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> Principal:
        if not p.has(permission):
            audit(db, p.user, "auth.denied", "permission", permission, {"path": request.url.path}, getattr(request.state, "request_id", None),
                  ip=client_ip(request), outcome="denied")
            db.commit()
            raise HTTPException(status_code=403, detail=f"Permission '{permission}' required")
        return p
    return dep


def engine_read_guard(request: Request, db: Session = Depends(get_db)) -> None:
    """Applied to the existing engine routers. Public only if AUTH_ENGINE_READS_PUBLIC=true (off by default)."""
    if settings.auth_engine_reads_public:
        return
    p = current_principal(request, db)
    perm = "assistant.use" if request.url.path.startswith(f"{settings.api_prefix}/assistant") else "engine.read"
    if not p.has(perm):
        raise HTTPException(status_code=403, detail=f"Permission '{perm}' required")
    if request.url.path.startswith(f"{settings.api_prefix}/reports"):
        audit(db, p.user, "report.generate", "report", request.url.path, dict(request.query_params), getattr(request.state, "request_id", None),
              ip=client_ip(request))
        db.commit()
