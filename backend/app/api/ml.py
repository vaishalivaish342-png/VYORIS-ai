from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.auth import User
from app.models.ml import MLDataset, MLEvaluation, MLModel
from app.services.ml_service import SUPPORTED_MODELS, run_inference, train_model, upload_ml_dataset

router = APIRouter(prefix="/ml", tags=["ML Training Center"])


def _serialize_model(m: MLModel) -> dict[str, Any]:
    evals = sorted(m.evaluations, key=lambda e: e.evaluated_at, reverse=True)
    latest_eval = evals[0] if evals else None
    return {
        "id": m.id,
        "dataset_id": m.dataset_id,
        "model_key": m.model_key,
        "display_name": m.display_name,
        "version": m.version,
        "status": m.status,
        "is_active": m.is_active,
        "target_column": m.target_column,
        "text_column": m.text_column,
        "feature_columns": m.feature_columns or [],
        "hyperparameters": m.hyperparameters or {},
        "preprocessing_info": m.preprocessing_info or {},
        "train_rows": m.train_rows,
        "test_rows": m.test_rows,
        "error_message": m.error_message,
        "trained_at": m.trained_at.isoformat() if m.trained_at else None,
        "created_at": m.created_at.isoformat(),
        "latest_evaluation": (
            {
                "id": latest_eval.id,
                "task_type": latest_eval.task_type,
                "metrics": latest_eval.metrics,
                "confusion_matrix": latest_eval.confusion_matrix,
                "feature_importance": latest_eval.feature_importance,
                "class_distribution": latest_eval.class_distribution,
                "prediction_distribution": latest_eval.prediction_distribution,
                "evaluated_at": latest_eval.evaluated_at.isoformat(),
            }
            if latest_eval
            else None
        ),
    }


@router.get("/registry")
def get_ml_registry(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tid = current_user.tenant_id
    models = db.query(MLModel).filter(MLModel.tenant_id == tid).order_by(MLModel.created_at.desc()).all()
    datasets = db.query(MLDataset).filter(MLDataset.tenant_id == tid).order_by(MLDataset.created_at.desc()).all()

    catalog = []
    for key, meta in SUPPORTED_MODELS.items():
        matching = [m for m in models if m.model_key == key]
        active = next((m for m in matching if m.is_active and m.status == "trained"), None)
        latest = matching[0] if matching else None
        if active:
            workflow_status = "TRAINED"
        elif latest and latest.status == "failed":
            workflow_status = "BLOCKED"
        else:
            workflow_status = "NOT TRAINED"
        catalog.append(
            {
                "model_key": key,
                "display_name": meta["display_name"],
                "purpose": meta["purpose"],
                "task_type": meta["task_type"],
                "requires_target": meta["requires_target"],
                "workflow_status": workflow_status,
                "active_version": active.version if active else None,
                "active_model_id": active.id if active else None,
                "total_runs": len(matching),
            }
        )

    return {
        "catalog": catalog,
        "datasets": [
            {
                "id": d.id,
                "name": d.name,
                "filename": d.filename,
                "file_type": d.file_type,
                "row_count": d.row_count,
                "column_count": d.column_count,
                "columns_schema": d.columns_schema,
                "profile_summary": d.profile_summary,
                "missing_values": d.missing_values,
                "validation_status": d.validation_status,
                "created_at": d.created_at.isoformat(),
            }
            for d in datasets
        ],
        "models": [_serialize_model(m) for m in models],
    }


@router.post("/datasets/upload", status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    file: UploadFile = File(...),
    dataset_name: Optional[str] = Form(None),
    current_user: User = Depends(require_roles("analyst", "engineer", "admin")),
    db: Session = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required.")
    content = await file.read()
    try:
        ds = upload_ml_dataset(db, current_user.tenant_id, current_user, file.filename, content, dataset_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "id": ds.id,
        "name": ds.name,
        "filename": ds.filename,
        "file_type": ds.file_type,
        "row_count": ds.row_count,
        "column_count": ds.column_count,
        "columns_schema": ds.columns_schema,
        "profile_summary": ds.profile_summary,
        "missing_values": ds.missing_values,
        "validation_status": ds.validation_status,
        "created_at": ds.created_at.isoformat(),
    }


class TrainModelRequest(BaseModel):
    dataset_id: str
    model_key: str
    feature_columns: list[str] = Field(default_factory=list)
    target_column: Optional[str] = None
    text_column: Optional[str] = None
    test_size: float = Field(default=0.2, ge=0.1, le=0.4)
    hyperparameters: dict[str, Any] = Field(default_factory=dict)


@router.post("/train", status_code=status.HTTP_201_CREATED)
def train_ml_model(
    payload: TrainModelRequest,
    current_user: User = Depends(require_roles("engineer", "admin")),
    db: Session = Depends(get_db),
):
    ds = (
        db.query(MLDataset)
        .filter(MLDataset.id == payload.dataset_id, MLDataset.tenant_id == current_user.tenant_id)
        .first()
    )
    if not ds:
        raise HTTPException(status_code=404, detail="ML dataset not found.")
    try:
        model_rec = train_model(
            db=db,
            tenant_id=current_user.tenant_id,
            user=current_user,
            dataset=ds,
            model_key=payload.model_key,
            feature_columns=payload.feature_columns,
            target_column=payload.target_column,
            text_column=payload.text_column,
            test_size=payload.test_size,
            hyperparameters=payload.hyperparameters,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _serialize_model(model_rec)


class InferenceRequest(BaseModel):
    inputs: dict[str, Any]


@router.post("/models/{model_id}/predict")
def predict(
    model_id: str,
    payload: InferenceRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    model_rec = (
        db.query(MLModel)
        .filter(MLModel.id == model_id, MLModel.tenant_id == current_user.tenant_id)
        .first()
    )
    if not model_rec:
        raise HTTPException(status_code=404, detail="Model not found.")
    try:
        return run_inference(db, current_user.tenant_id, model_rec, payload.inputs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
