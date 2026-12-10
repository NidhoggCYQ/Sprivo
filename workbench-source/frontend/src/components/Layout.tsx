import { useEffect } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  Activity,
  Blocks,
  Clapperboard,
  Film,
  Moon,
  Sun,
} from 'lucide-react';
import { api } from '../lib/api';
import { useAppStore } from '../store/useAppStore';

const NAV_ITEMS = [
  { to: '/review', label: '视听拉片台', icon: Film },
  { to: '/library', label: '爆款积木库', icon: Blocks },
  { to: '/storyboard', label: '分镜创作画布', icon: Clapperboard },
  { to: '/hub', label: '设置与观测', icon: Activity },
];

const ROUTE_META: Record<string, { label: string; dot: string }> = {
  native_video: { label: '原生多模态直通', dot: 'bg-emerald-500' },
  dual_relay: { label: '视觉 + 推理接力', dot: 'bg-[#0A84FF]' },
  text_rhythm: { label: '文本 + 节奏模式', dot: 'bg-amber-500' },
  demo: { label: '演示测试模式', dot: 'bg-indigo-500' },
  unconfigured: { label: '待配置模型', dot: 'bg-neutral-400' },
};

export function Layout() {
  const { theme, setTheme, routing, setRouting, toasts, dismissToast } = useAppStore();

  useEffect(() => {
    api.getRoutingStatus().then(setRouting).catch(() => {});
  }, [setRouting]);

  const badge = ROUTE_META[routing?.mode || 'unconfigured'] || ROUTE_META.unconfigured;

  const handleSidebarDblClick = () => {
    window.pywebview?.api?.toggle_maximize?.().catch?.(() => {});
  };

  return (
    <div className="apple-frame flex h-screen w-screen gap-2.5 overflow-hidden p-2.5">
      {/* 左侧：macOS Tahoe / Arc 风格悬浮毛玻璃侧栏岛（全屏唯一 Logo 处） */}
      <aside className="apple-sidebar-island flex w-[224px] shrink-0 flex-col justify-between rounded-[20px] px-3.5 py-4">
        <div className="space-y-6">
          {/* 顶部品牌区同时支持拖拽窗口 */}
          <div
            onDoubleClick={handleSidebarDblClick}
            className="pywebview-drag-region flex items-center gap-2.5 px-2 pt-1 select-none"
          >
            <div className="apple-inset flex h-9 w-9 shrink-0 items-center justify-center rounded-[11px] p-1.5">
              <img src="/brand/sprivo-logo.svg" alt="Sprivo" className="h-full w-full" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="t-primary text-[16px] font-semibold tracking-[-0.025em]">Sprivo</span>
                <span className="badge-accent rounded-md px-1.5 py-0.5 text-[10px] font-semibold leading-none">
                  2.0
                </span>
              </div>
              <p className="t-tertiary mt-0.5 truncate text-[11.5px]">AI 视听导演工作台</p>
            </div>
          </div>

          {/* 极简 4 入口导航 */}
          <nav className="space-y-1">
            {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) =>
                  `group flex items-center gap-2.5 rounded-[12px] px-3 py-2.5 text-[14px] font-medium transition-all ${
                    isActive
                      ? 'apple-glass t-primary'
                      : 't-secondary hover:bg-[var(--bg-inset)] hover:text-[var(--text-primary)]'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <Icon
                      className={`h-[17px] w-[17px] shrink-0 transition-colors ${
                        isActive ? 't-accent' : 't-tertiary group-hover:text-[var(--text-primary)]'
                      }`}
                    />
                    <span className="truncate whitespace-nowrap">{label}</span>
                  </>
                )}
              </NavLink>
            ))}
          </nav>
        </div>

        {/* 底部：模型状态 + 浅/深切换 */}
        <div className="space-y-2.5 pt-3">
          <NavLink
            to="/hub"
            className="apple-inset flex items-center justify-between gap-2 rounded-[12px] px-3 py-2 text-[12px] transition hover:border-[var(--border-strong)]"
            title={routing?.notes?.join('；')}
          >
            <span className="flex min-w-0 items-center gap-2">
              <span className={`h-2 w-2 shrink-0 rounded-full ${badge.dot}`} />
              <span className="t-primary truncate font-medium">{badge.label}</span>
            </span>
            <span className="t-tertiary shrink-0 font-mono text-[10px]">MCP</span>
          </NavLink>

          <div className="apple-segmented grid grid-cols-2 gap-1 text-[12px] font-medium">
            <button
              type="button"
              data-active={theme === 'light'}
              onClick={() => setTheme('light')}
              className="apple-segment-btn flex items-center justify-center gap-1.5 py-1.5"
            >
              <Sun className="h-3.5 w-3.5" />
              浅色
            </button>
            <button
              type="button"
              data-active={theme === 'dark'}
              onClick={() => setTheme('dark')}
              className="apple-segment-btn flex items-center justify-center gap-1.5 py-1.5"
            >
              <Moon className="h-3.5 w-3.5" />
              深色
            </button>
          </div>
        </div>
      </aside>

      {/* 右侧：完整悬浮圆角主舞台（零田字格硬切割） */}
      <main className="apple-stage relative flex min-w-0 flex-1 flex-col overflow-hidden rounded-[20px]">
        <Outlet />

        {/* 悬浮液态玻璃 Toast */}
        <div className="pointer-events-none fixed right-6 bottom-6 z-50 flex flex-col gap-2">
          {toasts.map((t) => (
            <div
              key={t.id}
              onClick={() => dismissToast(t.id)}
              className="apple-glass-strong pointer-events-auto flex cursor-pointer items-center gap-2.5 rounded-[14px] px-4 py-2.5 text-[13px] font-medium"
            >
              <span
                className={`h-2 w-2 shrink-0 rounded-full ${
                  t.type === 'error' ? 'bg-rose-500' : t.type === 'success' ? 'bg-emerald-500' : 'bg-[#0A84FF]'
                }`}
              />
              <span className="t-primary">{t.message}</span>
            </div>
          ))}
        </div>
      </main>
    </div>
  );
}
