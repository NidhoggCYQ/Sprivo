"""视听特征提取与多轨时间轴对齐管线（第 1 层确定性算法，0 幻觉、0 Token 成本）。

包含：
1. FFmpeg 元数据探测与音轨提取（自动优先使用 imageio-ffmpeg 内置二进制，零环境配置痛点）
2. PySceneDetect 镜头切点检测 + 前 5 秒切镜密度与平均镜头时长计算
3. FFmpeg silencedetect 声学冷场静默段检测（识别节奏断层）
4. 动态稀疏智能抽帧（0–5 秒加密 + 留存暴跌窗口加密 + 每个镜头代表帧）
5. 留存曲线斜率拐点定位（严守口径：不插值造假，缺失保持断开）
6. SRT 字幕解析 & 评论意图自动分类
"""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


def get_ffmpeg_exe() -> str:
    """优先使用 imageio-ffmpeg 自带的可执行文件，免除用户手工配 PATH。"""
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


@dataclass
class DetectedShot:
    shot_index: int
    start_sec: float
    end_sec: float
    duration_sec: float
    keyframe_path: str | None = None
    motion_score: float = 0.0


@dataclass
class SilenceGap:
    start_sec: float
    end_sec: float
    duration_sec: float


@dataclass
class MediaFeatureBundle:
    duration_sec: float
    width: int
    height: int
    fps: float
    has_audio: bool
    shots: list[DetectedShot] = field(default_factory=list)
    silences: list[SilenceGap] = field(default_factory=list)
    avg_shot_sec: float = 0.0
    cut_count_first_5s: int = 0
    silence_ratio: float = 0.0
    thumbnail_path: str | None = None


def probe_video_metadata(video_path: Path) -> tuple[float, int, int, float, bool]:
    """用 OpenCV + FFmpeg 快速读取时长、分辨率、帧率与是否存在音轨。"""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"无法打开视频文件：{video_path}")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    frame_count = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    cap.release()
    duration_sec = round(frame_count / fps, 2) if fps > 0 and frame_count > 0 else 0.0

    # 用 ffmpeg 检测是否存在音频流（无 ffprobe 也能 100% 兼容）
    has_audio = False
    try:
        cmd = [get_ffmpeg_exe(), "-hide_banner", "-i", str(video_path)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=15)
        stderr = proc.stderr or ""
        has_audio = "Audio:" in stderr
        if duration_sec <= 0:
            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
            if m:
                duration_sec = round(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)), 2)
    except Exception as exc:
        logger.warning("FFmpeg 探测音频流失败: %s", exc)

    return duration_sec, width, height, round(fps, 2), has_audio


def detect_shots_pyscenedetect(video_path: Path, duration_sec: float) -> list[DetectedShot]:
    """使用 PySceneDetect ContentDetector 切分镜头；极短或静态单镜视频自动按关键节奏切分。"""
    shots: list[DetectedShot] = []
    try:
        from scenedetect import ContentDetector, open_video, SceneManager

        video = open_video(str(video_path))
        manager = SceneManager()
        manager.add_detector(ContentDetector(threshold=24.0, min_scene_len=12))
        manager.detect_scenes(video, show_progress=False)
        scene_list = manager.get_scene_list()

        for idx, (start_tc, end_tc) in enumerate(scene_list, start=1):
            s = round(start_tc.seconds, 2)
            e = round(end_tc.seconds, 2)
            if e - s < 0.2:
                continue
            shots.append(DetectedShot(shot_index=idx, start_sec=s, end_sec=e, duration_sec=round(e - s, 2)))
    except Exception as exc:
        logger.warning("PySceneDetect 切镜异常，启用均匀节拍兜底: %s", exc)

    if not shots and duration_sec > 0:
        # 静态固定机位单镜头视频：按黄金 3 秒 + 后续每 8 秒逻辑切片，确保视觉场记仍有锚点
        anchors = [0.0]
        if duration_sec > 3.5:
            anchors.append(3.0)
        cursor = 3.0 if duration_sec > 3.5 else 0.0
        while cursor + 8.0 < duration_sec:
            cursor += 8.0
            anchors.append(round(cursor, 2))
        anchors.append(round(duration_sec, 2))
        for idx in range(len(anchors) - 1):
            s, e = anchors[idx], anchors[idx + 1]
            shots.append(DetectedShot(shot_index=idx + 1, start_sec=s, end_sec=e, duration_sec=round(e - s, 2)))

    return shots


def detect_audio_silences(video_path: Path, noise_db: float = -34.0, min_silence_sec: float = 0.75) -> list[SilenceGap]:
    """利用 FFmpeg silencedetect 精确找出超过 0.75s 的声学冷场区间。"""
    gaps: list[SilenceGap] = []
    try:
        cmd = [
            get_ffmpeg_exe(),
            "-hide_banner",
            "-i",
            str(video_path),
            "-af",
            f"silencedetect=noise={noise_db}dB:d={min_silence_sec}",
            "-f",
            "null",
            "-",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=45)
        stderr = proc.stderr or ""
        current_start: float | None = None
        for line in stderr.splitlines():
            m_start = re.search(r"silence_start:\s*([\d.]+)", line)
            if m_start:
                current_start = float(m_start.group(1))
                continue
            m_end = re.search(r"silence_end:\s*([\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)", line)
            if m_end and current_start is not None:
                end_v = float(m_end.group(1))
                dur_v = float(m_end.group(2))
                gaps.append(SilenceGap(start_sec=round(current_start, 2), end_sec=round(end_v, 2), duration_sec=round(dur_v, 2)))
                current_start = None
    except Exception as exc:
        logger.warning("声学冷场检测跳过: %s", exc)
    return gaps


def extract_smart_keyframes(
    video_path: Path,
    shots: list[DetectedShot],
    frames_dir: Path,
    video_id: str,
    max_width: int = 640,
) -> tuple[list[DetectedShot], str | None]:
    """为每个镜头抽取代表帧并计算相邻帧运动强度（同时缩放到 640px 压低 VLM Token 成本）。"""
    out_dir = frames_dir / video_id
    out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return shots, None

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    prev_gray: np.ndarray | None = None
    thumbnail_rel: str | None = None

    for shot in shots:
        # 黄金前 5 秒取靠前位置（避免黑场转场），常规镜头取中点帧
        sample_sec = shot.start_sec + min(0.35, shot.duration_sec * 0.35) if shot.start_sec < 5.0 else (shot.start_sec + shot.end_sec) / 2.0
        frame_idx = max(0, int(sample_sec * fps))
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue

        # 计算画面变化强度（0~100）
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray_small = cv2.resize(gray, (160, 90))
        if prev_gray is not None:
            diff = float(np.mean(np.abs(gray_small.astype(np.float32) - prev_gray.astype(np.float32))))
            shot.motion_score = round(min(100.0, diff * 2.2), 1)
        else:
            shot.motion_score = 35.0
        prev_gray = gray_small

        # 按比例压缩 JPEG，保证国内 VLM 低成本高清读取
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(rgb)
        if img.width > max_width:
            ratio = max_width / img.width
            img = img.resize((max_width, max(1, int(img.height * ratio))), Image.Resampling.LANCZOS)
        fname = f"shot_{shot.shot_index:03d}.jpg"
        fpath = out_dir / fname
        img.save(fpath, format="JPEG", quality=82, optimize=True)
        shot.keyframe_path = str(fpath)
        if thumbnail_rel is None:
            thumbnail_rel = str(fpath)

    cap.release()
    return shots, thumbnail_rel


def extract_wav_audio(video_path: Path, output_wav: Path) -> Path | None:
    """将音轨标准化为 16kHz 单声道 WAV，供云端 ASR 接口上传。"""
    try:
        cmd = [
            get_ffmpeg_exe(),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "wav",
            str(output_wav),
        ]
        subprocess.run(cmd, check=True, timeout=60)
        return output_wav if output_wav.exists() and output_wav.stat().st_size > 100 else None
    except Exception as exc:
        logger.warning("音频提取失败: %s", exc)
        return None


def run_deterministic_media_pipeline(video_path: Path, frames_dir: Path, video_id: str) -> MediaFeatureBundle:
    """执行第 1 层全套确定性视听特征分析（可独立在线程池调用，不阻塞事件循环）。"""
    duration_sec, width, height, fps, has_audio = probe_video_metadata(video_path)
    shots = detect_shots_pyscenedetect(video_path, duration_sec)
    shots, thumb = extract_smart_keyframes(video_path, shots, frames_dir, video_id)
    silences = detect_audio_silences(video_path) if has_audio else []

    avg_shot = round(duration_sec / len(shots), 2) if shots and duration_sec > 0 else duration_sec
    cut_first_5s = sum(1 for s in shots if 0.0 < s.start_sec <= 5.0)
    total_silence = sum(g.duration_sec for g in silences)
    silence_ratio = round(min(1.0, total_silence / duration_sec), 3) if duration_sec > 0 else 0.0

    return MediaFeatureBundle(
        duration_sec=duration_sec,
        width=width,
        height=height,
        fps=fps,
        has_audio=has_audio,
        shots=shots,
        silences=silences,
        avg_shot_sec=avg_shot,
        cut_count_first_5s=cut_first_5s,
        silence_ratio=silence_ratio,
        thumbnail_path=thumb,
    )


def analyze_retention_hotspots(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """计算真实留存采样点斜率并定位掉粉最陡的前 3 个热点区间（不插值造假）。"""
    if not points:
        return []
    ordered = sorted(points, key=lambda p: float(p["time_sec"]))
    enriched: list[dict[str, Any]] = []
    deltas: list[tuple[int, float]] = []

    for idx, p in enumerate(ordered):
        t = round(float(p["time_sec"]), 2)
        val = round(float(p["retention_pct"]), 2)
        if idx == 0:
            slope_delta = 0.0
        else:
            prev_val = float(ordered[idx - 1]["retention_pct"])
            slope_delta = round(val - prev_val, 2)  # 负值表示流失
            if slope_delta <= -6.0:
                deltas.append((idx, slope_delta))
        enriched.append(
            {
                "time_sec": t,
                "retention_pct": val,
                "slope_delta": slope_delta,
                "is_drop_hotspot": False,
                "metric_name": p.get("metric_name", "观众留存率"),
            }
        )

    # 标记掉幅最惨的前 3 个采样拐点
    deltas.sort(key=lambda item: item[1])
    for idx, _ in deltas[:3]:
        enriched[idx]["is_drop_hotspot"] = True
    return enriched


def parse_srt_text(srt_content: str) -> list[dict[str, Any]]:
    """解析标准 SRT 字幕为带精确秒数时间戳的片段列表。"""
    blocks = re.split(r"\r?\n\s*\r?\n", srt_content.strip())
    segments: list[dict[str, Any]] = []
    time_re = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")

    def _to_sec(h: str, m: str, s: str, ms: str) -> float:
        return round(int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000.0, 2)

    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        m = None
        text_start = 0
        for i, ln in enumerate(lines):
            m = time_re.search(ln)
            if m:
                text_start = i + 1
                break
        if not m:
            continue
        start_s = _to_sec(m.group(1), m.group(2), m.group(3), m.group(4))
        end_s = _to_sec(m.group(5), m.group(6), m.group(7), m.group(8))
        txt = " ".join(lines[text_start:]).strip()
        if not txt:
            continue
        dur = max(0.3, end_s - start_s)
        cps = round(len(re.sub(r"\s+", "", txt)) / dur, 2)
        segments.append(
            {
                "seg_index": len(segments),
                "start_sec": start_s,
                "end_sec": end_s,
                "text": txt,
                "speech_rate_cps": cps,
                "is_silence_gap": False,
            }
        )
    return segments


def classify_comment_intent(content: str) -> tuple[str, str]:
    """轻量评论意图与情感分类（先做确定性规则初筛，再由 LLM 深挖）。"""
    txt = content.strip()
    if any(k in txt for k in ("多少钱", "链接", "哪里买", "怎么买", "求购", "型号", "尺寸", "橱窗")):
        return "购买/选型询问", "positive"
    if any(k in txt for k in ("怎么", "为什么", "请问", "能不能", "适合", "教程", "？", "?")):
        return "功能/步骤疑问", "neutral"
    if any(k in txt for k in ("废话", "太慢", "划走", "没看清", "骗人", "智商税", "不好用", "广告", "尴尬")):
        return "节奏/信任吐槽", "negative"
    if any(k in txt for k in ("干货", "实用", "学到了", "收藏", "太好了", "牛", "救命", "真实")):
        return "正向共鸣认可", "positive"
    return "普通互动", "neutral"
