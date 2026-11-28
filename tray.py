"""
Нативный системный трей Windows через Win32 API (shell32.dll / user32.dll).
Работает без сторонних библиотек на 64-битной Windows.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
from queue import Empty, SimpleQueue
import threading
from typing import Callable, List, Optional, Tuple

_user32 = ctypes.windll.user32
_shell32 = ctypes.windll.shell32
_kernel32 = ctypes.windll.kernel32

WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_TRAY_VISIBILITY = WM_USER + 21
WM_COMMAND = 0x0111
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_POWERBROADCAST = 0x0218
WM_DEVICECHANGE = 0x0219
DBT_DEVNODES_CHANGED = 0x0007
ENDSESSION_CLOSEAPP = 0x1
ENDSESSION_LOGOFF = 0x80000000
PBT_APMSUSPEND = 0x4
PBT_APMRESUMEAUTOMATIC = 0x12
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205

NIM_ADD = 0x00000000
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
TPM_RETURNCMD = 0x0100
TPM_RIGHTBUTTON = 0x0002

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT),
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
        ("hIconSm", wt.HICON),
    ]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("hWnd", wt.HWND),
        ("uID", wt.UINT),
        ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT),
        ("hIcon", wt.HICON),
        ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD),
        ("dwStateMask", wt.DWORD),
        ("szInfo", wt.WCHAR * 256),
        ("uVersion", wt.UINT),
        ("szInfoTitle", wt.WCHAR * 64),
        ("dwInfoFlags", wt.DWORD),
        ("guidItem", ctypes.c_ubyte * 16),
        ("hBalloonIcon", wt.HICON),
    ]


_user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
_user32.DefWindowProcW.restype = LRESULT
_user32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
_user32.RegisterClassExW.restype = wt.ATOM
_user32.CreateWindowExW.argtypes = [
    wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
]
_user32.CreateWindowExW.restype = wt.HWND
_user32.DestroyWindow.argtypes = [wt.HWND]
_user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
_user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
_user32.LoadImageW.restype = wt.HICON
_user32.LoadIconW.argtypes = [wt.HINSTANCE, wt.LPCWSTR]
_user32.LoadIconW.restype = wt.HICON
_user32.CreatePopupMenu.restype = wt.HMENU
_user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
_user32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, ctypes.c_void_p]
_user32.TrackPopupMenu.restype = wt.BOOL
_user32.DestroyMenu.argtypes = [wt.HMENU]
_user32.SetForegroundWindow.argtypes = [wt.HWND]
_user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
_user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
_user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
_user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
_user32.PostQuitMessage.argtypes = [ctypes.c_int]
_shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
_shell32.Shell_NotifyIconW.restype = wt.BOOL
_kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
_kernel32.GetModuleHandleW.restype = wt.HINSTANCE


class PowerRequests:
    def __init__(self) -> None:
        self.pending = SimpleQueue()

    def notify(self, event: str) -> None:
        done = threading.Event()
        self.pending.put((event, done))
        if event != "resume":
            done.wait(1.5)

    def dispatch(self, callback: Callable[[str], None]) -> None:
        while True:
            try:
                event, done = self.pending.get_nowait()
            except Empty:
                return
            try:
                callback(event)
            finally:
                done.set()


class TrayIcon:
    """Иконка в системном трее Windows с контекстным меню."""

    def __init__(
        self,
        tooltip: str,
        icon_path: Optional[str],
        on_show: Callable[[], None],
        menu_items: List[Tuple[str, Optional[Callable[[], None]]]],
        on_power: Optional[Callable[[str], None]] = None,
        show_icon: bool = True,
        on_device_change: Optional[Callable[[], None]] = None,
    ) -> None:
        self.tooltip = tooltip[:127]
        self.icon_path = icon_path
        self.on_show = on_show
        self.menu_items = menu_items
        self.on_power = on_power
        self.show_icon = show_icon
        self.on_device_change = on_device_change
        self._hwnd: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._wndproc_ref: Optional[WNDPROC] = None
        self._nid: Optional[_NOTIFYICONDATAW] = None
        self._icon_visible = False

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._hwnd:
            _user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)

    def set_visible(self, visible: bool) -> None:
        self.show_icon = visible
        if self._hwnd:
            _user32.PostMessageW(self._hwnd, WM_TRAY_VISIBILITY, 0, 0)

    def _run(self) -> None:
        hinst = _kernel32.GetModuleHandleW(None)
        class_name = f"LumaKeysTray_{id(self)}"

        def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_DEVICECHANGE and wparam == DBT_DEVNODES_CHANGED:
                if self.on_device_change:
                    self.on_device_change()
                return 1
            if self.on_power is not None:
                if msg == WM_QUERYENDSESSION:
                    return 1
                if msg == WM_ENDSESSION:
                    if wparam:
                        if lparam & ENDSESSION_CLOSEAPP:
                            self.on_power("close_app")
                        elif not lparam & ENDSESSION_LOGOFF:
                            self.on_power("shutdown")
                    return 0
                if msg == WM_POWERBROADCAST:
                    if wparam == PBT_APMSUSPEND:
                        self.on_power("suspend")
                    elif wparam == PBT_APMRESUMEAUTOMATIC:
                        self.on_power("resume")
                    return 1
            if msg == WM_TRAY_VISIBILITY:
                self._set_icon_visibility(hwnd, self.show_icon)
                return 0
            if msg == WM_TRAYICON:
                if lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self.on_show()
                elif lparam == WM_RBUTTONUP:
                    self._show_menu(hwnd)
                return 0
            if msg == WM_DESTROY:
                self._set_icon_visibility(hwnd, False)
                _user32.PostQuitMessage(0)
                return 0
            return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(wnd_proc)
        wc = _WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        _user32.RegisterClassExW(ctypes.byref(wc))

        # Windows only broadcasts power and shutdown messages to top-level windows.
        hwnd = _user32.CreateWindowExW(0, class_name, class_name, 0, 0, 0, 0, 0, None, None, hinst, None)
        if not hwnd:
            return
        self._hwnd = hwnd

        self._set_icon_visibility(hwnd, self.show_icon)

        msg = wt.MSG()
        while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            _user32.TranslateMessage(ctypes.byref(msg))
            _user32.DispatchMessageW(ctypes.byref(msg))
        self._hwnd = None

    def _set_icon_visibility(self, hwnd: int, visible: bool) -> None:
        if visible == self._icon_visible:
            return
        if self._nid is None:
            self._nid = self._make_icon(hwnd)
        command = NIM_ADD if visible else NIM_DELETE
        if _shell32.Shell_NotifyIconW(command, ctypes.byref(self._nid)):
            self._icon_visible = visible

    def _make_icon(self, hwnd: int) -> _NOTIFYICONDATAW:
        hicon = None
        if self.icon_path and os.path.exists(self.icon_path):
            hicon = _user32.LoadImageW(None, self.icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if not hicon:
            hicon = _user32.LoadIconW(None, ctypes.cast(32512, wt.LPCWSTR))

        nid = _NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = hicon
        nid.szTip = self.tooltip
        return nid

    def _show_menu(self, hwnd: int) -> None:
        hmenu = _user32.CreatePopupMenu()
        if not hmenu:
            return
        callbacks: dict[int, Callable[[], None]] = {}
        for idx, (label, cb) in enumerate(self.menu_items, start=100):
            if label == "---" or cb is None:
                _user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            else:
                _user32.AppendMenuW(hmenu, MF_STRING, idx, label)
                callbacks[idx] = cb

        pt = wt.POINT()
        _user32.GetCursorPos(ctypes.byref(pt))
        _user32.SetForegroundWindow(hwnd)
        cmd = _user32.TrackPopupMenu(hmenu, TPM_RETURNCMD | TPM_RIGHTBUTTON, pt.x, pt.y, 0, hwnd, None)
        _user32.DestroyMenu(hmenu)
        if cmd in callbacks:
            callbacks[cmd]()
