"""Autentizace a správa uživatelů SaaS portálu (JWT + HttpOnly cookie)."""

import secrets
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Optional

import bcrypt
import jwt
from fastapi import Depends, Header, HTTPException, Request
from sqlmodel import select

from aiaudit.config import get_settings
from aiaudit.db import ClientProject, Organization, User, get_session, init_db

PLAN_LIMITS: dict[str, dict[str, int]] = {
    "free": {"max_projects": 2, "monthly_audit_limit": 20},
    "pro": {"max_projects": 10, "monthly_audit_limit": 200},
    "enterprise": {"max_projects": 100, "monthly_audit_limit": 5000},
}


@lru_cache
def _ephemeral_jwt_secret() -> str:
    """Vygeneruje dočasný podpisový klíč, pokud není nastaven JWT_SECRET v .env."""
    return secrets.token_urlsafe(32)


def get_jwt_secret() -> str:
    """Vrátí tajný klíč pro podepisování JWT tokenů."""
    settings = get_settings()
    return settings.jwt_secret or _ephemeral_jwt_secret()


def hash_password(password: str) -> str:
    """Zahashuje heslo pomocí bcrypt."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed_password: str) -> bool:
    """Ověří heslo proti bcrypt hashi."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed_password.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    """Vytvoří podepsaný JWT token pro přihlášeného uživatele."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    """Dekóduje a ověří JWT token."""
    try:
        return jwt.decode(token, get_jwt_secret(), algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Neplatný nebo expirovaný token") from exc


def create_report_token(run_id: int, expires_minutes: int = 10080) -> str:
    """Vytvoří podepsaný časově omezený JWT token pro přímé otevření reportu z e-mailu."""
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": f"report:{run_id}",
        "run_id": run_id,
        "scope": "report",
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm="HS256")


def verify_report_token(token: str, run_id: int) -> None:
    """Ověří podepsaný report token pro konkrétní run_id."""
    payload = decode_access_token(token)
    if payload.get("scope") != "report" or payload.get("run_id") != run_id:
        raise HTTPException(status_code=401, detail="Neplatný token pro tento report")


def ensure_default_organization() -> Organization:
    """Zajistí existenci výchozí organizace a přiřadí k ní sirotčí uživatele/projekty."""
    init_db()
    with get_session() as session:
        org = session.exec(select(Organization).order_by(Organization.id)).first()
        if org is None:
            org = Organization(
                name="Default Workspace",
                plan="enterprise",
                **PLAN_LIMITS["enterprise"],
            )
            session.add(org)
            session.commit()
            session.refresh(org)

        # Backfill existujících záznamů bez organization_id
        changed = False
        for u in session.exec(select(User).where(User.organization_id == None)):  # noqa: E711
            u.organization_id = org.id
            session.add(u)
            changed = True
        for p in session.exec(
            select(ClientProject).where(ClientProject.organization_id == None)  # noqa: E711
        ):
            p.organization_id = org.id
            session.add(p)
            changed = True
        if changed:
            session.commit()
        return org


def create_user(
    email: str,
    password: str,
    role: str = "admin",
    organization_id: Optional[int] = None,
) -> User:
    """Vytvoří nového uživatele v databázi (nebo vyvolá ValueError, pokud už existuje)."""
    init_db()
    normalized_email = email.strip().lower()
    if not normalized_email or not password:
        raise ValueError("E-mail i heslo jsou povinné.")

    org_id = organization_id if organization_id is not None else ensure_default_organization().id

    with get_session() as session:
        existing = session.exec(select(User).where(User.email == normalized_email)).first()
        if existing:
            raise ValueError(f"Uživatel '{normalized_email}' již existuje.")
        user = User(
            organization_id=org_id,
            email=normalized_email,
            hashed_password=hash_password(password),
            role=role,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return user


def register_organization_and_owner(
    email: str,
    password: str,
    organization_name: str,
) -> tuple[User, Organization]:
    """Zaregistruje novou organizaci (tarif free) a jejího vlastníka (owner)."""
    init_db()
    normalized_email = email.strip().lower()
    org_title = organization_name.strip()
    if not normalized_email or not password or not org_title:
        raise ValueError("E-mail, heslo i název organizace jsou povinné.")

    with get_session() as session:
        existing = session.exec(select(User).where(User.email == normalized_email)).first()
        if existing:
            raise ValueError(f"Uživatel '{normalized_email}' již existuje.")
        org = Organization(
            name=org_title,
            plan="free",
            **PLAN_LIMITS["free"],
        )
        session.add(org)
        session.commit()
        session.refresh(org)

        user = User(
            organization_id=org.id,
            email=normalized_email,
            hashed_password=hash_password(password),
            role="owner",
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return user, org


def ensure_default_admin() -> Optional[User]:
    """Založí výchozího admina z .env (ADMIN_EMAIL / ADMIN_PASSWORD), pokud v DB není žádný uživatel."""
    settings = get_settings()
    org = ensure_default_organization()
    if not settings.admin_email or not settings.admin_password:
        return None
    with get_session() as session:
        any_user = session.exec(select(User)).first()
        if any_user is not None:
            return None
    return create_user(
        settings.admin_email,
        settings.admin_password,
        role="owner",
        organization_id=org.id,
    )


def authenticate_user(email: str, password: str) -> Optional[User]:
    """Ověří přihlašovací údaje uživatele."""
    init_db()
    normalized_email = email.strip().lower()
    with get_session() as session:
        user = session.exec(select(User).where(User.email == normalized_email)).first()
        if not user or not user.is_active:
            return None
        if not verify_password(password, user.hashed_password):
            return None
        return user


def get_current_user(
    request: Request,
    authorization: Optional[str] = Header(default=None),
) -> User:
    """FastAPI dependency: ověří JWT z Authorization hlavičky nebo HttpOnly cookie."""
    settings = get_settings()
    token: Optional[str] = None

    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif settings.auth_cookie_name in request.cookies:
        token = request.cookies.get(settings.auth_cookie_name)

    if not token:
        raise HTTPException(status_code=401, detail="Vyžadováno přihlášení")

    payload = decode_access_token(token)
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="Neplatný token")

    init_db()
    with get_session() as session:
        user = session.get(User, int(sub))
        if not user or not user.is_active:
            raise HTTPException(status_code=401, detail="Uživatel není aktivní")
        if user.organization_id is None:
            user.organization_id = ensure_default_organization().id
            session.add(user)
            session.commit()
            session.refresh(user)
        return user


def require_roles(*allowed_roles: str):
    """FastAPI dependency pro kontrolu role uživatele (RBAC)."""

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"Nedostatečná oprávnění (vyžadována role: {', '.join(allowed_roles)}).",
            )
        return current_user

    return _checker
