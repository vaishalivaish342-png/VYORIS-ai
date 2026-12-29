import hashlib
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import mask_sensitive_text
from app.models.audit import TenantConfig
from app.models.auth import User
from app.models.base import new_id, utcnow
from app.models.incident import Evidence, Incident, IncidentEvent
from app.models.ingestion import (
    DataSource,
    LogEntry,
    Service,
    ServiceDependency,
    TelemetryPoint,
    UploadedFile,
)
from app.services.audit_service import create_notification, record_audit_event

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls", ".json", ".log", ".txt"}

_LOG_LINE_REGEX = re.compile(
    r"^(?P<timestamp>\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?)?\s*"
    r"(?:\[?(?P<level>DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL|FATAL)\]?)?\s*"
    r"(?:\[?(?P<service>[A-Za-z0-9_.\-/]+)\]?)?[:\-\s]*"
    r"(?P<message>.+)$"
)


def _parse_timestamp(value: Any) -> Optional[datetime]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    try:
        dt = pd.to_datetime(text, utc=True, errors="raise")
        return dt.to_pydatetime()
    except Exception:
        return None


def _get_or_create_service(db: Session, tenant_id: str, name: str, seen_at: Optional[datetime] = None) -> Service:
    clean_name = (name or "unspecified-service").strip()[:160]
    svc = (
        db.query(Service)
        .filter(Service.tenant_id == tenant_id, Service.name == clean_name)
        .first()
    )
    if not svc:
        svc = Service(
            tenant_id=tenant_id,
            name=clean_name,
            health_status="unknown",
            last_signal_at=seen_at,
        )
        db.add(svc)
        db.flush()
    elif seen_at:
        cur = svc.last_signal_at
        if cur is not None and cur.tzinfo is None:
            cur = cur.replace(tzinfo=timezone.utc)
        cmp_seen = seen_at if seen_at.tzinfo else seen_at.replace(tzinfo=timezone.utc)
        if cur is None or cmp_seen > cur:
            svc.last_signal_at = cmp_seen
    return svc


def _is_pii_masking_enabled(db: Session, tenant_id: str) -> bool:
    cfg = db.query(TenantConfig).filter(TenantConfig.tenant_id == tenant_id).first()
    return True if cfg is None else cfg.pii_masking_enabled


def _normalize_col(col: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(col).strip().lower()).strip("_")


def _pick(row: dict[str, Any], candidates: list[str], default: Any = None) -> Any:
    for c in candidates:
        if c in row and row[c] is not None and not (isinstance(row[c], float) and pd.isna(row[c])):
            val = row[c]
            if isinstance(val, str) and not val.strip():
                continue
            return val
    return default


def _parse_records_from_bytes(
    filename: str, content: bytes
) -> tuple[list[dict[str, Any]], str, list[str], Optional[str]]:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        return [], ext.lstrip("."), [], f"Unsupported file format '{ext}'. Allowed: CSV, XLSX, JSON, LOG, TXT."

    try:
        if ext == ".csv":
            df = pd.read_csv(io.BytesIO(content))
            df.columns = [_normalize_col(c) for c in df.columns]
            records = df.where(pd.notnull(df), None).to_dict(orient="records")
            return records, "csv", list(df.columns), None

        if ext in {".xlsx", ".xls"}:
            df = pd.read_excel(io.BytesIO(content))
            df.columns = [_normalize_col(c) for c in df.columns]
            records = df.where(pd.notnull(df), None).to_dict(orient="records")
            return records, "xlsx", list(df.columns), None

        if ext == ".json":
            raw = json.loads(content.decode("utf-8"))
            if isinstance(raw, dict):
                # Support wrapped arrays like {"logs": [...]} or single record
                for key in ("records", "logs", "metrics", "telemetry", "incidents", "dependencies", "data"):
                    if key in raw and isinstance(raw[key], list):
                        raw = raw[key]
                        break
                else:
                    raw = [raw]
            if not isinstance(raw, list):
                return [], "json", [], "JSON payload must be an object or array of objects."
            records = [{_normalize_col(k): v for k, v in item.items()} for item in raw if isinstance(item, dict)]
            cols = sorted({k for r in records for k in r.keys()})
            return records, "json", cols, None

        # .log / .txt plain text lines
        text = content.decode("utf-8", errors="replace")
        records = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            # Try JSON line first
            if stripped.startswith("{") and stripped.endswith("}"):
                try:
                    parsed = json.loads(stripped)
                    if isinstance(parsed, dict):
                        records.append({_normalize_col(k): v for k, v in parsed.items()})
                        continue
                except json.JSONDecodeError:
                    pass
            m = _LOG_LINE_REGEX.match(stripped)
            if m:
                lvl = (m.group("level") or "INFO").upper()
                if lvl == "WARNING":
                    lvl = "WARN"
                records.append(
                    {
                        "timestamp": m.group("timestamp"),
                        "level": lvl,
                        "service": m.group("service") or "unspecified-service",
                        "message": m.group("message").strip(),
                    }
                )
            else:
                records.append({"timestamp": None, "level": "INFO", "service": "unspecified-service", "message": stripped})
        return records, ext.lstrip("."), ["timestamp", "level", "service", "message"], None
    except Exception as exc:
        return [], ext.lstrip("."), [], f"Failed to parse file '{filename}': {exc}"


def _infer_category(requested: str, columns: list[str]) -> str:
    if requested and requested != "auto":
        return requested
    col_set = set(columns)
    if {"source_service", "target_service"} <= col_set or {"source", "target"} <= col_set or {"from_service", "to_service"} <= col_set:
        return "dependencies"
    if {"metric_name", "metric_value"} <= col_set or {"metric", "value"} <= col_set:
        return "telemetry"
    if {"title", "severity"} <= col_set or {"incident_id", "title"} <= col_set:
        return "incidents"
    return "logs"


def ingest_file_upload(
    db: Session,
    tenant_id: str,
    user: User,
    filename: str,
    content: bytes,
    data_category: str = "auto",
    data_source_name: Optional[str] = None,
) -> UploadedFile:
    settings = get_settings()
    if len(content) == 0:
        raise ValueError("Uploaded file is empty.")
    if len(content) > settings.max_upload_bytes:
        raise ValueError(f"File exceeds maximum allowed size of {settings.max_upload_mb} MB.")

    sha256 = hashlib.sha256(content).hexdigest()
    safe_name = Path(filename).name
    stored_filename = f"{new_id()}_{safe_name}"
    tenant_upload_dir = Path(settings.upload_dir) / tenant_id
    tenant_upload_dir.mkdir(parents=True, exist_ok=True)
    stored_path = tenant_upload_dir / stored_filename
    stored_path.write_bytes(content)

    records, file_type, columns, parse_error = _parse_records_from_bytes(safe_name, content)
    category = _infer_category(data_category, columns)

    ds = DataSource(
        tenant_id=tenant_id,
        name=data_source_name or f"{safe_name} ({category})",
        source_type=f"{file_type}_upload",
        status="error" if parse_error else "active",
        schema_metadata={"columns": columns, "category": category},
        last_ingested_at=utcnow(),
        last_error=parse_error,
        total_records=0,
        created_by=user.id,
    )
    db.add(ds)
    db.flush()

    upload_rec = UploadedFile(
        tenant_id=tenant_id,
        data_source_id=ds.id,
        filename=safe_name,
        stored_path=str(stored_path),
        file_type=file_type,
        data_category=category,
        size_bytes=len(content),
        sha256_checksum=sha256,
        validation_status="invalid" if parse_error else "pending",
        row_count=len(records),
        preview_rows=records[:10] if records else [],
        error_details=parse_error,
        uploaded_by=user.id,
    )
    db.add(upload_rec)
    db.flush()

    if parse_error:
        record_audit_event(
            db, tenant_id, "data_upload_failed", "uploaded_file",
            f"Upload '{safe_name}' failed validation: {parse_error}",
            resource_id=upload_rec.id, actor=user,
        )
        db.commit()
        db.refresh(upload_rec)
        return upload_rec

    if not records:
        upload_rec.validation_status = "invalid"
        upload_rec.error_details = "File parsed successfully but contained zero records."
        ds.status = "error"
        ds.last_error = upload_rec.error_details
        db.commit()
        db.refresh(upload_rec)
        return upload_rec

    pii_enabled = _is_pii_masking_enabled(db, tenant_id)
    ingested, rejected, pii_total, missing_fields = _persist_records(
        db=db,
        tenant_id=tenant_id,
        user=user,
        category=category,
        columns=columns,
        records=records,
        data_source=ds,
        upload_rec=upload_rec,
        pii_enabled=pii_enabled,
    )

    upload_rec.ingested_count = ingested
    upload_rec.rejected_count = rejected
    upload_rec.pii_redactions = pii_total
    upload_rec.missing_fields = missing_fields
    if ingested == 0:
        upload_rec.validation_status = "invalid"
        upload_rec.error_details = "No valid rows matched the expected schema."
        ds.status = "error"
        ds.last_error = upload_rec.error_details
    elif rejected > 0:
        upload_rec.validation_status = "partial"
    else:
        upload_rec.validation_status = "valid"

    null_counts = {
        col: sum(1 for r in records if r.get(col) is None or str(r.get(col, "")).strip() == "")
        for col in columns
    }
    upload_rec.quality_report = {
        "total_rows": len(records),
        "ingested_rows": ingested,
        "rejected_rows": rejected,
        "completeness_ratio": round(ingested / max(len(records), 1), 4),
        "null_counts": null_counts,
        "columns_detected": columns,
        "pii_redactions": pii_total,
    }
    ds.total_records = ingested

    record_audit_event(
        db, tenant_id, "data_uploaded", "uploaded_file",
        f"Ingested {ingested}/{len(records)} {category} records from '{safe_name}' (status: {upload_rec.validation_status}).",
        resource_id=upload_rec.id, actor=user,
        details={"category": category, "ingested": ingested, "rejected": rejected, "pii_redactions": pii_total},
    )
    create_notification(
        db, tenant_id,
        title=f"Data ingested: {safe_name}",
        message=f"{ingested} {category} records ingested ({rejected} rejected).",
        level="success" if rejected == 0 else "warning",
        link_path="/data-sources",
    )
    db.commit()
    db.refresh(upload_rec)
    return upload_rec


def _persist_records(
    db: Session,
    tenant_id: str,
    user: User,
    category: str,
    columns: list[str],
    records: list[dict[str, Any]],
    data_source: DataSource,
    upload_rec: UploadedFile,
    pii_enabled: bool,
) -> tuple[int, int, int, list[str]]:
    ingested = 0
    rejected = 0
    pii_total = 0
    missing_fields: list[str] = []

    if category == "logs":
        if not any(c in columns for c in ("message", "msg", "log", "log_message", "text")):
            missing_fields.append("message")
        for r in records:
            msg_raw = _pick(r, ["message", "msg", "log", "log_message", "text"])
            if not msg_raw:
                rejected += 1
                continue
            msg_text = str(msg_raw)
            masked_count = 0
            if pii_enabled:
                msg_text, masked_count = mask_sensitive_text(msg_text)
                pii_total += masked_count
            service_name = str(_pick(r, ["service", "service_name", "component", "app", "host"], "unspecified-service"))[:160]
            level = str(_pick(r, ["level", "severity", "log_level"], "INFO")).upper()[:32]
            if level == "WARNING":
                level = "WARN"
            ts = _parse_timestamp(_pick(r, ["timestamp", "time", "ts", "created_at", "event_time"]))
            trace_id = _pick(r, ["trace_id", "traceid", "correlation_id", "request_id"])
            error_code = _pick(r, ["error_code", "err_code", "code", "status_code"])
            _get_or_create_service(db, tenant_id, service_name, ts)
            extra = {k: v for k, v in r.items() if k not in {"message", "msg", "log", "log_message", "text", "service", "service_name", "level", "severity", "timestamp", "time", "ts"}}
            db.add(
                LogEntry(
                    tenant_id=tenant_id,
                    data_source_id=data_source.id,
                    uploaded_file_id=upload_rec.id,
                    service_name=service_name,
                    timestamp=ts,
                    level=level,
                    message=msg_text,
                    trace_id=str(trace_id)[:128] if trace_id is not None else None,
                    error_code=str(error_code)[:64] if error_code is not None else None,
                    attributes=extra or None,
                    is_anomalous=level in {"ERROR", "CRITICAL", "FATAL"},
                    pii_masked=masked_count > 0,
                )
            )
            ingested += 1

    elif category == "telemetry":
        if not any(c in columns for c in ("metric_name", "metric", "name")):
            missing_fields.append("metric_name")
        if not any(c in columns for c in ("metric_value", "value", "val")):
            missing_fields.append("metric_value")
        for r in records:
            m_name = _pick(r, ["metric_name", "metric", "name"])
            m_val = _pick(r, ["metric_value", "value", "val"])
            if m_name is None or m_val is None:
                rejected += 1
                continue
            try:
                val_f = float(m_val)
            except (TypeError, ValueError):
                rejected += 1
                continue
            t_up = _pick(r, ["threshold_upper", "upper_threshold", "max_threshold", "threshold"])
            t_lo = _pick(r, ["threshold_lower", "lower_threshold", "min_threshold"])
            try:
                t_up_f = float(t_up) if t_up is not None else None
            except (TypeError, ValueError):
                t_up_f = None
            try:
                t_lo_f = float(t_lo) if t_lo is not None else None
            except (TypeError, ValueError):
                t_lo_f = None
            service_name = str(_pick(r, ["service", "service_name", "component", "host"], "unspecified-service"))[:160]
            ts = _parse_timestamp(_pick(r, ["timestamp", "time", "ts", "recorded_at"]))
            _get_or_create_service(db, tenant_id, service_name, ts)
            breach = (t_up_f is not None and val_f > t_up_f) or (t_lo_f is not None and val_f < t_lo_f)
            db.add(
                TelemetryPoint(
                    tenant_id=tenant_id,
                    data_source_id=data_source.id,
                    uploaded_file_id=upload_rec.id,
                    service_name=service_name,
                    metric_name=str(m_name)[:160],
                    metric_value=val_f,
                    unit=str(_pick(r, ["unit", "units"]))[:32] if _pick(r, ["unit", "units"]) else None,
                    timestamp=ts,
                    threshold_upper=t_up_f,
                    threshold_lower=t_lo_f,
                    is_anomaly=breach,
                )
            )
            ingested += 1

    elif category == "dependencies":
        if not any(c in columns for c in ("source_service", "source", "from_service", "upstream")):
            missing_fields.append("source_service")
        if not any(c in columns for c in ("target_service", "target", "to_service", "downstream")):
            missing_fields.append("target_service")
        for r in records:
            src_name = _pick(r, ["source_service", "source", "from_service", "upstream"])
            tgt_name = _pick(r, ["target_service", "target", "to_service", "downstream"])
            if not src_name or not tgt_name or str(src_name).strip() == str(tgt_name).strip():
                rejected += 1
                continue
            rel = str(_pick(r, ["relationship_type", "relation", "type", "edge_type"], "depends_on"))[:64]
            try:
                conf = float(_pick(r, ["confidence", "weight"], 1.0))
            except (TypeError, ValueError):
                conf = 1.0
            src_svc = _get_or_create_service(db, tenant_id, str(src_name))
            tgt_svc = _get_or_create_service(db, tenant_id, str(tgt_name))
            exists = (
                db.query(ServiceDependency)
                .filter(
                    ServiceDependency.tenant_id == tenant_id,
                    ServiceDependency.source_service_id == src_svc.id,
                    ServiceDependency.target_service_id == tgt_svc.id,
                    ServiceDependency.relationship_type == rel,
                )
                .first()
            )
            if not exists:
                db.add(
                    ServiceDependency(
                        tenant_id=tenant_id,
                        source_service_id=src_svc.id,
                        target_service_id=tgt_svc.id,
                        relationship_type=rel,
                        confidence=max(0.0, min(1.0, conf)),
                        source_file_id=upload_rec.id,
                    )
                )
            ingested += 1

    elif category == "incidents":
        if not any(c in columns for c in ("title", "summary", "incident_title")):
            missing_fields.append("title")
        existing_count = db.query(Incident).filter(Incident.tenant_id == tenant_id).count()
        for idx, r in enumerate(records, start=1):
            title_raw = _pick(r, ["title", "summary", "incident_title"])
            desc_raw = _pick(r, ["description", "details", "message", "body"], title_raw)
            if not title_raw:
                rejected += 1
                continue
            title_s = str(title_raw)
            desc_s = str(desc_raw)
            if pii_enabled:
                title_s, c1 = mask_sensitive_text(title_s)
                desc_s, c2 = mask_sensitive_text(desc_s)
                pii_total += c1 + c2
            sev = str(_pick(r, ["severity", "priority", "level"], "medium")).lower()
            if sev not in {"critical", "high", "medium", "low", "info"}:
                sev = "medium"
            svc_raw = _pick(r, ["affected_services", "services", "service", "service_name", "component"])
            if isinstance(svc_raw, list):
                svcs = [str(s).strip() for s in svc_raw if str(s).strip()]
            elif svc_raw:
                svcs = [s.strip() for s in str(svc_raw).split(",") if s.strip()]
            else:
                svcs = []
            ts = _parse_timestamp(_pick(r, ["timestamp", "occurred_at", "created_at", "time"]))
            for s in svcs:
                _get_or_create_service(db, tenant_id, s, ts)
            code = f"INC-{existing_count + idx:04d}"
            inc = Incident(
                tenant_id=tenant_id,
                incident_code=code,
                title=title_s[:255],
                description=desc_s,
                source=f"upload:{upload_rec.filename}",
                data_source_id=data_source.id,
                uploaded_file_id=upload_rec.id,
                severity=sev,
                classification=str(_pick(r, ["classification", "category", "type"], "unclassified"))[:100],
                status="validated",
                affected_services=svcs,
                supporting_signals={"uploaded_file_id": upload_rec.id, "raw_fields": list(r.keys())},
                detection_explanation=f"Submitted via uploaded file '{upload_rec.filename}'.",
                detection_method="file_upload",
                occurred_at=ts,
                created_by=user.id,
                execution_allowed=False,
            )
            db.add(inc)
            db.flush()
            db.add(
                IncidentEvent(
                    tenant_id=tenant_id,
                    incident_id=inc.id,
                    from_status="submitted",
                    to_status="validated",
                    actor_id=user.id,
                    actor_name=user.full_name,
                    note=f"Ingested and validated from '{upload_rec.filename}'.",
                )
            )
            db.add(
                Evidence(
                    tenant_id=tenant_id,
                    incident_id=inc.id,
                    evidence_code=f"EV-{code}-001",
                    source_type="user_input",
                    source_ref_id=upload_rec.id,
                    source_name=upload_rec.filename,
                    service_name=svcs[0] if svcs else None,
                    observed_at=ts,
                    content=desc_s,
                    observation_summary=title_s[:255],
                    fact_type="fact",
                    relevance_score=1.0,
                )
            )
            ingested += 1
    else:
        raise ValueError(f"Unsupported data category '{category}'.")

    return ingested, rejected, pii_total, missing_fields


def ingest_json_payload(
    db: Session,
    tenant_id: str,
    user: User,
    category: str,
    records: list[dict[str, Any]],
    source_name: str = "JSON API Input",
) -> UploadedFile:
    encoded = json.dumps(records, default=str).encode("utf-8")
    return ingest_file_upload(
        db=db,
        tenant_id=tenant_id,
        user=user,
        filename=f"{_normalize_col(source_name) or 'json_input'}.json",
        content=encoded,
        data_category=category,
        data_source_name=source_name,
    )
