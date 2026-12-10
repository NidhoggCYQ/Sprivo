"""Sprivo v2.0 原生无边框桌面窗口宿主（基于 Windows 自带 Edge WebView2）。

特性：
- 彻底消除 Chrome `--app` 模式顶部死黑系统标题栏；
- 使用 Win11 DWM 原生大圆角与柔和投影，窗口与页面液态玻璃浑然一体；
- 通过 `window.pywebview.api` 向前端提供最小化 / 最大化还原 / 关闭 / 主题阴影同步接口；
- 仅用于本地桌面端双击启动，不影响 Web / Docker 在线部署模式。
"""

from __future__ import annotations

import argparse
import ctypes
import sys
from pathlib import Path

import webview

from app.core.config import get_settings

# Win32 DWM 常量
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_ROUND = 2


class MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


def _find_window_hwnd(title: str) -> int:
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, title)
        return int(hwnd or 0)
    except Exception:
        return 0


def _apply_win11_dwm_style(hwnd: int, dark: bool = True) -> None:
    """为无边框窗口启用 Win11 原生圆角、柔和阴影与匹配主题的极细边框色。"""
    if not hwnd or sys.platform != "win32":
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        # 1. 原生大圆角
        pref = ctypes.c_int(DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), ctypes.sizeof(pref))

        # 2. 沉浸式深浅模式阴影
        dark_flag = ctypes.c_int(1 if dark else 0)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark_flag), ctypes.sizeof(dark_flag))

        # 3. 柔和极细描边色（COLORREF = 0x00BBGGRR）
        border_color = ctypes.c_int(0x002A2622 if dark else 0x00E4E1DE)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR, ctypes.byref(border_color), ctypes.sizeof(border_color))

        # 4. 启用系统级无边框投影
        margins = MARGINS(1, 1, 1, 1)
        dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
    except Exception:
        pass


def _apply_window_icon(hwnd: int, ico_path: Path) -> None:
    """将保留的 Sprivo.ico 绑定到无边框窗口的任务栏图标。"""
    if not hwnd or not ico_path.exists() or sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        LR_DEFAULTSIZE = 0x0040
        WM_SETICON = 0x0080
        hicon_big = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        hicon_small = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 16, 16, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if hicon_big:
            user32.SendMessageW(hwnd, WM_SETICON, 1, hicon_big)
        if hicon_small:
            user32.SendMessageW(hwnd, WM_SETICON, 0, hicon_small)
    except Exception:
        pass


class DesktopBridge:
    """暴露给前端 React 融合标题栏的安全原生窗口控制接口。"""

    def __init__(self, title: str) -> None:
        self._window: webview.Window | None = None
        self._title = title
        self._maximized = False

    def bind(self, window: webview.Window) -> None:
        self._window = window

    def minimize(self) -> bool:
        if self._window:
            self._window.minimize()
        return True

    def toggle_maximize(self) -> bool:
        if not self._window:
            return False
        if self._maximized:
            self._window.restore()
            self._maximized = False
        else:
            self._window.maximize()
            self._maximized = True
        return self._maximized

    def is_maximized(self) -> bool:
        return self._maximized

    def close(self) -> bool:
        if self._window:
            self._window.destroy()
        return True

    def set_theme(self, mode: str) -> bool:
        hwnd = _find_window_hwnd(self._title)
        _apply_win11_dwm_style(hwnd, dark=(mode != "light"))
        return True


def launch_desktop_window(url: str) -> None:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

    settings = get_settings()
    title = "Sprivo"
    bridge = DesktopBridge(title)
    storage_dir = settings.resolved_data_dir / "webview-profile"
    storage_dir.mkdir(parents=True, exist_ok=True)
    ico_path = settings.resolved_brand_dir / "sprivo.ico"

    window = webview.create_window(
        title=title,
        url=url,
        width=1440,
        height=900,
        min_size=(1120, 700),
        resizable=True,
        frameless=True,
        easy_drag=False,
        background_color="#090A0D",
        js_api=bridge,
    )
    bridge.bind(window)

    def _on_shown():
        hwnd = _find_window_hwnd(title)
        _apply_win11_dwm_style(hwnd, dark=True)
        _apply_window_icon(hwnd, ico_path)

    window.events.shown += _on_shown

    webview.start(
        gui="edgechromium",
        storage_path=str(storage_dir),
        private_mode=False,
        debug=False,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Sprivo v2.0 原生无边框窗口")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="工作台地址")
    args = parser.parse_args()
    launch_desktop_window(args.url)


if __name__ == "__main__":
    main()
