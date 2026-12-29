import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_tenant, get_current_user, require_roles
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    decrypt_secret,
    encrypt_secret,
    generate_mfa_secret,
    get_mfa_provisioning_uri,
    hash_password,
    hash_token,
    validate_password_strength,
    verify_mfa_code,
    verify_password,
)
from app.models.audit import TenantConfig
from app.models.auth import LoginAttempt, PasswordResetToken, RevokedToken, Tenant, User
from app.models.base import utcnow
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "workspace"


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(..., min_length=10, max_length=128)
    workspace_name: str = Field(..., min_length=2, max_length=150)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    mfa_code: Optional[str] = None


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=10)
    new_password: str = Field(..., min_length=10, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = None


class MFAVerifyRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=8)


def _user_payload(user: User, tenant: Tenant) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "tenant_id": tenant.id,
        "tenant_name": tenant.name,
        "mfa_enabled": user.mfa_enabled,
        "is_active": user.is_active,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    settings = get_settings()
    secure = settings.environment == "production"
    response.set_cookie(
        "eg_access_token",
        access_token,
        httponly=True,
        samesite="lax",
        secure=secure,
        max_age=settings.access_token_expire_minutes * 60,
    )
    response.set_cookie(
        "eg_refresh_token",
        refresh_token,
        httponly=True,
        samesite="lax",
        secure=secure,
        max_age=settings.refresh_token_expire_days * 86400,
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    pw_err = validate_password_strength(payload.password)
    if pw_err:
        raise HTTPException(status_code=400, detail=pw_err)

    raw_ws_name = payload.workspace_name.strip()
    ws_name = raw_ws_name
    slug = _slugify(raw_ws_name)
    base_slug = slug
    idx = 1
    while (
        db.query(Tenant).filter(Tenant.slug == slug).first()
        or db.query(Tenant).filter(Tenant.name == ws_name).first()
    ):
        idx += 1
        slug = f"{base_slug}-{idx}"
        ws_name = f"{raw_ws_name} ({idx})"

    tenant = Tenant(name=ws_name, slug=slug, is_active=True)
    db.add(tenant)
    db.flush()
    db.add(TenantConfig(tenant_id=tenant.id, execution_allowed=False))
    db.flush()

    user = User(
        tenant_id=tenant.id,
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role="admin",  # Creator of a new workspace is its workspace admin
        is_active=True,
        is_verified=True,
        last_login_at=utcnow(),
    )
    db.add(user)
    db.flush()

    access_token, access_exp = create_access_token(user.id, tenant.id, user.role)
    refresh_token, _ = create_refresh_token(user.id, tenant.id, user.role)
    _set_auth_cookies(response, access_token, refresh_token)

    record_audit_event(
        db, tenant.id, "user_registered", "user",
        f"New workspace '{tenant.name}' and admin account '{email}' registered.",
        resource_id=user.id, actor=user,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_at": access_exp.isoformat(),
        "user": _user_payload(user, tenant),
    }


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    settings = get_settings()
    email = payload.email.strip().lower()
    ip = request.client.host if request.client else None
    now = utcnow()

    user = db.query(User).filter(User.email == email).first()
    if user and user.locked_until:
        locked_until = user.locked_until
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            mins = max(1, int((locked_until - now).total_seconds() // 60) + 1)
            db.add(LoginAttempt(email=email, ip_address=ip, succeeded=False, reason="account_locked"))
            db.commit()
            raise HTTPException(
                status_code=429,
                detail=f"Account temporarily locked due to failed login attempts. Try again in {mins} minute(s).",
            )
        else:
            user.locked_until = None
            user.failed_login_attempts = 0

    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        reason = "invalid_credentials"
        if user and user.is_active:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= settings.max_failed_login_attempts:
                user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
                reason = "locked_after_max_attempts"
        db.add(LoginAttempt(email=email, ip_address=ip, succeeded=False, reason=reason))
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    if user.mfa_enabled:
        secret = decrypt_secret(user.mfa_secret_encrypted or "")
        if not payload.mfa_code or not verify_mfa_code(secret, payload.mfa_code):
            db.add(LoginAttempt(email=email, ip_address=ip, succeeded=False, reason="mfa_required_or_invalid"))
            db.commit()
            raise HTTPException(
                status_code=401,
                detail="MFA_REQUIRED" if not payload.mfa_code else "Invalid multi-factor authentication code.",
            )

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if not tenant or not tenant.is_active:
        raise HTTPException(status_code=403, detail="Workspace is disabled.")

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    db.add(LoginAttempt(email=email, ip_address=ip, succeeded=True, reason="ok"))

    access_token, access_exp = create_access_token(user.id, tenant.id, user.role)
    refresh_token, _ = create_refresh_token(user.id, tenant.id, user.role)
    _set_auth_cookies(response, access_token, refresh_token)

    record_audit_event(
        db, tenant.id, "user_login", "auth",
        f"User '{email}' signed in successfully.",
        resource_id=user.id, actor=user, ip_address=ip,
    )
    db.commit()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_at": access_exp.isoformat(),
        "user": _user_payload(user, tenant),
    }


@router.post("/refresh")
def refresh_session(payload: RefreshRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    raw = payload.refresh_token or request.cookies.get("eg_refresh_token")
    if not raw:
        raise HTTPException(status_code=401, detail="Refresh token required.")
    try:
        decoded = decode_token(raw)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if decoded.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid refresh token type.")
    if decoded.get("jti") and db.query(RevokedToken).filter(RevokedToken.jti == decoded["jti"]).first():
        raise HTTPException(status_code=401, detail="Refresh token has been revoked.")

    user = db.query(User).filter(User.id == decoded.get("sub"), User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=401, detail="Account not found.")
    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id, Tenant.is_active.is_(True)).first()
    if not tenant:
        raise HTTPException(status_code=403, detail="Workspace unavailable.")

    access_token, access_exp = create_access_token(user.id, tenant.id, user.role)
    new_refresh, _ = create_refresh_token(user.id, tenant.id, user.role)
    _set_auth_cookies(response, access_token, new_refresh)
    return {
        "access_token": access_token,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_at": access_exp.isoformat(),
        "user": _user_payload(user, tenant),
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    auth_header = request.headers.get("Authorization", "")
    token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else request.cookies.get("eg_access_token")
    if token:
        try:
            decoded = decode_token(token)
            if decoded.get("jti"):
                exp_ts = decoded.get("exp")
                exp_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc) if exp_ts else utcnow() + timedelta(hours=1)
                if not db.query(RevokedToken).filter(RevokedToken.jti == decoded["jti"]).first():
                    db.add(RevokedToken(jti=decoded["jti"], expires_at=exp_dt))
        except Exception:
            pass
    response.delete_cookie("eg_access_token")
    response.delete_cookie("eg_refresh_token")
    record_audit_event(
        db, current_user.tenant_id, "user_logout", "auth",
        f"User '{current_user.email}' logged out.", resource_id=current_user.id, actor=current_user,
    )
    db.commit()
    return {"status": "logged_out"}


@router.get("/me")
def me(current_user: User = Depends(get_current_user), tenant: Tenant = Depends(get_current_tenant)):
    return _user_payload(current_user, tenant)


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    settings = get_settings()
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    response_body: dict = {
        "message": "If an active account matches that email, a password reset link/token has been issued.",
        "smtp_configured": False,
    }
    if user:
        raw_token = secrets.token_urlsafe(32)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=utcnow() + timedelta(minutes=30),
            )
        )
        record_audit_event(
            db, user.tenant_id, "password_reset_requested", "auth",
            f"Password reset token issued for '{email}'.", resource_id=user.id, actor=user,
        )
        db.commit()
        # In non-production standalone mode without SMTP, return the token so the reset flow is genuinely testable.
        if settings.environment != "production":
            response_body["dev_reset_token"] = raw_token
            response_body["note"] = "SMTP is not configured in this environment. Use the returned token directly on /reset-password."
    return response_body


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    pw_err = validate_password_strength(payload.new_password)
    if pw_err:
        raise HTTPException(status_code=400, detail=pw_err)
    tok_hash = hash_token(payload.token.strip())
    rec = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == tok_hash).first()
    if not rec or rec.used_at is not None:
        raise HTTPException(status_code=400, detail="Invalid or already-used reset token.")
    exp = rec.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < utcnow():
        raise HTTPException(status_code=400, detail="Password reset token has expired.")

    user = db.query(User).filter(User.id == rec.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    user.password_hash = hash_password(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    rec.used_at = utcnow()
    record_audit_event(
        db, user.tenant_id, "password_reset_completed", "auth",
        f"Password was reset for '{user.email}'.", resource_id=user.id, actor=user,
    )
    db.commit()
    return {"status": "password_updated"}


@router.post("/mfa/setup")
def setup_mfa(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    secret = generate_mfa_secret()
    current_user.mfa_secret_encrypted = encrypt_secret(secret)
    current_user.mfa_enabled = False
    db.commit()
    return {
        "secret": secret,
        "provisioning_uri": get_mfa_provisioning_uri(secret, current_user.email),
        "note": "Scan with an authenticator app and verify with /api/v1/auth/mfa/verify to enable MFA.",
    }


@router.post("/mfa/verify")
def verify_and_enable_mfa(
    payload: MFAVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    secret = decrypt_secret(current_user.mfa_secret_encrypted or "")
    if not secret:
        raise HTTPException(status_code=400, detail="MFA setup has not been initiated.")
    if not verify_mfa_code(secret, payload.code):
        raise HTTPException(status_code=400, detail="Invalid authenticator code.")
    current_user.mfa_enabled = True
    record_audit_event(
        db, current_user.tenant_id, "mfa_enabled", "user",
        f"TOTP MFA enabled for '{current_user.email}'.", resource_id=current_user.id, actor=current_user,
    )
    db.commit()
    return {"status": "mfa_enabled"}


@router.post("/mfa/disable")
def disable_mfa(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current_user.mfa_enabled = False
    current_user.mfa_secret_encrypted = None
    record_audit_event(
        db, current_user.tenant_id, "mfa_disabled", "user",
        f"TOTP MFA disabled for '{current_user.email}'.", resource_id=current_user.id, actor=current_user,
    )
    db.commit()
    return {"status": "mfa_disabled"}


class ProvisionUserRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=150)
    password: str = Field(..., min_length=10, max_length=128)
    role: str = Field(default="analyst")


@router.get("/users")
def list_workspace_users(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    users = db.query(User).filter(User.tenant_id == current_user.tenant_id).order_by(User.created_at.asc()).all()
    return [
        {
            "id": u.id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "is_active": u.is_active,
            "mfa_enabled": u.mfa_enabled,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        }
        for u in users
    ]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def provision_user(
    payload: ProvisionUserRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    allowed_roles = {"viewer", "analyst", "engineer", "approver", "admin"}
    if payload.role not in allowed_roles:
        raise HTTPException(status_code=400, detail=f"Invalid role. Allowed: {sorted(allowed_roles)}.")
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email already registered.")
    pw_err = validate_password_strength(payload.password)
    if pw_err:
        raise HTTPException(status_code=400, detail=pw_err)
    new_user = User(
        tenant_id=current_user.tenant_id,
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
        is_verified=True,
    )
    db.add(new_user)
    db.flush()
    record_audit_event(
        db, current_user.tenant_id, "user_provisioned", "user",
        f"Admin provisioned '{email}' with role '{payload.role}'.",
        resource_id=new_user.id, actor=current_user,
    )
    db.commit()
    return {
        "id": new_user.id,
        "email": new_user.email,
        "full_name": new_user.full_name,
        "role": new_user.role,
        "is_active": new_user.is_active,
    }
