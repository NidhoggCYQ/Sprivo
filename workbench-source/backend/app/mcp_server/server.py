"""Sprivo v2.0 FastMCP Server（一核双端架构的外部 Agent 协议层）。

供 Antigravity / Codex / Claude Code / Cursor 无侵入接入：
- 支持 Streamable HTTP（直接挂载在 FastAPI `/mcp`）
- 支持独立 stdio 模式（`python -m app.mcp_server.server`）
- 外部强 Agent 调用工具拉取 0.1s 精度时间轴、检索爆款积木库、写回复盘报告或分镜卡片后，
  所有工具均返回可视化工作台直达链接，实现「强 Agent 当大脑 + Sprivo 当眼睛、手脚和画布」。
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from sqlalchemy import select

from app.agents.storyboard_graph import generate_storyboard_with_langgraph
from app.agents.teardown_graph import run_teardown_stream
from app.core.config import get_settings
from app.core.skills_loader import list_skills, load_skill_prompt
from app.db.database import get_session_factory, init_db
from app.db.models import Storyboard, StoryboardCard, TeardownReport, Video, ViralPattern
from app.rag.hybrid_search import hybrid_search_patterns, sync_pattern_index
from app.services.douyin_cli import detect_douyin_cli_status, try_sync_douyin_cli_items
from app.services.video_service import build_video_timeline_dict, ingest_local_video_path

mcp = FastMCP(
    name="Sprivo Short-Video Workbench",
    instructions=(
        "你是已接入 Sprivo v2.0 短视频 AI 视听拉片与爆款重构工作台的顶级短视频主创导演。"
        "优先调用 get_video_timeline 获取 0.1s 精度视听时间轴，结合 search_viral_library 爆款积木，"
        "严格遵守 get_skill('video-teardown') 中的质量红线，写回结果后将可视化直达链接返回给用户。"
    ),
)


def _web_link(path: str) -> str:
    base = get_settings().frontend_url.rstrip("/")
    return f"{base}{path}"


@mcp.tool()
async def list_videos(limit: int = 15) -> list[dict[str, Any]]:
    """列出工作台已入库的短视频列表（含时长、切镜密度、留存摘要与可视化直达链接）。"""
    async with get_session_factory()() as db:
        rows = (await db.execute(select(Video).order_by(Video.created_at.desc()).limit(limit))).scalars().all()
        return [
            {
                "id": v.id,
                "title": v.title,
                "purpose": v.purpose,
                "duration_sec": v.duration_sec,
                "shot_count": v.shot_count,
                "cut_count_first_5s": v.cut_count_first_5s,
                "completion_rate": v.completion_rate,
                "retention_5s": v.retention_5s,
                "is_demo": v.is_demo,
                "review_url": _web_link(f"/review/{v.id}"),
            }
            for v in rows
        ]


@mcp.tool()
async def ingest_video(local_file_path: str, title: str = "", purpose: str = "own") -> dict[str, Any]:
    """将本机 MP4/MOV 视频导入 Sprivo，自动跑完 PySceneDetect 切镜、声学冷场检测与智能抽帧。"""
    p = Path(local_file_path)
    async with get_session_factory()() as db:
        v = await ingest_local_video_path(
            db=db,
            file_path=p,
            title=title or p.stem,
            purpose=purpose,
            source_type="mcp_ingest",
        )
        return {
            "video_id": v.id,
            "title": v.title,
            "duration_sec": v.duration_sec,
            "shot_count": v.shot_count,
            "avg_shot_sec": v.avg_shot_sec,
            "cut_count_first_5s": v.cut_count_first_5s,
            "silence_ratio": v.silence_ratio,
            "review_url": _web_link(f"/review/{v.id}"),
        }


@mcp.tool()
async def get_video_timeline(video_id: str) -> dict[str, Any]:
    """读取指定视频的 0.1 秒精度全息多轨时间轴（镜头场记、字幕与冷场、留存掉点、评论与最新报告）。"""
    async with get_session_factory()() as db:
        data = await build_video_timeline_dict(db, video_id)
        data["review_url"] = _web_link(f"/review/{video_id}")
        return data


@mcp.tool()
async def run_video_teardown(video_id: str) -> dict[str, Any]:
    """触发工作台内置 LangGraph 多步拉片复盘状态图（含视觉场记、Hybrid RAG 对标与 Critic 质检）。"""
    async with get_session_factory()() as db:
        last_evt: dict[str, Any] = {}
        async for evt in run_teardown_stream(db, video_id):
            if evt["event"] in ("completed", "error"):
                last_evt = evt
        last_evt["review_url"] = _web_link(f"/review/{video_id}")
        return last_evt


@mcp.tool()
async def save_external_teardown_report(
    video_id: str,
    summary: str,
    hook_score: int,
    pacing_score: int,
    structure_score: int,
    timeline_markers: list[dict[str, Any]],
    action_items: list[dict[str, Any]],
    drop_attributions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """由外部强 Agent（Antigravity / Codex）亲自完成深度分析后，将结构化诊断与时间轴气泡写回 Sprivo 可视化界面。"""
    async with get_session_factory()() as db:
        rep = TeardownReport(
            video_id=video_id,
            route_mode="external_agent",
            summary=summary,
            hook_score=max(0, min(100, hook_score)),
            pacing_score=max(0, min(100, pacing_score)),
            structure_score=max(0, min(100, structure_score)),
            timeline_markers=timeline_markers,
            drop_attributions=drop_attributions or [],
            action_items=action_items,
            critic_passed=True,
            critic_notes="由外部强 Agent（MCP 协议）直写并落盘。",
            critic_rounds=1,
        )
        db.add(rep)
        await db.commit()
        await db.refresh(rep)
        return {
            "report_id": rep.id,
            "video_id": video_id,
            "review_url": _web_link(f"/review/{video_id}"),
        }


@mcp.tool()
async def search_viral_library(query: str, category: str = "", hook_type: str = "", top_k: int = 5) -> list[dict[str, Any]]:
    """使用 Hybrid RAG（FTS5 BM25 + 向量相似度 + RRF 融合）检索爆款积木知识库。"""
    async with get_session_factory()() as db:
        hits = await hybrid_search_patterns(
            db=db,
            query=query,
            category=category or None,
            hook_type=hook_type or None,
            top_k=top_k,
        )
        return [
            {
                "id": h["pattern"].id,
                "title": h["pattern"].title,
                "category": h["pattern"].category,
                "hook_type": h["pattern"].hook_type,
                "hook_formula": h["pattern"].hook_formula,
                "structure_blocks": h["pattern"].structure_blocks,
                "visual_tactics": h["pattern"].visual_tactics,
                "score": h["score"],
                "match_channel": h["match_channel"],
            }
            for h in hits
        ]


@mcp.tool()
async def save_viral_pattern(
    title: str,
    hook_formula: str,
    category: str = "通用",
    hook_type: str = "结果前置",
    structure_blocks: list[dict[str, Any]] | None = None,
    visual_tactics: str = "",
    comment_insights: str = "",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """将拆解好的同行爆款结构作为可复用积木存入 Hybrid RAG 知识库。"""
    async with get_session_factory()() as db:
        pattern = ViralPattern(
            title=title,
            category=category,
            hook_type=hook_type,
            hook_formula=hook_formula,
            structure_blocks=structure_blocks or [],
            visual_tactics=visual_tactics,
            comment_insights=comment_insights,
            tags=tags or [],
            is_demo=False,
        )
        db.add(pattern)
        await db.flush()
        await sync_pattern_index(db, pattern)
        await db.commit()
        return {"pattern_id": pattern.id, "library_url": _web_link("/library")}


@mcp.tool()
async def save_storyboard(
    title: str,
    topic: str,
    cards: list[dict[str, Any]] | None = None,
    source_video_id: str | None = None,
    reference_pattern_ids: list[str] | None = None,
    target_duration_sec: int = 45,
) -> dict[str, Any]:
    """保存外部 Agent 编排好的分镜卡片，或若未传 cards 则触发内置 LangGraph 自动生成分镜画布。"""
    async with get_session_factory()() as db:
        if cards:
            sb = Storyboard(
                title=title,
                topic=topic,
                source_video_id=source_video_id,
                reference_pattern_ids=reference_pattern_ids or [],
                target_duration_sec=target_duration_sec,
            )
            db.add(sb)
            await db.flush()
            for idx, c in enumerate(cards, start=1):
                db.add(
                    StoryboardCard(
                        storyboard_id=sb.id,
                        card_index=idx,
                        segment_role=str(c.get("segment_role", "demo")),
                        duration_sec=float(c.get("duration_sec", 5.0)),
                        framing=str(c.get("framing", "中景")),
                        visual_script=str(c.get("visual_script", "")),
                        spoken_copy=str(c.get("spoken_copy", "")),
                        on_screen_text=str(c.get("on_screen_text", "")),
                        broll_note=str(c.get("broll_note", "")),
                        reference_citation=str(c.get("reference_citation", "MCP External Agent")),
                    )
                )
            await db.commit()
        else:
            sb = await generate_storyboard_with_langgraph(
                db=db,
                title=title,
                topic=topic,
                target_duration_sec=target_duration_sec,
                shooting_constraints={},
                source_video_id=source_video_id,
                reference_pattern_ids=reference_pattern_ids,
            )
        return {"storyboard_id": sb.id, "storyboard_url": _web_link(f"/storyboard/{sb.id}")}


@mcp.tool()
async def get_skill(skill_id: str = "video-teardown") -> dict[str, Any]:
    """读取 Sprivo 内置垂类运营 Skill 与体检量化标准（可选：video-teardown / viral-decompose / storyboard-rewrite / comment-mining）。"""
    return {
        "skill_id": skill_id,
        "available_skills": [s["id"] for s in list_skills()],
        "instructions": load_skill_prompt(skill_id),
        "douyin_cli": detect_douyin_cli_status(),
    }


@mcp.tool()
async def sync_douyin_account(limit: int = 10) -> dict[str, Any]:
    """通过本机已授权的官方 douyin-open-cli 拉取个人账号作品列表。"""
    return try_sync_douyin_cli_items(limit=limit)


async def _run_stdio() -> None:
    await init_db()
    await mcp.run_stdio_async()


if __name__ == "__main__":
    asyncio.run(_run_stdio())
