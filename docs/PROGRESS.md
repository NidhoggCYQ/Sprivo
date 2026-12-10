# Sprivo v2.0 开发进度与验收记录

- **架构基线**：方案 C「一核双端」（Headless Core + 现代 React 19 Liquid Glass 工作台 + FastMCP 4.x & Agent Skills）
- **保留资产**：`Sprivo` 品牌名及 `workbench-source/assets/brand/sprivo-logo.{svg,png,ico}`

## 模块交付清单
- [x] **板块 1**：保留品牌 Logo 资产，建立「开发工作区 (`workbench-source`) + 应用数据区 (`workbench-data`) + 精简文档 (`docs`)」物理隔离结构
- [x] **板块 2**：搭建 Python 3.13 独立后端环境，完成 12 张规范化异步关系表（SQLAlchemy 2.0 + aiosqlite）、Windows 系统凭据管理器 API Key 安全隔离与 4 档能力路由（`native_video` / `dual_relay` / `text_rhythm` / `unconfigured`）
- [x] **板块 3**：实现第 1 层确定性视听管线（`PySceneDetect` 切镜 + `FFmpeg` 智能抽帧与声学冷场 + 留存斜率掉点 + SRT/评论分类）、垂类 Hybrid RAG（SQLite FTS5 BM25 + 向量 + RRF 融合）与 4 套内外通用短视频 Skills
- [x] **板块 4**：实现 `LangGraph` 拉片复盘状态图（含 Critic 审片官质检反思闭环）与分镜生成/单卡局部重写状态图、SSE 实时流式推送、FastMCP 10 个外部接入工具、`/skill.md` 入口、官方 `douyin-open-cli` 适配器与 `sprivo-cli`
- [x] **板块 5**：实现 React 19 + TypeScript + TailwindCSS v4 双主题 Liquid Glass 工作台（AI 视听五轨时间轴与多泳道气泡避让 / Hybrid RAG 爆款积木库 / 分镜创作画布 / 模型·MCP·Trace 观测中心），采用 macOS Tahoe 风格悬浮玻璃侧栏岛与唯一单层顶栏，默认保持无假案例的纯净空状态
- [x] **板块 6**：交付原生 Windows 启动器 `Sprivo.exe`（60fps `UpdateLayeredWindow` 透明矢量启动动画 + 系统托盘）与 `pywebview` Edge WebView2 无边框原生桌面壳、自动化 `eval/run_eval.py` 评测套件与 Docker 单容器配置
- [x] **板块 7**：全量测试、前端生产构建、单端口服务 SSE/SPA/CLI/Eval 与无头浏览器深浅双主题截图核验通过

## 验证状态区分

### 已实测通过
- **后端全量 `pytest`**：6/6 通过（0 warnings），覆盖数据库初始化、上传真实 MP4 运行 PySceneDetect 切镜与 FFmpeg 抽帧、SRT/留存导入、Hybrid RAG RRF 检索、LangGraph 5 节点拉片 + Critic 拦截、分镜单卡重写与 MD/TXT/DOCX 导出、API Key 脱敏隔离与 FastMCP 10 工具注册
- **前端静态检查与生产构建**：`tsc -b && vite build` 零报错通过
- **单端口服务与桌面壳**：SPA 路由、静态品牌资源、`/skill.md`、SSE 流式拉片、SSE 流式 AI 导演对话、`sprivo-cli list`、`eval/run_eval.py`、60fps 启动动画渲染及深/浅双主题 1440×900 截图全部核验通过

### 待实测项
- 填入真实国内/海外模型 API Key（如 DeepSeek + 通义千问 VL / 豆包视觉 / 硅基流动 ASR / Gemini）后的端到端内容诊断质量、真实 API 耗时与单条成本量化评测
- 挂载 MCP 到 Antigravity / Codex 实操联动及本机真实 `douyin-open-cli` 个人号同步
- Docker 容器在目标服务器上的实际构建与部署验证
