"""Isolated tests for all 4 ML Training Center scikit-learn workflows."""

import io

from tests.helpers import register_and_login


def test_all_four_ml_workflows(client):
    headers, _ = register_and_login(client, "ml@test.example", "ML Lab")

    # Empty registry shows NOT TRAINED for all 4 workflows
    reg0 = client.get("/api/v1/ml/registry", headers=headers)
    assert reg0.status_code == 200
    assert all(c["workflow_status"] == "NOT TRAINED" for c in reg0.json()["catalog"])

    # Build isolated synthetic test CSV strictly inside pytest
    rows = ["metric_value,cpu_pct,error_count,risk_score,severity_label,log_text"]
    for i in range(40):
        is_hi = i % 2 == 0
        mv = 900 + i if is_hi else 100 + i
        cpu = 85 + (i % 10) if is_hi else 25 + (i % 10)
        err = 12 if is_hi else 1
        risk = 82.0 + (i % 5) if is_hi else 18.0 + (i % 5)
        lbl = "critical" if is_hi else "normal"
        txt = "database timeout connection pool exhausted error" if is_hi else "request completed successfully status ok"
        rows.append(f"{mv},{cpu},{err},{risk},{lbl},{txt}")
    csv_bytes = "\n".join(rows).encode("utf-8")

    up = client.post(
        "/api/v1/ml/datasets/upload",
        headers=headers,
        files={"file": ("train.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"dataset_name": "Isolated Test Dataset"},
    )
    assert up.status_code == 201, up.text
    ds_id = up.json()["id"]

    # 1. Isolation Forest
    m1 = client.post(
        "/api/v1/ml/train",
        headers=headers,
        json={"dataset_id": ds_id, "model_key": "isolation_forest", "feature_columns": ["metric_value", "cpu_pct"]},
    )
    assert m1.status_code == 201, m1.text
    assert m1.json()["status"] == "trained"
    pred1 = client.post(f"/api/v1/ml/models/{m1.json()['id']}/predict", headers=headers, json={"inputs": {"metric_value": 1500, "cpu_pct": 99}})
    assert pred1.status_code == 200
    assert pred1.json()["prediction"] in {"normal", "anomaly"}

    # 2. Random Forest Classifier
    m2 = client.post(
        "/api/v1/ml/train",
        headers=headers,
        json={
            "dataset_id": ds_id,
            "model_key": "random_forest_classifier",
            "feature_columns": ["metric_value", "cpu_pct", "error_count"],
            "target_column": "severity_label",
        },
    )
    assert m2.status_code == 201, m2.text
    assert m2.json()["latest_evaluation"]["metrics"]["accuracy"] >= 0.8

    # 3. TF-IDF + Logistic Regression
    m3 = client.post(
        "/api/v1/ml/train",
        headers=headers,
        json={
            "dataset_id": ds_id,
            "model_key": "tfidf_logistic_regression",
            "text_column": "log_text",
            "target_column": "severity_label",
        },
    )
    assert m3.status_code == 201, m3.text
    pred3 = client.post(f"/api/v1/ml/models/{m3.json()['id']}/predict", headers=headers, json={"inputs": {"log_text": "database timeout error"}})
    assert pred3.status_code == 200
    assert pred3.json()["prediction"] == "critical"

    # 4. Random Forest Regressor (numeric target)
    m4 = client.post(
        "/api/v1/ml/train",
        headers=headers,
        json={
            "dataset_id": ds_id,
            "model_key": "random_forest_regressor",
            "feature_columns": ["metric_value", "cpu_pct", "error_count"],
            "target_column": "risk_score",
        },
    )
    assert m4.status_code == 201, m4.text
    assert "mae" in m4.json()["latest_evaluation"]["metrics"]

    # Non-numeric target MUST be blocked for regressor
    blocked = client.post(
        "/api/v1/ml/train",
        headers=headers,
        json={
            "dataset_id": ds_id,
            "model_key": "random_forest_regressor",
            "feature_columns": ["metric_value"],
            "target_column": "severity_label",
        },
    )
    assert blocked.status_code == 400
    assert "BLOCKED" in blocked.json()["detail"]
