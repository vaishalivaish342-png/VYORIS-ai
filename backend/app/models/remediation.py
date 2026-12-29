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


class RemediationStrategy(Base, TimestampMixin):
    __tablename__ = "remediation_strategies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    investigation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    hypothesis_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("hypotheses.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    strategy_type: Mapped[str] = mapped_column(String(64), nullable=False)
    # containment, mitigation, configuration_review, capacity_adjustment, rollback_review, deeper_investigation
    description: Mapped[str] = mapped_column(Text, nullable=False)
    action_steps: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    linked_evidence_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_recommended: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recommendation_reasoning: Mapped[str] = mapped_column(Text, nullable=False)
    uncertainty_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    inherent_risk_score: Mapped[float] = mapped_column(Float, nullable=False)  # 0..100
    residual_risk_score: Mapped[float] = mapped_column(Float, nullable=False)  # 0..100
    feasibility_score: Mapped[float] = mapped_column(Float, nullable=False)    # 0..100
    reversibility_score: Mapped[float] = mapped_column(Float, nullable=False)  # 0..100
    business_impact_level: Mapped[str] = mapped_column(String(32), nullable=False)  # low, medium, high, critical
    estimated_effort: Mapped[str] = mapped_column(String(64), nullable=False)
    what_if_analysis: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    # Strict read-only invariant — NEVER automatically executable
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    risk_assessment: Mapped[Optional["RiskAssessment"]] = relationship(
        "RiskAssessment", back_populates="strategy", uselist=False, cascade="all, delete-orphan"
    )
    validation_plan: Mapped[Optional["ValidationPlan"]] = relationship(
        "ValidationPlan", back_populates="strategy", uselist=False, cascade="all, delete-orphan"
    )
    rollback_plan: Mapped[Optional["RollbackPlan"]] = relationship(
        "RollbackPlan", back_populates="strategy", uselist=False, cascade="all, delete-orphan"
    )


class RiskAssessment(Base, TimestampMixin):
    __tablename__ = "risk_assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("remediation_strategies.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    inherent_risk: Mapped[str] = mapped_column(String(32), nullable=False)
    residual_risk: Mapped[str] = mapped_column(String(32), nullable=False)
    blast_radius_impact: Mapped[str] = mapped_column(Text, nullable=False)
    risk_factors: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    mitigations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)

    strategy: Mapped["RemediationStrategy"] = relationship("RemediationStrategy", back_populates="risk_assessment")


class ValidationPlan(Base, TimestampMixin):
    __tablename__ = "validation_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("remediation_strategies.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    pre_checks: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    post_checks: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    success_criteria: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    observation_window: Mapped[str] = mapped_column(String(120), nullable=False)

    strategy: Mapped["RemediationStrategy"] = relationship("RemediationStrategy", back_populates="validation_plan")


class RollbackPlan(Base, TimestampMixin):
    __tablename__ = "rollback_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("remediation_strategies.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    trigger_conditions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    rollback_steps: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    recovery_verification: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    estimated_rollback_time: Mapped[str] = mapped_column(String(120), nullable=False)
    reversibility_notes: Mapped[str] = mapped_column(Text, nullable=False)

    strategy: Mapped["RemediationStrategy"] = relationship("RemediationStrategy", back_populates="rollback_plan")


class ApprovalPackage(Base, TimestampMixin):
    __tablename__ = "approval_packages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    investigation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False
    )
    strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("remediation_strategies.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(48), default="pending", nullable=False, index=True)
    # pending, approved, rejected, further_investigation_requested
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    root_cause_summary: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_refs: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    risk_summary: Mapped[str] = mapped_column(Text, nullable=False)
    validation_summary: Mapped[str] = mapped_column(Text, nullable=False)
    rollback_summary: Mapped[str] = mapped_column(Text, nullable=False)
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    requested_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    decisions: Mapped[list["ApprovalDecision"]] = relationship(
        "ApprovalDecision", back_populates="package", cascade="all, delete-orphan"
    )


class ApprovalDecision(Base):
    __tablename__ = "approval_decisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    package_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("approval_packages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    decision: Mapped[str] = mapped_column(String(48), nullable=False)
    # approved, rejected, further_investigation_requested
    reasoning: Mapped[str] = mapped_column(Text, nullable=False)
    decided_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    decided_by_name: Mapped[str] = mapped_column(String(150), nullable=False)
    decided_by_role: Mapped[str] = mapped_column(String(32), nullable=False)
    execution_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    package: Mapped["ApprovalPackage"] = relationship("ApprovalPackage", back_populates="decisions")
