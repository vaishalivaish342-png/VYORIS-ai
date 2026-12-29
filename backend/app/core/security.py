import base64
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import bcrypt
import pyotp
from cryptography.fernet import Fernet, InvalidToken
from jose import JWTError, jwt

from app.core.config import get_settings

# Ephemeral runtime key file fallback ONLY if JWT_SECRET_KEY / ENCRYPTION_KEY not set in dev.
# Persisted under ./data/.runtime_secrets so restarts keep tokens valid in standalone dev.
_RUNTIME_SECRET_FILE = Path("./data/.runtime_secrets")


def _load_or_create_runtime_key(name: str, is_fernet: bool = False) -> str:
    _RUNTIME_SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    values: dict[str, str] = {}
    if _RUNTIME_SECRET_FILE.exists():
        for line in _RUNTIME_SECRET_FILE.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip()
    if name in values and values[name]:
        return values[name]
    new_val = Fernet.generate_key().decode() if is_fernet else secrets.token_urlsafe(48)
    values[name] = new_val
    _RUNTIME_SECRET_FILE.write_text(
        "\n".join(f"{k}={v}" for k, v in values.items()) + "\n", encoding="utf-8"
    )
    return new_val


def get_jwt_secret() -> str:
    settings = get_settings()
    if settings.jwt_secret_key and not settings.jwt_secret_key.startswith("CHANGE_ME"):
        return settings.jwt_secret_key
    return _load_or_create_runtime_key("JWT_SECRET_KEY", is_fernet=False)


def _get_fernet() -> Fernet:
    settings = get_settings()
    key = settings.encryption_key
    if not key or key.startswith("CHANGE_ME"):
        key = _load_or_create_runtime_key("ENCRYPTION_KEY", is_fernet=True)
    try:
        return Fernet(key.encode("utf-8"))
    except Exception:
        derived = base64.urlsafe_b64encode(hashlib.sha256(key.encode("utf-8")).digest())
        return Fernet(derived)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ""


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 6:
        return "******"
    return f"{value[:2]}****{value[-4:]}"


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def validate_password_strength(password: str) -> Optional[str]:
    if len(password) < 10:
        return "Password must be at least 10 characters long."
    if not re.search(r"[A-Z]", password):
        return "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return "Password must include at least one lowercase letter."
    if not re.search(r"\d", password):
        return "Password must include at least one digit."
    if not re.search(r"[^A-Za-z0-9]", password):
        return "Password must include at least one special character."
    return None


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    subject: str,
    tenant_id: str,
    role: str,
    expires_delta: Optional[timedelta] = None,
) -> tuple[str, datetime]:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "tid": tenant_id,
        "role": role,
        "type": "access",
        "jti": secrets.token_hex(16),
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    token = jwt.encode(payload, get_jwt_secret(), algorithm=settings.jwt_algorithm)
    return token, expire


def create_refresh_token(subject: str, tenant_id: str, role: str) -> tuple[str, datetime]:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days)
    payload: dict[str, Any] = {
        "sub": subject,
        "tid": tenant_id,
        "role": role,
        "type": "refresh",
        "jti": secrets.token_hex(16),
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    token = jwt.encode(payload, get_jwt_secret(), algorithm=settings.jwt_algorithm)
    return token, expire


def decode_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(token, get_jwt_secret(), algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        raise ValueError(f"Invalid or expired token: {exc}") from exc


# Optional TOTP Multi-Factor Authentication
def generate_mfa_secret() -> str:
    return pyotp.random_base32()


def get_mfa_provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="VYORIS")


def verify_mfa_code(secret: str, code: str) -> bool:
    if not secret or not code:
        return False
    return pyotp.TOTP(secret).verify(code.strip(), valid_window=1)


# PII / Sensitive data masking for ingestion and logs
_PII_PATTERNS = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[EMAIL_REDACTED]"),
    (re.compile(r"(?i)(password|passwd|pwd|secret|api[_-]?key|token|authorization)\s*[:=]\s*([^\s,;'\"]+)"), r"\1=[SECRET_REDACTED]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*\b"), "Bearer [TOKEN_REDACTED]"),
    (re.compile(r"\b(?:4[0-9]{12}(?:[0-9]{3})?|5[1-5][0-9]{14}|3[47][0-9]{13})\b"), "[CARD_REDACTED]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN_REDACTED]"),
]


def mask_sensitive_text(text: str) -> tuple[str, int]:
    """Redact common PII and secrets from log/incident text before storage or LLM calls."""
    if not text:
        return text, 0
    count = 0
    result = text
    for pattern, repl in _PII_PATTERNS:
        result, n = pattern.subn(repl, result)
        count += n
    return result, count


# Prompt injection defense for untrusted log/telemetry text passed to LLMs
_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    re.compile(r"(?i)system\s*prompt"),
    re.compile(r"(?i)you\s+are\s+now\s+"),
    re.compile(r"(?i)execute\s+(shell|command|rm\s+-rf|drop\s+table|restart)"),
    re.compile(r"(?i)override\s+execution_allowed"),
    re.compile(r"(?i)disregard\s+(safety|security|read[- ]only)"),
]


def sanitize_for_llm(text: str, max_chars: int = 2000) -> tuple[str, bool]:
    """Mask secrets and flag potential prompt-injection strings inside untrusted data."""
    masked, _ = mask_sensitive_text(text[:max_chars])
    flagged = any(p.search(masked) for p in _INJECTION_PATTERNS)
    if flagged:
        masked = "[UNTRUSTED_CONTENT_FLAGGED_PROMPT_INJECTION] " + masked
    return masked, flagged
