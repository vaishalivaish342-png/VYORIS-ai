"""Genuine ML Training Center service using scikit-learn.

Four supported model workflows:
1. isolation_forest — anomaly detection
2. random_forest_classifier — incident classification
3. tfidf_logistic_regression — text/log classification
4. random_forest_regressor — risk / numeric prediction (only if valid numeric target exists)

Zero fabricated datasets or metrics. Models without valid data are never trained.
"""

import io
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest, RandomForestClassifier, RandomForestRegressor
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.auth import User
from app.models.base import new_id, utcnow
from app.models.ml import MLDataset, MLEvaluation, MLModel
from app.services.audit_service import record_audit_event

SUPPORTED_MODELS = {
    "isolation_forest": {
        "display_name": "Isolation Forest",
        "purpose": "Unsupervised anomaly detection on numeric telemetry/features",
        "task_type": "anomaly",
        "requires_target": False,
    },
    "random_forest_classifier": {
        "display_name": "Random Forest Classifier",
        "purpose": "Supervised incident classification from tabular features",
        "task_type": "classification",
        "requires_target": True,
    },
    "tfidf_logistic_regression": {
        "display_name": "TF-IDF + Logistic Regression",
        "purpose": "Supervised text/log classification",
        "task_type": "classification",
        "requires_target": True,
    },
    "random_forest_regressor": {
        "display_name": "Random Forest Regressor",
        "purpose": "Risk or numeric target prediction (requires valid numeric target column)",
        "task_type": "regression",
        "requires_target": True,
    },
}


def _load_dataframe(path: str, file_type: str) -> pd.DataFrame:
    if file_type == "csv":
        return pd.read_csv(path)
    if file_type in {"xlsx", "xls"}:
        return pd.read_excel(path)
    raise ValueError(f"Unsupported ML dataset format '{file_type}'. Allowed: CSV, XLSX.")


def upload_ml_dataset(
    db: Session,
    tenant_id: str,
    user: User,
    filename: str,
    content: bytes,
    dataset_name: Optional[str] = None,
) -> MLDataset:
    ext = Path(filename).suffix.lower()
    if ext not in {".csv", ".xlsx", ".xls"}:
        raise ValueError("ML datasets must be CSV or XLSX files.")
    if not content:
        raise ValueError("Uploaded dataset file is empty.")

    settings = get_settings()
    if ext == ".csv":
        df = pd.read_csv(io.BytesIO(content))
        file_type = "csv"
    else:
        df = pd.read_excel(io.BytesIO(content))
        file_type = "xlsx"

    if df.empty or len(df.columns) == 0:
        raise ValueError("Dataset contains zero rows or columns.")

    ds_dir = Path(settings.upload_dir) / tenant_id / "ml_datasets"
    ds_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name
    stored_path = ds_dir / f"{new_id()}_{safe_name}"
    stored_path.write_bytes(content)

    cols_schema = []
    missing_values = {}
    numeric_cols = []
    text_cols = []
    for col in df.columns:
        dtype_str = str(df[col].dtype)
        miss = int(df[col].isna().sum())
        missing_values[str(col)] = miss
        nunique = int(df[col].nunique(dropna=True))
        is_num = bool(pd.api.types.is_numeric_dtype(df[col]))
        if is_num:
            numeric_cols.append(str(col))
        else:
            text_cols.append(str(col))
        cols_schema.append(
            {
                "name": str(col),
                "dtype": dtype_str,
                "is_numeric": is_num,
                "missing_count": miss,
                "unique_count": nunique,
            }
        )

    profile = {
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "numeric_columns": numeric_cols,
        "categorical_or_text_columns": text_cols,
        "duplicate_rows": int(df.duplicated().sum()),
        "total_missing_cells": int(df.isna().sum().sum()),
        "sample_rows": df.head(5).where(pd.notnull(df), None).to_dict(orient="records"),
    }

    ds = MLDataset(
        tenant_id=tenant_id,
        name=(dataset_name or Path(safe_name).stem)[:180],
        filename=safe_name,
        stored_path=str(stored_path),
        file_type=file_type,
        row_count=int(len(df)),
        column_count=int(len(df.columns)),
        columns_schema=cols_schema,
        profile_summary=profile,
        missing_values=missing_values,
        validation_status="valid" if len(df) >= 10 else "partial",
        uploaded_by=user.id,
    )
    db.add(ds)
    db.flush()
    record_audit_event(
        db, tenant_id, "ml_dataset_uploaded", "ml_dataset",
        f"Uploaded ML dataset '{ds.name}' ({ds.row_count} rows, {ds.column_count} cols).",
        resource_id=ds.id, actor=user,
    )
    db.commit()
    db.refresh(ds)
    return ds


def train_model(
    db: Session,
    tenant_id: str,
    user: User,
    dataset: MLDataset,
    model_key: str,
    feature_columns: list[str],
    target_column: Optional[str] = None,
    text_column: Optional[str] = None,
    test_size: float = 0.2,
    random_state: int = 42,
    hyperparameters: Optional[dict[str, Any]] = None,
) -> MLModel:
    if model_key not in SUPPORTED_MODELS:
        raise ValueError(f"Unsupported model key '{model_key}'.")
    meta = SUPPORTED_MODELS[model_key]
    hp = hyperparameters or {}
    df = _load_dataframe(dataset.stored_path, dataset.file_type)
    if len(df) < 10:
        raise ValueError("Dataset must contain at least 10 rows to train and evaluate safely.")

    test_size = max(0.1, min(0.4, float(test_size)))

    prev_version = (
        db.query(MLModel)
        .filter(MLModel.tenant_id == tenant_id, MLModel.model_key == model_key)
        .count()
    )
    model_rec = MLModel(
        tenant_id=tenant_id,
        dataset_id=dataset.id,
        model_key=model_key,
        display_name=meta["display_name"],
        version=prev_version + 1,
        status="training",
        is_active=False,
        target_column=target_column,
        text_column=text_column,
        feature_columns=feature_columns,
        hyperparameters=hp,
        trained_by=user.id,
    )
    db.add(model_rec)
    db.flush()

    settings = get_settings()
    model_dir = Path(settings.model_artifact_dir) / tenant_id
    model_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = model_dir / f"{model_key}_v{model_rec.version}_{model_rec.id[:8]}.joblib"

    try:
        if model_key == "isolation_forest":
            num_cols = [c for c in feature_columns if c in df.columns and pd.api.types.is_numeric_dtype(df[c])]
            if not num_cols:
                raise ValueError("Isolation Forest requires at least one numeric feature column.")
            X_raw = df[num_cols].copy()
            # Split BEFORE fitting imputer & scaler to prevent data leakage
            X_train, X_test = train_test_split(X_raw, test_size=test_size, random_state=random_state)
            imputer = SimpleImputer(strategy="median")
            scaler = StandardScaler()
            X_train_imp = scaler.fit_transform(imputer.fit_transform(X_train))
            X_test_imp = scaler.transform(imputer.transform(X_test))

            contamination = float(hp.get("contamination", 0.05))
            contamination = max(0.01, min(0.45, contamination))
            n_est = int(hp.get("n_estimators", 150))
            iso = IsolationForest(n_estimators=n_est, contamination=contamination, random_state=random_state)
            iso.fit(X_train_imp)
            test_preds = iso.predict(X_test_imp)
            test_scores = -iso.decision_function(X_test_imp)
            anomaly_count = int((test_preds == -1).sum())
            normal_count = int((test_preds == 1).sum())

            metrics = {
                "contamination_setting": contamination,
                "test_anomaly_rate": round(anomaly_count / max(len(test_preds), 1), 4),
                "mean_anomaly_score": round(float(np.mean(test_scores)), 4),
                "std_anomaly_score": round(float(np.std(test_scores)), 4),
                "min_anomaly_score": round(float(np.min(test_scores)), 4),
                "max_anomaly_score": round(float(np.max(test_scores)), 4),
                "note": "Unsupervised model — accuracy/precision/recall require ground-truth labels.",
            }
            if target_column and target_column in df.columns:
                y_eval = df.loc[X_test.index, target_column]
                if y_eval.dropna().nunique() == 2:
                    y_bin = y_eval.fillna(0).astype(int).values
                    y_pred_bin = (test_preds == -1).astype(int)
                    metrics["precision"] = round(float(precision_score(y_bin, y_pred_bin, zero_division=0)), 4)
                    metrics["recall"] = round(float(recall_score(y_bin, y_pred_bin, zero_division=0)), 4)
                    metrics["f1_score"] = round(float(f1_score(y_bin, y_pred_bin, zero_division=0)), 4)
                    metrics["accuracy"] = round(float(accuracy_score(y_bin, y_pred_bin)), 4)

            joblib.dump(
                {"model": iso, "imputer": imputer, "scaler": scaler, "feature_columns": num_cols, "model_key": model_key},
                artifact_path,
            )
            model_rec.feature_columns = num_cols
            model_rec.preprocessing_info = {"imputer": "median", "scaler": "StandardScaler", "leakage_safe_split": True}
            model_rec.train_rows = len(X_train)
            model_rec.test_rows = len(X_test)
            eval_rec = MLEvaluation(
                tenant_id=tenant_id,
                model_id=model_rec.id,
                task_type="anomaly",
                metrics=metrics,
                prediction_distribution={"normal": normal_count, "anomaly": anomaly_count},
            )

        elif model_key == "random_forest_classifier":
            if not target_column or target_column not in df.columns:
                raise ValueError("Random Forest Classifier requires a valid target column.")
            clean_feats = [c for c in feature_columns if c in df.columns and c != target_column]
            if not clean_feats:
                raise ValueError("Select at least one feature column distinct from the target column.")
            work_df = df.dropna(subset=[target_column]).copy()
            y = work_df[target_column].astype(str)
            if y.nunique() < 2:
                raise ValueError("Target column must contain at least 2 distinct classes.")
            X = work_df[clean_feats]
            stratify = y if y.value_counts().min() >= 2 else None
            X_train, X_test, y_train, y_test = train_test_split(
                X, y, test_size=test_size, random_state=random_state, stratify=stratify
            )
            num_cols = [c for c in clean_feats if pd.api.types.is_numeric_dtype(X_train[c])]
            cat_cols = [c for c in clean_feats if c not in num_cols]
            transformers = []
            if num_cols:
                transformers.append(("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), num_cols))
            if cat_cols:
                transformers.append(("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore"))]), cat_cols))
            pre = ColumnTransformer(transformers=transformers)
            clf = RandomForestClassifier(
                n_estimators=int(hp.get("n_estimators", 150)),
                max_depth=int(hp["max_depth"]) if hp.get("max_depth") else None,
                random_state=random_state,
            )
            pipe = Pipeline([("pre", pre), ("clf", clf)])
            pipe.fit(X_train, y_train)
            y_pred = pipe.predict(X_test)
            labels = sorted(y.unique().tolist())
            cm = confusion_matrix(y_test, y_pred, labels=labels).tolist()
            feat_names = list(pipe.named_steps["pre"].get_feature_names_out())
            importances = sorted(
                [{"feature": str(fn), "importance": round(float(im), 4)} for fn, im in zip(feat_names, pipe.named_steps["clf"].feature_importances_)],
                key=lambda x: x["importance"],
                reverse=True,
            )[:15]
            metrics = {
                "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
                "precision": round(float(precision_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
                "recall": round(float(recall_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
                "f1_score": round(float(f1_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
            }
            joblib.dump({"pipeline": pipe, "feature_columns": clean_feats, "model_key": model_key}, artifact_path)
            model_rec.feature_columns = clean_feats
            model_rec.preprocessing_info = {"numeric_cols": num_cols, "categorical_cols": cat_cols, "leakage_safe_split": True, "stratified": stratify is not None}
            model_rec.train_rows = len(X_train)
            model_rec.test_rows = len(X_test)
            eval_rec = MLEvaluation(
                tenant_id=tenant_id,
                model_id=model_rec.id,
                task_type="classification",
                metrics=metrics,
                confusion_matrix={"labels": labels, "matrix": cm},
                feature_importance=importances,
                class_distribution={str(k): int(v) for k, v in y.value_counts().to_dict().items()},
                prediction_distribution={str(k): int(v) for k, v in pd.Series(y_pred).value_counts().to_dict().items()},
            )

        elif model_key == "tfidf_logistic_regression":
            if not text_column or text_column not in df.columns:
                raise ValueError("TF-IDF + Logistic Regression requires a valid text column.")
            if not target_column or target_column not in df.columns or target_column == text_column:
                raise ValueError("TF-IDF + Logistic Regression requires a distinct target label column.")
            work_df = df.dropna(subset=[text_column, target_column]).copy()
            X = work_df[text_column].astype(str)
            y = work_df[target_column].astype(str)
            if y.nunique() < 2:
                raise ValueError("Target column must contain at least 2 distinct classes.")
            stratify = y if y.value_counts().min() >= 2 else None
            X_train, X_test, y_train, y_test = train_test_split(
                X, y, test_size=test_size, random_state=random_state, stratify=stratify
            )
            pipe = Pipeline(
                [
                    ("tfidf", TfidfVectorizer(max_features=int(hp.get("max_features", 3000)), ngram_range=(1, 2))),
                    ("lr", LogisticRegression(max_iter=1000, C=float(hp.get("C", 1.0)))),
                ]
            )
            pipe.fit(X_train, y_train)
            y_pred = pipe.predict(X_test)
            labels = sorted(y.unique().tolist())
            cm = confusion_matrix(y_test, y_pred, labels=labels).tolist()
            # Top TF-IDF feature weights
            feature_names = pipe.named_steps["tfidf"].get_feature_names_out()
            coefs = np.abs(pipe.named_steps["lr"].coef_)
            mean_coef = coefs.mean(axis=0) if coefs.ndim > 1 else coefs
            top_idx = np.argsort(mean_coef)[::-1][:15]
            importances = [{"feature": str(feature_names[i]), "importance": round(float(mean_coef[i]), 4)} for i in top_idx]
            metrics = {
                "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
                "precision": round(float(precision_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
                "recall": round(float(recall_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
                "f1_score": round(float(f1_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
            }
            joblib.dump({"pipeline": pipe, "text_column": text_column, "model_key": model_key}, artifact_path)
            model_rec.feature_columns = [text_column]
            model_rec.preprocessing_info = {"vectorizer": "TfidfVectorizer(1,2)", "leakage_safe_split": True, "stratified": stratify is not None}
            model_rec.train_rows = len(X_train)
            model_rec.test_rows = len(X_test)
            eval_rec = MLEvaluation(
                tenant_id=tenant_id,
                model_id=model_rec.id,
                task_type="classification",
                metrics=metrics,
                confusion_matrix={"labels": labels, "matrix": cm},
                feature_importance=importances,
                class_distribution={str(k): int(v) for k, v in y.value_counts().to_dict().items()},
                prediction_distribution={str(k): int(v) for k, v in pd.Series(y_pred).value_counts().to_dict().items()},
            )

        elif model_key == "random_forest_regressor":
            if not target_column or target_column not in df.columns:
                raise ValueError("BLOCKED: Random Forest Regressor requires a valid numeric target column.")
            if not pd.api.types.is_numeric_dtype(df[target_column]):
                raise ValueError(f"BLOCKED: Target column '{target_column}' is not numeric.")
            clean_feats = [c for c in feature_columns if c in df.columns and c != target_column]
            if not clean_feats:
                raise ValueError("Select at least one feature column distinct from the numeric target.")
            work_df = df.dropna(subset=[target_column]).copy()
            X = work_df[clean_feats]
            y = work_df[target_column].astype(float)
            X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=test_size, random_state=random_state)
            num_cols = [c for c in clean_feats if pd.api.types.is_numeric_dtype(X_train[c])]
            cat_cols = [c for c in clean_feats if c not in num_cols]
            transformers = []
            if num_cols:
                transformers.append(("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), num_cols))
            if cat_cols:
                transformers.append(("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore"))]), cat_cols))
            pipe = Pipeline(
                [
                    ("pre", ColumnTransformer(transformers=transformers)),
                    ("reg", RandomForestRegressor(n_estimators=int(hp.get("n_estimators", 150)), random_state=random_state)),
                ]
            )
            pipe.fit(X_train, y_train)
            y_pred = pipe.predict(X_test)
            rmse = float(np.sqrt(mean_squared_error(y_test, y_pred)))
            metrics = {
                "mae": round(float(mean_absolute_error(y_test, y_pred)), 4),
                "rmse": round(rmse, 4),
                "r2": round(float(r2_score(y_test, y_pred)), 4) if len(y_test) >= 2 else None,
            }
            feat_names = list(pipe.named_steps["pre"].get_feature_names_out())
            importances = sorted(
                [{"feature": str(fn), "importance": round(float(im), 4)} for fn, im in zip(feat_names, pipe.named_steps["reg"].feature_importances_)],
                key=lambda x: x["importance"],
                reverse=True,
            )[:15]
            joblib.dump({"pipeline": pipe, "feature_columns": clean_feats, "model_key": model_key}, artifact_path)
            model_rec.feature_columns = clean_feats
            model_rec.preprocessing_info = {"numeric_cols": num_cols, "categorical_cols": cat_cols, "leakage_safe_split": True}
            model_rec.train_rows = len(X_train)
            model_rec.test_rows = len(X_test)
            eval_rec = MLEvaluation(
                tenant_id=tenant_id,
                model_id=model_rec.id,
                task_type="regression",
                metrics=metrics,
                feature_importance=importances,
                prediction_distribution={
                    "min": round(float(np.min(y_pred)), 4),
                    "mean": round(float(np.mean(y_pred)), 4),
                    "max": round(float(np.max(y_pred)), 4),
                },
            )
        else:
            raise ValueError(f"Unsupported model key: {model_key}")

        # Mark prior versions inactive, activate newly trained version
        db.query(MLModel).filter(
            MLModel.tenant_id == tenant_id,
            MLModel.model_key == model_key,
            MLModel.id != model_rec.id,
        ).update({"is_active": False})

        model_rec.status = "trained"
        model_rec.is_active = True
        model_rec.artifact_path = str(artifact_path)
        model_rec.trained_at = utcnow()
        db.add(eval_rec)
        record_audit_event(
            db, tenant_id, "ml_model_trained", "ml_model",
            f"Trained {model_rec.display_name} v{model_rec.version} on dataset '{dataset.name}'.",
            resource_id=model_rec.id, actor=user,
            details={"model_key": model_key, "metrics": eval_rec.metrics},
        )
        db.commit()
        db.refresh(model_rec)
        return model_rec
    except Exception as exc:
        model_rec.status = "failed"
        model_rec.error_message = str(exc)
        db.commit()
        raise


def run_inference(db: Session, tenant_id: str, model_rec: MLModel, payload: dict[str, Any]) -> dict[str, Any]:
    if model_rec.tenant_id != tenant_id or model_rec.status != "trained" or not model_rec.artifact_path:
        raise ValueError("Model is not trained or artifact is unavailable.")
    bundle = joblib.load(model_rec.artifact_path)
    mk = model_rec.model_key

    if mk == "isolation_forest":
        cols = bundle["feature_columns"]
        row = [[float(payload[c]) for c in cols]]
        X = bundle["scaler"].transform(bundle["imputer"].transform(pd.DataFrame(row, columns=cols)))
        pred = int(bundle["model"].predict(X)[0])
        score = float(-bundle["model"].decision_function(X)[0])
        return {
            "prediction": "anomaly" if pred == -1 else "normal",
            "anomaly_score": round(score, 4),
            "note": "Supporting ML signal only — NOT a verified root cause.",
        }

    if mk == "tfidf_logistic_regression":
        txt_col = bundle["text_column"]
        text = str(payload.get(txt_col) or payload.get("text") or "")
        if not text:
            raise ValueError(f"Provide text input under key '{txt_col}' or 'text'.")
        pipe = bundle["pipeline"]
        pred = str(pipe.predict([text])[0])
        probs = None
        if hasattr(pipe, "predict_proba"):
            p = pipe.predict_proba([text])[0]
            probs = {str(cls): round(float(val), 4) for cls, val in zip(pipe.classes_, p)}
        return {
            "prediction": pred,
            "class_probabilities": probs,
            "note": "Supporting ML signal only — NOT a verified root cause.",
        }

    cols = bundle["feature_columns"]
    row_df = pd.DataFrame([{c: payload.get(c) for c in cols}])
    pipe = bundle["pipeline"]
    pred = pipe.predict(row_df)[0]
    result: dict[str, Any] = {
        "prediction": float(pred) if mk == "random_forest_regressor" else str(pred),
        "note": "Supporting ML signal only — NOT a verified root cause.",
    }
    if mk == "random_forest_classifier" and hasattr(pipe, "predict_proba"):
        p = pipe.predict_proba(row_df)[0]
        result["class_probabilities"] = {str(cls): round(float(val), 4) for cls, val in zip(pipe.classes_, p)}
    return result
