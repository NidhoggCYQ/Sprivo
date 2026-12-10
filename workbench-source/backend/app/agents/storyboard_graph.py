"""分镜画布生成（LangGraph 2 步生成 + 语速时长校验循环）、单卡局部重写与流式 AI 导演对话。"""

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
    extract_json_payload,
    resolve_capabilities,
    stream_openai_compatible_chat,
)
from app.core.skills_loader import load_skill_prompt
from app.db.models import (
    AgentTrace,
    ChatMessage,
    Storyboard,
    StoryboardCard,
    TeardownReport,
    TranscriptSegment,
    Video,
    VideoShot,
    ViralPattern,
)


class StoryboardState(TypedDict, total=False):
    title: str
    topic: str
    target_duration_sec: int
    shooting_constraints: dict[str, Any]
    source_report_summary: str
    reference_patterns: list[dict[str, Any]]
    cards: list[dict[str, Any]]
    critic_passed: bool
    critic_notes: str
    rounds: int
    steps: list[dict[str, Any]]
    input_tokens: int
    output_tokens: int
    cost_cny: float


def _demo_storyboard_cards(state: StoryboardState) -> list[dict[str, Any]]:
    topic = state.get("topic", "短视频实用教程")
    refs = state.get("reference_patterns", [])
    ref_label = f"参考爆款《{refs[0]['title']}》" if refs else "基于复盘 P0 倒叙改法"
    crew = (state.get("shooting_constraints") or {}).get("crew", "单人室内手机拍摄")

    return [
        {
            "segment_role": "hook",
            "duration_sec": 3.5,
            "framing": "俯拍特写（前后对比分屏）",
            "visual_script": f"0 秒直接展示「{topic}」的震撼前后对比成品，手部快速推开凌乱旧方案，展示整洁最终结果（{crew}可直接俯拍）。",
            "spoken_copy": "别再白花冤枉钱了，30 秒看懂怎么把痛点彻底搞定！",
            "on_screen_text": "30秒前后对比｜别再踩坑",
            "broll_note": "配 1 声清脆转场音效，零废话开场",
            "reference_citation": f"{ref_label} · 黄金3秒结果前置",
        },
        {
            "segment_role": "pain",
            "duration_sec": 7.5,
            "framing": "近景手持示范",
            "visual_script": "演示大众最常做错的动作导致卡顿/浪费，用红色叉号花字强化痛点共鸣。",
            "spoken_copy": "90% 的人一上来就买最贵的通用款，结果尺寸差两厘米根本塞不进，最后全堆在角落吃灰。",
            "on_screen_text": "❌ 盲买通用款＝直接吃灰",
            "broll_note": "画面 3.5 秒处切一次手部特写防视觉疲劳",
            "reference_citation": "修复原片 00:03.5 掉点 · 直击评论选型疑问",
        },
        {
            "segment_role": "demo",
            "duration_sec": 14.0,
            "framing": "中近景 3 步快切",
            "visual_script": "快速展示 3 步实操：第 1 步量内径、第 2 步分高频/低频区、第 3 步 20 元平替组合放入，每步切 1 个特写。",
            "spoken_copy": "记住这三步：先用卷尺量内径留 1 厘米余量；再把每天拿的东西放前排；最后用可伸缩隔板卡紧，一拉到底完全不位移。",
            "on_screen_text": "1量内径 → 2分频次 → 3卡紧固定",
            "broll_note": "配合右上角步骤进度条 1/3 → 3/3 提升完播",
            "reference_citation": f"{ref_label} · 三步结构化推进",
        },
        {
            "segment_role": "proof",
            "duration_sec": 10.0,
            "framing": "俯拍特写 + 参数清单贴纸",
            "visual_script": "把原本装不下的物品逐件放回，展示余出 40% 空间，并直接打出尺寸/花费清单回应评论质疑。",
            "spoken_copy": "实测同样 18 件物品放进去还多出一整排空位，整套下来不到 20 块，租房党搬家也能直接带走。",
            "on_screen_text": "实测多出 40% 空间｜总花费 ¥19.8",
            "broll_note": "屏幕停留 2 秒清晰参数表，拉升收藏与截图率",
            "reference_citation": "补拍细节证明镜头 · 回应价格与尺寸疑问",
        },
        {
            "segment_role": "cta",
            "duration_sec": 5.0,
            "framing": "近景自然收尾（无提前告别词）",
            "visual_script": "快速回放一次拉开抽屉的爽感镜头，叠加二选一互动问题卡片。",
            "spoken_copy": "你家最乱的是书桌抽屉还是衣柜？评论区扣 1 或 2，下期直接照着改造给你看。",
            "on_screen_text": "评论区扣 1书桌 / 2衣柜",
            "broll_note": "禁止说“以上就是本期分享”，防止末段掉完播",
            "reference_citation": "修复原片末段滑坡 · 二选一互动回钩",
        },
    ]


def _check_storyboard_pacing(cards: list[dict[str, Any]]) -> tuple[bool, str]:
    """确定性口播语速与分镜完整性校验（中文快节奏合理区间：2.0 ~ 6.2 字/秒）。"""
    if not cards or len(cards) < 3:
        return False, "分镜卡片少于 3 张，缺少完整起承转合。"
    issues: list[str] = []
    for idx, c in enumerate(cards, start=1):
        dur = max(1.0, float(c.get("duration_sec", 4.0)))
        copy = re.sub(r"\s+", "", str(c.get("spoken_copy", "")))
        if copy and len(copy) / dur > 6.5:
            issues.append(f"第 {idx} 镜口播 {len(copy)} 字但时长仅 {dur}s，语速过快念不完，请精简口播或拉长时长。")
        if not str(c.get("visual_script", "")).strip():
            issues.append(f"第 {idx} 镜缺少具体画面拍摄动作描述。")
    return len(issues) == 0, "；".join(issues) if issues else "口播字数与分镜时长匹配良好。"


async def generate_storyboard_with_langgraph(
    db: AsyncSession,
    title: str,
    topic: str,
    target_duration_sec: int,
    shooting_constraints: dict[str, Any],
    source_video_id: str | None = None,
    reference_pattern_ids: list[str] | None = None,
) -> Storyboard:
    """使用 LangGraph 状态图生成分镜画布（生成 → 语速/时长 Critic 校验 → 必要时自动微调），并持久化。"""
    t0 = time.perf_counter()
    cap = await resolve_capabilities(db)

    source_summary = ""
    if source_video_id:
        rep = (
            await db.execute(
                select(TeardownReport)
                .where(TeardownReport.video_id == source_video_id)
                .order_by(TeardownReport.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if rep:
            source_summary = f"复盘总结：{rep.summary}\n关键改法：{json.dumps(rep.action_items, ensure_ascii=False)}"

    ref_patterns: list[dict[str, Any]] = []
    for pid in reference_pattern_ids or []:
        p = await db.get(ViralPattern, pid)
        if p:
            ref_patterns.append(
                {
                    "id": p.id,
                    "title": p.title,
                    "hook_type": p.hook_type,
                    "hook_formula": p.hook_formula,
                    "structure_blocks": p.structure_blocks,
                    "visual_tactics": p.visual_tactics,
                }
            )

    async def draft_cards(state: StoryboardState) -> StoryboardState:
        st0 = time.perf_counter()
        rounds = int(state.get("rounds", 0)) + 1
        steps = list(state.get("steps", []))
        if not cap.reasoning:
            if cap.mode != "demo":
                raise RuntimeError("尚未配置可用的推理模型 API Key。请先在「设置与观测」中配置模型后再生成分镜。")
            cards = _demo_storyboard_cards(state)
            steps.append(
                {
                    "node": "draft_cards",
                    "label": f"分镜卡片生成（第 {rounds} 轮 · 演示引擎）",
                    "duration_ms": int((time.perf_counter() - st0) * 1000),
                    "model": "sprivo-demo-engine",
                    "summary": f"生成 {len(cards)} 张可执行分镜卡片",
                }
            )
            return {"cards": cards, "rounds": rounds, "steps": steps}

        skill_prompt = load_skill_prompt("storyboard-rewrite")
        feedback = f"\n\n上轮校验问题（务必修正）：{state.get('critic_notes')}" if state.get("critic_notes") else ""
        prompt = (
            f"请围绕选题生成一套约 {state['target_duration_sec']} 秒的短视频分镜卡片，严格返回 JSON：\n"
            '{"cards": [{"segment_role": "hook|pain|demo|proof|twist|cta", "duration_sec": float, '
            '"framing": "景别", "visual_script": "具体画面动作", "spoken_copy": "口播台词", '
            '"on_screen_text": "屏幕花字", "broll_note": "剪辑/音效/补拍提示", "reference_citation": "参考来源或修复点"}]}\n\n'
            f"标题：{state['title']}\n选题说明：{state['topic']}\n"
            f"现实拍摄条件：{json.dumps(state.get('shooting_constraints') or {}, ensure_ascii=False)}\n"
            f"原视频复盘依据：{state.get('source_report_summary') or '无'}\n"
            f"选中参考爆款积木：{json.dumps(state.get('reference_patterns') or [], ensure_ascii=False)}"
            f"{feedback}"
        )
        res = await call_openai_compatible_chat(
            profile=cap.reasoning,
            messages=[{"role": "system", "content": skill_prompt}, {"role": "user", "content": prompt}],
            temperature=0.45,
            max_tokens=2800,
            json_mode=True,
        )
        parsed = extract_json_payload(res.content)
        cards = parsed.get("cards", []) if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else [])
        steps.append(
            {
                "node": "draft_cards",
                "label": f"分镜卡片生成（第 {rounds} 轮）",
                "duration_ms": res.duration_ms,
                "model": cap.reasoning.model_id,
                "input_tokens": res.input_tokens,
                "output_tokens": res.output_tokens,
                "cost_cny": res.estimated_cost_cny,
                "summary": f"产出 {len(cards)} 张分镜卡片",
            }
        )
        return {
            "cards": cards,
            "rounds": rounds,
            "steps": steps,
            "input_tokens": state.get("input_tokens", 0) + res.input_tokens,
            "output_tokens": state.get("output_tokens", 0) + res.output_tokens,
            "cost_cny": round(state.get("cost_cny", 0.0) + res.estimated_cost_cny, 6),
        }

    async def check_pacing(state: StoryboardState) -> StoryboardState:
        st0 = time.perf_counter()
        ok, notes = _check_storyboard_pacing(state.get("cards", []))
        steps = list(state.get("steps", []))
        steps.append(
            {
                "node": "check_pacing",
                "label": "口播语速与分镜可执行性校验",
                "duration_ms": int((time.perf_counter() - st0) * 1000),
                "model": "pacing_critic",
                "summary": f"{'✅ 通过' if ok else '⚠️ 打回微调'}：{notes}",
            }
        )
        return {"critic_passed": ok, "critic_notes": notes, "steps": steps}

    def route_next(state: StoryboardState) -> str:
        if state.get("critic_passed", True) or int(state.get("rounds", 1)) >= 2:
            return END
        return "draft_cards"

    wf = StateGraph(StoryboardState)
    wf.add_node("draft_cards", draft_cards)
    wf.add_node("check_pacing", check_pacing)
    wf.set_entry_point("draft_cards")
    wf.add_edge("draft_cards", "check_pacing")
    wf.add_conditional_edges("check_pacing", route_next, {"draft_cards": "draft_cards", END: END})
    compiled = wf.compile()

    result: StoryboardState = await compiled.ainvoke(
        {
            "title": title,
            "topic": topic,
            "target_duration_sec": target_duration_sec,
            "shooting_constraints": shooting_constraints,
            "source_report_summary": source_summary,
            "reference_patterns": ref_patterns,
            "rounds": 0,
            "steps": [],
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_cny": 0.0,
        }
    )

    trace = AgentTrace(
        workflow_name="storyboard_generate",
        status="completed",
        route_mode=cap.mode,
        total_duration_ms=int((time.perf_counter() - t0) * 1000),
        total_input_tokens=int(result.get("input_tokens", 0)),
        total_output_tokens=int(result.get("output_tokens", 0)),
        estimated_cost_cny=float(result.get("cost_cny", 0.0)),
        critic_retries=max(0, int(result.get("rounds", 1)) - 1),
        steps=result.get("steps", []),
    )
    db.add(trace)
    await db.flush()

    sb = Storyboard(
        title=title,
        topic=topic,
        source_video_id=source_video_id,
        reference_pattern_ids=reference_pattern_ids or [],
        target_duration_sec=target_duration_sec,
        shooting_constraints=shooting_constraints,
        trace_id=trace.id,
    )
    db.add(sb)
    await db.flush()
    trace.target_id = sb.id

    for idx, c in enumerate(result.get("cards", []), start=1):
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
                reference_citation=str(c.get("reference_citation", "")),
            )
        )

    await db.commit()
    await db.refresh(sb)
    return sb


async def rewrite_single_card(
    db: AsyncSession,
    card: StoryboardCard,
    instruction: str,
) -> StoryboardCard:
    """单张分镜卡片局部 AI 重写（不动其他卡片，保持上下文衔接）。"""
    cap = await resolve_capabilities(db)
    sb = await db.get(Storyboard, card.storyboard_id)
    siblings = (
        await db.execute(
            select(StoryboardCard)
            .where(StoryboardCard.storyboard_id == card.storyboard_id)
            .order_by(StoryboardCard.card_index)
        )
    ).scalars().all()

    if not cap.reasoning:
        if cap.mode != "demo":
            raise RuntimeError("尚未配置可用的推理模型 API Key。请先在「设置与观测」中配置模型后再局部重写卡片。")
        card.visual_script = f"【已按指令局部重写：{instruction}】在书桌前单机位俯拍特写，手部拿尺子直接展示核心对比细节，画面干净不杂乱。"
        card.spoken_copy = f"（重写版）别纠结复杂操作，照着这个视角看，三秒就能看出明显差距！"
        card.on_screen_text = "单人可拍｜实测对比"
        card.broll_note = f"已结合指令「{instruction[:24]}」优化执行难度"
        card.revision_count += 1
        await db.commit()
        await db.refresh(card)
        return card

    skill_prompt = load_skill_prompt("storyboard-rewrite")
    context_cards = [
        {"card_index": c.card_index, "role": c.segment_role, "spoken_copy": c.spoken_copy, "visual_script": c.visual_script}
        for c in siblings
    ]
    prompt = (
        f"请仅重写第 {card.card_index} 张分镜卡片，严格满足用户修改要求并保持与前后卡片衔接，只返回 JSON：\n"
        '{"framing": "...", "duration_sec": float, "visual_script": "...", "spoken_copy": "...", "on_screen_text": "...", "broll_note": "..."}\n\n'
        f"用户要求：{instruction}\n"
        f"拍摄条件：{json.dumps((sb.shooting_constraints if sb else {}) or {}, ensure_ascii=False)}\n"
        f"全片分镜上下文：{json.dumps(context_cards, ensure_ascii=False)}"
    )
    res = await call_openai_compatible_chat(
        profile=cap.reasoning,
        messages=[{"role": "system", "content": skill_prompt}, {"role": "user", "content": prompt}],
        temperature=0.45,
        max_tokens=900,
        json_mode=True,
    )
    updated = extract_json_payload(res.content)
    if isinstance(updated, dict):
        card.framing = str(updated.get("framing", card.framing))
        card.duration_sec = float(updated.get("duration_sec", card.duration_sec))
        card.visual_script = str(updated.get("visual_script", card.visual_script))
        card.spoken_copy = str(updated.get("spoken_copy", card.spoken_copy))
        card.on_screen_text = str(updated.get("on_screen_text", card.on_screen_text))
        card.broll_note = str(updated.get("broll_note", card.broll_note))
        card.revision_count += 1
        await db.commit()
        await db.refresh(card)
    return card


async def stream_director_chat(
    db: AsyncSession,
    message: str,
    video_id: str | None = None,
    storyboard_id: str | None = None,
    focus_time_sec: float | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """内置 AI 导演流式对话（SSE 逐字吐出，自动绑定视频时间轴上下文并提取可点击时间戳引用）。"""
    cap = await resolve_capabilities(db)

    user_msg = ChatMessage(video_id=video_id, storyboard_id=storyboard_id, role="user", content=message)
    db.add(user_msg)
    await db.commit()

    context_blocks: list[str] = []
    if video_id:
        video = await db.get(Video, video_id)
        if video:
            shots = (
                await db.execute(select(VideoShot).where(VideoShot.video_id == video_id).order_by(VideoShot.shot_index))
            ).scalars().all()
            segs = (
                await db.execute(
                    select(TranscriptSegment).where(TranscriptSegment.video_id == video_id).order_by(TranscriptSegment.start_sec)
                )
            ).scalars().all()
            rep = (
                await db.execute(
                    select(TeardownReport).where(TeardownReport.video_id == video_id).order_by(TeardownReport.created_at.desc()).limit(1)
                )
            ).scalar_one_or_none()
            context_blocks.append(
                f"当前拉片视频：《{video.title}》（时长 {video.duration_sec}s，前5秒切镜 {video.cut_count_first_5s} 次，平均镜头 {video.avg_shot_sec}s）"
            )
            if focus_time_sec is not None:
                context_blocks.append(f"用户当前播放器停留在：{focus_time_sec:.1f}s")
            context_blocks.append(
                "镜头清单：" + " | ".join(f"[{s.start_sec:.1f}s-{s.end_sec:.1f}s 镜头#{s.shot_index}] {s.visual_summary}" for s in shots[:12])
            )
            context_blocks.append(
                "口播字幕：" + " | ".join(f"[{t.start_sec:.1f}s] {t.text}" for t in segs[:20])
            )
            if rep:
                context_blocks.append(f"最新复盘结论：{rep.summary}")

    yield {"event": "meta", "data": {"route_mode": cap.mode, "model": cap.reasoning.model_id if cap.reasoning else "sprivo-demo-engine"}}

    full_reply = ""
    if not cap.reasoning:
        if cap.mode != "demo":
            guide_text = (
                "尚未配置模型 API Key，当前无法发起真实 AI 对话。\n\n"
                "你可以任选两种方式立即开始：\n"
                "1. 前往左侧「设置与观测 → 国内/海外模型」，填入你的 DeepSeek / 通义千问 / 豆包 API Key；\n"
                "2. 若你手头有 Antigravity 或 Codex，前往「设置与观测 → 外部 Agent 接入」，一键复制 MCP 配置或启动咒语直接驱动本工作台。"
            )
            full_reply = guide_text
            yield {"event": "delta", "data": {"text": guide_text}}
        else:
            focus_label = f"[{int(focus_time_sec // 60):02d}:{focus_time_sec % 60:04.1f}]" if focus_time_sec is not None else "[00:00.0]"
            demo_text = (
                f"针对你提到的「{message[:40]}」，结合当前视频时间轴 {focus_label} 的镜头和节奏给出 3 条直接能拍的改法：\n\n"
                f"1. **黄金首帧立刻换画面（{focus_label}）**：直接把 [00:26.0] 处收纳前后对比的成品画面切 1.8 秒放进开头，去掉拆箱与寒暄，让观众 1 秒看懂收益。\n"
                "2. **重写 3 版低成本高完播首句**：\n"
                "   - 反差版：「花 19 块钱，怎么让乱成灾难的抽屉多装两倍？」\n"
                "   - 避坑版：「别再瞎买收纳盒了，量错内径 90% 都在吃灰！」\n"
                "   - 悬念版：「同样 18 件杂物，为什么换个摆法就能空出一整排？」\n"
                "3. **节奏防掉点提示**：在 [00:03.5] 到 [00:10.0] 之间切掉超过 0.8 秒的气口静默，并把评论区追问最多的尺寸数值做成屏幕常驻花字。"
            )
            step_size = 10
            for i in range(0, len(demo_text), step_size):
                chunk = demo_text[i : i + step_size]
                full_reply += chunk
                yield {"event": "delta", "data": {"text": chunk}}
    else:
        history = (
            await db.execute(
                select(ChatMessage)
                .where(ChatMessage.video_id == video_id)
                .order_by(ChatMessage.created_at.desc())
                .limit(10)
            )
        ).scalars().all()
        msgs: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    "你是 Sprivo 内置短视频主创导演。回答简洁犀利、拒绝空话，优先引用具体时间戳（格式如 [00:03.5]）与镜头编号，"
                    "方便用户在时间轴上一键跳转复看。\n\n" + "\n".join(context_blocks)
                ),
            }
        ]
        for h in reversed(history[1:]):
            msgs.append({"role": h.role, "content": h.content})
        msgs.append({"role": "user", "content": message})

        async for token in stream_openai_compatible_chat(cap.reasoning, msgs):
            full_reply += token
            yield {"event": "delta", "data": {"text": token}}

    # 自动提取回复里的 [MM:SS.x] 时间戳作为可点击跳转 Citation
    citations = []
    for m in re.finditer(r"\[(\d{2}):(\d{2}(?:\.\d)?)\]", full_reply):
        sec = round(int(m.group(1)) * 60 + float(m.group(2)), 1)
        citations.append({"label": m.group(0), "time_sec": sec})

    ai_msg = ChatMessage(
        video_id=video_id,
        storyboard_id=storyboard_id,
        role="assistant",
        content=full_reply,
        citations=citations,
    )
    db.add(ai_msg)
    await db.commit()
    await db.refresh(ai_msg)

    yield {"event": "done", "data": {"message_id": ai_msg.id, "citations": citations}}
