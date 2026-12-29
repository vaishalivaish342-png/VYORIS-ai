import json
from dataclasses import dataclass
from typing import Any, Optional

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decrypt_secret
from app.models.audit import TenantConfig


@dataclass
class LLMConfig:
    provider: str
    base_url: str
    api_key: str
    model: str
    timeout_seconds: int

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.model)


def resolve_llm_config(db: Session, tenant_id: str) -> LLMConfig:
    settings = get_settings()
    cfg = db.query(TenantConfig).filter(TenantConfig.tenant_id == tenant_id).first()

    if cfg and cfg.llm_base_url and cfg.llm_model:
        api_key = decrypt_secret(cfg.llm_api_key_encrypted or "") or settings.llm_api_key
        return LLMConfig(
            provider=cfg.llm_provider or "openai_compatible",
            base_url=cfg.llm_base_url.rstrip("/"),
            api_key=api_key,
            model=cfg.llm_model,
            timeout_seconds=cfg.llm_timeout_seconds or 45,
        )

    return LLMConfig(
        provider=settings.llm_provider or "",
        base_url=(settings.llm_base_url or "").rstrip("/"),
        api_key=settings.llm_api_key or "",
        model=settings.llm_model or "",
        timeout_seconds=settings.llm_timeout_seconds or 45,
    )


def call_llm_json(
    config: LLMConfig,
    system_prompt: str,
    user_prompt: str,
) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """Call a configured OpenAI-compatible chat completions endpoint (Qwen/vLLM/Ollama/OpenAI).

    Returns (parsed_json_or_none, error_message_or_none).
    Never fabricates or substitutes mock LLM output.
    """
    if not config.is_configured:
        return None, "No external LLM provider is configured. Configure LLM Base URL and Model in Settings or .env."

    url = config.base_url
    if not url.endswith("/chat/completions"):
        if url.endswith("/v1"):
            url = f"{url}/chat/completions"
        else:
            url = f"{url}/v1/chat/completions"

    headers = {"Content-Type": "application/json"}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"

    payload = {
        "model": config.model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    try:
        with httpx.Client(timeout=config.timeout_seconds) as client:
            resp = client.post(url, headers=headers, json=payload)
        if resp.status_code >= 400:
            return None, f"LLM provider returned HTTP {resp.status_code}: {resp.text[:300]}"
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        # Strip optional markdown code fences
        cleaned = content.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 2 and lines[-1].strip() == "```":
                cleaned = "\n".join(lines[1:-1]).strip()
                if cleaned.startswith("json"):
                    cleaned = cleaned[4:].strip()
        return json.loads(cleaned), None
    except json.JSONDecodeError as exc:
        return None, f"LLM returned non-JSON structured output: {exc}"
    except Exception as exc:
        return None, f"LLM provider unavailable: {exc}"


def check_llm_connectivity(config: LLMConfig) -> dict[str, Any]:
    if not config.is_configured:
        return {
            "status": "not_configured",
            "provider": config.provider or None,
            "model": config.model or None,
            "detail": "Configure LLM_BASE_URL and LLM_MODEL to enable generative agent synthesis.",
        }
    models_url = config.base_url
    if models_url.endswith("/chat/completions"):
        models_url = models_url[: -len("/chat/completions")] + "/models"
    elif models_url.endswith("/v1"):
        models_url = f"{models_url}/models"
    else:
        models_url = f"{models_url}/v1/models"

    headers = {}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"
    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(models_url, headers=headers)
        if resp.status_code < 400:
            return {
                "status": "available",
                "provider": config.provider or "openai_compatible",
                "model": config.model,
                "detail": "Endpoint responded successfully.",
            }
        return {
            "status": "error",
            "provider": config.provider or "openai_compatible",
            "model": config.model,
            "detail": f"Endpoint returned HTTP {resp.status_code}.",
        }
    except Exception as exc:
        return {
            "status": "unavailable",
            "provider": config.provider or "openai_compatible",
            "model": config.model,
            "detail": str(exc),
        }
