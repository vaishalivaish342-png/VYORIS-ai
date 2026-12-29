"""Controlled initial administrator bootstrap CLI.

Usage:
    python -m app.services.cli_setup --email admin@org.com --password 'StrongPassword!1' --name 'Admin' --tenant 'My Org'
"""

import argparse
import re

from sqlalchemy.orm import Session

from app.core.database import SessionLocal, engine
from app.core.security import hash_password, validate_password_strength
from app.models import Base
from app.models.audit import TenantConfig
from app.models.auth import Tenant, User
from app.services.audit_service import record_audit_event


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "default-workspace"


def bootstrap_admin(
    db: Session,
    email: str,
    password: str,
    full_name: str = "Platform Administrator",
    tenant_name: str = "Default Workspace",
) -> tuple[User, bool]:
    email_clean = email.strip().lower()
    existing = db.query(User).filter(User.email == email_clean).first()
    if existing:
        return existing, False

    pw_err = validate_password_strength(password)
    if pw_err:
        raise ValueError(pw_err)

    slug = _slugify(tenant_name)
    tenant = db.query(Tenant).filter(Tenant.slug == slug).first()
    if not tenant:
        tenant = Tenant(name=tenant_name.strip(), slug=slug, is_active=True)
        db.add(tenant)
        db.flush()
        db.add(TenantConfig(tenant_id=tenant.id, execution_allowed=False))
        db.flush()

    user = User(
        tenant_id=tenant.id,
        email=email_clean,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        role="admin",
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.flush()
    record_audit_event(
        db, tenant.id, "admin_bootstrapped", "user",
        f"Controlled initial administrator account created for {email_clean}.",
        resource_id=user.id, actor=user,
    )
    db.commit()
    db.refresh(user)
    return user, True


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap initial EvidenceGraph AI administrator account.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--name", default="Platform Administrator")
    parser.add_argument("--tenant", default="Default Workspace")
    args = parser.parse_args()

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        user, created = bootstrap_admin(db, args.email, args.password, args.name, args.tenant)
        status = "Created" if created else "Already exists"
        print(f"{status}: {user.email} (role={user.role}, tenant_id={user.tenant_id})")
    finally:
        db.close()


if __name__ == "__main__":
    main()
