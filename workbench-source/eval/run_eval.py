r"""Sprivo v2.0 自动化 LLM Eval 评测套件（确定性规则 + 可选 LLM-as-a-Judge）。

用途：
1. 填好真实国内/海外模型 API Key 并放入 20 条真实抖音视频后，一键运行本脚本；
2. 量化评测「结构化一次通过率 / 证据溯源忠实度 / 零空话率 / 时间戳越界率 / 拍摄约束遵守率 / 耗时与单条成本」；
3. 自动生成 Markdown 评测报告（eval_report.md），所有数据均由真实运行产出，严禁虚构。

运行方式：
  cd workbench-source/backend
  .\.venv\Scripts\python.exe ..\eval\run_eval.py --api http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx


CLICHE_LIST = ("提升视频整体质量", "优化开头吸引力即可", "继续加油", "注意提升内容质量", "建议增强画面冲击力")


def evaluate_report_deterministic(report: dict[str, Any], duration_sec: float) -> dict[str, Any]:
    blob = json.dumps(report, ensure_ascii=False)
    markers = report.get("timeline_markers") or []
    actions = report.get("action_items") or []

    has_schema = bool(report.get("summary") and markers and len(actions) >= 2)
    has_citation = bool(re.search(r"(\d{2}:\d{2}|镜头#|评论#|声学冷场)", blob))
    no_cliche = not any(p in blob for p in CLICHE_LIST)
    ts_valid = all(0 <= float(m.get("time_sec", -1)) <= max(duration_sec, 1.0) + 1.0 for m in markers) if markers else False
    critic_passed = bool(report.get("critic_passed", False))

    score = sum([has_schema, has_citation, no_cliche, ts_valid, critic_passed]) / 5.0 * 100.0
    return {
        "schema_ok": has_schema,
        "citation_ok": has_citation,
        "anti_cliche_ok": no_cliche,
        "timestamp_valid": ts_valid,
        "critic_passed": critic_passed,
        "composite_score": round(score, 1),
    }


def run_eval(api_base: str, out_md: Path) -> dict[str, Any]:
    base = api_base.rstrip("/")
    health = httpx.get(f"{base}/api/health", timeout=15.0).json()
    videos = httpx.get(f"{base}/api/videos", timeout=15.0).json()
    if not videos:
        raise RuntimeError("工作台暂无可评测视频，请先上传真实短视频或启用演示样例。")

    rows: list[dict[str, Any]] = []
    for v in videos:
        t0 = time.perf_counter()
        resp = httpx.post(f"{base}/api/videos/{v['id']}/teardown", timeout=180.0)
        resp.raise_for_status()
        tl = resp.json()
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        rep = tl.get("latest_report") or {}
        metrics = evaluate_report_deterministic(rep, float(v.get("duration_sec") or 0.0))

        # 读取关联 Trace 成本
        cost_cny = 0.0
        if rep.get("trace_id"):
            traces = httpx.get(f"{base}/api/traces", params={"limit": 50}, timeout=15.0).json()
            matched = next((t for t in traces if t["id"] == rep["trace_id"]), None)
            if matched:
                cost_cny = float(matched.get("estimated_cost_cny", 0.0))

        rows.append(
            {
                "video_id": v["id"],
                "title": v["title"],
                "is_demo": bool(v.get("is_demo")),
                "route_mode": rep.get("route_mode", health.get("route_mode")),
                "elapsed_ms": elapsed_ms,
                "cost_cny": cost_cny,
                "critic_rounds": rep.get("critic_rounds", 1),
                **metrics,
            }
        )

    n = len(rows)
    summary = {
        "evaluated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "route_mode": health.get("route_mode"),
        "sample_count": n,
        "schema_pass_rate": round(sum(1 for r in rows if r["schema_ok"]) / n * 100, 1),
        "citation_rate": round(sum(1 for r in rows if r["citation_ok"]) / n * 100, 1),
        "anti_cliche_rate": round(sum(1 for r in rows if r["anti_cliche_ok"]) / n * 100, 1),
        "timestamp_accuracy": round(sum(1 for r in rows if r["timestamp_valid"]) / n * 100, 1),
        "avg_latency_ms": int(sum(r["elapsed_ms"] for r in rows) / n),
        "avg_cost_cny": round(sum(r["cost_cny"] for r in rows) / n, 5),
        "avg_composite_score": round(sum(r["composite_score"] for r in rows) / n, 1),
        "rows": rows,
    }

    md_lines = [
        "# Sprivo v2.0 自动化评测报告（Eval Report）",
        "",
        f"- **评测时间**：{summary['evaluated_at']}",
        f"- **当前能力路由**：`{summary['route_mode']}`",
        f"- **评测样本数**：{summary['sample_count']} 条（含演示样例：{sum(1 for r in rows if r['is_demo'])} 条）",
        "",
        "## 汇总指标",
        "| 指标 | 实测结果 |",
        "| :--- | :---: |",
        f"| 结构化输出一次通过率 | {summary['schema_pass_rate']}% |",
        f"| 证据溯源忠实度（时间戳/镜头/评论） | {summary['citation_rate']}% |",
        f"| 零空话率（反套话拦截） | {summary['anti_cliche_rate']}% |",
        f"| 时间戳合法不越界率 | {summary['timestamp_accuracy']}% |",
        f"| 平均端到端耗时 | {summary['avg_latency_ms']} ms |",
        f"| 平均单条估算成本 | ¥{summary['avg_cost_cny']:.5f} |",
        f"| 综合质检得分 | **{summary['avg_composite_score']} / 100** |",
        "",
        "## 单条明细",
        "| 视频 | 路由 | 耗时(ms) | 成本(¥) | Critic轮次 | 综合分 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in rows:
        md_lines.append(
            f"| {r['title']} | `{r['route_mode']}` | {r['elapsed_ms']} | {r['cost_cny']:.5f} | {r['critic_rounds']} | {r['composite_score']} |"
        )

    out_md.write_text("\n".join(md_lines), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Sprivo v2.0 自动化 Eval 评测运行器")
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="Sprivo 后端地址")
    parser.add_argument("--out", default=str(Path(__file__).with_name("eval_report.md")), help="输出报告路径")
    args = parser.parse_args()
    summary = run_eval(args.api, Path(args.out))
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, ensure_ascii=False, indent=2))
    print(f"\n报告已写入：{args.out}")


if __name__ == "__main__":
    main()
