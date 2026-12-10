import type { ReactNode } from 'react';
import { WindowControls } from './WindowTitleBar';

interface StageHeaderProps {
  left: ReactNode;
  right?: ReactNode;
  subtleBorder?: boolean;
}

/**
 * 全站唯一单层一体化舞台顶栏（54px）：
 * - 中间留白处天然作为窗口拖拽区（双击最大化/还原）；
 * - 桌面模式下最右侧无缝整合极简窗口控制按钮，彻底消除双层标题栏套娃。
 */
export function StageHeader({ left, right, subtleBorder = true }: StageHeaderProps) {
  const handleDblClick = () => {
    window.pywebview?.api?.toggle_maximize?.().catch?.(() => {});
  };

  return (
    <header
      className={`flex h-[54px] shrink-0 items-center justify-between gap-3 px-6 select-none ${
        subtleBorder ? 'b-hairline border-b' : ''
      }`}
    >
      <div className="flex min-w-0 items-center gap-3">{left}</div>

      {/* 中间透明自由拖拽区 */}
      <div
        onDoubleClick={handleDblClick}
        className="pywebview-drag-region h-full min-w-[36px] flex-1"
      />

      <div className="flex shrink-0 items-center gap-2">
        {right}
        <WindowControls />
      </div>
    </header>
  );
}
