"""Sprivo v2.0 后端核心模块端到端自动化测试。

覆盖：
1. 数据库 12 表初始化与演示多镜头真实 MP4 种子生成
2. 确定性视听管线（PySceneDetect 切镜 + FFmpeg 探测 + 留存斜率拐点 + SRT 解析 + 评论分类）
3. Hybrid RAG（SQLite FTS5 BM25 + 向量相似度 + RRF 融合检索）
4. LangGraph 拉片状态图 + Critic 反思闭环拦截空话/越界规则 + AgentTrace 落库
5. 分镜画布 LangGraph 生成 + 单卡局部重写 + MD/TXT/DOCX 三格式导出
6. FastMCP 工具注册校验 + `/skill.md` + `/api/agent-bridge/config`
7. 模型配置安全隔离（API Key 不落盘数据库，仅返回脱敏掩码）
"""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest


@pytest.fixture()
async def test_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SPRIVO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SPRIVO_DATABASE_URL", f"sqlite+aiosqlite:///{(tmp_path / 'test.sqlite3').as_posix()}")
    monkeypatch.setenv("SPRIVO_ALLOW_DEMO_FALLBACK", "true")

    from app.core.config import get_settings
    from app.db.database import init_db, reset_engine_for_testing

    get_settings.cache_clear()
    reset_engine_for_testing()
    await init_db()

    from app.main import create_app

    app = create_app()
    # 手动初始化演示种子（ASGI transport 不一定触发外部 ASGI lifespan，测试显式调用）
    from app.db.database import get_session_factory
    from app.services.demo_seed import ensure_demo_workspace_seeded

    async with get_session_factory()() as db:
        await ensure_demo_workspace_seeded(db)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client

    get_settings.cache_clear()
    reset_engine_for_testing()


@pytest.mark.asyncio
async def test_health_and_agent_bridge_and_skills(test_client: httpx.AsyncClient):
    r = await test_client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["app"] == "Sprivo"
    assert body["route_mode"] == "demo"

    # 验证 /skill.md 面向外部 Agent 的零侵入说明书
    sk = await test_client.get("/skill.md")
    assert sk.status_code == 200
    assert "sprivo-short-video-workbench" in sk.text
    assert "video-teardown" in sk.text

    # 验证 MCP 配置一键生成
    bridge = await test_client.get("/api/agent-bridge/config")
    assert bridge.status_code == 200
    bdata = bridge.json()
    assert "sprivo" in bdata["mcp_http_config"]["mcpServers"]
    assert "sprivo" in bdata["mcp_stdio_config"]["mcpServers"]
    assert "/skill.md" in bdata["quick_prompt"]

    # 验证 4 个内置 Skill 完整加载
    skills = (await test_client.get("/api/skills")).json()
    ids = {s["id"] for s in skills}
    assert {"video-teardown", "viral-decompose", "storyboard-rewrite", "comment-mining"}.issubset(ids)


@pytest.mark.asyncio
async def test_demo_video_timeline_stream_and_teardown(test_client: httpx.AsyncClient):
    videos = (await test_client.get("/api/videos")).json()
    assert len(videos) >= 1
    vid = videos[0]["id"]

    # 读取完整五轨时间轴
    tl_resp = await test_client.get(f"/api/videos/{vid}/timeline")
    assert tl_resp.status_code == 200
    tl = tl_resp.json()
    assert len(tl["shots"]) == 6
    assert len(tl["transcripts"]) >= 5
    assert any(r["is_drop_hotspot"] for r in tl["retentions"])
    assert len(tl["comments"]) >= 3

    # 验证 Range 视频流播放与关键帧读取
    stream_resp = await test_client.get(f"/api/videos/{vid}/stream", headers={"Range": "bytes=0-1023"})
    assert stream_resp.status_code in (200, 206)
    assert len(stream_resp.content) > 0

    kf_url = tl["shots"][0]["keyframe_url"]
    assert kf_url
    kf_resp = await test_client.get(kf_url)
    assert kf_resp.status_code == 200
    assert kf_resp.headers["content-type"].startswith("image/jpeg")

    # 触发 LangGraph 拉片复盘（含 Hybrid RAG 与 Critic 质检）并校验 AgentTrace 落库
    td_resp = await test_client.post(f"/api/videos/{vid}/teardown")
    assert td_resp.status_code == 200
    rep = td_resp.json()["latest_report"]
    assert rep["critic_passed"] is True
    assert len(rep["timeline_markers"]) >= 3
    assert len(rep["action_items"]) >= 2

    traces = (await test_client.get("/api/traces")).json()
    assert len(traces) >= 1
    assert traces[0]["workflow_name"] == "video_teardown"
    assert traces[0]["status"] == "completed"
    node_names = [s["node"] for s in traces[0]["steps"]]
    assert node_names == [
        "prepare_context",
        "visual_logger",
        "rag_benchmark_retrieve",
        "diagnose_and_plan",
        "critic_review",
    ]


@pytest.mark.asyncio
async def test_upload_real_mp4_and_deterministic_pipeline(test_client: httpx.AsyncClient):
    """用演示视频真实 MP4 作为上传文件，实测 PySceneDetect 切镜 + FFmpeg 抽帧 + SRT 导入 + 留存更新。"""
    videos = (await test_client.get("/api/videos")).json()
    demo_id = videos[0]["id"]
    mp4_bytes = (await test_client.get(f"/api/videos/{demo_id}/stream")).content
    assert len(mp4_bytes) > 5000

    up = await test_client.post(
        "/api/videos/upload",
        files={"file": ("real_upload_test.mp4", mp4_bytes, "video/mp4")},
        data={"title": "实测上传多镜头视频", "purpose": "own", "tags": "实测,收纳"},
    )
    assert up.status_code == 200
    uploaded = up.json()
    new_vid = uploaded["video"]["id"]
    assert uploaded["video"]["duration_sec"] > 20.0
    assert len(uploaded["shots"]) >= 3

    # 导入 SRT 字幕
    srt = "1\n00:00:00,000 --> 00:00:03,200\n前3秒直接看前后对比结果\n\n2\n00:00:03,500 --> 00:00:08,000\n三步搞定凌乱抽屉\n"
    srt_resp = await test_client.post(f"/api/videos/{new_vid}/srt", data={"srt_text": srt})
    assert srt_resp.status_code == 200
    assert srt_resp.json()["imported_segments"] == 2

    # 写入真实留存采样点并检测热点
    ret_resp = await test_client.put(
        f"/api/videos/{new_vid}/retentions",
        json=[
            {"time_sec": 0, "retention_pct": 100},
            {"time_sec": 3, "retention_pct": 72},
            {"time_sec": 10, "retention_pct": 55},
        ],
    )
    assert ret_resp.status_code == 200
    assert ret_resp.json()["hotspots"] >= 1


@pytest.mark.asyncio
async def test_hybrid_rag_and_storyboard_and_exports(test_client: httpx.AsyncClient):
    # Hybrid RAG 混合检索（FTS5 BM25 + 向量 RRF）
    hits = (await test_client.get("/api/library/search", params={"q": "抽屉 收纳 结果前置"})).json()
    assert len(hits) >= 1
    assert hits[0]["match_channel"] in ("hybrid_rrf", "bm25", "vector")
    top_pid = hits[0]["id"]

    # LangGraph 生成分镜画布
    sb_resp = await test_client.post(
        "/api/storyboards/generate",
        json={
            "title": "测试新分镜",
            "topic": "19元书桌收纳避坑指南",
            "reference_pattern_ids": [top_pid],
            "target_duration_sec": 40,
            "shooting_constraints": {"crew": "单人室内手机", "budget": "0元"},
        },
    )
    assert sb_resp.status_code == 200
    sb = sb_resp.json()
    assert len(sb["cards"]) >= 4
    first_card_id = sb["cards"][0]["id"]

    # 单卡局部 AI 重写（不动其他卡片）
    rw = await test_client.post(
        f"/api/storyboards/{sb['id']}/cards/{first_card_id}/rewrite",
        json={"instruction": "改成单人桌前俯拍特写，字数更精炼"},
    )
    assert rw.status_code == 200
    assert rw.json()["cards"][0]["revision_count"] == 2

    # 校验 MD / TXT / DOCX 三种格式导出
    for fmt in ("md", "txt", "docx"):
        exp = await test_client.get(f"/api/storyboards/{sb['id']}/export", params={"fmt": fmt})
        assert exp.status_code == 200
        assert len(exp.content) > 50


@pytest.mark.asyncio
async def test_model_profile_key_security_and_critic_rules(test_client: httpx.AsyncClient):
    # 创建模型配置时，API Key 绝不以明文返回
    created = await test_client.post(
        "/api/models",
        json={
            "name": "测试 DeepSeek",
            "provider_type": "deepseek",
            "role": "reasoning",
            "base_url": "https://api.deepseek.com/v1",
            "model_id": "deepseek-chat",
            "api_key": "sk-test-secret-value-998877",
            "is_active": False,
        },
    )
    assert created.status_code == 200
    pdata = created.json()
    assert pdata["has_api_key"] is True
    assert "sk-test-secret-value-998877" not in str(pdata)
    assert pdata["masked_key"].startswith("sk-t")

    # 删除清理凭据
    dl = await test_client.delete(f"/api/models/{pdata['id']}")
    assert dl.status_code == 200

    # 验证 Critic 审片官拦截空话套话与超界时间戳
    from app.agents.teardown_graph import _deterministic_critic_check

    ok, issues = _deterministic_critic_check(
        {"summary": "建议提升视频整体质量", "timeline_markers": [{"time_sec": 999}], "action_items": []},
        duration_sec=30.0,
        constraints={"budget": "0元", "crew": "一人"},
    )
    assert ok is False
    assert len(issues) >= 3


@pytest.mark.asyncio
async def test_fastmcp_tools_registered():
    from app.mcp_server.server import mcp

    tools = await mcp.list_tools()
    tool_names = {t.name for t in tools}
    expected = {
        "list_videos",
        "ingest_video",
        "get_video_timeline",
        "run_video_teardown",
        "save_external_teardown_report",
        "search_viral_library",
        "save_viral_pattern",
        "save_storyboard",
        "get_skill",
        "sync_douyin_account",
    }
    assert expected.issubset(tool_names)
