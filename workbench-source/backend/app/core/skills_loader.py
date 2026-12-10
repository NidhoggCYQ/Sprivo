"""统一 Skill 资产加载器（内外通用：一份 SKILL.md 同时服务内置 LangGraph 与外部 Antigravity / Codex）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.config import get_settings


def list_skills() -> list[dict[str, Any]]:
    """扫描 skills/ 目录，返回全部可用短视频运营 Skill 元数据与内容。"""
    skills_dir = get_settings().resolved_skills_dir
    if not skills_dir.exists():
        return []

    results: list[dict[str, Any]] = []
    for sub in sorted(skills_dir.iterdir()):
        if not sub.is_dir():
            continue
        skill_md = sub / "SKILL.md"
        if not skill_md.exists():
            continue
        raw = skill_md.read_text(encoding="utf-8")
        meta = _parse_frontmatter(raw)
        rubric_path = sub / "rubric.md"
        rubric = rubric_path.read_text(encoding="utf-8") if rubric_path.exists() else ""
        results.append(
            {
                "id": sub.name,
                "name": meta.get("name", sub.name),
                "description": meta.get("description", ""),
                "content": raw,
                "rubric": rubric,
                "path": str(skill_md),
            }
        )
    return results


def load_skill_prompt(skill_id: str) -> str:
    """加载指定 Skill 的 SKILL.md + rubric.md 作为 Agent 节点领域指令。"""
    skills_dir = get_settings().resolved_skills_dir
    sub = skills_dir / skill_id
    parts: list[str] = []
    for fname in ("SKILL.md", "rubric.md"):
        p = sub / fname
        if p.exists():
            parts.append(p.read_text(encoding="utf-8").strip())
    return "\n\n---\n\n".join(parts)


def render_master_agent_skill_md(api_base: str, web_base: str) -> str:
    """动态生成面向 Antigravity / Codex / Claude Code 的统一 `/skill.md` 入口说明书。"""
    skills = list_skills()
    skill_lines = "\n".join(
        f"- **`{s['id']}`**: {s['description']}（详情接口：`GET {api_base}/api/skills/{s['id']}`）"
        for s in skills
    )
    return f"""---
name: sprivo-short-video-workbench
description: 连接本地或远程 Sprivo v2.0 短视频 AI 视听拉片与爆款重构工作台，在不导入工作台源码的前提下，通过 MCP 工具或 HTTP/CLI 驱动专业级短视频复盘、爆款积木检索与分镜改写。
---

# Sprivo v2.0 外部 AI Agent 接入指南（Antigravity / Codex / Claude Code）

> **核心原则**：不要打开或修改 Sprivo 的源代码仓库。你只需要通过 MCP 工具（推荐）或以下本地 API / `sprivo-cli` 调用工作台的视听解析、爆款知识库与可视化写回能力。

## 1. 服务端点
- **API & MCP 根地址**：`{api_base}`
- **Streamable HTTP MCP 端点**：`{api_base}/mcp`
- **可视化工作台地址**：`{web_base}`

## 2. 推荐协作闭环（你在当「顶级导演大脑」，Sprivo 当「眼睛、手脚和画布」）
1. **视频入库与特征提取**：调用 `ingest_video`（支持本地 MP4 路径或视频 ID），Sprivo 后端自动用 PySceneDetect + FFmpeg + ASR 完成切镜、冷场检测与时间轴对齐。
2. **获取全息时间轴**：调用 `get_video_timeline(video_id)`，获取精确到 0.1 秒的 `[镜头分镜 + 画面描述 + 口播字幕 + 留存掉点 + 评论]`。
3. **检索爆款积木库（Hybrid RAG）**：调用 `search_viral_library(query)` 找出同赛道高完播结构卡片。
4. **按内置领域 Skill 深度分析**：严格遵循下方专业 Skill 与红线（禁止空话、每条结论必须带 `[00:03.2 | 镜头#2]` 或 `[评论#N]` 证据溯源）。
5. **写回可视化工作台**：调用 `save_teardown_report` 或 `save_storyboard` 持久化结构化结果，并将返回的**可视化直达链接**（如 `{web_base}/review/{{video_id}}`）呈现给用户，让用户在多轨时间轴上点击掉点看画面、拖拽精修分镜。

## 3. 内置垂类专业 Skills（内外共用）
{skill_lines}

## 4. 快速命令参考（若未配置 MCP，也可直接用 curl / sprivo-cli）
- 查看视频列表：`GET {api_base}/api/videos`
- 读取完整时间轴：`GET {api_base}/api/videos/{{video_id}}/timeline`
- 触发内置 LangGraph 自动拉片：`POST {api_base}/api/videos/{{video_id}}/teardown`
- 混合检索爆款积木：`GET {api_base}/api/library/search?q=结果前置`
- 生成分镜卡片板：`POST {api_base}/api/storyboards/generate`
"""


def _parse_frontmatter(text: str) -> dict[str, str]:
    meta: dict[str, str] = {}
    if not text.startswith("---"):
        return meta
    parts = text.split("---", 2)
    if len(parts) < 3:
        return meta
    for line in parts[1].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta
