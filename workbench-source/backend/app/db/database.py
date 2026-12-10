"""异步数据库引擎、会话管理与 SQLite FTS5 混合检索索引初始化。"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        db_url = settings.database_url
        connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
        _engine = create_async_engine(db_url, echo=False, future=True, connect_args=connect_args)

        if db_url.startswith("sqlite"):
            @event.listens_for(_engine.sync_engine, "connect")
            def _set_sqlite_pragmas(dbapi_connection, _connection_record):
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA journal_mode=WAL;")
                cursor.execute("PRAGMA foreign_keys=ON;")
                cursor.execute("PRAGMA synchronous=NORMAL;")
                cursor.close()
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


def reset_engine_for_testing() -> None:
    """测试环境下重建引擎（切换临时数据库路径时使用）。"""
    global _engine, _session_factory
    _engine = None
    _session_factory = None


async def init_db() -> None:
    """建表并初始化 SQLite FTS5 爆款积木全文检索表与同步触发器。"""
    from app.db import models  # noqa: F401

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        # 为 Hybrid RAG 的 BM25 通道建立 SQLite FTS5 索引（兼容中文字符 trigram / unicode61）
        if str(engine.url).startswith("sqlite"):
            await conn.execute(
                text(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS viral_patterns_fts USING fts5(
                        pattern_id UNINDEXED,
                        title,
                        category,
                        hook_type,
                        hook_formula,
                        visual_tactics,
                        comment_insights,
                        tags_text,
                        tokenize='unicode61'
                    );
                    """
                )
            )


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory()
    async with factory() as session:
        yield session
