"""Sprivo v2.0 规范化关系数据模型（12 张核心实体表）。

彻底取代旧版单张 records JSON 大表，保证外键完整性、毫秒级索引查询与清晰扩展性。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def _uuid() -> str:
    return uuid.uuid4().hex[:16]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ModelProfile(Base):
    """多模型服务配置（不含 API Key 明文，仅保存凭据引用 secret_ref）。"""

    __tablename__ = "model_profiles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    # role: reasoning | vision | asr | embedding | multimodal
    role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    base_url: Mapped[str] = mapped_column(String(300), nullable=False)
    model_id: Mapped[str] = mapped_column(String(120), nullable=False)
    secret_ref: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    supports_vision: Mapped[bool] = mapped_column(Boolean, default=False)
    supports_video: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    input_price_per_1m: Mapped[float] = mapped_column(Float, default=2.0)  # 元/百万输入token
    output_price_per_1m: Mapped[float] = mapped_column(Float, default=8.0)  # 元/百万输出token
    extra_config: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class Video(Base):
    """视频资产主表（含确定性视听体检摘要特征）。"""

    __tablename__ = "videos"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # own（自己待复盘作品） | benchmark（同行对标爆款）
    purpose: Mapped[str] = mapped_column(String(24), default="own", index=True)
    # upload | url | douyin_cli | demo
    source_type: Mapped[str] = mapped_column(String(24), default="upload")
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    platform_item_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    thumbnail_path: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # 基础媒体与确定性算法提取的客观特征（0 幻觉）
    duration_sec: Mapped[float] = mapped_column(Float, default=0.0)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    fps: Mapped[float] = mapped_column(Float, default=0.0)
    has_audio: Mapped[bool] = mapped_column(Boolean, default=True)
    shot_count: Mapped[int] = mapped_column(Integer, default=0)
    avg_shot_sec: Mapped[float] = mapped_column(Float, default=0.0)
    cut_count_first_5s: Mapped[int] = mapped_column(Integer, default=0)
    speech_rate_cps: Mapped[float] = mapped_column(Float, default=0.0)  # 字/秒
    silence_ratio: Mapped[float] = mapped_column(Float, default=0.0)  # 静默占比 0~1

    # 核心运营指标快照（缺失保留 None，绝不补 0）
    views: Mapped[int | None] = mapped_column(Integer, nullable=True)
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shares: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_rate: Mapped[float | None] = mapped_column(Float, nullable=True)  # 0~100
    retention_5s: Mapped[float | None] = mapped_column(Float, nullable=True)  # 0~100

    # 处理状态与拍摄背景
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    shooting_constraints: Mapped[dict] = mapped_column(JSON, default=dict)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    shots: Mapped[list["VideoShot"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", order_by="VideoShot.shot_index"
    )
    transcripts: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", order_by="TranscriptSegment.start_sec"
    )
    retentions: Mapped[list["RetentionPoint"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", order_by="RetentionPoint.time_sec"
    )
    comments: Mapped[list["VideoComment"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", order_by="VideoComment.likes.desc()"
    )
    reports: Mapped[list["TeardownReport"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", order_by="TeardownReport.created_at.desc()"
    )


class VideoShot(Base):
    """镜头切分与视觉场记描述表。"""

    __tablename__ = "video_shots"
    __table_args__ = (Index("ix_video_shots_video_start", "video_id", "start_sec"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False)
    shot_index: Mapped[int] = mapped_column(Integer, nullable=False)
    start_sec: Mapped[float] = mapped_column(Float, nullable=False)
    end_sec: Mapped[float] = mapped_column(Float, nullable=False)
    duration_sec: Mapped[float] = mapped_column(Float, nullable=False)
    keyframe_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    framing: Mapped[str] = mapped_column(String(60), default="未知景别")
    visual_summary: Mapped[str] = mapped_column(Text, default="")
    on_screen_text: Mapped[str] = mapped_column(Text, default="")
    visual_hook_present: Mapped[bool] = mapped_column(Boolean, default=False)
    motion_score: Mapped[float] = mapped_column(Float, default=0.0)

    video: Mapped["Video"] = relationship(back_populates="shots")


class TranscriptSegment(Base):
    """词/句级时间轴字幕与声学冷场段表。"""

    __tablename__ = "transcript_segments"
    __table_args__ = (Index("ix_transcript_video_start", "video_id", "start_sec"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False)
    seg_index: Mapped[int] = mapped_column(Integer, nullable=False)
    start_sec: Mapped[float] = mapped_column(Float, nullable=False)
    end_sec: Mapped[float] = mapped_column(Float, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    speech_rate_cps: Mapped[float] = mapped_column(Float, default=0.0)
    is_silence_gap: Mapped[bool] = mapped_column(Boolean, default=False)
    energy_db: Mapped[float | None] = mapped_column(Float, nullable=True)

    video: Mapped["Video"] = relationship(back_populates="transcripts")


class RetentionPoint(Base):
    """真实留存采样点与掉点斜率表（绝不插值造假，缺失保持断开）。"""

    __tablename__ = "retention_points"
    __table_args__ = (Index("ix_retention_video_time", "video_id", "time_sec"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False)
    time_sec: Mapped[float] = mapped_column(Float, nullable=False)
    retention_pct: Mapped[float] = mapped_column(Float, nullable=False)  # 0 ~ 100
    slope_delta: Mapped[float] = mapped_column(Float, default=0.0)  # 相对上一点下降幅度
    is_drop_hotspot: Mapped[bool] = mapped_column(Boolean, default=False)
    metric_name: Mapped[str] = mapped_column(String(60), default="观众留存率")

    video: Mapped["Video"] = relationship(back_populates="retentions")


class VideoComment(Base):
    """评论样本与意图聚类表。"""

    __tablename__ = "video_comments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    external_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    intent_tag: Mapped[str] = mapped_column(String(40), default="普通互动")  # 疑问/吐槽/购买意向/共鸣
    sentiment: Mapped[str] = mapped_column(String(20), default="neutral")

    video: Mapped["Video"] = relationship(back_populates="comments")


class TeardownReport(Base):
    """AI 视听拉片复盘报告（结构化诊断 + 证据溯源 + 质检记录）。"""

    __tablename__ = "teardown_reports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    # native_video | dual_relay | text_rhythm | demo | external_agent
    route_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    hook_score: Mapped[int] = mapped_column(Integer, default=0)  # 0~100
    pacing_score: Mapped[int] = mapped_column(Integer, default=0)
    structure_score: Mapped[int] = mapped_column(Integer, default=0)

    # 带时间戳与镜头/评论引用的时间轴标注气泡
    timeline_markers: Mapped[list] = mapped_column(JSON, default=list)
    hook_diagnosis: Mapped[dict] = mapped_column(JSON, default=dict)
    drop_attributions: Mapped[list] = mapped_column(JSON, default=list)
    action_items: Mapped[list] = mapped_column(JSON, default=list)
    referenced_pattern_ids: Mapped[list] = mapped_column(JSON, default=list)

    critic_passed: Mapped[bool] = mapped_column(Boolean, default=True)
    critic_notes: Mapped[str] = mapped_column(Text, default="")
    critic_rounds: Mapped[int] = mapped_column(Integer, default=1)
    trace_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    video: Mapped["Video"] = relationship(back_populates="reports")


class ViralPattern(Base):
    """爆款积木知识库（供 Hybrid RAG：FTS5 BM25 + Dense Vector RRF 融合检索）。"""

    __tablename__ = "viral_patterns"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    source_video_id: Mapped[str | None] = mapped_column(ForeignKey("videos.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="通用", index=True)
    hook_type: Mapped[str] = mapped_column(String(80), default="结果前置", index=True)
    duration_sec: Mapped[float] = mapped_column(Float, default=45.0)
    pacing_style: Mapped[str] = mapped_column(String(80), default="快节奏高密度")
    hook_formula: Mapped[str] = mapped_column(Text, nullable=False)
    structure_blocks: Mapped[list] = mapped_column(JSON, default=list)
    visual_tactics: Mapped[str] = mapped_column(Text, default="")
    comment_insights: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Storyboard(Base):
    """分镜创作画布主表。"""

    __tablename__ = "storyboards"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    source_video_id: Mapped[str | None] = mapped_column(ForeignKey("videos.id", ondelete="SET NULL"), nullable=True)
    reference_pattern_ids: Mapped[list] = mapped_column(JSON, default=list)
    target_duration_sec: Mapped[int] = mapped_column(Integer, default=45)
    shooting_constraints: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="draft")
    trace_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    cards: Mapped[list["StoryboardCard"]] = relationship(
        back_populates="storyboard", cascade="all, delete-orphan", order_by="StoryboardCard.card_index"
    )


class StoryboardCard(Base):
    """分镜画布单张分镜卡片（支持单卡局部 AI 重写与拖拽排序）。"""

    __tablename__ = "storyboard_cards"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    storyboard_id: Mapped[str] = mapped_column(ForeignKey("storyboards.id", ondelete="CASCADE"), nullable=False, index=True)
    card_index: Mapped[int] = mapped_column(Integer, nullable=False)
    # hook | pain | demo | proof | twist | cta
    segment_role: Mapped[str] = mapped_column(String(32), default="demo")
    duration_sec: Mapped[float] = mapped_column(Float, default=5.0)
    framing: Mapped[str] = mapped_column(String(80), default="中景")
    visual_script: Mapped[str] = mapped_column(Text, default="")
    spoken_copy: Mapped[str] = mapped_column(Text, default="")
    on_screen_text: Mapped[str] = mapped_column(Text, default="")
    broll_note: Mapped[str] = mapped_column(Text, default="")
    reference_citation: Mapped[str] = mapped_column(String(200), default="")
    revision_count: Mapped[int] = mapped_column(Integer, default=1)

    storyboard: Mapped["Storyboard"] = relationship(back_populates="cards")


class ChatMessage(Base):
    """内置 AI 导演对话记录（绑定具体视频或分镜画布，支持引用溯源）。"""

    __tablename__ = "chat_messages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    video_id: Mapped[str | None] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=True, index=True)
    storyboard_id: Mapped[str | None] = mapped_column(ForeignKey("storyboards.id", ondelete="CASCADE"), nullable=True, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    trace_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class AgentTrace(Base):
    """全链路可观测性（Observability）记录：节点耗时、模型路由、Token 与费用。"""

    __tablename__ = "agent_traces"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    workflow_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(24), default="running")  # running | completed | failed
    route_mode: Mapped[str] = mapped_column(String(32), default="demo")
    total_duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    total_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_cny: Mapped[float] = mapped_column(Float, default=0.0)
    critic_retries: Mapped[int] = mapped_column(Integer, default=0)
    steps: Mapped[list] = mapped_column(JSON, default=list)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
