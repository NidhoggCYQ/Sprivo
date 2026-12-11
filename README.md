<div align="center">

<img src="workbench-source/assets/brand/sprivo-logo.svg" alt="Sprivo Logo" width="80" height="80" />

# Sprivo

**本地优先的短视频 AI 视听拉片、复盘诊断与爆款重构工作台**

把短视频拆到 **0.1 秒镜头级**，查清观众到底在哪一秒划走；沉淀同行爆款结构，直接改出能拿去拍的下一条分镜脚本。

[![License](https://img.shields.io/badge/License-Apache_2.0-0A84FF.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB.svg)](workbench-source/backend/pyproject.toml)
[![React](https://img.shields.io/badge/React-19-61DAFB.svg)](workbench-source/frontend/package.json)
[![FastAPI](https://img.shields.io/badge/FastAPI-LangGraph-009688.svg)](workbench-source/backend/app/main.py)
[![MCP](https://img.shields.io/badge/Protocol-FastMCP_4.x-7C3AED.svg)](workbench-source/backend/app/mcp_server/server.py)

</div>

---

## 这是什么？能解决什么问题？

做抖音、小红书、视频号或 B 站短视频时，创作者和运营最常卡在三个地方：

1. **发出去完播率低，却说不清哪一秒出了问题** —— 只看到后台“5 秒留存掉得快”，复盘全靠主观猜。
2. **用通用聊天 AI 复盘，全是“正确废话”** —— 把文案丢给大模型，它看不到画面切镜和冷场停顿，只会给“开头加强钩子、节奏再紧凑点”这种无法落地的套话。
3. **刷到同行爆款只会收藏吃灰** —— 知道某条视频数据好，但没拆出可复用的结构模板，下一次写新选题依然从零硬憋。

**Sprivo** 就是为了把「**看数据复盘 → 找准掉点原因 → 拆解爆款结构 → 写下一条拍摄分镜**」做成一条完整闭环而生的**本地 AI 导演工作台**。

### 痛点与解决方案对照

| 创作者 / 运营日常痛点 | 传统人工 / 通用对话 AI 的局限 | Sprivo 的解决方式 |
| :--- | :--- | :--- |
| **不知道观众在哪一秒划走** | 只看大盘完播率，画面、口播、留存三张皮 | **五轨联动视听时间轴**：把自动切镜（PySceneDetect）、声学冷场（FFmpeg）、口播字幕、观众留存曲线与评论全部对齐到同一时间轴，点哪一秒画面瞬间跳转 |
| **AI 诊断满屏空话、拍不了** | 缺证据溯源，动辄建议“换航拍、加特效” | **LangGraph 多步诊断 + Critic 审片官质检**：强制结合具体时间戳、画面镜头、冷场与评论交叉归因，自动拦截套话与超出实拍条件的建议 |
| **同行爆款拆完就忘、抄不到精髓** | 灵感散落在收藏夹和文档里，写稿时找不到 | **垂类爆款积木库（Hybrid RAG）**：把高完播视频拆成“钩子公式 + 段落积木 + 视觉战术”，下次写同类题材秒级语义检索并直接套用 |
| **复盘完还是不知道下一条怎么拍** | 诊断报告和实际拍摄脚本断层 | **分镜创作画布**：直接结合本轮病灶与爆款积木，生成含景别、时长、画面、口播、花字与 B-roll 的拍摄卡片，支持单卡局部重写并一键导出 `DOCX / MD / TXT` |
| **既要开箱好用，又要能接 AI Agent** | 商业 SaaS 封闭、素材上传云端有隐私顾虑 | **一核双端 + 本地优先**：视频与数据全留本机；普通用户填国内 API Key 即可用桌面端对话改稿，极客可直接接入 **Antigravity / Codex / Claude Code** 驱动工作台 |

---

## 适合谁用？

- **短视频创作者 / 编导 / 运营团队（开箱即用桌面端）**
  无需懂代码。配置好任意国内主流大模型 Key（如 DeepSeek + 通义千问 VL / 豆包视觉），拖入本地 `MP4 / MOV` 视频即可自动切镜拉片、定位留存掉点、流式对话改稿，并导出可直接拿去拍的分镜提词单。
- **AI 开发者 / 极客 / Agent 工作流玩家（外部强 Agent 驱动）**
  支持标准 **FastMCP 4.x（HTTP / stdio）** 与 `GET /skill.md` 零侵入协议。只需把 5 行 MCP 配置粘进 **Antigravity、Codex、Claude Code 或 Cursor**，即可让外部强 Agent 直接读取 0.1 秒时间轴、检索爆款积木库，并把深度诊断与新分镜写回 Sprivo 可视化界面——**强 Agent 当大脑，Sprivo 当眼睛、手脚和画布**。

---

## 完整工作流与四大核心模块

```mermaid
flowchart LR
    A["导入本地短视频<br/>MP4 / MOV + 留存/字幕/评论"] --> B["确定性视听解析管线<br/>PySceneDetect 切镜 · FFmpeg 冷场抽帧 · 留存掉点"]
    B --> C["1. 视听拉片台<br/>五轨联动时间轴 · 逐秒定位病灶"]
    B --> D["2. 爆款积木库<br/>拆解同行结构 · FTS5 + 向量 RRF 检索"]
    C --> E{"双端 AI 导演引擎"}
    D --> E
    E -- "内置模式<br/>国内/海外 API Key" --> F["LangGraph 多步诊断<br/>+ Critic 质检闭环"]
    E -- "极客模式<br/>MCP / skill.md / CLI" --> G["Antigravity / Codex<br/>Claude Code 外部驱动"]
    F --> H["3. 分镜创作画布<br/>套用积木生成 · 单卡局部重写"]
    G --> H
    H --> I["导出拍摄脚本<br/>DOCX / Markdown / TXT"]
```

### 1. 视听拉片台（Review）
- **五轨同步时间轴**：同屏联动「留存曲线掉点轨」「AI 多泳道防重叠诊断气泡轨」「镜头缩略图轨」「口播字幕轨」「声学冷场轨」，点击任意掉点或气泡立即跳转对应画面帧。
- **数据快捷导入**：支持粘贴或导入 SRT 字幕、留存曲线采样点与观众评论，自动计算留存斜率前 3 掉点并做评论意图分类。
- **绑定时间轴的 AI 导演对话**：基于当前视频镜头与病灶进行流式多轮追问改稿。

### 2. 爆款积木库（Library）
- 将同行高完播视频拆解沉淀为结构化公式（品类、钩子类型、开头公式、分段积木、视觉战术、评论洞察）。
- 内置纯本地 **Hybrid RAG**（`SQLite FTS5` 中文 2-gram BM25 + 语义向量余弦 + `RRF` 倒数排名融合），零外部向量库运维成本。

### 3. 分镜创作画布（Storyboard）
- 基于历史复盘病灶、选中的爆款积木与你的实拍条件，通过 LangGraph 自动编排带语速校验的分镜卡片（景别、时长、画面、口播、花字、B-roll 提示）。
- 支持针对任意单张分镜卡片下达精细修改指令做**局部重写**，并一键导出 `DOCX` / `Markdown` / `TXT` 拍摄单。

### 4. 设置与观测中心（Hub）
- **一键主流模型预设**：内置 DeepSeek、阿里通义千问（`qwen-vl-plus` / `qwen-max` / `text-embedding-v3`）、火山引擎豆包视觉、硅基流动云端 ASR（`SenseVoiceSmall`）与 Google Gemini，支持国内低成本**双模型接力**（视觉小模型做场记 + 强推理模型做导演诊断）。
- **外部 Agent 接入与 Skills**：一键复制 HTTP / stdio MCP JSON 与 3 行启动咒语，内置 4 套内外通用的短视频领域 Skill（`video-teardown` / `viral-decompose` / `storyboard-rewrite` / `comment-mining`）。
- **全链路 Trace 可观测**：完整记录每次 LangGraph 节点耗时、调用模型、Token 用量与估算人民币成本。

---

## 核心工程设计与安全原则

- **4 档能力自动路由**：按本机已配置凭据自动在 `native_video`（原生多模态看片）/ `dual_relay`（视觉场记 + 强推理接力）/ `text_rhythm`（文本 + 视听节奏特征）/ `unconfigured` 间无缝切换；首次下载打开默认保持 **100% 纯净留白**，不灌入虚假演示案例。
- **严格凭据与数据隔离**：API Key 仅存于本机系统凭据管理器（`keyring`）或环境变量，**严禁写入源码、SQLite 数据库、运行日志或导出文件**；业务数据目录 `workbench-data/` 与源码完全隔离。
- **原生桌面交互质感**：32.5 KB 原生 Windows 启动器 `Sprivo.exe`（60fps `UpdateLayeredWindow` 透明矢量启动动画 + 系统托盘）+ Edge WebView2 无边框窗口 + macOS Tahoe 风格悬浮玻璃侧栏岛与深/浅双主题。
- **可量化自动化评测**：内置 `workbench-source/eval/run_eval.py`，可对真实视频跑批输出结构化通过率、溯源忠实度、耗时与成本报告。

---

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

---

## 快速开始

### 1. 环境准备

- **Python** 3.11+（推荐 3.13）
- **Node.js** 20+
- **Windows 原生桌面模式**：依赖系统内置 Edge WebView2 Runtime（Windows 11 默认自带）

```powershell
# 安装后端依赖（在 workbench-source/backend 下创建独立虚拟环境）
cd workbench-source/backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 安装并构建前端静态资源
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

### 3. 推荐模型配置（首次使用）

打开工作台左侧 **「设置与观测 → 国内/海外模型」**，按需填入任意一套组合即可开始 AI 诊断与对话（Key 仅加密保存在本机系统凭据管理器）：

- **高性价比国内组合（推荐）**：`阿里通义千问视觉 (qwen-vl-plus)` + `DeepSeek 强推理 (deepseek-chat)`，可选配 `硅基流动云端 ASR` 自动语音转字幕与 `阿里云百炼向量` 增强爆款检索。
- **海外原生看片方案**：`Google Gemini 多模态 (gemini-2.5-flash)`，一步直通画面与推理。
- **零额外 Key 极客方案**：不填模型 Key，直接通过下方 MCP 接入你已有的 Antigravity / Codex / Claude Code。

---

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

或直接让外部 Agent 阅读 `http://127.0.0.1:8000/skill.md` 获取完整调用规范。内置暴露的 **10 个 MCP 业务工具**：

| 工具名 | 用途说明 |
| :--- | :--- |
| `list_videos` / `ingest_video` | 列出已入库视频，或导入本地 MP4/MOV 自动跑完切镜、抽帧与冷场分析 |
| `get_video_timeline` | 拉取 0.1 秒精度全息多轨时间轴（镜头、字幕、冷场、留存掉点与评论） |
| `run_video_teardown` | 触发内置 LangGraph 五节点拉片与 Critic 质检循环 |
| `save_external_teardown_report` | 由外部强 Agent 深度分析后，将结构化诊断与时间轴气泡写回界面 |
| `search_viral_library` / `save_viral_pattern` | Hybrid RAG 检索或入库可复用爆款结构积木 |
| `save_storyboard` | 写回分镜卡片或触发 LangGraph 生成新分镜画布 |
| `get_skill` / `sync_douyin_account` | 读取内置 4 套领域 Skill 与质检标准 / 适配调用本机 `douyin-open-cli` |

---

## 运行测试与评测

```powershell
# 运行后端端到端测试（切镜、抽帧、Hybrid RAG、LangGraph、MCP、凭据脱敏）
cd workbench-source/backend
.\.venv\Scripts\python.exe -m pytest -q

# 运行自动化 Eval 评测脚本
cd ../..
.\workbench-source\backend\.venv\Scripts\python.exe workbench-source\eval\run_eval.py
```

---

## 开源协议

本项目基于 [Apache License 2.0](LICENSE) 开源。
