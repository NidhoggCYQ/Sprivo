"""sprivo-cli：面向极客与外部 AI Agent 的轻量命令行工具。

用法示例：
  sprivo-cli skill                     # 打印面向 Antigravity/Codex 的完整接入说明
  sprivo-cli list                      # 列出工作台视频
  sprivo-cli timeline <video_id>       # 输出视频 0.1s 精度视听时间轴 JSON
  sprivo-cli search "结果前置 抽屉"    # Hybrid RAG 检索爆款积木
  sprivo-cli teardown <video_id>       # 触发 LangGraph 拉片复盘
  sprivo-cli mcp                       # 以 stdio 模式启动标准 MCP Server
"""

from __future__ import annotations

import asyncio
import json
import os
import click
import httpx
from rich.console import Console
from rich.table import Table

console = Console()


def _base_url(ctx_url: str | None) -> str:
    return (ctx_url or os.environ.get("SPRIVO_API_URL") or "http://127.0.0.1:8000").rstrip("/")


@click.group()
@click.option("--url", default=None, help="Sprivo 后端地址，默认 http://127.0.0.1:8000")
@click.pass_context
def main(ctx: click.Context, url: str | None) -> None:
    """Sprivo v2.0 极客命令行工作流工具（不触碰源码，直连工作台引擎）。"""
    ctx.ensure_object(dict)
    ctx.obj["url"] = _base_url(url)


@main.command()
@click.pass_context
def skill(ctx: click.Context) -> None:
    """打印供 Antigravity / Codex 读取的接入技能说明书 (/skill.md)。"""
    r = httpx.get(f"{ctx.obj['url']}/skill.md", timeout=15.0)
    r.raise_for_status()
    click.echo(r.text)


@main.command("list")
@click.pass_context
def list_videos(ctx: click.Context) -> None:
    """列出工作台中的所有视频资产。"""
    r = httpx.get(f"{ctx.obj['url']}/api/videos", timeout=15.0)
    r.raise_for_status()
    rows = r.json()
    table = Table(title="Sprivo 视频资产")
    table.add_column("ID", style="cyan")
    table.add_column("标题")
    table.add_column("时长")
    table.add_column("镜头数")
    table.add_column("5s留存")
    table.add_column("钩子分")
    for v in rows:
        table.add_row(
            v["id"],
            v["title"],
            f"{v['duration_sec']:.1f}s",
            str(v["shot_count"]),
            f"{v['retention_5s']}%" if v.get("retention_5s") is not None else "-",
            str(v.get("latest_hook_score") or "-"),
        )
    console.print(table)


@main.command()
@click.argument("video_id")
@click.pass_context
def timeline(ctx: click.Context, video_id: str) -> None:
    """输出指定视频的完整 JSON 多轨时间轴。"""
    r = httpx.get(f"{ctx.obj['url']}/api/videos/{video_id}/timeline", timeout=20.0)
    r.raise_for_status()
    click.echo(json.dumps(r.json(), ensure_ascii=False, indent=2))


@main.command()
@click.argument("query")
@click.option("--top-k", default=5, show_default=True)
@click.pass_context
def search(ctx: click.Context, query: str, top_k: int) -> None:
    """通过 Hybrid RAG (BM25 + Vector RRF) 搜索爆款积木库。"""
    r = httpx.get(f"{ctx.obj['url']}/api/library/search", params={"q": query, "top_k": top_k}, timeout=20.0)
    r.raise_for_status()
    click.echo(json.dumps(r.json(), ensure_ascii=False, indent=2))


@main.command()
@click.argument("video_id")
@click.pass_context
def teardown(ctx: click.Context, video_id: str) -> None:
    """触发 LangGraph 多步拉片复盘并输出最新报告。"""
    r = httpx.post(f"{ctx.obj['url']}/api/videos/{video_id}/teardown", timeout=120.0)
    r.raise_for_status()
    data = r.json()
    click.echo(json.dumps(data.get("latest_report"), ensure_ascii=False, indent=2))


@main.command()
def mcp() -> None:
    """以标准 stdio 模式启动 FastMCP Server（供本地 Agent 直连）。"""
    from app.mcp_server.server import _run_stdio

    asyncio.run(_run_stdio())


if __name__ == "__main__":
    main()
