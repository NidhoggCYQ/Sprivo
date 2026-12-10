"""API Key 安全凭据存储。

安全红线：
- API Key 严禁写入 SQLite 数据库、日志、导出或代码仓库。
- 优先使用系统凭据管理器（Windows Credential Locker via keyring），
  在容器/无头环境自动降级为进程环境变量读取（SPRIVO_KEY_<PROFILE_ID>）及内存缓存。
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

SERVICE_NAME = "Sprivo-v2-API-Keys"
_memory_fallback: dict[str, str] = {}


def _keyring_available() -> bool:
    try:
        import keyring  # noqa: F401
        return True
    except Exception:
        return False


def store_api_key(secret_ref: str, api_key: str) -> str:
    """将 API Key 存入系统安全凭据库，返回存储方式标识。"""
    cleaned = api_key.strip()
    if not cleaned:
        delete_api_key(secret_ref)
        return "cleared"

    if _keyring_available():
        try:
            import keyring

            keyring.set_password(SERVICE_NAME, secret_ref, cleaned)
            _memory_fallback.pop(secret_ref, None)
            return "system_keyring"
        except Exception as exc:
            logger.warning("系统凭据存储不可用，退回进程内存存储: %s", exc)

    _memory_fallback[secret_ref] = cleaned
    return "memory_session"


def get_api_key(secret_ref: str, provider_type: str = "") -> str | None:
    """按优先级读取 API Key：系统凭据库 -> 进程内存 -> 环境变量。"""
    if _keyring_available():
        try:
            import keyring

            val = keyring.get_password(SERVICE_NAME, secret_ref)
            if val:
                return val.strip()
        except Exception:
            pass

    if secret_ref in _memory_fallback:
        return _memory_fallback[secret_ref]

    # 支持环境变量快速注入（方便 Docker 部署与 CI 评测）
    env_candidates = [
        f"SPRIVO_KEY_{secret_ref.upper().replace('-', '_')}",
    ]
    provider_env_map = {
        "deepseek": "DEEPSEEK_API_KEY",
        "qwen": "DASHSCOPE_API_KEY",
        "doubao": "ARK_API_KEY",
        "siliconflow": "SILICONFLOW_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "openai_compat": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
    }
    if provider_type in provider_env_map:
        env_candidates.append(provider_env_map[provider_type])

    for env_name in env_candidates:
        val = os.environ.get(env_name)
        if val and val.strip():
            return val.strip()
    return None


def delete_api_key(secret_ref: str) -> None:
    """安全清除已保存的 API Key。"""
    _memory_fallback.pop(secret_ref, None)
    if _keyring_available():
        try:
            import keyring

            keyring.delete_password(SERVICE_NAME, secret_ref)
        except Exception:
            pass


def mask_api_key(api_key: str | None) -> str | None:
    """仅向前端返回脱敏掩码，绝不暴露明文。"""
    if not api_key:
        return None
    if len(api_key) <= 8:
        return "****"
    return f"{api_key[:4]}••••{api_key[-4:]}"
