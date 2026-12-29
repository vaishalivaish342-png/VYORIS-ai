from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_tenant, get_current_user, require_roles
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.models.audit import TenantConfig
from app.models.auth import Tenant, User
from app.services.audit_service import record_audit_event
from app.services.llm_client import check_llm_connectivity, resolve_llm_config

router = APIRouter(prefix="/settings", tags=["Settings"])


def _get_or_create_cfg(db: Session, tenant_id: str) -> TenantConfig:
    cfg = db.query(TenantConfig).filter(TenantConfig.tenant_id == tenant_id).first()
    if not cfg:
        cfg = TenantConfig(tenant_id=tenant_id, execution_allowed=False)
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


@router.get("")
def get_settings_overview(
    current_user: User = Depends(get_current_user),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    cfg = _get_or_create_cfg(db, tenant.id)
    has_key = bool(cfg.llm_api_key_encrypted)
    masked_key = mask_secret(decrypt_secret(cfg.llm_api_key_encrypted)) if has_key else ""
    return {
        "user": {
            "id": current_user.id,
            "email": current_user.email,
            "full_name": current_user.full_name,
            "role": current_user.role,
            "mfa_enabled": current_user.mfa_enabled,
        },
        "tenant": {
            "id": tenant.id,
            "name": tenant.name,
            "slug": tenant.slug,
            "is_active": tenant.is_active,
        },
        "llm": {
            "provider": cfg.llm_provider or "",
            "base_url": cfg.llm_base_url or "",
            "model": cfg.llm_model or "",
            "timeout_seconds": cfg.llm_timeout_seconds,
            "api_key_configured": has_key,
            "api_key_masked": masked_key,
        },
        "detection": {
            "anomaly_zscore_threshold": cfg.anomaly_zscore_threshold,
            "error_burst_threshold": cfg.error_burst_threshold,
            "use_isolation_forest_when_trained": cfg.use_isolation_forest_when_trained,
        },
        "security": {
            "pii_masking_enabled": cfg.pii_masking_enabled,
            "prompt_injection_guard_enabled": cfg.prompt_injection_guard_enabled,
            "require_mfa_for_approvers": cfg.require_mfa_for_approvers,
            "execution_allowed": False,
        },
    }


class UpdateSettingsRequest(BaseModel):
    llm_provider: Optional[str] = None
    llm_base_url: Optional[str] = None
    llm_model: Optional[str] = None
    llm_api_key: Optional[str] = None
    llm_timeout_seconds: Optional[int] = Field(None, ge=5, le=180)
    anomaly_zscore_threshold: Optional[float] = Field(None, ge=1.0, le=10.0)
    error_burst_threshold: Optional[int] = Field(None, ge=1, le=500)
    use_isolation_forest_when_trained: Optional[bool] = None
    pii_masking_enabled: Optional[bool] = None
    prompt_injection_guard_enabled: Optional[bool] = None
    require_mfa_for_approvers: Optional[bool] = None


@router.put("")
def update_settings(
    payload: UpdateSettingsRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    cfg = _get_or_create_cfg(db, current_user.tenant_id)
    if payload.llm_provider is not None:
        cfg.llm_provider = payload.llm_provider.strip() or None
    if payload.llm_base_url is not None:
        val = payload.llm_base_url.strip()
        if val and not val.startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="LLM Base URL must start with http:// or https://")
        cfg.llm_base_url = val or None
    if payload.llm_model is not None:
        cfg.llm_model = payload.llm_model.strip() or None
    if payload.llm_api_key is not None:
        if payload.llm_api_key.strip() == "":
            cfg.llm_api_key_encrypted = None
        else:
            cfg.llm_api_key_encrypted = encrypt_secret(payload.llm_api_key.strip())
    if payload.llm_timeout_seconds is not None:
        cfg.llm_timeout_seconds = payload.llm_timeout_seconds
    if payload.anomaly_zscore_threshold is not None:
        cfg.anomaly_zscore_threshold = payload.anomaly_zscore_threshold
    if payload.error_burst_threshold is not None:
        cfg.error_burst_threshold = payload.error_burst_threshold
    if payload.use_isolation_forest_when_trained is not None:
        cfg.use_isolation_forest_when_trained = payload.use_isolation_forest_when_trained
    if payload.pii_masking_enabled is not None:
        cfg.pii_masking_enabled = payload.pii_masking_enabled
    if payload.prompt_injection_guard_enabled is not None:
        cfg.prompt_injection_guard_enabled = payload.prompt_injection_guard_enabled
    if payload.require_mfa_for_approvers is not None:
        cfg.require_mfa_for_approvers = payload.require_mfa_for_approvers

    # Strict invariant
    cfg.execution_allowed = False

    record_audit_event(
        db, current_user.tenant_id, "settings_updated", "tenant_config",
        f"Admin '{current_user.email}' updated workspace configuration (API key not logged).",
        resource_id=cfg.id, actor=current_user,
    )
    db.commit()
    return {"status": "updated", "execution_allowed": False}


@router.get("/llm-status")
def llm_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cfg = resolve_llm_config(db, current_user.tenant_id)
    return check_llm_connectivity(cfg)
