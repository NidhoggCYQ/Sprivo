"""Sprivo v2.0 全部 REST & SSE 流式业务路由。"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.agents.storyboard_graph import (
    generate_storyboard_with_langgraph,
    rewrite_single_card,
    stream_director_chat,
)
from app.agents.teardown_graph import run_teardown_stream
from app.core.config import get_settings
from app.core.llm_router import (
    PROVIDER_PRESETS,
    call_openai_compatible_chat,
    extract_json_payload,
    resolve_capabilities,
    test_profile_connectivity,
)
from app.core.secrets import delete_api_key, get_api_key, mask_api_key, store_api_key
from app.core.skills_loader import list_skills, load_skill_prompt, render_master_agent_skill_md
from app.db.database import get_db
from app.db.models import (
    AgentTrace,
    ChatMessage,
    ModelProfile,
    Storyboard,
    StoryboardCard,
    TeardownReport,
    Video,
    ViralPattern,
)
from app.db.schemas import (
    CardRewriteIn,
    ChatRequest,
    CommentIn,
    ModelProfileCreate,
    ModelProfileOut,
    ModelProfileUpdate,
    RetentionPointIn,
    StoryboardCardUpdate,
    StoryboardGenerateIn,
    VideoMetricsUpdate,
    ViralPatternCreate,
)
from app.rag.hybrid_search import delete_pattern_index, hybrid_search_patterns, sync_pattern_index
from app.services.demo_seed import ensure_demo_workspace_seeded
from app.services.douyin_cli import (
    detect_douyin_cli_status,
    export_storyboard_docx,
    export_storyboard_markdown,
    export_storyboard_teleprompter_txt,
    try_sync_douyin_cli_items,
)
from app.services.video_service import (
    append_comments,
    build_video_timeline_dict,
    import_srt_for_video,
    ingest_uploaded_video,
    replace_retention_points,
)

router = APIRouter()


# =========================================================================
# 1. 系统概览、Skill 暴露与 MCP/Agent 一键接入配置
# =========================================================================

@router.get("/api/health")
async def health_check(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    cap = await resolve_capabilities(db)
    return {
        "status": "ok",
        "app": "Sprivo",
        "version": get_settings().app_version,
        "route_mode": cap.mode,
        "route_notes": cap.notes,
    }


@router.get("/skill.md", response_class=PlainTextResponse)
async def get_master_skill_md(request: Request) -> str:
    """面向 Antigravity / Codex / Claude Code 的统一零侵入接入说明书。"""
    api_base = str(request.base_url).rstrip("/")
    web_base = get_settings().frontend_url.rstrip("/")
    return render_master_agent_skill_md(api_base=api_base, web_base=web_base)


@router.get("/api/skills")
async def get_all_skills() -> list[dict[str, Any]]:
    return list_skills()


@router.get("/api/skills/{skill_id}")
async def get_skill_detail(skill_id: str) -> dict[str, Any]:
    content = load_skill_prompt(skill_id)
    if not content:
        raise HTTPException(status_code=404, detail="Skill 不存在")
    return {"id": skill_id, "content": content}


@router.get("/api/agent-bridge/config")
async def get_agent_bridge_config(request: Request) -> dict[str, Any]:
    """一键生成供 Antigravity / Codex / Claude Code 复制的 MCP JSON 配置与 3 行启动咒语。"""
    api_base = str(request.base_url).rstrip("/")
    settings = get_settings()
    backend_dir = Path(__file__).resolve().parents[2]
    venv_python = backend_dir / ".venv" / "Scripts" / "python.exe"
    python_cmd = str(venv_python) if venv_python.exists() else "python"

    mcp_http_config = {
        "mcpServers": {
            "sprivo": {
                "url": f"{api_base}/mcp",
                "transport": "streamable-http",
            }
        }
    }
    mcp_stdio_config = {
        "mcpServers": {
            "sprivo": {
                "command": python_cmd,
                "args": ["-m", "app.mcp_server.server"],
                "cwd": str(backend_dir),
            }
        }
    }
    quick_prompt = (
        f"请读取我本机 Sprivo 短视频工作台的接入说明书 {api_base}/skill.md（不要读取或修改工作台源码），"
        "然后列出工作台中的视频，深度诊断最新一条视频的前 5 秒流失问题，并结合爆款积木库帮我写回一版新分镜，最后给我可视化页面直达链接。"
    )
    return {
        "api_base": api_base,
        "web_base": settings.frontend_url,
        "skill_md_url": f"{api_base}/skill.md",
        "mcp_endpoint": f"{api_base}/mcp",
        "mcp_http_config": mcp_http_config,
        "mcp_stdio_config": mcp_stdio_config,
        "quick_prompt": quick_prompt,
        "douyin_cli": detect_douyin_cli_status(),
    }


@router.post("/api/integrations/douyin-cli/sync")
async def sync_douyin_cli(limit: int = 10) -> dict[str, Any]:
    return try_sync_douyin_cli_items(limit=limit)


# =========================================================================
# 2. 模型配置（国内/海外 API Key 安全管理与能力路由）
# =========================================================================

def _serialize_profile(row: ModelProfile) -> ModelProfileOut:
    key = get_api_key(row.secret_ref, row.provider_type)
    return ModelProfileOut(
        id=row.id,
        name=row.name,
        provider_type=row.provider_type,
        role=row.role,
        base_url=row.base_url,
        model_id=row.model_id,
        supports_vision=row.supports_vision,
        supports_video=row.supports_video,
        is_active=row.is_active,
        has_api_key=bool(key),
        masked_key=mask_api_key(key),
        input_price_per_1m=row.input_price_per_1m,
        output_price_per_1m=row.output_price_per_1m,
        created_at=row.created_at,
    )


@router.get("/api/models/presets")
async def get_model_presets() -> list[dict[str, Any]]:
    return PROVIDER_PRESETS


@router.get("/api/models/status")
async def get_model_routing_status(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    cap = await resolve_capabilities(db)
    return {
        "mode": cap.mode,
        "notes": cap.notes,
        "slots": {
            "reasoning": cap.reasoning.model_id if cap.reasoning else None,
            "vision": cap.vision.model_id if cap.vision else None,
            "asr": cap.asr.model_id if cap.asr else None,
            "embedding": cap.embedding.model_id if cap.embedding else None,
            "multimodal": cap.multimodal.model_id if cap.multimodal else None,
        },
    }


@router.get("/api/models", response_model=list[ModelProfileOut])
async def list_model_profiles(db: AsyncSession = Depends(get_db)) -> list[ModelProfileOut]:
    rows = (await db.execute(select(ModelProfile).order_by(ModelProfile.created_at.desc()))).scalars().all()
    return [_serialize_profile(r) for r in rows]


@router.post("/api/models", response_model=ModelProfileOut)
async def create_model_profile(body: ModelProfileCreate, db: AsyncSession = Depends(get_db)) -> ModelProfileOut:
    secret_ref = f"profile_{uuid.uuid4().hex[:12]}"
    if body.api_key and body.api_key.strip():
        store_api_key(secret_ref, body.api_key)

    if body.is_active:
        # 同角色只保留一个激活项，避免路由歧义
        others = (await db.execute(select(ModelProfile).where(ModelProfile.role == body.role))).scalars().all()
        for o in others:
            o.is_active = False

    row = ModelProfile(
        name=body.name,
        provider_type=body.provider_type,
        role=body.role,
        base_url=body.base_url.rstrip("/"),
        model_id=body.model_id.strip(),
        secret_ref=secret_ref,
        supports_vision=body.supports_vision,
        supports_video=body.supports_video,
        is_active=body.is_active,
        input_price_per_1m=body.input_price_per_1m,
        output_price_per_1m=body.output_price_per_1m,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _serialize_profile(row)


@router.patch("/api/models/{profile_id}", response_model=ModelProfileOut)
async def update_model_profile(
    profile_id: str, body: ModelProfileUpdate, db: AsyncSession = Depends(get_db)
) -> ModelProfileOut:
    row = await db.get(ModelProfile, profile_id)
    if not row:
        raise HTTPException(status_code=404, detail="模型配置不存在")

    if body.api_key is not None and body.api_key.strip():
        store_api_key(row.secret_ref, body.api_key)
    if body.name is not None:
        row.name = body.name
    if body.base_url is not None:
        row.base_url = body.base_url.rstrip("/")
    if body.model_id is not None:
        row.model_id = body.model_id.strip()
    if body.supports_vision is not None:
        row.supports_vision = body.supports_vision
    if body.supports_video is not None:
        row.supports_video = body.supports_video
    if body.input_price_per_1m is not None:
        row.input_price_per_1m = body.input_price_per_1m
    if body.output_price_per_1m is not None:
        row.output_price_per_1m = body.output_price_per_1m
    if body.is_active is not None:
        if body.is_active:
            others = (
                await db.execute(select(ModelProfile).where(ModelProfile.role == row.role, ModelProfile.id != row.id))
            ).scalars().all()
            for o in others:
                o.is_active = False
        row.is_active = body.is_active

    await db.commit()
    await db.refresh(row)
    return _serialize_profile(row)


@router.delete("/api/models/{profile_id}")
async def delete_model_profile(profile_id: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    row = await db.get(ModelProfile, profile_id)
    if not row:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    delete_api_key(row.secret_ref)
    await db.delete(row)
    await db.commit()
    return {"deleted": True, "id": profile_id}


@router.post("/api/models/{profile_id}/test")
async def test_model_profile(profile_id: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    row = await db.get(ModelProfile, profile_id)
    if not row:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    key = get_api_key(row.secret_ref, row.provider_type)
    if not key:
        return {"ok": False, "latency_ms": 0, "message": "未保存有效 API Key，请先填写并保存。"}
    from app.core.llm_router import ResolvedProfile

    prof = ResolvedProfile(
        id=row.id,
        name=row.name,
        provider_type=row.provider_type,
        role=row.role,
        base_url=row.base_url,
        model_id=row.model_id,
        api_key=key,
        supports_vision=row.supports_vision,
        supports_video=row.supports_video,
        input_price_per_1m=row.input_price_per_1m,
        output_price_per_1m=row.output_price_per_1m,
    )
    return await test_profile_connectivity(prof)


# =========================================================================
# 3. 视频管理、流式播放、多轨时间轴与 SSE 拉片复盘
# =========================================================================

@router.post("/api/demo/seed")
async def seed_demo_data(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    return await ensure_demo_workspace_seeded(db)


@router.get("/api/videos")
async def list_videos_api(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    videos = (await db.execute(select(Video).order_by(Video.created_at.desc()))).scalars().all()
    out: list[dict[str, Any]] = []
    for v in videos:
        latest_rep = (
            await db.execute(
                select(TeardownReport).where(TeardownReport.video_id == v.id).order_by(TeardownReport.created_at.desc()).limit(1)
            )
        ).scalar_one_or_none()
        out.append(
            {
                "id": v.id,
                "title": v.title,
                "purpose": v.purpose,
                "source_type": v.source_type,
                "duration_sec": v.duration_sec,
                "shot_count": v.shot_count,
                "avg_shot_sec": v.avg_shot_sec,
                "cut_count_first_5s": v.cut_count_first_5s,
                "speech_rate_cps": v.speech_rate_cps,
                "silence_ratio": v.silence_ratio,
                "views": v.views,
                "likes": v.likes,
                "completion_rate": v.completion_rate,
                "retention_5s": v.retention_5s,
                "status": v.status,
                "is_demo": v.is_demo,
                "tags": v.tags or [],
                "has_report": latest_rep is not None,
                "latest_hook_score": latest_rep.hook_score if latest_rep else None,
                "created_at": v.created_at,
            }
        )
    return out


@router.post("/api/videos/upload")
async def upload_video(
    file: UploadFile = File(...),
    title: str = Form(""),
    purpose: str = Form("own"),
    tags: str = Form(""),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    tag_list = [t.strip() for t in tags.split(",") if t.strip()]
    video = await ingest_uploaded_video(db=db, file=file, title=title or None, purpose=purpose, tags=tag_list)
    return await build_video_timeline_dict(db, video.id)


@router.get("/api/videos/{video_id}/timeline")
async def get_video_timeline_api(video_id: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    try:
        return await build_video_timeline_dict(db, video_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="视频不存在")


@router.delete("/api/videos/{video_id}")
async def delete_video_api(video_id: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    video = await db.get(Video, video_id)
    if not video:
        raise HTTPException(status_code=404, detail="视频不存在")
    if video.file_path:
        Path(video.file_path).unlink(missing_ok=True)
    await db.delete(video)
    await db.commit()
    return {"deleted": True, "id": video_id}


@router.get("/api/videos/{video_id}/stream")
async def stream_video_file(video_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """支持 HTTP Range 分块拖放的视频播放流（点击时间轴任意秒数瞬间精准 seek）。"""
    video = await db.get(Video, video_id)
    if not video or not video.file_path:
        raise HTTPException(status_code=404, detail="视频源文件不存在")
    path = Path(video.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="视频文件已丢失")

    file_size = path.stat().st_size
    range_header = request.headers.get("range")
    if not range_header:
        return FileResponse(path, media_type="video/mp4")

    range_val = range_header.replace("bytes=", "").split(",")[0]
    start_s, _, end_s = range_val.partition("-")
    start = int(start_s) if start_s else 0
    end = int(end_s) if end_s else min(start + 1024 * 1024 * 2 - 1, file_size - 1)
    end = min(end, file_size - 1)
    length = end - start + 1

    def _iter_range():
        with path.open("rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(65536, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
    }
    return StreamingResponse(_iter_range(), status_code=206, headers=headers, media_type="video/mp4")


@router.get("/api/videos/{video_id}/frames/{frame_name}")
async def get_shot_keyframe(video_id: str, frame_name: str):
    safe_name = Path(frame_name).name
    fpath = get_settings().resolved_data_dir / "frames" / video_id / safe_name
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="关键帧图片不存在")
    return FileResponse(fpath, media_type="image/jpeg")


@router.patch("/api/videos/{video_id}/metrics")
async def update_video_metrics(
    video_id: str, body: VideoMetricsUpdate, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    video = await db.get(Video, video_id)
    if not video:
        raise HTTPException(status_code=404, detail="视频不存在")
    for field in ("views", "likes", "comments_count", "shares", "completion_rate", "retention_5s", "shooting_constraints"):
        val = getattr(body, field)
        if val is not None:
            setattr(video, field, val)
    await db.commit()
    return {"updated": True, "video_id": video_id}


@router.post("/api/videos/{video_id}/srt")
async def import_video_srt(
    video_id: str,
    srt_text: str = Form(...),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        count = await import_srt_for_video(db, video_id, srt_text)
        return {"imported_segments": count}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.put("/api/videos/{video_id}/retentions")
async def update_video_retentions(
    video_id: str,
    points: list[RetentionPointIn],
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    rows = await replace_retention_points(db, video_id, [p.model_dump() for p in points])
    return {"count": len(rows), "hotspots": sum(1 for r in rows if r.is_drop_hotspot)}


@router.post("/api/videos/{video_id}/comments")
async def add_video_comments(
    video_id: str,
    comments: list[CommentIn],
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    count = await append_comments(db, video_id, [c.model_dump() for c in comments])
    return {"imported": count}


@router.post("/api/videos/{video_id}/teardown/stream")
async def stream_video_teardown(video_id: str, db: AsyncSession = Depends(get_db)):
    """SSE 实时推送 LangGraph 每个节点的状态、耗时与最终拉片报告。"""
    video = await db.get(Video, video_id)
    if not video:
        raise HTTPException(status_code=404, detail="视频不存在")

    async def event_gen():
        async for evt in run_teardown_stream(db, video_id):
            yield {"event": evt["event"], "data": json.dumps(evt["data"], ensure_ascii=False)}

    return EventSourceResponse(event_gen())


@router.post("/api/videos/{video_id}/teardown")
async def run_video_teardown_sync(video_id: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """非流式拉片接口（供 CLI / 自动化脚本 / Eval 调用）。"""
    video = await db.get(Video, video_id)
    if not video:
        raise HTTPException(status_code=404, detail="视频不存在")
    final_evt: dict[str, Any] = {}
    async for evt in run_teardown_stream(db, video_id):
        if evt["event"] in ("completed", "error"):
            final_evt = evt
    if final_evt.get("event") == "error":
        raise HTTPException(status_code=500, detail=final_evt["data"].get("message", "复盘失败"))
    return await build_video_timeline_dict(db, video_id)


# =========================================================================
# 4. 爆款积木库（Hybrid RAG: BM25 + 向量 + RRF 融合）
# =========================================================================

@router.get("/api/library/search")
async def search_library_api(
    q: str = Query("", description="自然语言或关键词查询"),
    category: str = Query("", description="品类过滤"),
    hook_type: str = Query("", description="钩子类型过滤"),
    top_k: int = Query(12, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    cap = await resolve_capabilities(db)
    hits = await hybrid_search_patterns(
        db=db,
        query=q,
        category=category or None,
        hook_type=hook_type or None,
        top_k=top_k,
        embedding_profile=cap.embedding,
    )
    return [
        {
            "id": h["pattern"].id,
            "source_video_id": h["pattern"].source_video_id,
            "title": h["pattern"].title,
            "category": h["pattern"].category,
            "hook_type": h["pattern"].hook_type,
            "duration_sec": h["pattern"].duration_sec,
            "pacing_style": h["pattern"].pacing_style,
            "hook_formula": h["pattern"].hook_formula,
            "structure_blocks": h["pattern"].structure_blocks or [],
            "visual_tactics": h["pattern"].visual_tactics,
            "comment_insights": h["pattern"].comment_insights,
            "tags": h["pattern"].tags or [],
            "source_url": h["pattern"].source_url,
            "is_demo": h["pattern"].is_demo,
            "score": h["score"],
            "match_channel": h["match_channel"],
            "created_at": h["pattern"].created_at,
        }
        for h in hits
    ]


@router.post("/api/library")
async def create_viral_pattern(body: ViralPatternCreate, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    cap = await resolve_capabilities(db)
    p = ViralPattern(
        source_video_id=body.source_video_id,
        title=body.title,
        category=body.category,
        hook_type=body.hook_type,
        duration_sec=body.duration_sec,
        pacing_style=body.pacing_style,
        hook_formula=body.hook_formula,
        structure_blocks=body.structure_blocks,
        visual_tactics=body.visual_tactics,
        comment_insights=body.comment_insights,
        tags=body.tags,
        source_url=body.source_url,
        is_demo=False,
    )
    db.add(p)
    await db.flush()
    await sync_pattern_index(db, p, embedding_profile=cap.embedding)
    await db.commit()
    await db.refresh(p)
    return {"id": p.id, "title": p.title}


@router.post("/api/library/decompose/{video_id}")
async def decompose_video_into_pattern(video_id: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """一键将已导入的对标视频解剖为结构化「爆款积木卡片」并写入 Hybrid RAG 知识库。"""
    tl = await build_video_timeline_dict(db, video_id)
    cap = await resolve_capabilities(db)
    v = tl["video"]

    if not cap.reasoning:
        if cap.mode != "demo":
            raise HTTPException(
                status_code=400,
                detail="尚未配置推理模型 API Key，请先在「设置与观测」中配置模型后再执行爆款拆解。",
            )
        p = ViralPattern(
            source_video_id=video_id,
            title=f"拆解积木 · {v['title']}",
            category=(v["tags"][0] if v["tags"] else "综合内容"),
            hook_type="结果前置",
            duration_sec=v["duration_sec"] or 35.0,
            pacing_style=f"平均 {v['avg_shot_sec']}s/镜",
            hook_formula=f"【前3秒直接亮成果】针对「{v['title']}」受众痛点，首帧展示强对比结果 + 8字利益点大字。",
            structure_blocks=[
                {"phase": "0-3s 钩子段", "sec": 3, "goal": "建立停留预期", "technique": "结果前置 + 视觉对比"},
                {"phase": "3-15s 痛点/演示", "sec": 12, "goal": "推进核心价值", "technique": "高频切镜 + 花字锚点"},
                {"phase": "15-30s 证据/收尾", "sec": 15, "goal": "打消疑虑促互动", "technique": "细节特写 + 二选一提问"},
            ],
            visual_tactics=f"全片共 {v['shot_count']} 镜，前 5 秒切镜 {v['cut_count_first_5s']} 次，建议高价值结果镜头前置。",
            comment_insights="；".join(c["content"][:30] for c in tl["comments"][:2]) or "建议重点回应价格、尺寸与实操门槛问题。",
            tags=list(set((v["tags"] or []) + ["视频拆解"])),
            is_demo=v["is_demo"],
        )
    else:
        skill_prompt = load_skill_prompt("viral-decompose")
        res = await call_openai_compatible_chat(
            profile=cap.reasoning,
            messages=[
                {"role": "system", "content": skill_prompt},
                {
                    "role": "user",
                    "content": (
                        "请将以下视频时间轴解剖为可复用的爆款积木 JSON：\n"
                        '{"title": "...", "category": "...", "hook_type": "结果前置|反常识打脸|痛点场景直击|视觉强反差|悬念提问", '
                        '"pacing_style": "...", "hook_formula": "...", '
                        '"structure_blocks": [{"phase": "...", "sec": float, "goal": "...", "technique": "..."}], '
                        '"visual_tactics": "...", "comment_insights": "...", "tags": ["..."]}\n\n'
                        + json.dumps(
                            {
                                "title": v["title"],
                                "duration_sec": v["duration_sec"],
                                "shots": tl["shots"][:15],
                                "transcripts": tl["transcripts"][:30],
                                "comments": tl["comments"][:10],
                            },
                            ensure_ascii=False,
                        )
                    ),
                },
            ],
            temperature=0.35,
            max_tokens=1800,
            json_mode=True,
        )
        data = extract_json_payload(res.content)
        p = ViralPattern(
            source_video_id=video_id,
            title=str(data.get("title") or f"拆解积木 · {v['title']}"),
            category=str(data.get("category") or "通用"),
            hook_type=str(data.get("hook_type") or "结果前置"),
            duration_sec=v["duration_sec"] or 45.0,
            pacing_style=str(data.get("pacing_style") or "快节奏"),
            hook_formula=str(data.get("hook_formula") or ""),
            structure_blocks=data.get("structure_blocks") or [],
            visual_tactics=str(data.get("visual_tactics") or ""),
            comment_insights=str(data.get("comment_insights") or ""),
            tags=data.get("tags") or [],
            is_demo=False,
        )

    db.add(p)
    await db.flush()
    await sync_pattern_index(db, p, embedding_profile=cap.embedding)
    await db.commit()
    await db.refresh(p)
    return {"id": p.id, "title": p.title}


@router.delete("/api/library/{pattern_id}")
async def delete_viral_pattern(pattern_id: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    p = await db.get(ViralPattern, pattern_id)
    if not p:
        raise HTTPException(status_code=404, detail="积木不存在")
    await delete_pattern_index(db, pattern_id)
    await db.delete(p)
    await db.commit()
    return {"deleted": True, "id": pattern_id}


# =========================================================================
# 5. 分镜创作画布（生成 / 卡片局部重写 / 导出 TXT·MD·DOCX）
# =========================================================================

async def _serialize_storyboard(db: AsyncSession, sb: Storyboard) -> dict[str, Any]:
    cards = (
        await db.execute(
            select(StoryboardCard).where(StoryboardCard.storyboard_id == sb.id).order_by(StoryboardCard.card_index)
        )
    ).scalars().all()
    return {
        "id": sb.id,
        "title": sb.title,
        "topic": sb.topic,
        "source_video_id": sb.source_video_id,
        "reference_pattern_ids": sb.reference_pattern_ids or [],
        "target_duration_sec": sb.target_duration_sec,
        "shooting_constraints": sb.shooting_constraints or {},
        "status": sb.status,
        "trace_id": sb.trace_id,
        "cards": [
            {
                "id": c.id,
                "card_index": c.card_index,
                "segment_role": c.segment_role,
                "duration_sec": c.duration_sec,
                "framing": c.framing,
                "visual_script": c.visual_script,
                "spoken_copy": c.spoken_copy,
                "on_screen_text": c.on_screen_text,
                "broll_note": c.broll_note,
                "reference_citation": c.reference_citation,
                "revision_count": c.revision_count,
            }
            for c in cards
        ],
        "created_at": sb.created_at,
        "updated_at": sb.updated_at,
    }


@router.get("/api/storyboards")
async def list_storyboards(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    rows = (await db.execute(select(Storyboard).order_by(Storyboard.updated_at.desc()))).scalars().all()
    return [await _serialize_storyboard(db, sb) for sb in rows]


@router.get("/api/storyboards/{sb_id}")
async def get_storyboard(sb_id: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    sb = await db.get(Storyboard, sb_id)
    if not sb:
        raise HTTPException(status_code=404, detail="分镜画布不存在")
    return await _serialize_storyboard(db, sb)


@router.post("/api/storyboards/generate")
async def generate_storyboard_api(body: StoryboardGenerateIn, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    sb = await generate_storyboard_with_langgraph(
        db=db,
        title=body.title,
        topic=body.topic,
        target_duration_sec=body.target_duration_sec,
        shooting_constraints=body.shooting_constraints,
        source_video_id=body.source_video_id,
        reference_pattern_ids=body.reference_pattern_ids,
    )
    return await _serialize_storyboard(db, sb)


@router.patch("/api/storyboards/{sb_id}/cards/{card_id}")
async def update_card_api(
    sb_id: str, card_id: str, body: StoryboardCardUpdate, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    card = await db.get(StoryboardCard, card_id)
    if not card or card.storyboard_id != sb_id:
        raise HTTPException(status_code=404, detail="分镜卡片不存在")
    for field in ("segment_role", "duration_sec", "framing", "visual_script", "spoken_copy", "on_screen_text", "broll_note"):
        val = getattr(body, field)
        if val is not None:
            setattr(card, field, val)
    await db.commit()
    await db.refresh(card)
    sb = await db.get(Storyboard, sb_id)
    return await _serialize_storyboard(db, sb)


@router.post("/api/storyboards/{sb_id}/cards/{card_id}/rewrite")
async def rewrite_card_api(
    sb_id: str, card_id: str, body: CardRewriteIn, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    card = await db.get(StoryboardCard, card_id)
    if not card or card.storyboard_id != sb_id:
        raise HTTPException(status_code=404, detail="分镜卡片不存在")
    await rewrite_single_card(db, card, body.instruction)
    sb = await db.get(Storyboard, sb_id)
    return await _serialize_storyboard(db, sb)


@router.delete("/api/storyboards/{sb_id}")
async def delete_storyboard_api(sb_id: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    sb = await db.get(Storyboard, sb_id)
    if not sb:
        raise HTTPException(status_code=404, detail="分镜画布不存在")
    await db.delete(sb)
    await db.commit()
    return {"deleted": True, "id": sb_id}


@router.get("/api/storyboards/{sb_id}/export")
async def export_storyboard_api(
    sb_id: str,
    fmt: str = Query("md", pattern="^(md|txt|docx)$"),
    db: AsyncSession = Depends(get_db),
):
    sb = await db.get(Storyboard, sb_id)
    if not sb:
        raise HTTPException(status_code=404, detail="分镜画布不存在")
    cards = (
        await db.execute(
            select(StoryboardCard).where(StoryboardCard.storyboard_id == sb.id).order_by(StoryboardCard.card_index)
        )
    ).scalars().all()
    if fmt == "md":
        return PlainTextResponse(
            export_storyboard_markdown(sb, cards),
            headers={"Content-Disposition": f'attachment; filename="storyboard_{sb.id}.md"'},
        )
    if fmt == "txt":
        return PlainTextResponse(
            export_storyboard_teleprompter_txt(sb, cards),
            headers={"Content-Disposition": f'attachment; filename="teleprompter_{sb.id}.txt"'},
        )
    docx_path = export_storyboard_docx(sb, cards)
    return FileResponse(
        docx_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=docx_path.name,
    )


# =========================================================================
# 6. 内置 AI 导演流式对话 & Agent 全链路 Trace 观测
# =========================================================================

@router.get("/api/chat/history")
async def get_chat_history(video_id: str | None = None, db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    stmt = select(ChatMessage).order_by(ChatMessage.created_at.asc())
    if video_id:
        stmt = stmt.where(ChatMessage.video_id == video_id)
    rows = (await db.execute(stmt.limit(60))).scalars().all()
    return [
        {
            "id": r.id,
            "role": r.role,
            "content": r.content,
            "citations": r.citations or [],
            "trace_id": r.trace_id,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/api/chat/stream")
async def stream_chat_api(body: ChatRequest, db: AsyncSession = Depends(get_db)):
    async def gen():
        async for evt in stream_director_chat(
            db=db,
            message=body.message,
            video_id=body.video_id,
            storyboard_id=body.storyboard_id,
            focus_time_sec=body.focus_time_sec,
        ):
            yield {"event": evt["event"], "data": json.dumps(evt["data"], ensure_ascii=False)}

    return EventSourceResponse(gen())


@router.get("/api/traces")
async def list_agent_traces(limit: int = 30, db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    rows = (await db.execute(select(AgentTrace).order_by(desc(AgentTrace.created_at)).limit(limit))).scalars().all()
    return [
        {
            "id": r.id,
            "workflow_name": r.workflow_name,
            "target_id": r.target_id,
            "status": r.status,
            "route_mode": r.route_mode,
            "total_duration_ms": r.total_duration_ms,
            "total_input_tokens": r.total_input_tokens,
            "total_output_tokens": r.total_output_tokens,
            "estimated_cost_cny": r.estimated_cost_cny,
            "critic_retries": r.critic_retries,
            "steps": r.steps or [],
            "error_message": r.error_message,
            "created_at": r.created_at,
        }
        for r in rows
    ]
