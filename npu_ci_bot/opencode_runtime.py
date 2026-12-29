"""OpenCode runtime configuration for the Volcano gateway.

The provider is configured from repository/environment secrets only:

* ``VOLC_API_KEY``  -> provider API key (never written to disk or logs)
* ``VOLC_BASE_URL`` -> OpenAI-compatible base URL (never written to disk or logs)
* ``--model 火山AI网关/dashscope/deepseek-v4.1-flash``

A temporary OpenCode config is generated that references ``{env:...}``
placeholders; OpenCode resolves them at runtime.  The user's local OpenCode
config (which may contain real keys) is never read or copied into this repo.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Mapping

DEFAULT_PROVIDER = "火山AI网关"
DEFAULT_MODEL_ID = "dashscope/deepseek-v4.1-flash"
DEFAULT_MODEL = f"{DEFAULT_PROVIDER}/{DEFAULT_MODEL_ID}"
VOLC_API_KEY_ENV = "VOLC_API_KEY"
VOLC_BASE_URL_ENV = "VOLC_BASE_URL"
SECRET_ENV_KEYS = (
    VOLC_API_KEY_ENV,
    VOLC_BASE_URL_ENV,
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "SGLANG_READ_TOKEN",
)


class OpenCodeConfigError(RuntimeError):
    pass


def _split_model(model: str) -> tuple[str, str]:
    """Split ``provider/model-id`` (model ids may contain additional slashes)."""
    if "/" not in model:
        raise OpenCodeConfigError(
            f"model must be provider/model-id, got {model!r}; expected {DEFAULT_MODEL!r}"
        )
    provider, model_id = model.split("/", 1)
    if not provider or not model_id:
        raise OpenCodeConfigError(f"invalid OpenCode model {model!r}")
    return provider, model_id


def build_opencode_config(model: str = DEFAULT_MODEL) -> dict:
    """Build an OpenCode config with env placeholders and no secret values."""
    provider, model_id = _split_model(model)
    return {
        "$schema": "https://opencode.ai/config.json",
        "provider": {
            provider: {
                "name": provider,
                "npm": "@ai-sdk/openai-compatible",
                "options": {
                    "baseURL": f"{{env:{VOLC_BASE_URL_ENV}}}",
                    "apiKey": f"{{env:{VOLC_API_KEY_ENV}}}",
                },
                "models": {
                    model_id: {
                        "name": "DeepSeek-V4.1-Flash" if model_id == DEFAULT_MODEL_ID else model_id,
                        "modalities": {"input": ["text"]},
                        # User explicitly does not want an artificial token/time cap for deep runs.
                        "limit": {"context": 262144, "output": 32768},
                    }
                },
            }
        },
    }


def write_opencode_config(path: str | Path, model: str = DEFAULT_MODEL) -> Path:
    """Write a placeholder-only OpenCode config (no API key/base URL literals)."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(build_opencode_config(model), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def require_volc_env(env: Mapping[str, str] | None = None) -> None:
    """Fail with names only (never values) when the gateway secrets are missing."""
    source = os.environ if env is None else env
    missing = [key for key in (VOLC_API_KEY_ENV, VOLC_BASE_URL_ENV) if not source.get(key)]
    if missing:
        raise OpenCodeConfigError(
            "missing OpenCode/Volcano environment: " + ", ".join(missing)
            + " (set them via repo/environment secrets; keys are never written to files or logs)"
        )


def redact_secrets(text: str, env: Mapping[str, str] | None = None) -> str:
    """Replace any configured secret/sensitive env values in captured output."""
    source = os.environ if env is None else env
    values = [str(source.get(key) or "") for key in SECRET_ENV_KEYS]
    for value in sorted({v for v in values if len(v) >= 4}, key=len, reverse=True):
        text = text.replace(value, "<redacted>")
    return text


def build_opencode_env(
    config_path: str | Path,
    *,
    base_env: Mapping[str, str] | None = None,
    gh_config_dir: str | Path | None = None,
    xdg_config_home: str | Path | None = None,
) -> dict[str, str]:
    """Build a minimal OpenCode env: no GitHub token, explicit config path.

    When ``xdg_config_home`` is provided, OpenCode's global config directory is
    isolated to an empty temp dir so the user's local config (which may contain
    real keys) cannot influence the run.  The generated placeholder config is the
    only provider source.
    """
    env = dict(os.environ if base_env is None else base_env)
    for key in ("GITHUB_TOKEN", "GH_TOKEN", "OPENCODE_CONFIG_CONTENT"):
        env.pop(key, None)
    if gh_config_dir is not None:
        env["GH_CONFIG_DIR"] = str(gh_config_dir)
    if xdg_config_home is not None:
        env["XDG_CONFIG_HOME"] = str(xdg_config_home)
    env["OPENCODE_CONFIG"] = str(config_path)
    return env
