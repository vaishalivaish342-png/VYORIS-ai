from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id, utcnow


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    actor_role: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    action: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    prev_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(String(32), default="info", nullable=False)  # info, warning, critical, success
    link_path: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class TenantConfig(Base, TimestampMixin):
    __tablename__ = "tenant_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    # LLM configuration (API key encrypted at rest, never returned raw)
    llm_provider: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    llm_base_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    llm_model: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    llm_api_key_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    llm_timeout_seconds: Mapped[int] = mapped_column(Integer, default=45, nullable=False)

    # Detection thresholds
    anomaly_zscore_threshold: Mapped[float] = mapped_column(Float, default=3.0, nullable=False)
    error_burst_threshold: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    use_isolation_forest_when_trained: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Security / privacy preferences
    pii_masking_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    prompt_injection_guard_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    require_mfa_for_approvers: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Always false — backend invariant
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
