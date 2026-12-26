"""Read-only Weixin window discovery. Never construct WeChat or switch pages here."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Optional

import win32gui

from wxauto4 import uia
from wxauto4.exceptions import WxautoUINotFoundError
from wxauto4.utils.win32 import GetPathByHwnd, GetVersionByPath


@dataclass
class WindowProbe:
    hwnd: int
    version: Optional[str]
    status: str
    root: Optional[uia.Control] = field(default=None, repr=False)


def probe_windows(hwnd: Optional[int] = None) -> list[WindowProbe]:
    """Inspect top-level types without querying window titles or conversation content."""
    results = []
    handles = []
    win32gui.EnumWindows(lambda handle, _: handles.append(handle), None)
    for handle in handles:
        if hwnd is not None and handle != hwnd:
            continue
        try:
            cls = win32gui.GetClassName(handle)
        except win32gui.error:
            continue
        if not re.fullmatch(r'Qt\d+QWindowIcon', cls):
            continue
        path = GetPathByHwnd(handle)
        if not path or os.path.basename(path).lower() not in ('weixin.exe', 'wechat.exe'):
            continue
        version = GetVersionByPath(path)
        try:
            if not win32gui.IsWindowVisible(handle):
                continue
            root = uia.ControlFromHandle(handle)
            if root is None:
                results.append(WindowProbe(handle, version, 'unavailable'))
                continue
            if root.ClassName == 'mmui::MainWindow':
                results.append(WindowProbe(handle, version, 'main', root))
                continue
            if root.ClassName == 'mmui::LoginWindow':
                results.append(WindowProbe(handle, version, 'login'))
                continue
            if root.ClassName != cls:
                results.append(WindowProbe(handle, version, 'other'))
                continue
            # Some Qt providers wrap the actual main window in a native host.
            children = root.GetChildren()
            main = next((c for c in children if c.ClassName == 'mmui::MainWindow'), None)
            if main is not None:
                results.append(WindowProbe(handle, version, 'main', main))
            elif any(c.ClassName == 'mmui::LoginWindow' for c in children):
                results.append(WindowProbe(handle, version, 'login'))
            elif any(c.ClassName == 'MMUIRenderSubWindowHW' for c in children):
                results.append(WindowProbe(handle, version, 'render_host'))
            else:
                results.append(WindowProbe(handle, version, 'other'))
        except Exception:
            # A transient popup can disappear between enumeration and UIA lookup.
            results.append(WindowProbe(handle, version, 'unavailable'))
    return results


def select_main(hwnd: Optional[int] = None) -> WindowProbe:
    windows = probe_windows(hwnd)
    for window in windows:
        if window.status == 'main':
            return window
    versions = ', '.join(sorted({w.version for w in windows if w.version})) or '未知'
    states = {w.status for w in windows}
    if 'render_host' in states:
        reason = '仅检测到渲染宿主，未找到 mmui::MainWindow；请确认主窗口可见及 UIA 控件是否可用'
    elif 'login' in states:
        reason = '检测到登录窗口，请先手动登录'
    else:
        reason = '未找到可识别的微信主窗口'
    raise WxautoUINotFoundError(message=f'{reason}（客户端版本：{versions}）')


def main() -> None:
    windows = probe_windows()
    if not windows:
        print('未检测到可见的微信窗口。')
    for window in windows:
        print(f'版本={window.version or "未知"} 窗口状态={window.status}')
    if not any(w.status == 'main' for w in windows):
        print('未识别到微信主控件，不能确认聊天或朋友圈可用。')


if __name__ == '__main__':
    main()
