"""全局路径与应用配置模块。

默认自动将开发源码区 (`workbench-source`) 与应用数据区 (`workbench-data`) 物理隔离，
并支持通过环境变量覆盖以便 Docker 容器化部署。
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_project_root() -> Path:
    # workbench-source/backend/app/core/config.py -> 项目根目录
    return Path(__file__).resolve().parents[4]


def _default_source_root() -> Path:
    # workbench-source/
    return Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SPRIVO_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Sprivo"
    app_version: str = "2.0.0"
    host: str = "127.0.0.1"
    port: int = 8000
    frontend_url: str = "http://127.0.0.1:5173"
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:8000,http://localhost:8000"

    # 路径配置
    data_dir: Path | None = None
    skills_dir: Path | None = None
    brand_dir: Path | None = None

    # 上传与处理保护上限
    max_upload_mb: int = 512
    max_keyframes_for_vlm: int = 18
    request_timeout_sec: float = 90.0

    # 默认不自动灌入任何演示数据，保持新用户首次打开纯净留白（仅测试或显式开启时启用）
    seed_demo_on_startup: bool = False
    allow_demo_fallback: bool = False

    @property
    def resolved_data_dir(self) -> Path:
        base = self.data_dir or (_default_project_root() / "workbench-data")
        base.mkdir(parents=True, exist_ok=True)
        (base / "media").mkdir(parents=True, exist_ok=True)
        (base / "frames").mkdir(parents=True, exist_ok=True)
        (base / "exports").mkdir(parents=True, exist_ok=True)
        (base / "logs").mkdir(parents=True, exist_ok=True)
        return base

    @property
    def resolved_skills_dir(self) -> Path:
        return self.skills_dir or (_default_source_root() / "skills")

    @property
    def resolved_brand_dir(self) -> Path:
        return self.brand_dir or (_default_source_root() / "assets" / "brand")

    @property
    def database_url(self) -> str:
        override = os.environ.get("SPRIVO_DATABASE_URL")
        if override:
            return override
        db_file = self.resolved_data_dir / "sprivo_v2.sqlite3"
        return f"sqlite+aiosqlite:///{db_file.as_posix()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
