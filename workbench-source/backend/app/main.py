"""Sprivo v2.0 FastAPI 主应用入口（同时挂载 REST/SSE、FastMCP Streamable HTTP 与静态前端）。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.core.config import get_settings
from app.db.database import get_session_factory, init_db
from app.mcp_server.server import mcp
from app.services.demo_seed import ensure_demo_workspace_seeded

mcp_asgi_app = mcp.http_app(path="/")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    settings = get_settings()
    if settings.seed_demo_on_startup:
        async with get_session_factory()() as db:
            await ensure_demo_workspace_seeded(db)

    # 嵌套 FastMCP 4.x 会话生命周期，确保 /mcp 端点正常工作
    async with mcp_asgi_app.lifespan(app):
        yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Sprivo v2.0 — 短视频 AI 视听拉片与爆款重构工作台",
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 注册业务 REST/SSE 与 /skill.md
    app.include_router(api_router)

    # 挂载标准 MCP Server 端点（供 Antigravity / Codex / Claude Code 无侵入连接）
    app.mount("/mcp", mcp_asgi_app)

    # 静态托管保留的品牌 Logo 资产
    brand_dir = settings.resolved_brand_dir
    if brand_dir.exists():
        app.mount("/brand", StaticFiles(directory=str(brand_dir)), name="brand")

    # 若存在已构建的前端 dist，则生产模式直接单端口统一提供 Web UI
    frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if frontend_dist.exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            candidate = frontend_dist / full_path
            if full_path and candidate.exists() and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(frontend_dist / "index.html")

    return app


app = create_app()
