"""多模型统一客户端、能力分级路由与成本统计引擎。

支持三大核心模式（自动检测，优雅降级）：
1. native_video：原生视频多模态模型（如 Gemini / Qwen-Omni）
2. dual_relay：国内视觉小模型（场记转译）+ 强推理文本模型（如 DeepSeek）双模型接力
3. text_rhythm：纯文本推理模型 + 确定性视听节奏特征兜底
4. demo：未配置真实 API Key 时的内置演示引擎（明示标识，零崩溃体验全链路）
"""

from __future__ import annotations

import base64
import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncGenerator

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.secrets import get_api_key
from app.db.models import ModelProfile

logger = logging.getLogger(__name__)


# 国内与海外主流服务商一键预设目录（使用真实通用模型编号，用户可随时修改）
PROVIDER_PRESETS: list[dict[str, Any]] = [
    {
        "id": "deepseek_reasoner",
        "name": "DeepSeek 强推理（推荐国产大脑）",
        "provider_type": "deepseek",
        "role": "reasoning",
        "base_url": "https://api.deepseek.com/v1",
        "model_id": "deepseek-chat",
        "supports_vision": False,
        "supports_video": False,
        "input_price_per_1m": 2.0,
        "output_price_per_1m": 8.0,
        "hint": "性价比极高的国产导演大脑，搭配千问 VL 或豆包视觉组成双模型接力",
    },
    {
        "id": "qwen_vl_plus",
        "name": "阿里通义千问视觉（推荐国产眼睛）",
        "provider_type": "qwen",
        "role": "vision",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model_id": "qwen-vl-plus",
        "supports_vision": True,
        "supports_video": True,
        "input_price_per_1m": 1.5,
        "output_price_per_1m": 4.5,
        "hint": "国内直连，单条视频关键帧场记转译仅需几分钱",
    },
    {
        "id": "qwen_max",
        "name": "阿里通义千问 Qwen-Max（推理）",
        "provider_type": "qwen",
        "role": "reasoning",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model_id": "qwen-max",
        "supports_vision": False,
        "supports_video": False,
        "input_price_per_1m": 2.4,
        "output_price_per_1m": 9.6,
        "hint": "阿里云百炼统一 Key 可同时驱动文本、视觉与向量检索",
    },
    {
        "id": "doubao_vision",
        "name": "火山引擎豆包视觉（国产视觉/推理）",
        "provider_type": "doubao",
        "role": "vision",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model_id": "doubao-1-5-vision-pro-32k-250115",
        "supports_vision": True,
        "supports_video": False,
        "input_price_per_1m": 3.0,
        "output_price_per_1m": 9.0,
        "hint": "字节自家视觉模型，中文花字与画面识别准确（模型 ID 可换为你的推理接入点）",
    },
    {
        "id": "siliconflow_asr",
        "name": "硅基流动云端 ASR（廉价语音转字幕）",
        "provider_type": "siliconflow",
        "role": "asr",
        "base_url": "https://api.siliconflow.cn/v1",
        "model_id": "FunAudioLLM/SenseVoiceSmall",
        "supports_vision": False,
        "supports_video": False,
        "input_price_per_1m": 0.5,
        "output_price_per_1m": 0.5,
        "hint": "无需打包 500MB 本地权重，秒出中文精确口播字幕",
    },
    {
        "id": "qwen_embedding",
        "name": "阿里云百炼向量模型（Hybrid RAG）",
        "provider_type": "qwen",
        "role": "embedding",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model_id": "text-embedding-v3",
        "supports_vision": False,
        "supports_video": False,
        "input_price_per_1m": 0.5,
        "output_price_per_1m": 0.0,
        "hint": "为爆款积木库提供语义向量检索，与 BM25 组成 RRF 混合检索",
    },
    {
        "id": "gemini_native_video",
        "name": "Google Gemini 多模态（海外原生看片）",
        "provider_type": "gemini",
        "role": "multimodal",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model_id": "gemini-2.5-flash",
        "supports_vision": True,
        "supports_video": True,
        "input_price_per_1m": 2.2,
        "output_price_per_1m": 18.0,
        "hint": "海外网络环境可选，支持 OpenAI 兼容端点与原生多模态理解",
    },
]


@dataclass
class ResolvedProfile:
    id: str
    name: str
    provider_type: str
    role: str
    base_url: str
    model_id: str
    api_key: str
    supports_vision: bool
    supports_video: bool
    input_price_per_1m: float
    output_price_per_1m: float


@dataclass
class LLMCallResult:
    content: str
    model_id: str
    provider_type: str
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_cny: float = 0.0
    duration_ms: int = 0
    used_demo: bool = False


@dataclass
class RouteCapability:
    mode: str  # native_video | dual_relay | text_rhythm | demo
    reasoning: ResolvedProfile | None = None
    vision: ResolvedProfile | None = None
    asr: ResolvedProfile | None = None
    embedding: ResolvedProfile | None = None
    multimodal: ResolvedProfile | None = None
    notes: list[str] = field(default_factory=list)


def extract_json_payload(raw_text: str) -> Any:
    """稳健提取模型返回的 JSON（容忍 markdown 代码块、思维链标签及前后说明文字）。"""
    text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()

    # 优先匹配 ```json ... ``` 代码块
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        candidate = fence.group(1).strip()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    # 尝试直接解析全文
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 定位最外层 {} 或 []
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = text.find(open_ch)
        end = text.rfind(close_ch)
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue

    raise ValueError(f"无法从模型响应中解析有效 JSON：{text[:240]}")


def _estimate_tokens(text: str) -> int:
    # 中文约 1.5 字/token，英文约 4 字符/token，给保守估算用于演示或缺少 usage 时的回退
    return max(1, int(len(text) / 2.2))


def _calc_cost_cny(in_tok: int, out_tok: int, in_price: float, out_price: float) -> float:
    return round((in_tok / 1_000_000) * in_price + (out_tok / 1_000_000) * out_price, 6)


async def resolve_capabilities(db: AsyncSession) -> RouteCapability:
    """根据当前已激活且拥有有效 API Key 的模型配置，自动决定最优分析路由。"""
    rows = (await db.execute(select(ModelProfile).where(ModelProfile.is_active.is_(True)))).scalars().all()
    resolved_by_role: dict[str, ResolvedProfile] = {}

    for row in rows:
        key = get_api_key(row.secret_ref, row.provider_type)
        if not key:
            continue
        prof = ResolvedProfile(
            id=row.id,
            name=row.name,
            provider_type=row.provider_type,
            role=row.role,
            base_url=row.base_url.rstrip("/"),
            model_id=row.model_id,
            api_key=key,
            supports_vision=row.supports_vision,
            supports_video=row.supports_video,
            input_price_per_1m=row.input_price_per_1m,
            output_price_per_1m=row.output_price_per_1m,
        )
        # 同角色取最新激活的一条
        resolved_by_role[row.role] = prof

    multimodal = resolved_by_role.get("multimodal")
    reasoning = resolved_by_role.get("reasoning") or multimodal
    vision = resolved_by_role.get("vision") or (multimodal if multimodal and multimodal.supports_vision else None)
    asr = resolved_by_role.get("asr")
    embedding = resolved_by_role.get("embedding")

    notes: list[str] = []
    if multimodal and multimodal.supports_video and not resolved_by_role.get("reasoning"):
        mode = "native_video"
        notes.append(f"走原生多模态路由：{multimodal.name} ({multimodal.model_id})")
    elif reasoning and vision:
        mode = "dual_relay"
        notes.append(f"走双模型接力路由：视觉场记 {vision.model_id} + 推理大脑 {reasoning.model_id}")
    elif reasoning:
        mode = "text_rhythm"
        notes.append(f"走纯文本+声学节奏兜底路由：{reasoning.model_id}（配置视觉模型可解锁镜头构图诊断）")
    elif get_settings().allow_demo_fallback:
        mode = "demo"
        notes.append("当前处于演示推理模式（仅测试/演示使用）")
    else:
        mode = "unconfigured"
        notes.append("尚未配置模型 API Key；请前往「设置与观测」添加 DeepSeek / 通义千问 / 豆包等模型，或通过 MCP 接入 Antigravity / Codex")

    return RouteCapability(
        mode=mode,
        reasoning=reasoning,
        vision=vision,
        asr=asr,
        embedding=embedding,
        multimodal=multimodal,
        notes=notes,
    )


async def call_openai_compatible_chat(
    profile: ResolvedProfile,
    messages: list[dict[str, Any]],
    temperature: float = 0.35,
    max_tokens: int = 3000,
    json_mode: bool = False,
) -> LLMCallResult:
    """统一调用所有 OpenAI 兼容协议模型（DeepSeek / 通义千问 / 豆包 / 硅基流动 / Gemini OpenAI 端点等）。"""
    settings = get_settings()
    t0 = time.perf_counter()
    url = f"{profile.base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {profile.api_key}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": profile.model_id,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode and profile.provider_type in {"deepseek", "qwen", "openai_compat", "gemini", "siliconflow"}:
        payload["response_format"] = {"type": "json_object"}

    async with httpx.AsyncClient(timeout=settings.request_timeout_sec) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code == 400 and json_mode:
            # 某些兼容端点不支持 response_format，优雅回退重试一次
            payload.pop("response_format", None)
            resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    content = data["choices"][0]["message"]["content"]
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))

    usage = data.get("usage") or {}
    in_tok = int(usage.get("prompt_tokens") or _estimate_tokens(json.dumps(messages, ensure_ascii=False)))
    out_tok = int(usage.get("completion_tokens") or _estimate_tokens(content))
    cost = _calc_cost_cny(in_tok, out_tok, profile.input_price_per_1m, profile.output_price_per_1m)

    return LLMCallResult(
        content=content,
        model_id=profile.model_id,
        provider_type=profile.provider_type,
        input_tokens=in_tok,
        output_tokens=out_tok,
        estimated_cost_cny=cost,
        duration_ms=elapsed_ms,
        used_demo=False,
    )


async def stream_openai_compatible_chat(
    profile: ResolvedProfile,
    messages: list[dict[str, Any]],
    temperature: float = 0.5,
    max_tokens: int = 2400,
) -> AsyncGenerator[str, None]:
    """真正异步 SSE Token 流式调用。"""
    settings = get_settings()
    url = f"{profile.base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {profile.api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": profile.model_id,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }

    async with httpx.AsyncClient(timeout=settings.request_timeout_sec) as client:
        async with client.stream("POST", url, headers=headers, json=payload) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if raw == "[DONE]":
                    break
                try:
                    chunk = json.loads(raw)
                    delta = chunk["choices"][0].get("delta", {})
                    piece = delta.get("content")
                    if piece:
                        yield piece
                except Exception:
                    continue


async def describe_keyframe_batch_with_vlm(
    profile: ResolvedProfile,
    frames: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], LLMCallResult]:
    """第 2 层核心：让国内视觉小模型只做「客观摄影场记」，严禁发散写运营废话。"""
    content_parts: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "你是客观严谨的视频摄影场记员。请严格按顺序观察以下短视频关键帧，"
                "不要评价视频好坏，也不要给运营建议，只输出纯 JSON 数组，每项包含：\n"
                '{"shot_index": int, "framing": "特写/近景/中景/全景/俯拍/屏录", '
                '"visual_summary": "20-45字客观描述画面主体、动作与信息变化", '
                '"on_screen_text": "画面中醒目大字或花字，无则空串", '
                '"visual_hook_present": true/false（画面是否存在强烈前后对比、结果展示或视觉冲击）}'
            ),
        }
    ]

    for item in frames:
        img_path = Path(item["frame_path"])
        if not img_path.exists():
            continue
        b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
        content_parts.append(
            {
                "type": "text",
                "text": f"[镜头#{item['shot_index']} | 时间 {item['start_sec']:.1f}s-{item['end_sec']:.1f}s]",
            }
        )
        content_parts.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
            }
        )

    res = await call_openai_compatible_chat(
        profile=profile,
        messages=[{"role": "user", "content": content_parts}],
        temperature=0.1,
        max_tokens=2000,
        json_mode=False,
    )
    parsed = extract_json_payload(res.content)
    if isinstance(parsed, dict) and "shots" in parsed:
        parsed = parsed["shots"]
    if not isinstance(parsed, list):
        parsed = []
    return parsed, res


async def transcribe_audio_with_cloud_asr(
    profile: ResolvedProfile,
    audio_path: Path,
) -> list[dict[str, Any]]:
    """调用 OpenAI 兼容云端 ASR 接口（如硅基流动 SenseVoice / Whisper API）。"""
    settings = get_settings()
    url = f"{profile.base_url}/audio/transcriptions"
    headers = {"Authorization": f"Bearer {profile.api_key}"}

    async with httpx.AsyncClient(timeout=settings.request_timeout_sec) as client:
        with audio_path.open("rb") as f:
            files = {"file": (audio_path.name, f, "audio/wav")}
            data = {
                "model": profile.model_id,
                "response_format": "verbose_json",
            }
            resp = await client.post(url, headers=headers, files=files, data=data)
            if resp.status_code >= 400:
                # 某些云端 ASR 仅支持 json 响应格式，自动回退
                f.seek(0)
                data["response_format"] = "json"
                resp = await client.post(url, headers=headers, files={"file": (audio_path.name, f, "audio/wav")}, data=data)
            resp.raise_for_status()
            payload = resp.json()

    segments = payload.get("segments")
    if isinstance(segments, list) and segments:
        out: list[dict[str, Any]] = []
        for idx, seg in enumerate(segments):
            txt = str(seg.get("text", "")).strip()
            if not txt:
                continue
            out.append(
                {
                    "seg_index": idx,
                    "start_sec": round(float(seg.get("start", 0.0)), 2),
                    "end_sec": round(float(seg.get("end", 0.0)), 2),
                    "text": txt,
                }
            )
        return out

    # 若仅返回整段 text，按标点均匀切分
    full_text = str(payload.get("text", "")).strip()
    if not full_text:
        return []
    clauses = [c.strip() for c in re.split(r"[。！？!?；;\n]+", full_text) if c.strip()]
    duration_est = max(len(full_text) / 4.2, 5.0)
    cursor = 0.0
    out = []
    total_chars = max(sum(len(c) for c in clauses), 1)
    for idx, c in enumerate(clauses):
        span = round(duration_est * (len(c) / total_chars), 2)
        out.append(
            {
                "seg_index": idx,
                "start_sec": round(cursor, 2),
                "end_sec": round(cursor + span, 2),
                "text": c,
            }
        )
        cursor += span
    return out


async def compute_text_embedding(
    text: str,
    profile: ResolvedProfile | None = None,
) -> list[float]:
    """优先调用真实 Embedding API；无配置或调用失败时回退为确定性字符 n-gram 局部敏感哈希向量。"""
    if profile:
        try:
            url = f"{profile.base_url}/embeddings"
            headers = {
                "Authorization": f"Bearer {profile.api_key}",
                "Content-Type": "application/json",
            }
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    url,
                    headers=headers,
                    json={"model": profile.model_id, "input": text[:2000]},
                )
                resp.raise_for_status()
                data = resp.json()
                vec = data["data"][0]["embedding"]
                if isinstance(vec, list) and vec:
                    return [float(x) for x in vec]
        except Exception as exc:
            logger.warning("云端 Embedding 调用失败，优雅降级为本地字符向量: %s", exc)

    return local_char_ngram_embedding(text, dim=128)


def local_char_ngram_embedding(text: str, dim: int = 128) -> list[float]:
    """零外部依赖的确定性中文 2-gram/3-gram 归一化哈希向量（保证本地离线也能跑通 Hybrid RRF 检索）。"""
    clean = re.sub(r"\s+", "", text.lower())
    vec = [0.0] * dim
    if not clean:
        return vec
    grams: list[str] = []
    for n in (1, 2, 3):
        for i in range(max(0, len(clean) - n + 1)):
            grams.append(clean[i : i + n])
    for g in grams:
        h = 2166136261
        for ch in g:
            h ^= ord(ch)
            h = (h * 16777619) & 0xFFFFFFFF
        idx = h % dim
        sign = 1.0 if ((h >> 16) & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 5) for v in vec]


async def test_profile_connectivity(profile: ResolvedProfile) -> dict[str, Any]:
    """测试模型连通性（返回延迟、模型响应摘要或明确错误原因）。"""
    t0 = time.perf_counter()
    try:
        if profile.role == "embedding":
            vec = await compute_text_embedding("Sprivo 连通性测试", profile=profile)
            return {
                "ok": True,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "message": f"Embedding 连通成功，向量维度 {len(vec)}",
            }
        if profile.role == "asr":
            # 检查 endpoint 可达性（部分 ASR 服务仅支持 POST multipart，先试 models 列表）
            async with httpx.AsyncClient(timeout=15.0) as client:
                r = await client.get(
                    f"{profile.base_url}/models",
                    headers={"Authorization": f"Bearer {profile.api_key}"},
                )
            ok = r.status_code < 500
            return {
                "ok": ok,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "message": f"ASR 服务响应状态 {r.status_code}" if ok else f"服务不可达 ({r.status_code})",
            }

        res = await call_openai_compatible_chat(
            profile=profile,
            messages=[{"role": "user", "content": '请仅回复 JSON: {"status":"ok"}'}],
            temperature=0.0,
            max_tokens=32,
        )
        return {
            "ok": True,
            "latency_ms": res.duration_ms,
            "message": f"连通成功：{res.content[:80]}",
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
        }
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "message": f"连接失败：{exc}",
        }
