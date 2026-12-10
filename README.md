# Sprivo v2.0 — 短视频 AI 视听拉片与爆款重构工作台

> **「一核双端」架构**：同一套无头视频智能核心引擎（Headless Core），同时服务于**现代桌面 / Web 可视化工作台（普通创作者配国内 API Key 即可对话拉片）**与**标准 MCP Server / `/skill.md` / CLI 开放接口（极客用 Antigravity / Codex / Claude Code 无侵入驱动）**。

## 目录结构（源码与数据物理隔离）

```text
Sprivo/
├── Sprivo.exe               # Windows 原生无边框启动器（32.5 KB，60fps 矢量启动动画 + 系统托盘）
├── workbench-source/        # 【开发工作区】完整全栈源码工程
│   ├── backend/             # FastAPI + LangGraph + FastMCP + PySceneDetect + Hybrid RAG + sprivo-cli
│   ├── frontend/            # React 19 + TypeScript + TailwindCSS v4 + Liquid Glass 双主题 + 五轨时间轴
│   ├── launcher/            # Windows 原生启动器源码 (SprivoLauncher.cs) 与编译脚本
│   ├── skills/              # 内外通用 4 套短视频领域 Skills（SKILL.md + rubric.md）
│   ├── eval/                # 自动化 LLM Eval 评测套件（确定性规则 + 成本耗时报告）
│   ├── assets/brand/        # Sprivo 品牌 Logo 与图标资产
│   └── docker-compose.yml   # 单容器一键部署配置
├── workbench-data/          # 【运行数据区】运行时自动生成（SQLite / 抽帧缓存 / 导出文件，不入库）
├── docs/                    # 精简开发进度与验收记录
└── LICENSE                  # Apache License 2.0
```

## 核心技术亮点

1. **多模型 4 档自动路由与工程提质**：
   - **第 1 层确定性视听管线**：`PySceneDetect` 自动切镜 + `FFmpeg` 声学冷场定位与智能抽帧 + 留存斜率掉点算法 + 评论意图聚类（确定性解析，零幻觉）；
   - **第 2 层视觉小模型客观场记**：支持通义千问 VL / 豆包视觉低成本转译画面镜头与花字；
   - **第 3 层强推理大脑与 Critic 质检循环**：基于 **LangGraph 有向状态图**，内置 Critic 审片官拦截空话套话、缺证据溯源、时间戳越界与脱离实拍条件的建议；
   - **4 档自动路由**：按已配置的模型凭据自动在 `native_video` / `dual_relay` / `text_rhythm` / `unconfigured` 间无缝切换；新用户首次打开保持 100% 纯净空白，不注入虚假演示数据。
2. **「一核双端」极客开放接入（零侵入源码）**：
   - 内置 **FastMCP 4.x Server**（同时支持 `/mcp` Streamable HTTP 与 `stdio` 模式，暴露 10 个核心业务工具）；
   - 提供 `GET /skill.md` 与「设置与观测」页一键复制 MCP JSON / 3 行启动咒语，外部 Agent 写回诊断与分镜后可直接联动前端五轨时间轴；
   - 预留官方 `douyin-open-cli` 适配器与 `sprivo-cli` 命令行工具。
3. **垂类 Hybrid RAG 爆款积木库**：
   - `SQLite FTS5 (BM25)` + 语义向量余弦相似度 + **RRF 倒数排名融合** + 元数据过滤，纯本地轻量运行，零外部重型向量库运维成本。
4. **原生桌面质感与安全红线**：
   - **桌面一体化体验**：Edge WebView2 无边框窗口 + Win11 DWM 原生大圆角 + macOS Tahoe 风格悬浮玻璃侧栏岛与单层顶栏（深/浅双主题自动联动）；
   - **凭据隔离**：所有模型 API Key 仅存本机系统凭据管理器（`keyring`）或环境变量，绝不写入代码、SQLite 数据库、日志或导出备份；
   - **全链路观测与 Eval**：记录每次 LangGraph 节点耗时、Token 与估算成本（人民币），配套 `eval/run_eval.py` 输出量化评测报告。

## 快速开始

### 1. 环境准备

- **Python** 3.11+（推荐 3.13）
- **Node.js** 20+
- **Windows 原生桌面模式**：依赖系统内置 Edge WebView2 Runtime（Windows 11 默认已带）

```powershell
# 安装后端依赖（在 workbench-source/backend 下创建虚拟环境）
cd workbench-source/backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 安装并构建前端
cd ../frontend
npm install
npm run build
```

### 2. 启动工作台

#### 方式 A：Windows 一键正式启动（推荐）
直接双击根目录的 **`Sprivo.exe`**（自动展示 60fps 启动动画、拉起本地核心服务与无边框原生窗口，并驻留右下角系统托盘）。如需重新编译启动器：

```powershell
powershell -ExecutionPolicy Bypass -File workbench-source\launcher\build-launcher.ps1
```

#### 方式 B：前后端开发模式

```powershell
# 终端 1：启动后端服务（端口 8000，同时挂载 /mcp 与 /skill.md）
cd workbench-source/backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# 终端 2：启动前端开发服（端口 5173，自动代理 /api /mcp /skill.md）
cd workbench-source/frontend
npm run dev
```

#### 方式 C：Docker 单容器部署

```bash
cd workbench-source
docker compose up -d --build
```

## 外部 AI Agent 接入（Antigravity / Codex / Claude Code）

启动后端后，在任意支持 MCP 的客户端中添加：

```json
{
  "mcpServers": {
    "sprivo": {
      "url": "http://127.0.0.1:8000/mcp",
      "transport": "streamable-http"
    }
  }
}
```

或直接让外部 Agent 阅读 `http://127.0.0.1:8000/skill.md` 获取全部工具与调用规范。

## 运行测试与评测

```powershell
cd workbench-source/backend
.\.venv\Scripts\python.exe -m pytest -q
```

## 开源协议

本项目基于 [Apache License 2.0](LICENSE) 开源。
