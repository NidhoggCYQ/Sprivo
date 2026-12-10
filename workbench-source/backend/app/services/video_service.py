"""视频入库、确定性视听特征提取、云端 ASR 转录、留存与评论数据服务。"""

from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.llm_router import resolve_capabilities, transcribe_audio_with_cloud_asr
from app.db.models import (
    RetentionPoint,
    TeardownReport,
    TranscriptSegment,
    Video,
    VideoComment,
    VideoShot,
)
from app.media.pipeline import (
    analyze_retention_hotspots,
    classify_comment_intent,
    extract_wav_audio,
    parse_srt_text,
    run_deterministic_media_pipeline,
)

logger = logging.getLogger(__name__)


async def ingest_uploaded_video(
    db: AsyncSession,
    file: UploadFile,
    title: str | None = None,
    purpose: str = "own",
    tags: list[str] | None = None,
) -> Video:
    """保存上传视频至 workbench-data/media，并在线程池运行 PySceneDetect + FFmpeg + 可选云端 ASR。"""
    settings = get_settings()
    suffix = Path(file.filename or "video.mp4").suffix.lower() or ".mp4"
    video_id = uuid.uuid4().hex[:16]
    save_path = settings.resolved_data_dir / "media" / f"{video_id}{suffix}"

    with save_path.open("wb") as buf:
        shutil.copyfileobj(file.file, buf)

    return await ingest_local_video_path(
        db=db,
        file_path=save_path,
        title=title or Path(file.filename or "未命名视频").stem,
        purpose=purpose,
        source_type="upload",
        tags=tags or [],
        video_id=video_id,
    )


async def ingest_local_video_path(
    db: AsyncSession,
    file_path: Path,
    title: str,
    purpose: str = "own",
    source_type: str = "upload",
    tags: list[str] | None = None,
    video_id: str | None = None,
) -> Video:
    """将本地视频路径纳入工作台并完成第 1 层确定性视听特征分析 + 可选云端 ASR。"""
    settings = get_settings()
    if not file_path.exists():
        raise FileNotFoundError(f"视频文件不存在: {file_path}")

    vid = video_id or uuid.uuid4().hex[:16]
    # 若外部文件不在受控 media 目录，复制一份受控副本避免破坏原文件
    media_dir = settings.resolved_data_dir / "media"
    if file_path.resolve().parent != media_dir.resolve():
        dest = media_dir / f"{vid}{file_path.suffix or '.mp4'}"
        shutil.copy2(file_path, dest)
        managed_path = dest
    else:
        managed_path = file_path

    # 在后台线程池跑 CPU 密集的 PySceneDetect 与 FFmpeg 抽帧/冷场检测
    bundle = await asyncio.to_thread(
        run_deterministic_media_pipeline,
        managed_path,
        settings.resolved_data_dir / "frames",
        vid,
    )

    video = Video(
        id=vid,
        title=title.strip() or "未命名视频",
        purpose=purpose,
        source_type=source_type,
        file_path=str(managed_path),
        thumbnail_path=bundle.thumbnail_path,
        duration_sec=bundle.duration_sec,
        width=bundle.width,
        height=bundle.height,
        fps=bundle.fps,
        has_audio=bundle.has_audio,
        shot_count=len(bundle.shots),
        avg_shot_sec=bundle.avg_shot_sec,
        cut_count_first_5s=bundle.cut_count_first_5s,
        silence_ratio=bundle.silence_ratio,
        status="ready",
        tags=tags or [],
        is_demo=False,
    )
    db.add(video)
    await db.flush()

    for s in bundle.shots:
        db.add(
            VideoShot(
                video_id=video.id,
                shot_index=s.shot_index,
                start_sec=s.start_sec,
                end_sec=s.end_sec,
                duration_sec=s.duration_sec,
                keyframe_path=s.keyframe_path,
                motion_score=s.motion_score,
            )
        )

    # 先写入声学冷场段
    seg_cursor = 0
    for gap in bundle.silences:
        db.add(
            TranscriptSegment(
                video_id=video.id,
                seg_index=seg_cursor,
                start_sec=gap.start_sec,
                end_sec=gap.end_sec,
                text=f"（声学冷场停顿 {gap.duration_sec:.2f}s）",
                speech_rate_cps=0.0,
                is_silence_gap=True,
            )
        )
        seg_cursor += 1

    # 若配置了云端 ASR 模型且视频有音轨，自动提取 WAV 并转写带时间戳字幕
    cap = await resolve_capabilities(db)
    if bundle.has_audio and cap.asr:
        wav_path = settings.resolved_data_dir / "frames" / vid / "audio_16k.wav"
        extracted = await asyncio.to_thread(extract_wav_audio, managed_path, wav_path)
        if extracted:
            try:
                asr_segs = await transcribe_audio_with_cloud_asr(cap.asr, extracted)
                total_chars = 0
                total_speech_sec = 0.0
                for seg in asr_segs:
                    dur = max(0.3, float(seg["end_sec"]) - float(seg["start_sec"]))
                    chars = len(seg["text"].replace(" ", ""))
                    total_chars += chars
                    total_speech_sec += dur
                    db.add(
                        TranscriptSegment(
                            video_id=video.id,
                            seg_index=seg_cursor,
                            start_sec=seg["start_sec"],
                            end_sec=seg["end_sec"],
                            text=seg["text"],
                            speech_rate_cps=round(chars / dur, 2),
                            is_silence_gap=False,
                        )
                    )
                    seg_cursor += 1
                if total_speech_sec > 0:
                    video.speech_rate_cps = round(total_chars / total_speech_sec, 2)
            except Exception as exc:
                logger.warning("云端 ASR 自动转写失败（可手动导入 SRT 字幕）: %s", exc)
            finally:
                wav_path.unlink(missing_ok=True)

    await db.commit()
    await db.refresh(video)
    return video


async def import_srt_for_video(db: AsyncSession, video_id: str, srt_text: str) -> int:
    """导入人工/剪映导出的 SRT 字幕，替换非冷场字幕段并重算平均语速。"""
    video = await db.get(Video, video_id)
    if not video:
        raise ValueError("视频不存在")

    parsed = parse_srt_text(srt_text)
    if not parsed:
        raise ValueError("未解析到有效 SRT 字幕时间戳")

    await db.execute(
        delete(TranscriptSegment).where(
            TranscriptSegment.video_id == video_id,
            TranscriptSegment.is_silence_gap.is_(False),
        )
    )
    total_chars = 0
    total_dur = 0.0
    for seg in parsed:
        db.add(TranscriptSegment(video_id=video_id, **seg))
        total_chars += len(seg["text"].replace(" ", ""))
        total_dur += max(0.3, seg["end_sec"] - seg["start_sec"])

    if total_dur > 0:
        video.speech_rate_cps = round(total_chars / total_dur, 2)
    await db.commit()
    return len(parsed)


async def replace_retention_points(db: AsyncSession, video_id: str, raw_points: list[dict[str, Any]]) -> list[RetentionPoint]:
    """写入真实留存采样点并自动标注斜率陡降前 3 热点。"""
    video = await db.get(Video, video_id)
    if not video:
        raise ValueError("视频不存在")

    enriched = analyze_retention_hotspots(raw_points)
    await db.execute(delete(RetentionPoint).where(RetentionPoint.video_id == video_id))
    created: list[RetentionPoint] = []
    for p in enriched:
        row = RetentionPoint(video_id=video_id, **p)
        db.add(row)
        created.append(row)

    # 若存在 5 秒附近采样点，顺带更新摘要指标（不造假插值）
    near_5 = [p for p in enriched if abs(p["time_sec"] - 5.0) <= 1.0]
    if near_5:
        video.retention_5s = near_5[0]["retention_pct"]
    await db.commit()
    return created


async def append_comments(db: AsyncSession, video_id: str, items: list[dict[str, Any]]) -> int:
    """批量导入评论并自动打上意图与情感标签。"""
    video = await db.get(Video, video_id)
    if not video:
        raise ValueError("视频不存在")
    count = 0
    for it in items:
        content = str(it.get("content", "")).strip()
        if not content:
            continue
        intent, sentiment = classify_comment_intent(content)
        db.add(
            VideoComment(
                video_id=video_id,
                external_id=it.get("external_id"),
                content=content,
                likes=int(it.get("likes") or 0),
                intent_tag=intent,
                sentiment=sentiment,
            )
        )
        count += 1
    await db.commit()
    return count


async def build_video_timeline_dict(db: AsyncSession, video_id: str) -> dict[str, Any]:
    """组装多轨时间轴完整视图（视频信息 + 镜头 + 字幕/冷场 + 留存曲线 + 评论 + 最新拉片报告）。"""
    video = await db.get(Video, video_id)
    if not video:
        raise ValueError("视频不存在")

    shots = (
        await db.execute(select(VideoShot).where(VideoShot.video_id == video_id).order_by(VideoShot.shot_index))
    ).scalars().all()
    transcripts = (
        await db.execute(select(TranscriptSegment).where(TranscriptSegment.video_id == video_id).order_by(TranscriptSegment.start_sec))
    ).scalars().all()
    retentions = (
        await db.execute(select(RetentionPoint).where(RetentionPoint.video_id == video_id).order_by(RetentionPoint.time_sec))
    ).scalars().all()
    comments = (
        await db.execute(select(VideoComment).where(VideoComment.video_id == video_id).order_by(VideoComment.likes.desc()))
    ).scalars().all()
    latest_report = (
        await db.execute(
            select(TeardownReport).where(TeardownReport.video_id == video_id).order_by(TeardownReport.created_at.desc()).limit(1)
        )
    ).scalar_one_or_none()

    return {
        "video": {
            "id": video.id,
            "title": video.title,
            "purpose": video.purpose,
            "source_type": video.source_type,
            "duration_sec": video.duration_sec,
            "shot_count": video.shot_count,
            "avg_shot_sec": video.avg_shot_sec,
            "cut_count_first_5s": video.cut_count_first_5s,
            "speech_rate_cps": video.speech_rate_cps,
            "silence_ratio": video.silence_ratio,
            "views": video.views,
            "likes": video.likes,
            "completion_rate": video.completion_rate,
            "retention_5s": video.retention_5s,
            "status": video.status,
            "is_demo": video.is_demo,
            "tags": video.tags or [],
            "has_report": latest_report is not None,
            "latest_hook_score": latest_report.hook_score if latest_report else None,
            "created_at": video.created_at,
        },
        "video_stream_url": f"/api/videos/{video.id}/stream" if video.file_path else None,
        "shooting_constraints": video.shooting_constraints or {},
        "shots": [
            {
                "id": s.id,
                "shot_index": s.shot_index,
                "start_sec": s.start_sec,
                "end_sec": s.end_sec,
                "duration_sec": s.duration_sec,
                "keyframe_url": f"/api/videos/{video.id}/frames/{Path(s.keyframe_path).name}" if s.keyframe_path else None,
                "framing": s.framing,
                "visual_summary": s.visual_summary,
                "on_screen_text": s.on_screen_text,
                "visual_hook_present": s.visual_hook_present,
                "motion_score": s.motion_score,
            }
            for s in shots
        ],
        "transcripts": [
            {
                "id": t.id,
                "seg_index": t.seg_index,
                "start_sec": t.start_sec,
                "end_sec": t.end_sec,
                "text": t.text,
                "speech_rate_cps": t.speech_rate_cps,
                "is_silence_gap": t.is_silence_gap,
                "energy_db": t.energy_db,
            }
            for t in transcripts
        ],
        "retentions": [
            {
                "id": r.id,
                "time_sec": r.time_sec,
                "retention_pct": r.retention_pct,
                "slope_delta": r.slope_delta,
                "is_drop_hotspot": r.is_drop_hotspot,
                "metric_name": r.metric_name,
            }
            for r in retentions
        ],
        "comments": [
            {
                "id": c.id,
                "content": c.content,
                "likes": c.likes,
                "intent_tag": c.intent_tag,
                "sentiment": c.sentiment,
            }
            for c in comments
        ],
        "latest_report": (
            {
                "id": latest_report.id,
                "video_id": latest_report.video_id,
                "route_mode": latest_report.route_mode,
                "summary": latest_report.summary,
                "hook_score": latest_report.hook_score,
                "pacing_score": latest_report.pacing_score,
                "structure_score": latest_report.structure_score,
                "timeline_markers": latest_report.timeline_markers or [],
                "hook_diagnosis": latest_report.hook_diagnosis or {},
                "drop_attributions": latest_report.drop_attributions or [],
                "action_items": latest_report.action_items or [],
                "referenced_pattern_ids": latest_report.referenced_pattern_ids or [],
                "critic_passed": latest_report.critic_passed,
                "critic_notes": latest_report.critic_notes,
                "critic_rounds": latest_report.critic_rounds,
                "trace_id": latest_report.trace_id,
                "created_at": latest_report.created_at,
            }
            if latest_report
            else None
        ),
    }
