"""Isolated pytest configuration using a temporary test database and temp storage dirs.

Test fixtures NEVER enter production data stores.
"""

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_TMP_DIR = Path(tempfile.mkdtemp(prefix="eg_test_"))
_TEST_DB = _TMP_DIR / "test_evidencegraph.db"

os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TMP_DIR / "uploads")
os.environ["MODEL_ARTIFACT_DIR"] = str(_TMP_DIR / "models")
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-for-isolated-pytest-suite-123456"
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_MODEL"] = ""

from app.core.config import get_settings

get_settings.cache_clear()

from app.core.database import get_db
from app.main import app
from app.models import Base

test_engine = create_engine(os.environ["DATABASE_URL"], connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine, expire_on_commit=False)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = _override_get_db


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def register_and_login(client: TestClient, email: str, workspace: str, password: str = "StrongPass!23"):
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": f"Test User ({workspace})",
            "email": email,
            "password": password,
            "workspace_name": workspace,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return headers, data["user"]
