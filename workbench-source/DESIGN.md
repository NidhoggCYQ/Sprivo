# Sprivo v2.0 — Apple Pro Studio & Liquid Glass 设计规范（DESIGN.md）

本规范吸收 Apple HIG（macOS Sequoia / Final Cut Pro / Liquid Glass）、UI 七大基础法则与双主题无障碍对比度红线，约束全站所有页面、组件、弹窗与时间轴。

## 1. 视觉气质与核心原则
- **克制、澄澈、有空气感**：拒绝赛博霓虹边框和满屏彩色渐变。主工作台以高纯净度中性色承载视频画面与核心数据，让用户视线聚焦在**视频内容、留存拐点与可执行改法**。
- **单主操作焦点**：每个视图仅保留 **1 个** Apple Blue 实心主按钮（`#0071E3` / `#0A84FF`）；其余操作退为半透明液态玻璃次按钮或无框幽灵按钮。
- **双主题 100% 语义化**：严禁在组件 JSX 中硬编码 `text-slate-100`、`bg-slate-800` 等单主题色；全部使用语义 Token，保证浅色与深色模式均达到 WCAG AA+ 清晰可读。

## 2. 双主题语义色彩系统
| 语义 Token | 浅色模式 (Apple Studio Light) | 深色模式 (Apple Pro Dark) | 用途 |
| :--- | :--- | :--- | :--- |
| `--bg-canvas` | `#F5F5F7` + 极柔环境微光 | `#0A0B0E` + 极克制环境微光 | 页面底层画布 |
| `--bg-glass` | `rgba(255, 255, 255, 0.78)` | `rgba(28, 28, 32, 0.74)` | 液态玻璃主卡片与侧栏 |
| `--bg-elevated` | `rgba(255, 255, 255, 0.94)` | `rgba(36, 36, 42, 0.88)` | 弹窗、浮层与高亮面板 |
| `--bg-inset` | `rgba(15, 23, 42, 0.045)` | `rgba(255, 255, 255, 0.055)` | 内部次级区块、输入框与代码槽 |
| `--text-primary` | `#1D1D1F` | `#F5F5F7` | 主标题、核心正文、大数值 |
| `--text-secondary` | `#515154` | `#A1A1A6` | 描述文案、辅助正文 |
| `--text-tertiary` | `#86868B` | `#6E6E73` | 时间戳、微标、次要元信息 |
| `--accent` | `#0071E3` | `#0A84FF` | 唯一主操作按钮与聚焦态 |
| `--danger` | `#D70015` / `#FF3B30` | `#FF453A` | 留存掉点、关键病灶预警 |
| `--success` | `#248A3D` / `#34C759` | `#30D158` | 质检通过、高价值镜头 |
| `--warning` | `#B25000` / `#FF9500` | `#FF9F0A` | 声学冷场、节奏偏快提醒 |

## 3. Liquid Glass（液态玻璃）五层视觉材质
所有核心玻璃表面（`.apple-glass`）均包含：
1. **半透明底色**（保留背景柔和色温）；
2. **毛玻璃与饱和度提亮**：`backdrop-filter: blur(24px) saturate(180%)`；
3. **顶部 1px 镜面高光棱线（Specular Edge）**：`inset 0 1px 0 rgba(255,255,255,0.85 / 0.14)`；
4. **光学细描边**：`0.5px–1px` 极柔透明边线替代生硬实线；
5. **大半径柔和弥散投影**：抬起卡片层级，彻底告别扁平死板框线。

## 4. 同心圆角（Concentric Radii）与 8pt 间距体系
- 外层玻璃主卡：`20px` + 内边距 `12px–16px` → 内部嵌套卡严格采用 `12px`；
- 顶部/右侧分段控制器（Segmented Control）：外框 `12px` + `p-[3px]` → 内部激活滑块 `9px`；
- 所有胶囊徽章、按钮、指标标签强制 `whitespace-nowrap shrink-0`，禁止在任何窗口宽度下发生中文竖排挤压。

## 5. 字体排印层级
- 字体栈：`-apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "PingFang SC", "Microsoft YaHei UI", sans-serif`；
- 页面标题：`17px–19px` / `600` / `tracking-[-0.02em]`；
- 数值指标：`22px–26px` / `600` / `font-variant-numeric: tabular-nums`；
- 正文阅读：`13px` / `400` / `line-height: 1.65`。
