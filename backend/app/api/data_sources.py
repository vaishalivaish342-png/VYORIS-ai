from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.security import encrypt_secret
from app.models.auth import User
from app.models.ingestion import DataSource, UploadedFile
from app.services.audit_service import record_audit_event
from app.services.ingestion_service import ingest_file_upload, ingest_json_payload

router = APIRouter(prefix="/data-sources", tags=["Data Sources"])


def _serialize_upload(u: UploadedFile) -> dict[str, Any]:
    return {
        "id": u.id,
        "data_source_id": u.data_source_id,
        "filename": u.filename,
        "file_type": u.file_type,
        "data_category": u.data_category,
        "size_bytes": u.size_bytes,
        "sha256_checksum": u.sha256_checksum,
        "validation_status": u.validation_status,
        "row_count": u.row_count,
        "ingested_count": u.ingested_count,
        "rejected_count": u.rejected_count,
        "pii_redactions": u.pii_redactions,
        "missing_fields": u.missing_fields or [],
        "quality_report": u.quality_report,
        "preview_rows": u.preview_rows or [],
        "error_details": u.error_details,
        "created_at": u.created_at.isoformat(),
    }


@router.get("")
def list_data_sources(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sources = (
        db.query(DataSource)
        .filter(DataSource.tenant_id == current_user.tenant_id)
        .order_by(DataSource.created_at.desc())
        .all()
    )
    return [
        {
            "id": ds.id,
            "name": ds.name,
            "source_type": ds.source_type,
            "status": ds.status,
            "endpoint_url": ds.endpoint_url,
            "has_auth_configured": bool(ds.auth_config_encrypted),
            "schema_metadata": ds.schema_metadata,
            "total_records": ds.total_records,
            "last_ingested_at": ds.last_ingested_at.isoformat() if ds.last_ingested_at else None,
            "last_error": ds.last_error,
            "created_at": ds.created_at.isoformat(),
        }
        for ds in sources
    ]


@router.get("/uploads")
def list_uploads(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(UploadedFile).filter(UploadedFile.tenant_id == current_user.tenant_id)
    total = q.count()
    items = q.order_by(UploadedFile.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_upload(u) for u in items],
    }


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile = File(...),
    data_category: str = Form("auto"),
    data_source_name: Optional[str] = Form(None),
    current_user: User = Depends(require_roles("analyst", "engineer", "admin")),
    db: Session = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required.")
    content = await file.read()
    try:
        upload_rec = ingest_file_upload(
            db=db,
            tenant_id=current_user.tenant_id,
            user=current_user,
            filename=file.filename,
            content=content,
            data_category=data_category,
            data_source_name=data_source_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _serialize_upload(upload_rec)


class JsonIngestRequest(BaseModel):
    category: str = Field(..., description="logs, telemetry, incidents, or dependencies")
    source_name: str = Field(default="JSON Direct Input", max_length=180)
    records: list[dict[str, Any]] = Field(..., min_length=1)


@router.post("/ingest-json", status_code=status.HTTP_201_CREATED)
def ingest_json(
    payload: JsonIngestRequest,
    current_user: User = Depends(require_roles("analyst", "engineer", "admin")),
    db: Session = Depends(get_db),
):
    if payload.category not in {"logs", "telemetry", "incidents", "dependencies"}:
        raise HTTPException(status_code=400, detail="Category must be logs, telemetry, incidents, or dependencies.")
    try:
        upload_rec = ingest_json_payload(
            db=db,
            tenant_id=current_user.tenant_id,
            user=current_user,
            category=payload.category,
            records=payload.records,
            source_name=payload.source_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _serialize_upload(upload_rec)


class ExternalSourceRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=180)
    source_type: str = Field(default="external_http")
    endpoint_url: str = Field(..., min_length=8, max_length=500)
    auth_token: Optional[str] = None


@router.post("/external", status_code=status.HTTP_201_CREATED)
def register_external_source(
    payload: ExternalSourceRequest,
    current_user: User = Depends(require_roles("engineer", "admin")),
    db: Session = Depends(get_db),
):
    if not payload.endpoint_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Endpoint URL must start with http:// or https://")
    ds = DataSource(
        tenant_id=current_user.tenant_id,
        name=payload.name.strip(),
        source_type=payload.source_type,
        status="pending",
        endpoint_url=payload.endpoint_url.strip(),
        auth_config_encrypted=encrypt_secret(payload.auth_token) if payload.auth_token else None,
        created_by=current_user.id,
    )
    db.add(ds)
    db.flush()
    record_audit_event(
        db, current_user.tenant_id, "external_source_registered", "data_source",
        f"Registered external source '{ds.name}' ({ds.endpoint_url}).",
        resource_id=ds.id, actor=current_user,
    )
    db.commit()
    return {
        "id": ds.id,
        "name": ds.name,
        "source_type": ds.source_type,
        "status": ds.status,
        "endpoint_url": ds.endpoint_url,
        "has_auth_configured": bool(ds.auth_config_encrypted),
        "created_at": ds.created_at.isoformat(),
    }


@router.delete("/{source_id}")
def delete_data_source(
    source_id: str,
    current_user: User = Depends(require_roles("engineer", "admin")),
    db: Session = Depends(get_db),
):
    ds = db.query(DataSource).filter(DataSource.id == source_id, DataSource.tenant_id == current_user.tenant_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Data source not found.")
    name = ds.name
    db.delete(ds)
    record_audit_event(
        db, current_user.tenant_id, "data_source_deleted", "data_source",
        f"Deleted data source '{name}'.", resource_id=source_id, actor=current_user,
    )
    db.commit()
    return {"status": "deleted", "id": source_id}
