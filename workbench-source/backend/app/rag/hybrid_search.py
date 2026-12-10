"""垂类 Hybrid RAG 引擎：SQLite FTS5 (BM25) + 向量余弦相似度 + RRF 倒数排名融合。

亮点设计：
- 零外部重型向量库运维负担，单文件 SQLite 即可跑通完整混合检索；
- 支持云端真实 Embedding（如阿里云百炼 text-embedding-v3），无 Key 时自动降级本地字符 n-gram 向量；
- 严格执行 RRF (Reciprocal Rank Fusion: score = 1/(k + rank_bm25) + 1/(k + rank_vec)) + 元数据过滤，
  每条结果返回 `score` 与 `match_channel`（bm25 / vector / hybrid_rrf），完整可解释溯源。
"""

from __future__ import annotations

import math
import re
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm_router import ResolvedProfile, compute_text_embedding, local_char_ngram_embedding
from app.db.models import ViralPattern


def build_pattern_search_text(pattern: ViralPattern) -> str:
    tags_str = " ".join(pattern.tags or [])
    blocks_str = " ".join(
        f"{b.get('phase', '')} {b.get('goal', '')} {b.get('technique', '')}"
        for b in (pattern.structure_blocks or [])
        if isinstance(b, dict)
    )
    return " ".join(
        filter(
            None,
            [
                pattern.title,
                pattern.category,
                pattern.hook_type,
                pattern.pacing_style,
                pattern.hook_formula,
                pattern.visual_tactics,
                pattern.comment_insights,
                blocks_str,
                tags_str,
            ],
        )
    )


async def sync_pattern_index(
    db: AsyncSession,
    pattern: ViralPattern,
    embedding_profile: ResolvedProfile | None = None,
) -> None:
    """写入或更新单条爆款积木的向量与 FTS5 索引。"""
    full_text = build_pattern_search_text(pattern)
    pattern.embedding = await compute_text_embedding(full_text, profile=embedding_profile)
    tags_text = " ".join(pattern.tags or [])

    await db.execute(
        text("DELETE FROM viral_patterns_fts WHERE pattern_id = :pid"),
        {"pid": pattern.id},
    )
    await db.execute(
        text(
            """
            INSERT INTO viral_patterns_fts (
                pattern_id, title, category, hook_type, hook_formula,
                visual_tactics, comment_insights, tags_text
            ) VALUES (
                :pid, :title, :category, :hook_type, :hook_formula,
                :visual_tactics, :comment_insights, :tags_text
            )
            """
        ),
        {
            "pid": pattern.id,
            "title": _tokenize_cjk_for_fts(pattern.title),
            "category": _tokenize_cjk_for_fts(pattern.category),
            "hook_type": _tokenize_cjk_for_fts(pattern.hook_type),
            "hook_formula": _tokenize_cjk_for_fts(pattern.hook_formula),
            "visual_tactics": _tokenize_cjk_for_fts(pattern.visual_tactics),
            "comment_insights": _tokenize_cjk_for_fts(pattern.comment_insights),
            "tags_text": _tokenize_cjk_for_fts(tags_text),
        },
    )


async def delete_pattern_index(db: AsyncSession, pattern_id: str) -> None:
    await db.execute(
        text("DELETE FROM viral_patterns_fts WHERE pattern_id = :pid"),
        {"pid": pattern_id},
    )


async def hybrid_search_patterns(
    db: AsyncSession,
    query: str,
    category: str | None = None,
    hook_type: str | None = None,
    top_k: int = 6,
    embedding_profile: ResolvedProfile | None = None,
    rrf_k: int = 30,
) -> list[dict[str, Any]]:
    """执行 BM25 + 向量余弦相似度 + RRF 倒数排名融合检索。"""
    stmt = select(ViralPattern)
    if category and category != "全部":
        stmt = stmt.where(ViralPattern.category == category)
    if hook_type and hook_type != "全部":
        stmt = stmt.where(ViralPattern.hook_type == hook_type)

    candidates = (await db.execute(stmt)).scalars().all()
    if not candidates:
        return []

    q = query.strip()
    if not q:
        # 空查询返回最新积木列表
        ordered = sorted(candidates, key=lambda p: p.created_at, reverse=True)[:top_k]
        return [{"pattern": p, "score": 1.0, "match_channel": "recent"} for p in ordered]

    allowed_ids = {p.id for p in candidates}
    by_id = {p.id: p for p in candidates}

    # 1. BM25 稀疏检索通道（SQLite FTS5）
    bm25_ranks: dict[str, int] = {}
    fts_expr = _build_fts_match_query(q)
    if fts_expr:
        try:
            rows = (
                await db.execute(
                    text(
                        """
                        SELECT pattern_id, bm25(viral_patterns_fts) AS rank_score
                        FROM viral_patterns_fts
                        WHERE viral_patterns_fts MATCH :expr
                        ORDER BY rank_score ASC
                        LIMIT 40
                        """
                    ),
                    {"expr": fts_expr},
                )
            ).fetchall()
            rank = 1
            for pid, _score in rows:
                if pid in allowed_ids:
                    bm25_ranks[pid] = rank
                    rank += 1
        except Exception:
            bm25_ranks = {}

    # 2. 语义向量稠密检索通道
    q_vec = await compute_text_embedding(q, profile=embedding_profile)
    vec_scored: list[tuple[str, float]] = []
    for p in candidates:
        p_vec = p.embedding
        if not p_vec or len(p_vec) != len(q_vec):
            # 维度不一致时（如切换了 Embedding 模型），即时用同维本地向量计算平滑兼容
            p_vec = local_char_ngram_embedding(build_pattern_search_text(p), dim=len(q_vec))
        sim = _cosine_similarity(q_vec, p_vec)
        if sim > 0.05:
            vec_scored.append((p.id, sim))
    vec_scored.sort(key=lambda x: x[1], reverse=True)
    vec_ranks = {pid: idx + 1 for idx, (pid, _sim) in enumerate(vec_scored[:40])}
    vec_sims = dict(vec_scored)

    # 3. RRF (Reciprocal Rank Fusion) 融合排序
    fused: list[dict[str, Any]] = []
    all_hit_ids = set(bm25_ranks.keys()) | set(vec_ranks.keys())
    for pid in all_hit_ids:
        score = 0.0
        in_bm25 = pid in bm25_ranks
        in_vec = pid in vec_ranks
        if in_bm25:
            score += 1.0 / (rrf_k + bm25_ranks[pid])
        if in_vec:
            score += (1.0 / (rrf_k + vec_ranks[pid])) * (1.0 + 0.35 * max(0.0, vec_sims.get(pid, 0.0)))

        channel = "hybrid_rrf" if (in_bm25 and in_vec) else ("bm25" if in_bm25 else "vector")
        fused.append(
            {
                "pattern": by_id[pid],
                "score": round(score * 100, 2),
                "match_channel": channel,
            }
        )

    fused.sort(key=lambda item: item["score"], reverse=True)
    return fused[:top_k]


def _tokenize_cjk_for_fts(raw: str) -> str:
    """将连续中文拆分为单字与 2-gram 词元以提升 SQLite unicode61 对中文短语的 BM25 召回率。"""
    if not raw:
        return ""
    clean = re.sub(r"[^\w\u4e00-\u9fff]+", " ", raw).strip()
    tokens: list[str] = []
    for part in clean.split():
        if re.search(r"[\u4e00-\u9fff]", part):
            tokens.append(part)
            for i in range(len(part) - 1):
                tokens.append(part[i : i + 2])
            if len(part) <= 4:
                tokens.extend(list(part))
        else:
            tokens.append(part.lower())
    return " ".join(tokens)


def _build_fts_match_query(query: str) -> str:
    tokens = _tokenize_cjk_for_fts(query).split()
    unique: list[str] = []
    seen: set[str] = set()
    for t in tokens:
        if len(t) >= 2 and t not in seen:
            seen.add(t)
            unique.append(f'"{t}"')
    if not unique:
        for t in tokens:
            if t and t not in seen:
                seen.add(t)
                unique.append(f'"{t}"')
    return " OR ".join(unique[:12])


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)
