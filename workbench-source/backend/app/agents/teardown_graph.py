"""短视频 AI 视听联合拉片复盘 LangGraph 状态图。

核心拓扑：
  prepare_context
        │
        ▼
  visual_logger        (若处于 dual_relay 且镜头缺少画面场记，调用国产视觉模型补全)
        │
        ▼
  rag_benchmark_retrieve (Hybrid RAG: FTS5 BM25 + Vector RRF 召回同品类爆款积木)
        │
        ▼
  diagnose_and_plan  ◄────────┐ (若 Critic 拦截，携带修改意见回流重修)
        │                     │
        ▼                     │
  critic_review ──[未通过]─────┘
        │
     [通过/达上限]
        ▼
       END
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, AsyncGenerator, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm_router import (
    RouteCapability,
    call_openai_compatible_chat,
    describe_keyframe_batch_with_vlm,
    extract_json_payload,
    resolve_capabilities,
)
from app.core.skills_loader import load_skill_prompt
from app.db.models import (
    AgentTrace,
    RetentionPoint,
    TeardownReport,
    TranscriptSegment,
    Video,
    VideoComment,
    VideoShot,
)
from app.rag.hybrid_search import hybrid_search_patterns


# 严禁出现的空话套话黑名单（确定性 Critic 规则之一）
CLICHE_PHRASES = (
    "提升视频整体质量",
    "优化开头吸引力即可",
    "继续加油",
    "注意提升内容质量",
    "建议增强画面冲击力",
)


class TeardownState(TypedDict, total=False):
    video_id: str
    video_title: str
    duration_sec: float
    route_mode: str
    route_notes: list[str]
    timeline_payload: dict[str, Any]
    shooting_constraints: dict[str, Any]
    rag_patterns: list[dict[str, Any]]
    draft_report: dict[str, Any]
    critic_passed: bool
    critic_notes: str
    critic_rounds: int
    max_critic_rounds: int
    trace_steps: list[dict[str, Any]]
    total_input_tokens: int
    total_output_tokens: int
    total_cost_cny: float


def _format_ts(sec: float) -> str:
    m = int(sec // 60)
    s = sec - m * 60
    return f"{m:02d}:{s:04.1f}"


def _build_demo_teardown(state: TeardownState) -> dict[str, Any]:
    """内置高仿真演示拉片输出（严格引用该视频的真实镜头、字幕、冷场与留存掉点，绝不编造不存在的时间）。"""
    tl = state["timeline_payload"]
    shots: list[dict[str, Any]] = tl.get("shots", [])
    transcripts: list[dict[str, Any]] = tl.get("transcripts", [])
    retentions: list[dict[str, Any]] = tl.get("retentions", [])
    comments: list[dict[str, Any]] = tl.get("comments", [])
    rag_patterns: list[dict[str, Any]] = state.get("rag_patterns", [])
    stats: dict[str, Any] = tl.get("stats", {})
    duration = float(state.get("duration_sec") or 36.0)

    first_shot = shots[0] if shots else {"shot_index": 1, "start_sec": 0.0, "end_sec": min(4.0, duration), "visual_summary": "开场画面"}
    first_seg = transcripts[0] if transcripts else {"start_sec": 0.0, "end_sec": 3.5, "text": "开场口播"}
    hotspots = [r for r in retentions if r.get("is_drop_hotspot")]
    silences = [t for t in transcripts if t.get("is_silence_gap")]
    top_comment = comments[0] if comments else None

    cut_5s = int(stats.get("cut_count_first_5s", 0))
    avg_shot = float(stats.get("avg_shot_sec", 4.0))
    hook_score = 54 if cut_5s <= 1 else 74
    pacing_score = 62 if silences or avg_shot > 5.0 else 80
    structure_score = 72 if len(shots) >= 4 else 60

    markers: list[dict[str, Any]] = [
        {
            "time_sec": round(float(first_shot.get("start_sec", 0.0)), 1),
            "end_sec": round(float(first_shot.get("end_sec", 3.5)), 1),
            "severity": "critical" if hook_score < 65 else "warning",
            "tag": "黄金3秒钩子",
            "title": "开场信息释放偏慢，首帧未先亮结果" if hook_score < 65 else "开头切入较快，但结果对比可更强",
            "detail": (
                f"[{_format_ts(first_shot.get('start_sec', 0))}-{_format_ts(first_shot.get('end_sec', 3.5))} | 镜头#{first_shot.get('shot_index', 1)}] "
                f"观测事实：前 5 秒切镜仅 {cut_5s} 次，画面为「{first_shot.get('visual_summary', '固定中景')}」，"
                f"首句台词「{first_seg.get('text', '')[:28]}」。归因推断：观众在前 3 秒尚未看到最终成果对比，缺乏停留预期。"
            ),
            "citation": f"[{_format_ts(first_shot.get('start_sec', 0))} | 镜头#{first_shot.get('shot_index', 1)}]",
        }
    ]

    drop_attributions: list[dict[str, Any]] = []
    for idx, hs in enumerate(hotspots[:3], start=1):
        t = float(hs["time_sec"])
        delta = float(hs["slope_delta"])
        matched_shot = next((s for s in shots if s["start_sec"] <= t <= s["end_sec"]), shots[min(idx, len(shots) - 1)] if shots else first_shot)
        matched_seg = next((seg for seg in transcripts if seg["start_sec"] <= t <= seg["end_sec"]), None)
        seg_hint = f"此时口播「{matched_seg['text'][:24]}」" if matched_seg else "此时口播信息密度偏低"
        comment_hint = f"，且 [评论#1] 提到「{top_comment['content'][:26]}」" if (top_comment and idx == 1) else ""

        drop_attributions.append(
            {
                "time_sec": t,
                "drop_pct": delta,
                "observation": (
                    f"[{_format_ts(t)} | 镜头#{matched_shot.get('shot_index', 1)}] 留存相对上一采样点变化 {delta:+.1f}%；"
                    f"画面为「{matched_shot.get('visual_summary', '持续同景别展示')}」，{seg_hint}{comment_hint}。"
                ),
                "hypothesis": (
                    "待验证归因：该区间处于准备过程/铺垫过渡阶段，缺少视觉反转或清晰收益承诺，易触发手指划走。"
                    if t < 12
                    else "待验证归因：中段信息推进放缓且缺少关键细节特写或数据证明，导致兴趣衰减。"
                ),
                "fix": (
                    f"裁剪 [{_format_ts(max(0, t - 1.5))}-{_format_ts(min(duration, t + 1.5))}] 冗余过程，插入 1.5 秒成品特写或前后同框分屏，并在画面中上方加 8 字以内的核心结果大字。"
                ),
                "citation": f"[{_format_ts(t)} | 镜头#{matched_shot.get('shot_index', 1)}]",
            }
        )
        markers.append(
            {
                "time_sec": t,
                "end_sec": min(duration, round(t + 2.0, 1)),
                "severity": "critical",
                "tag": f"留存掉点 {delta:+.0f}%",
                "title": f"{_format_ts(t)} 处观众集中划走",
                "detail": drop_attributions[-1]["observation"] + " " + drop_attributions[-1]["fix"],
                "citation": f"[{_format_ts(t)} | 镜头#{matched_shot.get('shot_index', 1)}]",
            }
        )

    if silences:
        sil = silences[0]
        markers.append(
            {
                "time_sec": sil["start_sec"],
                "end_sec": sil["end_sec"],
                "severity": "warning",
                "tag": "声学冷场",
                "title": f"检测到 {round(sil['end_sec'] - sil['start_sec'], 2)}s 静默断层",
                "detail": f"[{_format_ts(sil['start_sec'])}-{_format_ts(sil['end_sec'])}] 观测事实：出现明显声学静默停顿。建议在剪辑中切掉气口（Jump Cut）并加轻快音效过渡。",
                "citation": f"[{_format_ts(sil['start_sec'])} | 声学冷场]",
            }
        )

    best_shot = shots[-2] if len(shots) >= 3 else (shots[-1] if shots else first_shot)
    markers.append(
        {
            "time_sec": round(float(best_shot.get("start_sec", duration * 0.6)), 1),
            "end_sec": round(float(best_shot.get("end_sec", duration * 0.8)), 1),
            "severity": "good",
            "tag": "高价值镜头",
            "title": "适合前移至开场首帧的强结果镜头",
            "detail": f"[{_format_ts(best_shot.get('start_sec', 0))} | 镜头#{best_shot.get('shot_index', 1)}] 画面展示核心成果「{best_shot.get('visual_summary', '成果展示')}」，强烈建议倒叙剪切 1.8 秒放进 00:00.0 作为视觉钩子。",
            "citation": f"[{_format_ts(best_shot.get('start_sec', 0))} | 镜头#{best_shot.get('shot_index', 1)}]",
        }
    )

    ref_hint = f"参考爆款积木《{rag_patterns[0]['title']}》的「{rag_patterns[0]['hook_type']}」结构" if rag_patterns else "采用结果前置倒叙结构"
    action_items = [
        {
            "priority": "P0",
            "operation": "倒叙前置 + 删减铺垫",
            "time_range": f"00:00.0 - {_format_ts(min(4.0, duration))}",
            "before": f"原画面：{first_shot.get('visual_summary', '静态准备过程')}；原首句：{first_seg.get('text', '常规开场')}",
            "after": f"改法（{ref_hint}）：首帧直接切入 [{_format_ts(best_shot.get('start_sec', 0))} | 镜头#{best_shot.get('shot_index', 1)}] 前后对比画面 1.8 秒，花字写「别再白花冤枉钱，30秒看前后差距」，首句直接抛反差结果。",
            "expected_impact": "压缩前 3 秒无效等待，重点修复开头留存陡降",
        },
        {
            "priority": "P1",
            "operation": "补拍细节证明镜头",
            "time_range": f"{_format_ts(duration * 0.35)} - {_format_ts(duration * 0.55)}",
            "before": "中段单一景别口播偏长，缺少特写与量化参数对照",
            "after": (
                f"针对评论高频疑问「{top_comment['content'][:24]}」" if top_comment else "针对中段信息空转"
            ) + "，一人用手机俯拍补 2 个 2 秒特写（尺寸标尺对比 + 实际操作特写），口播同步给出明确适用边界。",
            "expected_impact": "回应观众核心异议，提升中段留存与评论区正向互动",
        },
        {
            "priority": "P2",
            "operation": "剪去气口冷场 + 改写结尾互动钩子",
            "time_range": f"{_format_ts(max(0, duration - 5.0))} - {_format_ts(duration)}",
            "before": "结尾提前预告结束，易导致最后 5 秒完播滑坡",
            "after": "删掉「以上就是今天分享」等结束信号词，最后 3 秒直接抛二选一提问（如「你家抽屉是哪种尺寸？评论区扣 1 或 2 我出下期」）。",
            "expected_impact": "拉高整体完播率与评论互动率",
        },
    ]

    return {
        "summary": (
            f"【演示模式 · 基于真实时间轴特征生成】本条视频总长 {duration:.1f}s，共 {len(shots)} 个镜头（平均 {avg_shot:.1f}s/镜，前 5 秒切镜 {cut_5s} 次）。"
            f"核心问题集中在开头 0–4s 释放结果过慢导致留存流失，以及中段缺少证明特写；建议采用倒叙结果前置 + 补拍 2 组近景对比镜头，单人手机即可在 15 分钟内完成重剪补拍。"
        ),
        "hook_score": hook_score,
        "pacing_score": pacing_score,
        "structure_score": structure_score,
        "hook_diagnosis": {
            "first_3s_verdict": "开场偏慢热，首帧缺少前后对比或结果冲击",
            "cut_count_first_5s": cut_5s,
            "visual_hook_found": bool(first_shot.get("visual_hook_present")),
            "rewrite_hooks": [
                "【结果前置版】花 19 块钱，怎么让乱成灾难的抽屉多塞两倍东西？先看最终对比！",
                "【反常识打脸版】别再买网红亚克力收纳盒了，90% 的人尺寸买错直接吃灰，看这 3 步避坑！",
                "【痛点直击版】抽屉一拉就卡死？不用花大钱定制，我用手机带你 30 秒抄作业！",
            ],
        },
        "drop_attributions": drop_attributions,
        "timeline_markers": sorted(markers, key=lambda m: float(m.get("time_sec", 0.0))),
        "action_items": action_items,
    }


def _deterministic_critic_check(report: dict[str, Any], duration_sec: float, constraints: dict[str, Any]) -> tuple[bool, list[str]]:
    """确定性审片官 Critic：校验空话套话、证据溯源、时间戳越界与拍摄约束冲突。"""
    issues: list[str] = []
    blob = json.dumps(report, ensure_ascii=False)

    for phrase in CLICHE_PHRASES:
        if phrase in blob:
            issues.append(f"包含空泛套话「{phrase}」，请替换为具体到镜头与台词的改法。")

    markers = report.get("timeline_markers") or []
    if not markers:
        issues.append("缺少 timeline_markers 时间轴标注气泡，前端无法联动画面。")
    else:
        for m in markers:
            t = float(m.get("time_sec", -1))
            if t < 0 or (duration_sec > 0 and t > duration_sec + 1.0):
                issues.append(f"气泡时间戳 {t}s 超出视频实际时长 {duration_sec}s。")

    # 检查证据引用（必须出现时间戳或镜头/评论引用）
    if not re.search(r"(\d{2}:\d{2}|镜头#|评论#|声学冷场)", blob):
        issues.append("结论缺少证据溯源（未引用具体时间戳、镜头编号或评论编号）。")

    actions = report.get("action_items") or []
    if len(actions) < 2:
        issues.append("可执行改法 action_items 少于 2 条，请给出具体的删减/前置/补拍方案。")

    # 拍摄条件冲突检查
    budget = str(constraints.get("budget", ""))
    crew = str(constraints.get("crew", ""))
    if ("0" in budget or "零预算" in budget or "一人" in crew) and any(
        bad in blob for bad in ("请专业演员", "租用摄影棚", "无人机航拍", "雇佣团队")
    ):
        issues.append("改法违背了用户声明的低预算/单人拍摄条件，请改为手机单人可执行动作。")

    return len(issues) == 0, issues


def build_teardown_graph(db: AsyncSession, cap: RouteCapability):
    """构建并返回编译后的 LangGraph 拉片复盘 StateGraph。"""

    async def prepare_context(state: TeardownState) -> TeardownState:
        t0 = time.perf_counter()
        video = await db.get(Video, state["video_id"])
        if not video:
            raise ValueError(f"视频不存在: {state['video_id']}")

        shots = (
            await db.execute(select(VideoShot).where(VideoShot.video_id == video.id).order_by(VideoShot.shot_index))
        ).scalars().all()
        transcripts = (
            await db.execute(
                select(TranscriptSegment).where(TranscriptSegment.video_id == video.id).order_by(TranscriptSegment.start_sec)
            )
        ).scalars().all()
        retentions = (
            await db.execute(
                select(RetentionPoint).where(RetentionPoint.video_id == video.id).order_by(RetentionPoint.time_sec)
            )
        ).scalars().all()
        comments = (
            await db.execute(
                select(VideoComment).where(VideoComment.video_id == video.id).order_by(VideoComment.likes.desc()).limit(25)
            )
        ).scalars().all()

        timeline_payload = {
            "video_id": video.id,
            "title": video.title,
            "duration_sec": video.duration_sec,
            "stats": {
                "shot_count": len(shots),
                "avg_shot_sec": video.avg_shot_sec,
                "cut_count_first_5s": video.cut_count_first_5s,
                "speech_rate_cps": video.speech_rate_cps,
                "silence_ratio": video.silence_ratio,
                "views": video.views,
                "likes": video.likes,
                "completion_rate": video.completion_rate,
                "retention_5s": video.retention_5s,
            },
            "shots": [
                {
                    "id": s.id,
                    "shot_index": s.shot_index,
                    "start_sec": s.start_sec,
                    "end_sec": s.end_sec,
                    "duration_sec": s.duration_sec,
                    "keyframe_path": s.keyframe_path,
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
                    "seg_index": t.seg_index,
                    "start_sec": t.start_sec,
                    "end_sec": t.end_sec,
                    "text": t.text,
                    "speech_rate_cps": t.speech_rate_cps,
                    "is_silence_gap": t.is_silence_gap,
                }
                for t in transcripts
            ],
            "retentions": [
                {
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
                    "idx": i + 1,
                    "content": c.content,
                    "likes": c.likes,
                    "intent_tag": c.intent_tag,
                }
                for i, c in enumerate(comments)
            ],
        }

        step = {
            "node": "prepare_context",
            "label": "汇总多轨视听时间轴与能力路由",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
            "model": "deterministic",
            "summary": f"已加载 {len(shots)} 镜头 / {len(transcripts)} 字幕 / {len(retentions)} 留存点 / {len(comments)} 评论，路由模式：{cap.mode}",
        }
        return {
            "video_title": video.title,
            "duration_sec": video.duration_sec,
            "route_mode": cap.mode,
            "route_notes": cap.notes,
            "timeline_payload": timeline_payload,
            "shooting_constraints": video.shooting_constraints or {},
            "critic_rounds": 0,
            "max_critic_rounds": 2,
            "trace_steps": [step],
            "total_input_tokens": 0,
            "total_output_tokens": 0,
            "total_cost_cny": 0.0,
        }

    async def visual_logger(state: TeardownState) -> TeardownState:
        """第 2 层：当配置了视觉模型且镜头缺少场记描述时，调用国内视觉小模型做客观画面场记。"""
        t0 = time.perf_counter()
        steps = list(state.get("trace_steps", []))
        tl = dict(state["timeline_payload"])
        shots = list(tl.get("shots", []))
        in_tok = state.get("total_input_tokens", 0)
        out_tok = state.get("total_output_tokens", 0)
        cost = state.get("total_cost_cny", 0.0)

        need_vlm = [s for s in shots if s.get("keyframe_path") and not (s.get("visual_summary") or "").strip()]
        if cap.vision and need_vlm:
            batch = [
                {
                    "shot_index": s["shot_index"],
                    "start_sec": s["start_sec"],
                    "end_sec": s["end_sec"],
                    "frame_path": s["keyframe_path"],
                }
                for s in need_vlm[:14]
            ]
            try:
                described, call_res = await describe_keyframe_batch_with_vlm(cap.vision, batch)
                by_idx = {int(d.get("shot_index", -1)): d for d in described if isinstance(d, dict)}
                updated_count = 0
                for s in shots:
                    d = by_idx.get(int(s["shot_index"]))
                    if not d:
                        continue
                    s["framing"] = str(d.get("framing") or s["framing"])
                    s["visual_summary"] = str(d.get("visual_summary") or "")
                    s["on_screen_text"] = str(d.get("on_screen_text") or "")
                    s["visual_hook_present"] = bool(d.get("visual_hook_present", False))
                    db_shot = await db.get(VideoShot, s["id"])
                    if db_shot:
                        db_shot.framing = s["framing"]
                        db_shot.visual_summary = s["visual_summary"]
                        db_shot.on_screen_text = s["on_screen_text"]
                        db_shot.visual_hook_present = s["visual_hook_present"]
                    updated_count += 1
                await db.commit()
                tl["shots"] = shots
                in_tok += call_res.input_tokens
                out_tok += call_res.output_tokens
                cost += call_res.estimated_cost_cny
                steps.append(
                    {
                        "node": "visual_logger",
                        "label": "视觉小模型场记转译",
                        "duration_ms": call_res.duration_ms,
                        "model": cap.vision.model_id,
                        "input_tokens": call_res.input_tokens,
                        "output_tokens": call_res.output_tokens,
                        "cost_cny": call_res.estimated_cost_cny,
                        "summary": f"已为 {updated_count} 个关键镜头生成客观画面与花字描述",
                    }
                )
            except Exception as exc:
                steps.append(
                    {
                        "node": "visual_logger",
                        "label": "视觉场记降级",
                        "duration_ms": int((time.perf_counter() - t0) * 1000),
                        "model": cap.vision.model_id,
                        "summary": f"视觉模型调用异常已自动降级为节奏特征分析：{exc}",
                    }
                )
        else:
            reason = (
                "全部镜头已有画面场记描述，复用缓存节省 Token"
                if not need_vlm
                else "当前未配置视觉模型，跳过图像转译并自动走节奏+口播分析通道"
            )
            steps.append(
                {
                    "node": "visual_logger",
                    "label": "视觉场记检查",
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                    "model": "skipped",
                    "summary": reason,
                }
            )

        return {
            "timeline_payload": tl,
            "trace_steps": steps,
            "total_input_tokens": in_tok,
            "total_output_tokens": out_tok,
            "total_cost_cny": round(cost, 6),
        }

    async def rag_benchmark_retrieve(state: TeardownState) -> TeardownState:
        """Hybrid RAG：BM25 + 向量 RRF 混合检索同品类爆款积木作为改进参考。"""
        t0 = time.perf_counter()
        steps = list(state.get("trace_steps", []))
        tl = state["timeline_payload"]
        first_text = " ".join(seg["text"] for seg in tl.get("transcripts", [])[:3])
        query = f"{state.get('video_title', '')} {first_text}".strip()

        hits = await hybrid_search_patterns(
            db=db,
            query=query,
            top_k=3,
            embedding_profile=cap.embedding,
        )
        rag_items = [
            {
                "id": h["pattern"].id,
                "title": h["pattern"].title,
                "category": h["pattern"].category,
                "hook_type": h["pattern"].hook_type,
                "hook_formula": h["pattern"].hook_formula,
                "pacing_style": h["pattern"].pacing_style,
                "score": h["score"],
                "match_channel": h["match_channel"],
            }
            for h in hits
        ]
        steps.append(
            {
                "node": "rag_benchmark_retrieve",
                "label": "Hybrid RAG 爆款积木检索",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
                "model": cap.embedding.model_id if cap.embedding else "fts5_bm25+local_vec_rrf",
                "summary": f"通过 RRF 融合召回 {len(rag_items)} 条同结构爆款积木"
                + (f"（Top1: {rag_items[0]['title']} / {rag_items[0]['match_channel']}）" if rag_items else ""),
            }
        )
        return {"rag_patterns": rag_items, "trace_steps": steps}

    async def diagnose_and_plan(state: TeardownState) -> TeardownState:
        """第 3 层：加载统一 video-teardown Skill + rubric，由强推理大脑输出结构化拉片复盘。"""
        t0 = time.perf_counter()
        steps = list(state.get("trace_steps", []))
        rounds = int(state.get("critic_rounds", 0)) + 1
        in_tok = state.get("total_input_tokens", 0)
        out_tok = state.get("total_output_tokens", 0)
        cost = state.get("total_cost_cny", 0.0)

        if not cap.reasoning:
            if cap.mode != "demo":
                raise RuntimeError("尚未配置可用的推理模型 API Key。请先在「设置与观测」中填写 DeepSeek / 通义千问 / 豆包等国内 Key，或通过 MCP 使用外部 AI Agent 分析。")
            draft = _build_demo_teardown(state)
            steps.append(
                {
                    "node": "diagnose_and_plan",
                    "label": f"导演级拉片诊断（第 {rounds} 轮 · 演示引擎）",
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                    "model": "sprivo-demo-engine",
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cost_cny": 0.0,
                    "summary": f"生成 {len(draft['timeline_markers'])} 个时间轴标注气泡与 {len(draft['action_items'])} 条可执行改法",
                }
            )
            return {
                "draft_report": draft,
                "critic_rounds": rounds,
                "trace_steps": steps,
            }

        skill_prompt = load_skill_prompt("video-teardown")
        critic_feedback = state.get("critic_notes", "")
        revision_hint = f"\n\n【上一轮审片官打回意见，本次必须全部修正】\n{critic_feedback}" if critic_feedback else ""

        compact_tl = {
            "title": state["timeline_payload"]["title"],
            "duration_sec": state["timeline_payload"]["duration_sec"],
            "stats": state["timeline_payload"]["stats"],
            "shots": [
                {k: v for k, v in s.items() if k not in ("id", "keyframe_path")}
                for s in state["timeline_payload"].get("shots", [])
            ],
            "transcripts": state["timeline_payload"].get("transcripts", [])[:45],
            "retentions": state["timeline_payload"].get("retentions", []),
            "comments": state["timeline_payload"].get("comments", [])[:15],
            "shooting_constraints": state.get("shooting_constraints", {}),
            "reference_viral_patterns": state.get("rag_patterns", []),
        }

        user_prompt = (
            "请严格按照系统 Skill 方法论和量化标准，对以下短视频全息时间轴进行深度拉片复盘，并只输出一个合法 JSON 对象：\n"
            "{\n"
            '  "summary": "120字以内核心诊断总结（点明最痛病灶与第一优先改法）",\n'
            '  "hook_score": 0-100整数,\n'
            '  "pacing_score": 0-100整数,\n'
            '  "structure_score": 0-100整数,\n'
            '  "hook_diagnosis": {\n'
            '    "first_3s_verdict": "黄金3秒体检结论",\n'
            '    "cut_count_first_5s": 整数,\n'
            '    "visual_hook_found": 布尔值,\n'
            '    "rewrite_hooks": ["3条可直接念的新开头台词"]\n'
            "  },\n"
            '  "drop_attributions": [{"time_sec": float, "drop_pct": float, "observation": "含[时间戳|镜头#]证据的客观事实", "hypothesis": "待验证归因", "fix": "具体镜头级改法", "citation": "[00:03.2 | 镜头#1]"}],\n'
            '  "timeline_markers": [{"time_sec": float, "end_sec": float, "severity": "critical|warning|good", "tag": "简短标签", "title": "气泡标题", "detail": "含证据溯源的说明与改法", "citation": "[00:00.0 | 镜头#1]"}],\n'
            '  "action_items": [{"priority": "P0|P1|P2", "operation": "操作类型", "time_range": "00:00.0 - 00:04.0", "before": "原画面与台词", "after": "改后具体画面+花字+台词", "expected_impact": "预期改善指标"}]\n'
            "}\n\n"
            f"输入视频全息时间轴数据：\n{json.dumps(compact_tl, ensure_ascii=False)}"
            f"{revision_hint}"
        )

        call_res = await call_openai_compatible_chat(
            profile=cap.reasoning,
            messages=[
                {"role": "system", "content": skill_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.3,
            max_tokens=3200,
            json_mode=True,
        )
        draft = extract_json_payload(call_res.content)
        in_tok += call_res.input_tokens
        out_tok += call_res.output_tokens
        cost += call_res.estimated_cost_cny
        steps.append(
            {
                "node": "diagnose_and_plan",
                "label": f"导演级拉片诊断（第 {rounds} 轮）",
                "duration_ms": call_res.duration_ms,
                "model": cap.reasoning.model_id,
                "input_tokens": call_res.input_tokens,
                "output_tokens": call_res.output_tokens,
                "cost_cny": call_res.estimated_cost_cny,
                "summary": f"产出 {len(draft.get('timeline_markers', []))} 个时间轴气泡与 {len(draft.get('action_items', []))} 条可执行改法",
            }
        )
        return {
            "draft_report": draft,
            "critic_rounds": rounds,
            "trace_steps": steps,
            "total_input_tokens": in_tok,
            "total_output_tokens": out_tok,
            "total_cost_cny": round(cost, 6),
        }

    async def critic_review(state: TeardownState) -> TeardownState:
        """独立审片官 Critic：拦截空话套话、缺证据溯源、时间戳越界与拍摄约束违背。"""
        t0 = time.perf_counter()
        steps = list(state.get("trace_steps", []))
        draft = state.get("draft_report", {})
        passed, issues = _deterministic_critic_check(
            draft,
            duration_sec=float(state.get("duration_sec") or 0.0),
            constraints=state.get("shooting_constraints") or {},
        )
        notes = "质检全部通过：含具体时间戳证据溯源、无空泛套话、符合拍摄约束。" if passed else "；".join(issues)
        steps.append(
            {
                "node": "critic_review",
                "label": "Critic 审片官红线质检",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
                "model": "rule_critic",
                "summary": f"{'✅ 通过' if passed else '⚠️ 打回重修'}：{notes}",
            }
        )
        return {
            "critic_passed": passed,
            "critic_notes": notes,
            "trace_steps": steps,
        }

    def should_retry(state: TeardownState) -> str:
        if state.get("critic_passed", True):
            return END
        if int(state.get("critic_rounds", 1)) >= int(state.get("max_critic_rounds", 2)):
            return END
        return "diagnose_and_plan"

    workflow = StateGraph(TeardownState)
    workflow.add_node("prepare_context", prepare_context)
    workflow.add_node("visual_logger", visual_logger)
    workflow.add_node("rag_benchmark_retrieve", rag_benchmark_retrieve)
    workflow.add_node("diagnose_and_plan", diagnose_and_plan)
    workflow.add_node("critic_review", critic_review)

    workflow.set_entry_point("prepare_context")
    workflow.add_edge("prepare_context", "visual_logger")
    workflow.add_edge("visual_logger", "rag_benchmark_retrieve")
    workflow.add_edge("rag_benchmark_retrieve", "diagnose_and_plan")
    workflow.add_edge("diagnose_and_plan", "critic_review")
    workflow.add_conditional_edges("critic_review", should_retry, {"diagnose_and_plan": "diagnose_and_plan", END: END})

    return workflow.compile()


async def run_teardown_stream(
    db: AsyncSession,
    video_id: str,
) -> AsyncGenerator[dict[str, Any], None]:
    """流式运行 LangGraph 拉片图，逐节点推送 SSE 事件，并在结束时落库 TeardownReport 与 AgentTrace。"""
    t_all = time.perf_counter()
    cap = await resolve_capabilities(db)
    trace = AgentTrace(
        workflow_name="video_teardown",
        target_id=video_id,
        status="running",
        route_mode=cap.mode,
        steps=[],
    )
    db.add(trace)
    await db.commit()
    await db.refresh(trace)

    yield {
        "event": "start",
        "data": {"trace_id": trace.id, "route_mode": cap.mode, "notes": cap.notes},
    }

    graph = build_teardown_graph(db, cap)
    final_state: dict[str, Any] = {"video_id": video_id}

    try:
        async for update in graph.astream({"video_id": video_id}, stream_mode="updates"):
            for node_name, node_delta in update.items():
                final_state.update(node_delta)
                node_steps = node_delta.get("trace_steps") or []
                latest_step = node_steps[-1] if node_steps else {"node": node_name, "label": node_name}
                yield {
                    "event": "node_update",
                    "data": {
                        "node": node_name,
                        "step": latest_step,
                        "route_mode": final_state.get("route_mode", cap.mode),
                    },
                }

        draft = final_state.get("draft_report") or {}
        total_ms = int((time.perf_counter() - t_all) * 1000)

        trace.status = "completed"
        trace.route_mode = final_state.get("route_mode", cap.mode)
        trace.total_duration_ms = total_ms
        trace.total_input_tokens = int(final_state.get("total_input_tokens", 0))
        trace.total_output_tokens = int(final_state.get("total_output_tokens", 0))
        trace.estimated_cost_cny = float(final_state.get("total_cost_cny", 0.0))
        trace.critic_retries = max(0, int(final_state.get("critic_rounds", 1)) - 1)
        trace.steps = final_state.get("trace_steps", [])

        report = TeardownReport(
            video_id=video_id,
            route_mode=trace.route_mode,
            summary=str(draft.get("summary", "")),
            hook_score=int(draft.get("hook_score", 60)),
            pacing_score=int(draft.get("pacing_score", 65)),
            structure_score=int(draft.get("structure_score", 65)),
            timeline_markers=draft.get("timeline_markers", []),
            hook_diagnosis=draft.get("hook_diagnosis", {}),
            drop_attributions=draft.get("drop_attributions", []),
            action_items=draft.get("action_items", []),
            referenced_pattern_ids=[p["id"] for p in final_state.get("rag_patterns", [])],
            critic_passed=bool(final_state.get("critic_passed", True)),
            critic_notes=str(final_state.get("critic_notes", "")),
            critic_rounds=int(final_state.get("critic_rounds", 1)),
            trace_id=trace.id,
        )
        db.add(report)
        await db.commit()
        await db.refresh(report)

        yield {
            "event": "completed",
            "data": {
                "report_id": report.id,
                "trace_id": trace.id,
                "total_duration_ms": total_ms,
                "estimated_cost_cny": trace.estimated_cost_cny,
            },
        }
    except Exception as exc:
        trace.status = "failed"
        trace.error_message = str(exc)
        trace.total_duration_ms = int((time.perf_counter() - t_all) * 1000)
        await db.commit()
        yield {"event": "error", "data": {"message": str(exc), "trace_id": trace.id}}
