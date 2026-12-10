"""内置演示数据与真实可播放多镜头合成视频生成器。

说明：
- 严格标记 `is_demo = True`，与用户的真实视频资产清晰区分；
- 利用 OpenCV + FFmpeg(H.264 + 音频轨) 生成一段 32 秒、6 个明显镜头切换的真实可播放 MP4，
  确保用户在未配置任何 API Key、未上传本地视频前，打开前端就能真实播放视频、
  点击时间轴掉点跳转画面、运行 LangGraph 流式拉片、检索 Hybrid RAG 爆款积木与编辑分镜卡片！
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import (
    RetentionPoint,
    Storyboard,
    StoryboardCard,
    TeardownReport,
    TranscriptSegment,
    Video,
    VideoComment,
    VideoShot,
    ViralPattern,
)
from app.media.pipeline import analyze_retention_hotspots, get_ffmpeg_exe
from app.rag.hybrid_search import sync_pattern_index

logger = logging.getLogger(__name__)


DEMO_SHOTS_SPEC = [
    (0.0, 4.5, (30, 41, 59), "SHOT 1 | 00:00 - 00:04.5", "Opening: Slow Unboxing", "固定中景", "博主低头慢速拆褐色快递盒，未展示任何收纳成品与对比", "今天分享一款抽屉收纳", False, 14.2),
    (4.5, 10.5, (51, 34, 48), "SHOT 2 | 00:04.5 - 00:10.5", "Pain Point: Messy Drawer", "手持近景", "拉开杂乱卡死的书桌抽屉，数据线和文具堆成一团", "每次找东西都要翻半天", False, 48.6),
    (10.5, 16.5, (24, 58, 66), "SHOT 3 | 00:10.5 - 00:16.5", "Step 1: Measure Size", "俯拍特写", "用卷尺测量抽屉内径长宽，但镜头略晃且数值未放大标出", "第一步先量内径", False, 52.0),
    (16.5, 22.5, (27, 67, 50), "SHOT 4 | 00:16.5 - 00:22.5", "Step 2: Divider Layout", "俯拍中景", "放入可伸缩隔板，按高频和低频物品分区域摆放", "高频放前排 低频放后排", False, 61.5),
    (22.5, 28.0, (23, 74, 118), "SHOT 5 | 00:22.5 - 00:28.0", "Result: Before vs After!", "俯拍前后分屏", "清晰展示改造前后对比，同样 18 件物品放完后多出 40% 空位", "多出40%空间｜仅花¥19.8", True, 82.4),
    (28.0, 32.0, (46, 37, 74), "SHOT 6 | 00:28.0 - 00:32.0", "Outro: Early Goodbye", "固定中景", "博主对着镜头说感谢观看，画面提前失去动作变化", "以上就是今天分享", False, 18.0),
]


def _generate_playable_demo_mp4(mp4_path: Path, frames_dir: Path, video_id: str) -> list[str]:
    """用 Pillow + FFmpeg 合成浏览器 100% 可硬解播放的 H.264/AAC 多镜头演示 MP4 并同步保存关键帧。"""
    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    shot_frame_dir = frames_dir / video_id
    shot_frame_dir.mkdir(parents=True, exist_ok=True)

    width, height, fps = 640, 360, 12
    raw_avi = mp4_path.with_suffix(".tmp.avi")
    writer = cv2.VideoWriter(str(raw_avi), cv2.VideoWriter_fourcc(*"MJPG"), fps, (width, height))
    frame_paths: list[str] = []

    try:
        font_lg = ImageFont.truetype("arial.ttf", 28)
        font_md = ImageFont.truetype("arial.ttf", 20)
        font_sm = ImageFont.truetype("arial.ttf", 15)
    except Exception:
        font_lg = font_md = font_sm = ImageFont.load_default()

    for idx, (s, e, bg_rgb, heading, sub, _framing, _vis, _txt, is_hook, _motion) in enumerate(DEMO_SHOTS_SPEC, start=1):
        n_frames = max(1, int(round((e - s) * fps)))
        saved_kf = False
        for f_i in range(n_frames):
            cur_t = s + f_i / fps
            img = Image.new("RGB", (width, height), bg_rgb)
            draw = ImageDraw.Draw(img)

            # 顶部状态条与进度条
            draw.rectangle([0, 0, width, 44], fill=(15, 23, 42))
            draw.text((18, 12), f"Sprivo Demo Video  |  {cur_t:04.1f}s / 32.0s", fill=(148, 163, 184), font=font_sm)
            badge_color = (16, 185, 129) if is_hook else (56, 189, 248)
            draw.rounded_rectangle([width - 148, 8, width - 16, 36], radius=6, fill=badge_color)
            draw.text((width - 134, 14), "VISUAL HOOK" if is_hook else f"SHOT #{idx}", fill=(15, 23, 42), font=font_sm)

            # 主体内容卡
            draw.rounded_rectangle([40, 82, width - 40, 265], radius=14, outline=(100, 116, 139), width=2)
            draw.text((68, 118), heading, fill=(248, 250, 252), font=font_lg)
            draw.text((68, 168), sub, fill=(125, 211, 252), font=font_md)

            # 动态脉冲条体现画面律动
            bar_w = int(80 + 260 * ((f_i % max(1, fps)) / max(1, fps)))
            draw.rounded_rectangle([68, 218, 68 + bar_w, 234], radius=6, fill=badge_color)

            # 底部播放进度条
            prog_w = int((cur_t / 32.0) * (width - 80))
            draw.rounded_rectangle([40, 312, width - 40, 322], radius=5, fill=(51, 65, 85))
            draw.rounded_rectangle([40, 312, 40 + prog_w, 322], radius=5, fill=(32, 184, 201))

            if not saved_kf and f_i == min(3, n_frames - 1):
                kf_path = shot_frame_dir / f"shot_{idx:03d}.jpg"
                img.save(kf_path, format="JPEG", quality=85)
                frame_paths.append(str(kf_path))
                saved_kf = True

            bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
            writer.write(bgr)

    writer.release()

    # 用 FFmpeg 转码为浏览器全兼容 H.264 + 柔和正弦测试音轨
    try:
        cmd = [
            get_ffmpeg_exe(),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(raw_avi),
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:duration=32",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-c:a",
            "aac",
            "-filter:a",
            "volume=0.05",
            "-shortest",
            str(mp4_path),
        ]
        subprocess.run(cmd, check=True, timeout=45)
    except Exception as exc:
        logger.warning("演示 MP4 H.264 转码失败，尝试无音轨转码: %s", exc)
        cmd_fallback = [
            get_ffmpeg_exe(),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(raw_avi),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(mp4_path),
        ]
        subprocess.run(cmd_fallback, check=True, timeout=45)
    finally:
        raw_avi.unlink(missing_ok=True)

    return frame_paths


DEMO_PATTERNS: list[dict] = [
    {
        "title": "结果前置倒叙 · 19元抽屉扩容实测（12万赞爆款）",
        "category": "家居收纳",
        "hook_type": "结果前置",
        "duration_sec": 38.0,
        "pacing_style": "快节奏高密度",
        "hook_formula": "花 [极低成本数字]，让 [视觉痛点场景] 多出 [量化结果]！前 2 秒直接放前后同框分屏，零寒暄切入。",
        "structure_blocks": [
            {"phase": "0-3s 视觉强对比钩子", "sec": 3, "goal": "瞬间建立预期", "technique": "左右分屏对比 + 价格锚点大字"},
            {"phase": "3-10s 错误避坑共鸣", "sec": 7, "goal": "引发身份代入", "technique": "指出大众买错尺寸的常见坑"},
            {"phase": "10-28s 三步极简演示", "sec": 18, "goal": "低门槛可抄作业", "technique": "每 4 秒切一次俯拍特写 + 进度条"},
            {"phase": "28-35s 参数证明", "sec": 7, "goal": "打消购买/实操疑虑", "technique": "屏幕打出完整尺寸与清单"},
            {"phase": "35-38s 二选一互动", "sec": 3, "goal": "拉高评论率", "technique": "不预告结尾，直接抛 1/2 选择题"},
        ],
        "visual_tactics": "前 5 秒切镜 3 次，全程俯拍固定机位 + 手部特写交替，单人手机零预算可直接复刻。",
        "comment_insights": "观众最爱追问「具体尺寸怎么量」和「租房能不能无损拆走」，在视频 25 秒处直接给答案能显著拉高收藏。",
        "tags": ["家居收纳", "结果前置", "单人手机可拍", "低成本测评", "高完播"],
    },
    {
        "title": "反常识打脸 · 90%人都在白交的AI工具智商税（8.6万赞）",
        "category": "知识科普",
        "hook_type": "反常识打脸",
        "duration_sec": 52.0,
        "pacing_style": "强观点快切",
        "hook_formula": "别再花钱买 [热门踩坑方案] 了！90% 的人根本不知道 [免费/低成本真相]，今天 40 秒把底层逻辑拆给你看。",
        "structure_blocks": [
            {"phase": "0-3s 否定常识钩子", "sec": 3, "goal": "制造认知冲突", "technique": "直接亮出错误界面打大红叉"},
            {"phase": "3-15s 拆穿痛点成本", "sec": 12, "goal": "算清时间/金钱账", "technique": "屏录对比耗时 30 分钟 vs 30 秒"},
            {"phase": "15-42s 核心方法拆解", "sec": 27, "goal": "给足干货密度", "technique": "3 个关键词卡片依次弹出"},
            {"phase": "42-52s 反转与资料引导", "sec": 10, "goal": "促收藏与关注", "technique": "附可复用模板清单截图"},
        ],
        "visual_tactics": "口播与录屏 1:1 穿插，每 3.5 秒用缩放动效或高亮红框引导视线，杜绝超过 5 秒的纯大头口播。",
        "comment_insights": "评论区高频出现「求清单」「手机能不能用」，说明跨设备适配是核心转化卡点。",
        "tags": ["知识科普", "反常识打脸", "口播录屏", "干货收藏"],
    },
    {
        "title": "痛点场景直击 · 一人食 5 分钟懒人减脂餐（15万赞）",
        "category": "美食生活",
        "hook_type": "痛点场景直击",
        "duration_sec": 35.0,
        "pacing_style": "ASMR 踩点快剪",
        "hook_formula": "下班累到不想洗碗？一口锅 [极短时间] 搞定 [高颜值成品]，连吃一周都不腻！",
        "structure_blocks": [
            {"phase": "0-2.5s 成品热气特写", "sec": 2.5, "goal": "食欲视觉轰炸", "technique": "筷子夹起拉丝/流心特写 + 声效"},
            {"phase": "2.5-8s 懒人场景代入", "sec": 5.5, "goal": "打消太麻烦顾虑", "technique": "食材一字排开展示极简准备"},
            {"phase": "8-26s 快剪工序", "sec": 18, "goal": "制造解压爽感", "technique": "每 1.8 秒一镜，保留切菜滋滋原声"},
            {"phase": "26-35s 热量与复刻清单", "sec": 9, "goal": "激发收藏欲", "technique": "清晰标明总热量与用料克数"},
        ],
        "visual_tactics": "极高切镜密度（平均 2.1s/镜），环境音与 BGM 踩点替代冗长解说。",
        "comment_insights": "观众集中关注「能不能带饭微波炉加热」和「调味酱替代表」。",
        "tags": ["美食", "痛点场景直击", "ASMR快剪", "高收藏"],
    },
    {
        "title": "悬念实测 · 39元 vs 399元护眼灯暴力拆解（21万赞）",
        "category": "数码测评",
        "hook_type": "视觉强反差",
        "duration_sec": 60.0,
        "pacing_style": "实验验证递进",
        "hook_formula": "[低价品] 和 [高价品] 差价 10 倍，拆开看内部用料到底差在哪？第三个测试直接看傻了。",
        "structure_blocks": [
            {"phase": "0-4s 同框盲测悬念", "sec": 4, "goal": "拉满好奇心", "technique": "两款并排通电对比 + 预埋第3项反转"},
            {"phase": "4-20s 实测维度一：频闪与显色", "sec": 16, "goal": "建立专业信任", "technique": "仪器读数特写"},
            {"phase": "20-45s 拆机与反转真相", "sec": 25, "goal": "兑现悬念高潮", "technique": "螺丝刀拧开展示同款灯珠/散热片"},
            {"phase": "45-60s 分人群选购结论", "sec": 15, "goal": "给出清晰决策", "technique": "直接给省钱购买区间表"},
        ],
        "visual_tactics": "强对比双机位桌面视角，每个实验用清晰柱状/表格花字给直观读数。",
        "comment_insights": "用户极反感纯念参数，最买单「拆开实物看差异」和「明确说哪款别买」。",
        "tags": ["数码测评", "视觉强反差", "悬念实测", "信任背书"],
    },
]


async def ensure_demo_workspace_seeded(db: AsyncSession) -> dict[str, str]:
    """幂等初始化演示视频、时间轴数据、爆款积木库（含 Hybrid RAG 索引）与示例分镜板。"""
    existing_demo = (await db.execute(select(Video).where(Video.is_demo.is_(True)).limit(1))).scalar_one_or_none()
    existing_patterns = (await db.execute(select(ViralPattern).limit(1))).scalar_one_or_none()

    created_pattern_ids: list[str] = []
    if not existing_patterns:
        for spec in DEMO_PATTERNS:
            p = ViralPattern(
                title=spec["title"],
                category=spec["category"],
                hook_type=spec["hook_type"],
                duration_sec=spec["duration_sec"],
                pacing_style=spec["pacing_style"],
                hook_formula=spec["hook_formula"],
                structure_blocks=spec["structure_blocks"],
                visual_tactics=spec["visual_tactics"],
                comment_insights=spec["comment_insights"],
                tags=spec["tags"],
                is_demo=True,
            )
            db.add(p)
            await db.flush()
            await sync_pattern_index(db, p)
            created_pattern_ids.append(p.id)
        await db.commit()
    else:
        rows = (await db.execute(select(ViralPattern.id).limit(3))).scalars().all()
        created_pattern_ids = list(rows)

    if existing_demo:
        return {"demo_video_id": existing_demo.id}

    settings = get_settings()
    video = Video(
        title="【演示样例】32秒抽屉收纳改造复盘（含留存掉点与评论）",
        purpose="own",
        source_type="demo",
        duration_sec=32.0,
        width=640,
        height=360,
        fps=12.0,
        has_audio=True,
        shot_count=len(DEMO_SHOTS_SPEC),
        avg_shot_sec=5.33,
        cut_count_first_5s=1,
        speech_rate_cps=3.4,
        silence_ratio=0.075,
        views=8640,
        likes=214,
        comments_count=38,
        shares=29,
        completion_rate=18.5,
        retention_5s=52.0,
        status="ready",
        shooting_constraints={
            "crew": "单人室内拍摄",
            "device": "一部手机 + 桌面支架",
            "budget": "0 元补拍预算",
            "avoid": "不出镜露脸，只拍手部与桌面",
        },
        tags=["演示样例", "家居收纳", "前3秒流失"],
        is_demo=True,
    )
    db.add(video)
    await db.flush()

    mp4_path = settings.resolved_data_dir / "media" / f"{video.id}_demo.mp4"
    frame_paths = _generate_playable_demo_mp4(mp4_path, settings.resolved_data_dir / "frames", video.id)
    video.file_path = str(mp4_path)
    video.thumbnail_path = frame_paths[0] if frame_paths else None

    for idx, (s, e, _bg, _h, _sub, framing, vis, txt, is_hook, motion) in enumerate(DEMO_SHOTS_SPEC, start=1):
        db.add(
            VideoShot(
                video_id=video.id,
                shot_index=idx,
                start_sec=s,
                end_sec=e,
                duration_sec=round(e - s, 2),
                keyframe_path=frame_paths[idx - 1] if idx - 1 < len(frame_paths) else None,
                framing=framing,
                visual_summary=vis,
                on_screen_text=txt,
                visual_hook_present=is_hook,
                motion_score=motion,
            )
        )

    demo_transcripts = [
        (0.0, 3.2, "哈喽大家好，今天拆一个刚买的抽屉收纳快递给大家看看", 5.8, False),
        (3.2, 4.5, "（声学静默冷场 1.3s · 撕胶带声）", 0.0, True),
        (4.5, 10.2, "你看平时我们书桌抽屉总是堆满各种数据线和杂物，每次找东西特别麻烦", 5.2, False),
        (10.5, 16.0, "那今天第一步我们先拿个尺子大概量一下抽屉的宽度和深度", 4.3, False),
        (16.5, 22.0, "然后把这几个分隔板按你平时习惯的顺序一个一个卡进去固定好", 4.6, False),
        (22.5, 27.8, "看最终效果，同样十八件东西装完还空出来一大排，整套不到二十块", 5.1, False),
        (28.0, 32.0, "好了以上就是今天的收纳分享，觉得有用的话记得点个关注哦", 5.4, False),
    ]
    for idx, (s, e, txt, cps, is_sil) in enumerate(demo_transcripts):
        db.add(
            TranscriptSegment(
                video_id=video.id,
                seg_index=idx,
                start_sec=s,
                end_sec=e,
                text=txt,
                speech_rate_cps=cps,
                is_silence_gap=is_sil,
            )
        )

    raw_ret = [
        {"time_sec": 0.0, "retention_pct": 100.0},
        {"time_sec": 2.0, "retention_pct": 78.0},
        {"time_sec": 4.0, "retention_pct": 56.0},
        {"time_sec": 8.0, "retention_pct": 48.0},
        {"time_sec": 12.0, "retention_pct": 43.0},
        {"time_sec": 16.0, "retention_pct": 33.0},
        {"time_sec": 22.0, "retention_pct": 29.0},
        {"time_sec": 28.0, "retention_pct": 27.0},
        {"time_sec": 32.0, "retention_pct": 18.5},
    ]
    for rp in analyze_retention_hotspots(raw_ret):
        db.add(RetentionPoint(video_id=video.id, **rp))

    demo_comments = [
        ("前面拆快递磨蹭了五秒差点直接划走，直接给看装完长啥样不行吗", 42, "节奏/信任吐槽", "negative"),
        ("请问抽屉内径 38cm 的能卡住吗？怕买回来尺寸不对", 35, "购买/选型询问", "positive"),
        ("第 25 秒对比图挺震撼的，整套 19.8 元求个尺寸清单", 28, "购买/选型询问", "positive"),
        ("租房党狂喜，搬家能拆走吗？", 14, "功能/步骤疑问", "neutral"),
    ]
    for content, likes, intent, sentiment in demo_comments:
        db.add(VideoComment(video_id=video.id, content=content, likes=likes, intent_tag=intent, sentiment=sentiment))

    # 预置 1 份完整演示报告（用户随时可再次点击“一键 AI 拉片”流式重跑）
    from app.agents.teardown_graph import _build_demo_teardown

    dummy_state = {
        "duration_sec": 32.0,
        "rag_patterns": [{"id": created_pattern_ids[0], "title": DEMO_PATTERNS[0]["title"], "hook_type": "结果前置"}] if created_pattern_ids else [],
        "timeline_payload": {
            "stats": {"cut_count_first_5s": 1, "avg_shot_sec": 5.33},
            "shots": [
                {"shot_index": i + 1, "start_sec": sp[0], "end_sec": sp[1], "visual_summary": sp[6], "visual_hook_present": sp[8]}
                for i, sp in enumerate(DEMO_SHOTS_SPEC)
            ],
            "transcripts": [
                {"start_sec": t[0], "end_sec": t[1], "text": t[2], "is_silence_gap": t[4]}
                for t in demo_transcripts
            ],
            "retentions": analyze_retention_hotspots(raw_ret),
            "comments": [{"content": c[0], "likes": c[1]} for c in demo_comments],
        },
    }
    demo_rep = _build_demo_teardown(dummy_state)
    db.add(
        TeardownReport(
            video_id=video.id,
            route_mode="demo",
            summary=demo_rep["summary"],
            hook_score=demo_rep["hook_score"],
            pacing_score=demo_rep["pacing_score"],
            structure_score=demo_rep["structure_score"],
            timeline_markers=demo_rep["timeline_markers"],
            hook_diagnosis=demo_rep["hook_diagnosis"],
            drop_attributions=demo_rep["drop_attributions"],
            action_items=demo_rep["action_items"],
            referenced_pattern_ids=created_pattern_ids[:1],
            critic_passed=True,
            critic_notes="质检全部通过：含具体时间戳证据溯源、无空泛套话、符合单人零预算拍摄约束。",
            critic_rounds=1,
        )
    )

    # 预置 1 套分镜画布示例
    from app.agents.storyboard_graph import _demo_storyboard_cards

    sb = Storyboard(
        title="【演示分镜】19元抽屉改造 v2（倒叙结果前置版）",
        topic="把原片 00:22.5 对比结果前置到 0 秒开头，单人手机零预算重剪补拍",
        source_video_id=video.id,
        reference_pattern_ids=created_pattern_ids[:1],
        target_duration_sec=40,
        shooting_constraints=video.shooting_constraints,
    )
    db.add(sb)
    await db.flush()
    for idx, c in enumerate(
        _demo_storyboard_cards(
            {
                "topic": "19元抽屉扩容实测",
                "reference_patterns": [{"title": DEMO_PATTERNS[0]["title"]}],
                "shooting_constraints": video.shooting_constraints,
            }
        ),
        start=1,
    ):
        db.add(StoryboardCard(storyboard_id=sb.id, card_index=idx, **c))

    await db.commit()
    return {"demo_video_id": video.id}
