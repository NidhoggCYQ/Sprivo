import { useEffect, useState } from 'react';
import { Copy, Minus, Square, X } from 'lucide-react';

declare global {
  interface Window {
    pywebview?: {
      api?: {
        minimize?: () => Promise<boolean>;
        toggle_maximize?: () => Promise<boolean>;
        is_maximized?: () => Promise<boolean>;
        close?: () => Promise<boolean>;
        set_theme?: (mode: 'dark' | 'light') => Promise<boolean>;
      };
    };
  }
}

export function syncNativeThemeChrome(mode: 'dark' | 'light') {
  const color = mode === 'dark' ? '#07080B' : '#E9ECF2';
  let meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
  if (!meta) {
    meta = document.createElement('meta');
    meta.name = 'theme-color';
    document.head.appendChild(meta);
  }
  meta.content = color;

  try {
    window.pywebview?.api?.set_theme?.(mode);
  } catch {
    // 浏览器模式忽略
  }
}

export function useDesktopMode() {
  const [isDesktop, setIsDesktop] = useState<boolean>(() => {
    const qDesktop = new URLSearchParams(window.location.search).get('desktop') === '1';
    return Boolean(window.pywebview) || qDesktop;
  });

  useEffect(() => {
    const onReady = () => {
      setIsDesktop(true);
      const isDark = document.documentElement.classList.contains('dark');
      syncNativeThemeChrome(isDark ? 'dark' : 'light');
    };
    if (window.pywebview) onReady();
    window.addEventListener('pywebviewready', onReady);
    return () => window.removeEventListener('pywebviewready', onReady);
  }, []);

  return isDesktop;
}

/**
 * 极简窗口控制钮：无缝融入页面唯一单层顶栏最右侧，彻底告别双层标题条。
 */
export function WindowControls() {
  const isDesktop = useDesktopMode();
  const [maximized, setMaximized] = useState(false);

  if (!isDesktop) return null;

  const handleToggleMax = async () => {
    try {
      const next = await window.pywebview?.api?.toggle_maximize?.();
      if (typeof next === 'boolean') setMaximized(next);
    } catch {
      // ignore
    }
  };

  return (
    <div className="ml-2 flex shrink-0 items-center gap-0.5 border-l b-hairline pl-2.5">
      <button
        type="button"
        onClick={() => window.pywebview?.api?.minimize?.()}
        title="最小化"
        className="t-tertiary flex h-7 w-7 items-center justify-center rounded-[8px] transition hover:bg-[var(--bg-inset-hover)] hover:text-[var(--text-primary)]"
      >
        <Minus className="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        onClick={handleToggleMax}
        title={maximized ? '还原窗口' : '最大化'}
        className="t-tertiary flex h-7 w-7 items-center justify-center rounded-[8px] transition hover:bg-[var(--bg-inset-hover)] hover:text-[var(--text-primary)]"
      >
        {maximized ? <Copy className="h-3 w-3" /> : <Square className="h-3 w-3" />}
      </button>
      <button
        type="button"
        onClick={() => window.pywebview?.api?.close?.()}
        title="关闭窗口"
        className="t-tertiary flex h-7 w-7 items-center justify-center rounded-[8px] transition hover:bg-[#FF3B30] hover:text-white"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}
