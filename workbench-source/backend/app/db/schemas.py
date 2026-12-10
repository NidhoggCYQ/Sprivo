"""API 与 Agent 共享的 Pydantic v2 数据契约。"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


# ---------- 模型配置 ----------

class ModelProfileCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    provider_type: str = Field(..., description="deepseek | qwen | doubao | siliconflow | openai_compat | gemini | anthropic")
    role: str = Field(..., description="reasoning | vision | asr | embedding | multimodal")
    base_url: str = Field(..., min_length=1)
    model_id: str = Field(..., min_length=1)
    api_key: str | None = None
    supports_vision: bool = False
    supports_video: bool = False
    is_active: bool = True
    input_price_per_1m: float = 2.0
    output_price_per_1m: float = 8.0


class ModelProfileUpdate(BaseModel):
    name: str | None = None
    base_url: str | None = None
    model_id: str | None = None
    api_key: str | None = None
    supports_vision: bool | None = None
    supports_video: bool | None = None
    is_active: bool | None = None
    input_price_per_1m: float | None = None
    output_price_per_1m: float | None = None


class ModelProfileOut(BaseModel):
    id: str
    name: str
    provider_type: str
    role: str
    base_url: str
    model_id: str
    supports_vision: bool
    supports_video: bool
    is_active: bool
    has_api_key: bool
    masked_key: str | None = None
    input_price_per_1m: float
    output_price_per_1m: float
    created_at: datetime


# ---------- 视频与多轨时间轴 ----------

class RetentionPointIn(BaseModel):
    time_sec: float = Field(..., ge=0)
    retention_pct: float = Field(..., ge=0, le=100)
    metric_name: str = "观众留存率"


class CommentIn(BaseModel):
    content: str = Field(..., min_length=1)
    likes: int = 0
    external_id: str | None = None


class VideoMetricsUpdate(BaseModel):
    views: int | None = None
    likes: int | None = None
    comments_count: int | None = None
    shares: int | None = None
    completion_rate: float | None = None
    retention_5s: float | None = None
    shooting_constraints: dict[str, Any] | None = None


class VideoCreateFromUrl(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    source_url: str = Field(..., min_length=1)
    purpose: str = "benchmark"
    tags: list[str] = Field(default_factory=list)


class ShotOut(BaseModel):
    id: str
    shot_index: int
    start_sec: float
    end_sec: float
    duration_sec: float
    keyframe_url: str | None = None
    framing: str
    visual_summary: str
    on_screen_text: str
    visual_hook_present: bool
    motion_score: float


class TranscriptOut(BaseModel):
    id: str
    seg_index: int
    start_sec: float
    end_sec: float
    text: str
    speech_rate_cps: float
    is_silence_gap: bool
    energy_db: float | None = None


class RetentionOut(BaseModel):
    id: str
    time_sec: float
    retention_pct: float
    slope_delta: float
    is_drop_hotspot: bool
    metric_name: str


class CommentOut(BaseModel):
    id: str
    content: str
    likes: int
    intent_tag: str
    sentiment: str


class TeardownReportOut(BaseModel):
    id: str
    video_id: str
    route_mode: str
    summary: str
    hook_score: int
    pacing_score: int
    structure_score: int
    timeline_markers: list[dict[str, Any]]
    hook_diagnosis: dict[str, Any]
    drop_attributions: list[dict[str, Any]]
    action_items: list[dict[str, Any]]
    referenced_pattern_ids: list[str]
    critic_passed: bool
    critic_notes: str
    critic_rounds: int
    trace_id: str | None = None
    created_at: datetime


class VideoSummaryOut(BaseModel):
    id: str
    title: str
    purpose: str
    source_type: str
    duration_sec: float
    shot_count: int
    avg_shot_sec: float
    cut_count_first_5s: int
    speech_rate_cps: float
    silence_ratio: float
    views: int | None = None
    likes: int | None = None
    completion_rate: float | None = None
    retention_5s: float | None = None
    status: str
    is_demo: bool
    tags: list[str]
    has_report: bool = False
    latest_hook_score: int | None = None
    created_at: datetime


class VideoTimelineOut(BaseModel):
    video: VideoSummaryOut
    video_stream_url: str | None = None
    shooting_constraints: dict[str, Any]
    shots: list[ShotOut]
    transcripts: list[TranscriptOut]
    retentions: list[RetentionOut]
    comments: list[CommentOut]
    latest_report: TeardownReportOut | None = None


# ---------- 爆款积木库（Hybrid RAG） ----------

class ViralPatternCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    category: str = "通用"
    hook_type: str = "结果前置"
    duration_sec: float = 45.0
    pacing_style: str = "快节奏高密度"
    hook_formula: str = Field(..., min_length=1)
    structure_blocks: list[dict[str, Any]] = Field(default_factory=list)
    visual_tactics: str = ""
    comment_insights: str = ""
    tags: list[str] = Field(default_factory=list)
    source_url: str | None = None
    source_video_id: str | None = None


class ViralPatternOut(BaseModel):
    id: str
    source_video_id: str | None = None
    title: str
    category: str
    hook_type: str
    duration_sec: float
    pacing_style: str
    hook_formula: str
    structure_blocks: list[dict[str, Any]]
    visual_tactics: str
    comment_insights: str
    tags: list[str]
    source_url: str | None = None
    is_demo: bool
    score: float | None = None
    match_channel: str | None = None  # bm25 | vector | hybrid_rrf
    created_at: datetime


# ---------- 分镜创作画布 ----------

class StoryboardGenerateIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    topic: str = Field(..., min_length=1)
    source_video_id: str | None = None
    reference_pattern_ids: list[str] = Field(default_factory=list)
    target_duration_sec: int = Field(default=45, ge=10, le=300)
    shooting_constraints: dict[str, Any] = Field(default_factory=dict)


class StoryboardCardUpdate(BaseModel):
    segment_role: str | None = None
    duration_sec: float | None = None
    framing: str | None = None
    visual_script: str | None = None
    spoken_copy: str | None = None
    on_screen_text: str | None = None
    broll_note: str | None = None


class CardRewriteIn(BaseModel):
    instruction: str = Field(..., min_length=1, description="例如：我一个人室内手机拍不了室外，改成书桌前能拍的动作")


class StoryboardCardOut(BaseModel):
    id: str
    card_index: int
    segment_role: str
    duration_sec: float
    framing: str
    visual_script: str
    spoken_copy: str
    on_screen_text: str
    broll_note: str
    reference_citation: str
    revision_count: int


class StoryboardOut(BaseModel):
    id: str
    title: str
    topic: str
    source_video_id: str | None = None
    reference_pattern_ids: list[str]
    target_duration_sec: int
    shooting_constraints: dict[str, Any]
    status: str
    trace_id: str | None = None
    cards: list[StoryboardCardOut]
    created_at: datetime
    updated_at: datetime


# ---------- 对话与可观测 ----------

class ChatRequest(BaseModel):
    video_id: str | None = None
    storyboard_id: str | None = None
    message: str = Field(..., min_length=1)
    focus_time_sec: float | None = None


class ChatMessageOut(BaseModel):
    id: str
    role: str
    content: str
    citations: list[dict[str, Any]]
    trace_id: str | None = None
    created_at: datetime


class AgentTraceOut(BaseModel):
    id: str
    workflow_name: str
    target_id: str | None = None
    status: str
    route_mode: str
    total_duration_ms: int
    total_input_tokens: int
    total_output_tokens: int
    estimated_cost_cny: float
    critic_retries: int
    steps: list[dict[str, Any]]
    error_message: str | None = None
    created_at: datetime
