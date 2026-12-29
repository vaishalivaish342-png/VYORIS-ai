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


class MLDataset(Base, TimestampMixin):
    __tablename__ = "ml_datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_type: Mapped[str] = mapped_column(String(32), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False)
    columns_schema: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    profile_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    missing_values: Mapped[dict[str, int]] = mapped_column(JSON, default=dict, nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), default="valid", nullable=False)
    uploaded_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)


class MLModel(Base, TimestampMixin):
    __tablename__ = "ml_models"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ml_datasets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    model_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # isolation_forest, random_forest_classifier, tfidf_logistic_regression, random_forest_regressor
    display_name: Mapped[str] = mapped_column(String(180), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="training", nullable=False, index=True)
    # training, trained, failed, archived
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    target_column: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    text_column: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    feature_columns: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    hyperparameters: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    preprocessing_info: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    artifact_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    train_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    test_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    trained_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    trained_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    evaluations: Mapped[list["MLEvaluation"]] = relationship(
        "MLEvaluation", back_populates="model", cascade="all, delete-orphan"
    )


class MLEvaluation(Base):
    __tablename__ = "ml_evaluations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ml_models.id", ondelete="CASCADE"), nullable=False, index=True
    )
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)  # anomaly, classification, regression
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    confusion_matrix: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    feature_importance: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    class_distribution: Mapped[Optional[dict[str, int]]] = mapped_column(JSON, nullable=True)
    prediction_distribution: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    model: Mapped["MLModel"] = relationship("MLModel", back_populates="evaluations")
