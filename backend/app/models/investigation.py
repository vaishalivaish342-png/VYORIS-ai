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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, new_id, utcnow


class Investigation(Base, TimestampMixin):
    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    # pending, running, completed, abstained, failed
    initiated_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    llm_mode: Mapped[str] = mapped_column(String(64), default="deterministic_only", nullable=False)
    llm_model_used: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    llm_status: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    incident_understanding: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    log_analysis: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    metric_analysis: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    dependency_analysis: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    blast_radius: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    timeline: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    missing_information: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    facts: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    assumptions: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    abstained: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    abstain_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    overall_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    uncertainty_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    hypotheses: Mapped[list["Hypothesis"]] = relationship(
        "Hypothesis", back_populates="investigation", cascade="all, delete-orphan"
    )
    agent_executions: Mapped[list["AgentExecution"]] = relationship(
        "AgentExecution", back_populates="investigation", cascade="all, delete-orphan"
    )


class Hypothesis(Base, TimestampMixin):
    __tablename__ = "hypotheses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    investigation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    suspected_service: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="candidate", nullable=False)
    # leading, plausible, weak, rejected, insufficient_evidence
    rank: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    uncertainty_level: Mapped[str] = mapped_column(String(32), default="high", nullable=False)
    supporting_evidence_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    contradicting_evidence_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    counterfactual_assessment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    missing_evidence: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    reasoning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_verified_fact: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    investigation: Mapped["Investigation"] = relationship("Investigation", back_populates="hypotheses")


class AgentExecution(Base):
    __tablename__ = "agent_executions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    investigation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    responsibility: Mapped[str] = mapped_column(Text, nullable=False)
    execution_order: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="running", nullable=False, index=True)
    # running, completed, skipped, failed
    input_payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    output_payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    investigation: Mapped["Investigation"] = relationship("Investigation", back_populates="agent_executions")
