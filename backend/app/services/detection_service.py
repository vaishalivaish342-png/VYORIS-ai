from collections import defaultdict
from typing import Any, Optional

import joblib
import numpy as np
from sqlalchemy.orm import Session

from app.models.audit import TenantConfig
from app.models.auth import User
from app.models.base import utcnow
from app.models.incident import Alert, Evidence, Incident, IncidentEvent
from app.models.ingestion import LogEntry, Service, TelemetryPoint
from app.models.ml import MLModel
from app.services.audit_service import create_notification, record_audit_event


def _classify_from_signals(text: str, metric_names: list[str]) -> tuple[str, str]:
    blob = (text + " " + " ".join(metric_names)).lower()
    if any(k in blob for k in ("oom", "memory", "heap", "leak", "ram")):
        return "resource_exhaustion_memory", "high"
    if any(k in blob for k in ("cpu", "throttl", "load average", "saturation")):
        return "resource_exhaustion_cpu", "high"
    if any(k in blob for k in ("timeout", "latency", "slow", "p99", "deadline")):
        return "latency_degradation", "high"
    if any(k in blob for k in ("500", "502", "503", "504", "exception", "crash", "fatal", "panic")):
        return "service_failure", "critical"
    if any(k in blob for k in ("disk", "storage", "space", "inode", "iops")):
        return "storage_exhaustion", "high"
    if any(k in blob for k in ("connection", "pool", "refused", "dns", "network", "tls", "ssl", "database", "sql", "deadlock")):
        return "connectivity_or_database", "high"
    if any(k in blob for k in ("auth", "401", "403", "unauthorized", "permission", "token")):
        return "access_or_auth_error", "medium"
    return "operational_anomaly", "medium"


def run_detection_cycle(
    db: Session,
    tenant_id: str,
    user: User,
    service_filter: Optional[str] = None,
) -> dict[str, Any]:
    """Layer 1: Analyze real persisted logs and telemetry to detect anomalies,
    create correlated alerts and incidents, and update service health.
    """
    cfg = db.query(TenantConfig).filter(TenantConfig.tenant_id == tenant_id).first()
    z_thresh = cfg.anomaly_zscore_threshold if cfg else 3.0
    err_burst_thresh = cfg.error_burst_threshold if cfg else 5
    use_iforest = cfg.use_isolation_forest_when_trained if cfg else True

    tel_q = db.query(TelemetryPoint).filter(TelemetryPoint.tenant_id == tenant_id)
    log_q = db.query(LogEntry).filter(LogEntry.tenant_id == tenant_id)
    if service_filter:
        tel_q = tel_q.filter(TelemetryPoint.service_name == service_filter)
        log_q = log_q.filter(LogEntry.service_name == service_filter)

    telemetry_points = tel_q.order_by(TelemetryPoint.timestamp.asc().nullslast()).all()
    logs = log_q.order_by(LogEntry.timestamp.asc().nullslast()).all()

    if not telemetry_points and not logs:
        return {
            "status": "no_data",
            "message": "No telemetry or log records exist to run detection on. Upload data in Data Sources first.",
            "alerts_created": 0,
            "incidents_created": 0,
            "services_evaluated": 0,
            "isolation_forest_used": False,
        }

    alerts_created: list[Alert] = []
    affected_by_service: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"alerts": [], "logs": [], "telemetry": [], "metrics": set(), "methods": set()}
    )

    # 1. Telemetry: Threshold breaches + Z-score statistical anomalies
    grouped_tel: dict[tuple[str, str], list[TelemetryPoint]] = defaultdict(list)
    for pt in telemetry_points:
        grouped_tel[(pt.service_name, pt.metric_name)].append(pt)

    for (svc, metric), pts in grouped_tel.items():
        vals = np.array([p.metric_value for p in pts], dtype=float)
        mean = float(np.mean(vals))
        std = float(np.std(vals)) if len(vals) >= 3 else 0.0

        for idx, pt in enumerate(pts):
            reasons: list[str] = []
            score: Optional[float] = None
            alert_type = "threshold_breach"

            if pt.threshold_upper is not None and pt.metric_value > pt.threshold_upper:
                reasons.append(f"{metric}={pt.metric_value} exceeded upper threshold {pt.threshold_upper}")
            if pt.threshold_lower is not None and pt.metric_value < pt.threshold_lower:
                reasons.append(f"{metric}={pt.metric_value} dropped below lower threshold {pt.threshold_lower}")

            # Compute robust leave-one-out z-score when >= 4 points so small-sample spikes are not masked
            z_val: Optional[float] = None
            if len(vals) >= 4:
                others = np.delete(vals, idx)
                o_mean = float(np.mean(others))
                o_std = float(np.std(others))
                if o_std > 1e-9:
                    z_val = abs((pt.metric_value - o_mean) / o_std)
            if z_val is None and std > 1e-9:
                z_val = abs((pt.metric_value - mean) / std)

            if z_val is not None:
                score = round(float(z_val), 3)
                if z_val >= z_thresh:
                    reasons.append(f"{metric}={pt.metric_value} has |z-score|={z_val:.2f} (threshold {z_thresh}, baseline mean={mean:.2f})")
                    if pt.threshold_upper is None and pt.threshold_lower is None:
                        alert_type = "statistical_anomaly"

            if reasons:
                pt.is_anomaly = True
                pt.anomaly_score = score
                corr_key = f"{svc}:{metric}:{alert_type}"
                existing = (
                    db.query(Alert)
                    .filter(
                        Alert.tenant_id == tenant_id,
                        Alert.signal_ref_type == "telemetry",
                        Alert.signal_ref_id == pt.id,
                    )
                    .first()
                )
                if not existing:
                    sev = "critical" if (score is not None and score >= z_thresh + 1.5) else "high"
                    alert = Alert(
                        tenant_id=tenant_id,
                        data_source_id=pt.data_source_id,
                        service_name=svc,
                        alert_type=alert_type,
                        severity=sev,
                        title=f"Telemetry anomaly on {svc}: {metric}",
                        description="; ".join(reasons),
                        signal_ref_type="telemetry",
                        signal_ref_id=pt.id,
                        detected_value=pt.metric_value,
                        threshold_value=pt.threshold_upper if pt.threshold_upper is not None else round(mean + z_thresh * std, 3),
                        correlation_key=corr_key,
                        detected_at=pt.timestamp or utcnow(),
                    )
                    db.add(alert)
                    db.flush()
                    alerts_created.append(alert)
                    affected_by_service[svc]["alerts"].append(alert)
                    affected_by_service[svc]["telemetry"].append(pt)
                    affected_by_service[svc]["metrics"].add(metric)
                    affected_by_service[svc]["methods"].add(alert_type)

    # 2. Optional trained Isolation Forest integration (supports single- & multi-feature models)
    iforest_used = False
    iforest_note = "No active Isolation Forest model trained in this workspace."
    if use_iforest and telemetry_points:
        active_if = (
            db.query(MLModel)
            .filter(
                MLModel.tenant_id == tenant_id,
                MLModel.model_key == "isolation_forest",
                MLModel.status == "trained",
                MLModel.is_active.is_(True),
            )
            .order_by(MLModel.trained_at.desc())
            .first()
        )
        if active_if and active_if.artifact_path:
            try:
                import pandas as pd

                bundle = joblib.load(active_if.artifact_path)
                model = bundle["model"]
                imputer = bundle.get("imputer")
                scaler = bundle.get("scaler")
                features = list(bundle.get("feature_columns") or active_if.feature_columns or [])

                # Map metric aliases so e.g. 'metric_latency_ms' matches ingested 'latency_ms'
                alias_map = {
                    "metric_latency_ms": "latency_ms",
                    "latency_ms": "metric_latency_ms",
                }
                def _match_feat(pt_metric: str, feat_name: str) -> bool:
                    return pt_metric == feat_name or alias_map.get(pt_metric) == feat_name or feat_name == "metric_value"

                buckets: dict[tuple[str, str], dict[str, Any]] = {}
                for pt in telemetry_points:
                    ts_key = pt.timestamp.isoformat()[:16] if pt.timestamp else "no-ts"
                    bkey = (pt.service_name, ts_key)
                    b = buckets.setdefault(bkey, {"pts": [], "values": {}})
                    b["pts"].append(pt)
                    for fn in features:
                        if _match_feat(pt.metric_name, fn):
                            b["values"][fn] = pt.metric_value

                valid_buckets = [b for b in buckets.values() if any(fn in b["values"] for fn in features)]
                if features and valid_buckets:
                    rows = [{fn: b["values"].get(fn, np.nan) for fn in features} for b in valid_buckets]
                    X_df = pd.DataFrame(rows, columns=features)
                    X_arr = X_df.values
                    if imputer is not None:
                        X_arr = imputer.transform(X_df)
                    if scaler is not None:
                        X_arr = scaler.transform(X_arr)
                    preds = model.predict(X_arr)
                    scores = model.decision_function(X_arr)
                    iforest_used = True
                    iforest_note = f"Ran {active_if.display_name} v{active_if.version} across {len(valid_buckets)} telemetry bucket(s) ({len(features)} features)."
                    for b, pred, sc in zip(valid_buckets, preds, scores):
                        if int(pred) == -1:
                            rep_pt = b["pts"][0]
                            rep_pt.is_anomaly = True
                            rep_pt.anomaly_score = round(float(-sc), 4)
                            existing = (
                                db.query(Alert)
                                .filter(
                                    Alert.tenant_id == tenant_id,
                                    Alert.signal_ref_type == "telemetry",
                                    Alert.signal_ref_id == rep_pt.id,
                                    Alert.alert_type == "isolation_forest",
                                )
                                .first()
                            )
                            if not existing:
                                alert = Alert(
                                    tenant_id=tenant_id,
                                    data_source_id=rep_pt.data_source_id,
                                    service_name=rep_pt.service_name,
                                    alert_type="isolation_forest",
                                    severity="high",
                                    title=f"Isolation Forest anomaly on {rep_pt.service_name}: {rep_pt.metric_name}",
                                    description=f"Trained model '{active_if.display_name}' v{active_if.version} flagged {rep_pt.service_name} ({len(b['pts'])} metric(s), anomaly_score={-sc:.4f}).",
                                    signal_ref_type="telemetry",
                                    signal_ref_id=rep_pt.id,
                                    detected_value=rep_pt.metric_value,
                                    correlation_key=f"{rep_pt.service_name}:isolation_forest",
                                    detected_at=rep_pt.timestamp or utcnow(),
                                )
                                db.add(alert)
                                db.flush()
                                alerts_created.append(alert)
                                affected_by_service[rep_pt.service_name]["alerts"].append(alert)
                                affected_by_service[rep_pt.service_name]["telemetry"].append(rep_pt)
                                affected_by_service[rep_pt.service_name]["metrics"].add(rep_pt.metric_name)
                                affected_by_service[rep_pt.service_name]["methods"].add("isolation_forest")
                else:
                    iforest_note = f"Model {active_if.display_name} v{active_if.version} trained, but ingested telemetry metrics did not match features {features}."
            except Exception as exc:
                iforest_used = False
                iforest_note = f"Isolation Forest skipped due to error: {exc}"
    elif not telemetry_points:
        iforest_note = "Skipped — no telemetry points ingested in this workspace."

    # 3. Log error burst detection
    error_logs_by_svc: dict[str, list[LogEntry]] = defaultdict(list)
    for entry in logs:
        if entry.level in {"ERROR", "CRITICAL", "FATAL"}:
            error_logs_by_svc[entry.service_name].append(entry)

    for svc, err_entries in error_logs_by_svc.items():
        if len(err_entries) >= err_burst_thresh:
            sample = err_entries[0]
            existing = (
                db.query(Alert)
                .filter(
                    Alert.tenant_id == tenant_id,
                    Alert.service_name == svc,
                    Alert.alert_type == "log_error_burst",
                    Alert.is_false_positive.is_(False),
                )
                .first()
            )
            if not existing:
                has_fatal = any(e.level in {"CRITICAL", "FATAL"} for e in err_entries)
                alert = Alert(
                    tenant_id=tenant_id,
                    data_source_id=sample.data_source_id,
                    service_name=svc,
                    alert_type="log_error_burst",
                    severity="critical" if has_fatal else "high",
                    title=f"Error log burst on {svc} ({len(err_entries)} error events)",
                    description=f"Detected {len(err_entries)} ERROR/CRITICAL/FATAL log entries on {svc} (threshold: {err_burst_thresh}). Latest: {sample.message[:200]}",
                    signal_ref_type="log",
                    signal_ref_id=sample.id,
                    detected_value=float(len(err_entries)),
                    threshold_value=float(err_burst_thresh),
                    correlation_key=f"{svc}:log_error_burst",
                    detected_at=err_entries[-1].timestamp or utcnow(),
                )
                db.add(alert)
                db.flush()
                alerts_created.append(alert)
                affected_by_service[svc]["alerts"].append(alert)
                affected_by_service[svc]["logs"].extend(err_entries[:25])
                affected_by_service[svc]["methods"].add("log_error_burst")

    # 4. Correlate alerts per service into persisted Incidents with grounded Evidence
    incidents_created: list[Incident] = []
    existing_inc_count = db.query(Incident).filter(Incident.tenant_id == tenant_id).count()

    for svc, bundle in affected_by_service.items():
        alerts_for_svc: list[Alert] = bundle["alerts"]
        if not alerts_for_svc:
            continue
        # Ensure we attach any error logs from this service even if anomaly started in telemetry
        if not bundle["logs"] and svc in error_logs_by_svc:
            bundle["logs"].extend(error_logs_by_svc[svc][:20])

        log_text = " ".join(e.message for e in bundle["logs"][:10])
        alert_text = " ".join(a.title + " " + a.description for a in alerts_for_svc[:10])
        classification, suggested_sev = _classify_from_signals(alert_text + " " + log_text, list(bundle["metrics"]))
        if any(a.severity == "critical" for a in alerts_for_svc):
            suggested_sev = "critical"

        code = f"INC-{existing_inc_count + len(incidents_created) + 1:04d}"
        methods = sorted(bundle["methods"])
        explanation = (
            f"Layer 1 correlated {len(alerts_for_svc)} alert(s) on service '{svc}' using "
            f"{', '.join(methods)}. Observed {len(bundle['logs'])} error log(s) and "
            f"{len(bundle['telemetry'])} anomalous telemetry point(s)."
        )
        inc = Incident(
            tenant_id=tenant_id,
            incident_code=code,
            title=f"Detected {classification.replace('_', ' ')} on {svc}",
            description=explanation,
            source=f"layer1:{','.join(methods)}",
            data_source_id=alerts_for_svc[0].data_source_id,
            severity=suggested_sev,
            classification=classification,
            status="detected",
            affected_services=[svc],
            supporting_signals={
                "alert_count": len(alerts_for_svc),
                "error_log_count": len(bundle["logs"]),
                "anomalous_telemetry_count": len(bundle["telemetry"]),
                "metrics": sorted(bundle["metrics"]),
                "detection_methods": methods,
            },
            detection_explanation=explanation,
            detection_method=",".join(methods),
            occurred_at=min(a.detected_at for a in alerts_for_svc),
            created_by=user.id,
            execution_allowed=False,
        )
        db.add(inc)
        db.flush()

        for a in alerts_for_svc:
            a.incident_id = inc.id

        ev_idx = 1
        for log_item in bundle["logs"][:15]:
            db.add(
                Evidence(
                    tenant_id=tenant_id,
                    incident_id=inc.id,
                    evidence_code=f"EV-{code}-{ev_idx:03d}",
                    source_type="log",
                    source_ref_id=log_item.id,
                    source_name=f"log:{log_item.service_name}",
                    service_name=log_item.service_name,
                    observed_at=log_item.timestamp,
                    content=log_item.message,
                    observation_summary=f"[{log_item.level}] {log_item.message[:200]}",
                    fact_type="fact",
                    relevance_score=0.9 if log_item.level in {"CRITICAL", "FATAL"} else 0.75,
                )
            )
            ev_idx += 1

        for tp in bundle["telemetry"][:15]:
            db.add(
                Evidence(
                    tenant_id=tenant_id,
                    incident_id=inc.id,
                    evidence_code=f"EV-{code}-{ev_idx:03d}",
                    source_type="telemetry",
                    source_ref_id=tp.id,
                    source_name=f"telemetry:{tp.service_name}:{tp.metric_name}",
                    service_name=tp.service_name,
                    observed_at=tp.timestamp,
                    content=f"{tp.metric_name} = {tp.metric_value}{(' ' + tp.unit) if tp.unit else ''} (threshold_upper={tp.threshold_upper}, threshold_lower={tp.threshold_lower}, anomaly_score={tp.anomaly_score})",
                    observation_summary=f"{tp.metric_name} anomalous value {tp.metric_value}",
                    fact_type="fact",
                    relevance_score=0.95 if (tp.anomaly_score and tp.anomaly_score >= 4) else 0.8,
                )
            )
            ev_idx += 1

        db.add(
            IncidentEvent(
                tenant_id=tenant_id,
                incident_id=inc.id,
                from_status="validated",
                to_status="detected",
                actor_id=user.id,
                actor_name=user.full_name,
                note=explanation,
            )
        )
        incidents_created.append(inc)

    # 5. Update Service health statuses strictly from observed alerts/logs
    services = db.query(Service).filter(Service.tenant_id == tenant_id).all()
    if service_filter:
        services = [s for s in services if s.name == service_filter]
    for svc_obj in services:
        active_alerts = (
            db.query(Alert)
            .filter(
                Alert.tenant_id == tenant_id,
                Alert.service_name == svc_obj.name,
                Alert.is_false_positive.is_(False),
            )
            .all()
        )
        has_logs = db.query(LogEntry.id).filter(LogEntry.tenant_id == tenant_id, LogEntry.service_name == svc_obj.name).first() is not None
        has_tel = db.query(TelemetryPoint.id).filter(TelemetryPoint.tenant_id == tenant_id, TelemetryPoint.service_name == svc_obj.name).first() is not None
        if not has_logs and not has_tel and not active_alerts:
            svc_obj.health_status = "unknown"
            svc_obj.health_score = None
        elif any(a.severity == "critical" for a in active_alerts):
            svc_obj.health_status = "critical"
            svc_obj.health_score = max(10.0, 100.0 - 20.0 * len(active_alerts))
        elif active_alerts:
            svc_obj.health_status = "degraded"
            svc_obj.health_score = max(35.0, 95.0 - 12.0 * len(active_alerts))
        else:
            svc_obj.health_status = "healthy"
            svc_obj.health_score = 100.0

    record_audit_event(
        db, tenant_id, "layer1_detection_run", "detection",
        f"Detection cycle evaluated {len(services)} service(s): created {len(alerts_created)} alert(s) and {len(incidents_created)} incident(s).",
        actor=user,
        details={
            "alerts_created": len(alerts_created),
            "incidents_created": len(incidents_created),
            "isolation_forest_used": iforest_used,
            "zscore_threshold": z_thresh,
            "error_burst_threshold": err_burst_thresh,
        },
    )
    if incidents_created:
        create_notification(
            db, tenant_id,
            title=f"{len(incidents_created)} incident(s) detected",
            message=f"Layer 1 correlated {len(alerts_created)} new alert(s) from ingested data.",
            level="warning",
            link_path="/incidents",
        )
    db.commit()

    total_active_alerts = (
        db.query(Alert)
        .filter(Alert.tenant_id == tenant_id, Alert.is_false_positive.is_(False))
        .count()
    )
    total_anomalous_points = sum(1 for p in telemetry_points if p.is_anomaly)
    total_error_logs = sum(1 for e in logs if e.level in {"ERROR", "CRITICAL", "FATAL"})

    return {
        "status": "completed",
        "alerts_created": len(alerts_created),
        "alerts_total_active": total_active_alerts,
        "anomalous_telemetry_count": total_anomalous_points,
        "error_log_count": total_error_logs,
        "incidents_created": len(incidents_created),
        "services_evaluated": len(services),
        "isolation_forest_used": iforest_used,
        "isolation_forest_note": iforest_note,
        "incident_ids": [i.id for i in incidents_created],
    }
