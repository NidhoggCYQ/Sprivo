# Sprivo v2.0 项目开发约定

- 仓库根目录划分为三大核心区：
  - `workbench-source/`：开发工作区（前后端源码、LangGraph Agent、FastMCP、Skills、Eval、Docker 与测试）。
  - `workbench-data/`：应用数据区（SQLite 数据库、媒体上传/抽帧缓存、导出文件与运行日志，与源码完全隔离，已纳入 `.gitignore`）。
  - `docs/`：精简架构文档与开发交接进度。
- 采用「一核双端」架构：同一套 Headless 视频智能核心同时提供现代 Web 工作台（支持国内/海外多模型 API Key 内置对话）与标准 MCP Server / `/skill.md` / CLI 入口（供 Antigravity / Codex / Claude Code 无侵入接入）。
- 安全红线：API Key 仅存储于 Windows 系统凭据（或本机环境变量），严禁写入代码、SQLite 数据库、日志或导出备份。
- 严禁虚构真实账号数据或假造真实评测指标；内置演示模式必须明确标识为演示样例，与真实数据隔离。
- 每次完成模块后执行本地静态检查、单元测试与构建验证，真实记录已验证与待实测项。
