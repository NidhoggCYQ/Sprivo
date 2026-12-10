"""抖音官方 CLI (`douyin-open-cli`) 适配器与分镜/提词稿多格式导出服务。"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from docx import Document

from app.core.config import get_settings
from app.db.models import Storyboard, StoryboardCard


def detect_douyin_cli_status() -> dict[str, Any]:
    """检测本机是否已安装抖音官方 `douyin-open-cli` 并返回集成状态。"""
    exe = shutil.which("douyin-open-cli") or shutil.which("douyin")
    if not exe:
        return {
            "installed": False,
            "executable": None,
            "message": "本机暂未检测到 douyin-open-cli；你仍可直接上传 MP4、粘贴留存/评论数据，或安装抖音官方 CLI 后一键同步个人号作品与评论。",
            "install_hint": "参考抖音开放平台官方指南安装 douyin-open-cli 并扫码登录后，刷新此页面即可同步。",
        }
    try:
        proc = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=8)
        ver = (proc.stdout or proc.stderr or "").strip()
        return {
            "installed": True,
            "executable": exe,
            "version": ver or "detected",
            "message": f"已检测到抖音官方 CLI ({ver or exe})，可直接同步授权个人账号作品与评论。",
        }
    except Exception as exc:
        return {
            "installed": True,
            "executable": exe,
            "message": f"已定位到 CLI，但探测版本异常：{exc}",
        }


def try_sync_douyin_cli_items(limit: int = 10) -> dict[str, Any]:
    """安全调用本机已授权的 douyin-open-cli 拉取作品列表（绝不碰 Cookie 或私密逆向）。"""
    status = detect_douyin_cli_status()
    if not status["installed"]:
        return {"ok": False, "items": [], "message": status["message"]}

    exe = status["executable"]
    for args in ([exe, "video", "list", "--json", "--limit", str(limit)], [exe, "item", "list", "--format", "json"]):
        try:
            proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=20)
            if proc.returncode == 0 and proc.stdout.strip():
                parsed = json.loads(proc.stdout)
                items = parsed if isinstance(parsed, list) else parsed.get("items") or parsed.get("data") or []
                return {"ok": True, "items": items[:limit], "message": f"成功拉取 {len(items[:limit])} 条抖音作品元数据"}
        except Exception:
            continue

    return {
        "ok": False,
        "items": [],
        "message": "CLI 已安装但当前未扫码登录或命令参数版本不同，请先在终端完成 douyin-open-cli 扫码授权。",
    }


def export_storyboard_markdown(sb: Storyboard, cards: list[StoryboardCard]) -> str:
    """导出清晰易读的拍摄分镜表 Markdown。"""
    total_sec = round(sum(c.duration_sec for c in cards), 1)
    lines = [
        f"# {sb.title}",
        "",
        f"- **选题方向**：{sb.topic}",
        f"- **计划总时长**：{total_sec} 秒（共 {len(cards)} 镜）",
        f"- **拍摄条件**：{json.dumps(sb.shooting_constraints or {}, ensure_ascii=False)}",
        "",
        "| 镜号 | 段落角色 | 时长(s) | 景别 | 画面动作 | 口播台词 | 屏幕花字 | 补拍/剪辑提示 | 参考溯源 |",
        "| :---: | :---: | :---: | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for c in cards:
        lines.append(
            f"| #{c.card_index} | {c.segment_role} | {c.duration_sec} | {c.framing} | "
            f"{c.visual_script.replace('|', '｜')} | {c.spoken_copy.replace('|', '｜')} | "
            f"{c.on_screen_text.replace('|', '｜')} | {c.broll_note.replace('|', '｜')} | {c.reference_citation.replace('|', '｜')} |"
        )
    return "\n".join(lines)


def export_storyboard_teleprompter_txt(sb: Storyboard, cards: list[StoryboardCard]) -> str:
    """导出纯口播提词器文本（直接复制到提词器开拍）。"""
    lines = [f"【{sb.title} · 提词器纯口播稿】", ""]
    for c in cards:
        if c.spoken_copy.strip():
            lines.append(f"[镜#{c.card_index} · {c.segment_role} · {c.duration_sec}s]")
            lines.append(c.spoken_copy.strip())
            lines.append("")
    return "\n".join(lines)


def export_storyboard_docx(sb: Storyboard, cards: list[StoryboardCard]) -> Path:
    """导出精美 Word (.docx) 拍摄执行表并落盘至 workbench-data/exports。"""
    settings = get_settings()
    doc = Document()
    doc.add_heading(sb.title, level=1)
    doc.add_paragraph(f"选题：{sb.topic}")
    doc.add_paragraph(f"计划总时长：{round(sum(c.duration_sec for c in cards), 1)} 秒 | 共 {len(cards)} 个分镜")
    if sb.shooting_constraints:
        doc.add_paragraph(f"拍摄约束：{json.dumps(sb.shooting_constraints, ensure_ascii=False)}")

    table = doc.add_table(rows=1, cols=7)
    headers = ["镜号/角色", "时长", "景别", "画面动作", "口播台词", "屏幕花字", "备注/溯源"]
    for i, h in enumerate(headers):
        table.rows[0].cells[i].text = h

    for c in cards:
        row = table.add_row().cells
        row[0].text = f"#{c.card_index}\n({c.segment_role})"
        row[1].text = f"{c.duration_sec}s"
        row[2].text = c.framing
        row[3].text = c.visual_script
        row[4].text = c.spoken_copy
        row[5].text = c.on_screen_text
        row[6].text = f"{c.broll_note}\n[{c.reference_citation}]"

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = settings.resolved_data_dir / "exports" / f"storyboard_{sb.id}_{stamp}.docx"
    doc.save(out_path)
    return out_path
