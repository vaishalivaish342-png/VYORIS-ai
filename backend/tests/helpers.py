"""Shared isolated test helper functions (never imported from conftest to avoid duplicate module loading)."""

from fastapi.testclient import TestClient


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
