import { create } from 'zustand';
import { syncNativeThemeChrome } from '../components/WindowTitleBar';
import type { RoutingStatus } from '../types/api';

interface ToastItem {
  id: number;
  type: 'success' | 'error' | 'info';
  message: string;
}

type ThemeMode = 'dark' | 'light';

function readInitialTheme(): ThemeMode {
  try {
    const qTheme = new URLSearchParams(window.location.search).get('theme');
    if (qTheme === 'light' || qTheme === 'dark') {
      document.documentElement.classList.toggle('dark', qTheme === 'dark');
      syncNativeThemeChrome(qTheme);
      return qTheme;
    }
    const saved = localStorage.getItem('sprivo_theme');
    if (saved === 'light' || saved === 'dark') {
      document.documentElement.classList.toggle('dark', saved === 'dark');
      syncNativeThemeChrome(saved);
      return saved;
    }
  } catch {
    // ignore
  }
  document.documentElement.classList.add('dark');
  syncNativeThemeChrome('dark');
  return 'dark';
}

interface AppState {
  theme: ThemeMode;
  routing: RoutingStatus | null;
  toasts: ToastItem[];
  setTheme: (next: ThemeMode) => void;
  toggleTheme: () => void;
  setRouting: (r: RoutingStatus) => void;
  notify: (message: string, type?: 'success' | 'error' | 'info') => void;
  dismissToast: (id: number) => void;
}

export const useAppStore = create<AppState>((set) => ({
  theme: readInitialTheme(),
  routing: null,
  toasts: [],
  setTheme: (next) => {
    document.documentElement.classList.toggle('dark', next === 'dark');
    syncNativeThemeChrome(next);
    try {
      localStorage.setItem('sprivo_theme', next);
    } catch {
      // ignore
    }
    set({ theme: next });
  },
  toggleTheme: () =>
    set((s) => {
      const next: ThemeMode = s.theme === 'dark' ? 'light' : 'dark';
      document.documentElement.classList.toggle('dark', next === 'dark');
      syncNativeThemeChrome(next);
      try {
        localStorage.setItem('sprivo_theme', next);
      } catch {
        // ignore
      }
      return { theme: next };
    }),
  setRouting: (routing) => set({ routing }),
  notify: (message, type = 'info') => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    set((s) => ({ toasts: [...s.toasts.slice(-2), { id, type, message }] }));
    setTimeout(() => {
      set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
    }, 3600);
  },
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));
