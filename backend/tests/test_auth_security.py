"""Isolated tests for authentication, RBAC, MFA, brute-force lockout, password reset, and tenant isolation."""

import pyotp

from tests.helpers import register_and_login


def test_unauthenticated_access_blocked(client):
    assert client.get("/api/v1/overview").status_code == 401
    assert client.get("/api/v1/incidents").status_code == 401
    assert client.get("/api/v1/ml/registry").status_code == 401


def test_register_login_me_logout_flow(client):
    headers, user = register_and_login(client, "alice@test.example", "Alpha Ops")
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "alice@test.example"

    # Empty dashboard returns zero mock data
    ov = client.get("/api/v1/overview", headers=headers)
    assert ov.status_code == 200
    assert ov.json()["has_data"] is False
    assert ov.json()["kpis"]["total_incidents"] == 0
    assert ov.json()["execution_allowed"] is False

    # Logout revokes session
    out = client.post("/api/v1/auth/logout", headers=headers)
    assert out.status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_brute_force_lockout(client):
    register_and_login(client, "lock@test.example", "Lock WS")
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"email": "lock@test.example", "password": "WrongPassword!9"})
        assert r.status_code == 401
    locked = client.post("/api/v1/auth/login", json={"email": "lock@test.example", "password": "StrongPass!23"})
    assert locked.status_code == 429


def test_password_reset_and_mfa_flow(client):
    headers, _ = register_and_login(client, "mfa@test.example", "MFA WS")
    fp = client.post("/api/v1/auth/forgot-password", json={"email": "mfa@test.example"})
    assert fp.status_code == 200
    token = fp.json().get("dev_reset_token")
    assert token

    rp = client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "NewStrongPass!99"})
    assert rp.status_code == 200

    # Setup & enable TOTP MFA
    login_r = client.post("/api/v1/auth/login", json={"email": "mfa@test.example", "password": "NewStrongPass!99"})
    assert login_r.status_code == 200
    new_headers = {"Authorization": f"Bearer {login_r.json()['access_token']}"}
    mfa_setup = client.post("/api/v1/auth/mfa/setup", headers=new_headers)
    secret = mfa_setup.json()["secret"]
    code = pyotp.TOTP(secret).now()
    assert client.post("/api/v1/auth/mfa/verify", headers=new_headers, json={"code": code}).status_code == 200

    # Login without MFA fails with MFA_REQUIRED
    no_mfa = client.post("/api/v1/auth/login", json={"email": "mfa@test.example", "password": "NewStrongPass!99"})
    assert no_mfa.status_code == 401
    assert no_mfa.json()["detail"] == "MFA_REQUIRED"

    # Login with valid MFA succeeds
    with_mfa = client.post(
        "/api/v1/auth/login",
        json={"email": "mfa@test.example", "password": "NewStrongPass!99", "mfa_code": pyotp.TOTP(secret).now()},
    )
    assert with_mfa.status_code == 200


def test_tenant_isolation_and_rbac(client):
    h1, _ = register_and_login(client, "t1@test.example", "Tenant One")
    h2, _ = register_and_login(client, "t2@test.example", "Tenant Two")

    # Tenant 1 creates an incident
    inc = client.post(
        "/api/v1/incidents",
        headers=h1,
        json={"title": "Tenant 1 Private Incident", "description": "Database timeout on private svc", "severity": "high", "affected_services": ["private-svc"]},
    )
    assert inc.status_code == 201
    inc_id = inc.json()["id"]

    # Tenant 2 cannot see Tenant 1's incident
    assert client.get(f"/api/v1/incidents/{inc_id}", headers=h2).status_code == 404
    assert client.get("/api/v1/incidents", headers=h2).json()["total"] == 0

    # Tenant 1 admin provisions a viewer account; viewer cannot submit incidents
    prov = client.post(
        "/api/v1/auth/users",
        headers=h1,
        json={"email": "viewer@test.example", "full_name": "Viewer", "password": "ViewerPass!23", "role": "viewer"},
    )
    assert prov.status_code == 201
    v_login = client.post("/api/v1/auth/login", json={"email": "viewer@test.example", "password": "ViewerPass!23"})
    v_headers = {"Authorization": f"Bearer {v_login.json()['access_token']}"}
    assert client.post("/api/v1/incidents", headers=v_headers, json={"title": "Nope", "description": "Blocked by RBAC", "severity": "low"}).status_code == 403
