import os
import sys
import time
import ctypes
import threading
from collections.abc import Sequence
from typing import Any
import psutil
import wx
import wx.adv
import wx.dataview

__version__ = "1.3.6"
APP_TITLE = "ProcessWriteMonitor"
APP_WINDOW_WIDTH = 1180
APP_WINDOW_HEIGHT = 660
SASH_POSITION = 200  # 分割線位置
DETAIL_PANE_HEIGHT = 107  # 詳細資訊面板高度

HOT_ACTIVE_SECONDS = 2.0  # 最近幾秒內有 I/O 活動或寫入視為高頻（每輪檢查）
MEDIUM_ACTIVE_CHECK_INTERVAL = 0.3  # 中頻檢查間隔下限（秒）
MAX_MEDIUM_ACTIVE_CHECK_INTERVAL = 3.0  # 中頻檢查間隔上限（秒）
SVC_SCAN_INTERVAL_SECONDS = 5.0  # Windows 服務清單重掃間隔秒數
OPEN_FILES_CACHE_TTL_SECONDS = 10.0  # 開啟檔案摘要快取有效時間（秒）
PROBE_DEBOUNCE_MS = 450  # 點選程序後啟動 2 秒取樣的防抖延遲（毫秒）
PROBE_DURATION_SECONDS = 2.0  # 單次取樣持續時間（秒）
PROBE_MAX_SNAPSHOT_ITEMS = 6  # 詳細資訊面板最多顯示幾筆開啟檔案快照
CUM_ALERT_COOLDOWN_SECONDS = 300.0  # 同一程序再次通知的最短冷卻秒數
CUM_ALERT_STEP_RATIO = 1.5  # 跨過前次通知量的倍率才提前再通知
CUM_ALERT_MAX_ITEMS_IN_TOAST = 3  # 單則通知最多列幾個程序

PRINT_PERF_DEBUG = True  # 是否在控制台輸出效能除錯資訊

STATIC_OPEN_FILE_EXTS = {
    ".ttf",
    ".otf",
    ".ttc",
    ".fon",
    ".pak",
    ".nls",
    ".mui",
    ".mun",
    ".dll",
    ".pyd",
    ".so",
    ".sys",
    ".exe",
    ".drv",
    ".ocx",
    ".ico",
    ".cur",
    ".ani",
    ".icm",
    ".cat",
    ".res",
    ".pri",
    ".winmd",
    ".manifest",
}

OPEN_FILE_PRIORITY_KEYWORDS = (
    ("local storage", 100),
    ("indexeddb", 95),
    ("sessions", 90),
    ("session storage", 90),
    ("cache", 80),
    ("temp", 75),
    ("tmp", 75),
    ("appdata", 70),
    ("logs", 65),
    ("log", 60),
    ("journal", 60),
    ("wal", 60),
    ("sqlite", 58),
    (".db", 55),
    (".ldb", 55),
    (".log", 55),
    (".evtx", 50),
)

THEME_MODES = [
    "Catppuccin Latte",
    "Catppuccin Frappe",
    "Catppuccin Macchiato",
    "Catppuccin Mocha",
    "Modern Light",
    "Modern Dark",
    "Nord Snow Storm",
    "Nord Polar Night",
    "Rose Pine Dawn",
    "Rose Pine Moon",
    "Solarized Light",
    "Solarized Dark",
]

THEME_PALETTES: dict[str, dict[str, Any]] = {
    "catppuccin_latte": {
        "window_bg": (239, 241, 245),
        "panel_bg": (230, 233, 239),
        "text_fg": (76, 79, 105),
        "muted_fg": (108, 111, 133),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (239, 241, 245),
        "list_fg": (76, 79, 105),
        "detail_bg": (239, 241, 245),
        "detail_fg": (76, 79, 105),
        "alert_bg": (239, 241, 245),
        "alert_fg": (210, 15, 57),
        "ok_bg": (64, 160, 43),
        "ok_fg": (239, 241, 245),
        "warn_bg": (246, 214, 222),
        "warn_fg": (210, 15, 57),
        "dark_titlebar": False,
    },
    "catppuccin_frappe": {
        "window_bg": (48, 52, 70),
        "panel_bg": (41, 44, 60),
        "text_fg": (198, 208, 245),
        "muted_fg": (165, 173, 206),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (48, 52, 70),
        "list_fg": (198, 208, 245),
        "detail_bg": (48, 52, 70),
        "detail_fg": (198, 208, 245),
        "alert_bg": (48, 52, 70),
        "alert_fg": (235, 140, 142),
        "ok_bg": (166, 209, 137),
        "ok_fg": (48, 52, 70),
        "warn_bg": (78, 49, 62),
        "warn_fg": (235, 140, 142),
        "dark_titlebar": True,
    },
    "catppuccin_macchiato": {
        "window_bg": (36, 39, 58),
        "panel_bg": (30, 32, 48),
        "text_fg": (202, 211, 245),
        "muted_fg": (165, 173, 203),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (36, 39, 58),
        "list_fg": (202, 211, 245),
        "detail_bg": (36, 39, 58),
        "detail_fg": (202, 211, 245),
        "alert_bg": (36, 39, 58),
        "alert_fg": (237, 135, 150),
        "ok_bg": (166, 218, 149),
        "ok_fg": (36, 39, 58),
        "warn_bg": (68, 40, 56),
        "warn_fg": (237, 135, 150),
        "dark_titlebar": True,
    },
    "catppuccin_mocha": {
        "window_bg": (30, 30, 46),
        "panel_bg": (24, 24, 37),
        "text_fg": (205, 214, 244),
        "muted_fg": (166, 173, 200),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (30, 30, 46),
        "list_fg": (205, 214, 244),
        "detail_bg": (30, 30, 46),
        "detail_fg": (205, 214, 244),
        "alert_bg": (30, 30, 46),
        "alert_fg": (243, 139, 168),
        "ok_bg": (166, 227, 161),
        "ok_fg": (30, 30, 46),
        "warn_bg": (64, 37, 56),
        "warn_fg": (243, 139, 168),
        "dark_titlebar": True,
    },
    "modern_light": {
        "window_bg": (248, 248, 248),
        "panel_bg": (255, 255, 255),
        "text_fg": (59, 59, 59),
        "muted_fg": (97, 97, 97),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (255, 255, 255),
        "list_fg": (59, 59, 59),
        "detail_bg": (255, 255, 255),
        "detail_fg": (59, 59, 59),
        "alert_bg": (255, 255, 255),
        "alert_fg": (199, 46, 15),
        "ok_bg": (0, 95, 184),
        "ok_fg": (255, 255, 255),
        "warn_bg": (253, 226, 222),
        "warn_fg": (199, 46, 15),
        "dark_titlebar": False,
    },
    "modern_dark": {
        "window_bg": (24, 24, 24),
        "panel_bg": (31, 31, 31),
        "text_fg": (204, 204, 204),
        "muted_fg": (157, 157, 157),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (31, 31, 31),
        "list_fg": (204, 204, 204),
        "detail_bg": (31, 31, 31),
        "detail_fg": (204, 204, 204),
        "alert_bg": (31, 31, 31),
        "alert_fg": (248, 113, 105),
        "ok_bg": (0, 120, 212),
        "ok_fg": (255, 255, 255),
        "warn_bg": (62, 31, 31),
        "warn_fg": (248, 113, 105),
        "dark_titlebar": True,
    },
    "nord_snow_storm": {
        "window_bg": (236, 239, 244),
        "panel_bg": (229, 233, 240),
        "text_fg": (46, 52, 64),
        "muted_fg": (76, 86, 106),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (216, 222, 233),
        "list_fg": (46, 52, 64),
        "detail_bg": (216, 222, 233),
        "detail_fg": (46, 52, 64),
        "alert_bg": (216, 222, 233),
        "alert_fg": (175, 72, 82),
        "ok_bg": (163, 190, 140),
        "ok_fg": (46, 52, 64),
        "warn_bg": (238, 212, 215),
        "warn_fg": (175, 72, 82),
        "dark_titlebar": False,
    },
    "nord_polar_night": {
        "window_bg": (46, 52, 64),
        "panel_bg": (59, 66, 82),
        "text_fg": (236, 239, 244),
        "muted_fg": (216, 222, 233),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (46, 52, 64),
        "list_fg": (236, 239, 244),
        "detail_bg": (46, 52, 64),
        "detail_fg": (236, 239, 244),
        "alert_bg": (46, 52, 64),
        "alert_fg": (225, 145, 120),
        "ok_bg": (163, 190, 140),
        "ok_fg": (46, 52, 64),
        "warn_bg": (74, 48, 56),
        "warn_fg": (225, 145, 120),
        "dark_titlebar": True,
    },
    "rose_pine_dawn": {
        "window_bg": (250, 244, 237),
        "panel_bg": (255, 250, 243),
        "text_fg": (87, 82, 121),
        "muted_fg": (121, 117, 147),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (255, 250, 243),
        "list_fg": (87, 82, 121),
        "detail_bg": (255, 250, 243),
        "detail_fg": (87, 82, 121),
        "alert_bg": (255, 250, 243),
        "alert_fg": (180, 99, 122),
        "ok_bg": (40, 105, 131),
        "ok_fg": (255, 250, 243),
        "warn_bg": (245, 220, 226),
        "warn_fg": (180, 99, 122),
        "dark_titlebar": False,
    },
    "rose_pine_moon": {
        "window_bg": (35, 33, 54),
        "panel_bg": (42, 39, 63),
        "text_fg": (224, 222, 244),
        "muted_fg": (144, 140, 170),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (35, 33, 54),
        "list_fg": (224, 222, 244),
        "detail_bg": (35, 33, 54),
        "detail_fg": (224, 222, 244),
        "alert_bg": (35, 33, 54),
        "alert_fg": (235, 111, 146),
        "ok_bg": (62, 143, 176),
        "ok_fg": (224, 222, 244),
        "warn_bg": (68, 37, 58),
        "warn_fg": (235, 111, 146),
        "dark_titlebar": True,
    },
    "solarized_light": {
        "window_bg": (253, 246, 227),
        "panel_bg": (238, 232, 213),
        "text_fg": (88, 110, 117),
        "muted_fg": (101, 123, 131),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (253, 246, 227),
        "list_fg": (88, 110, 117),
        "detail_bg": (253, 246, 227),
        "detail_fg": (88, 110, 117),
        "alert_bg": (253, 246, 227),
        "alert_fg": (185, 38, 36),
        "ok_bg": (133, 153, 0),
        "ok_fg": (253, 246, 227),
        "warn_bg": (247, 214, 204),
        "warn_fg": (185, 38, 36),
        "dark_titlebar": False,
    },
    "solarized_dark": {
        "window_bg": (0, 43, 54),
        "panel_bg": (7, 54, 66),
        "text_fg": (131, 148, 150),
        "muted_fg": (147, 161, 161),
        "input_bg": (253, 253, 253),
        "input_fg": (28, 28, 28),
        "list_bg": (0, 43, 54),
        "list_fg": (131, 148, 150),
        "detail_bg": (0, 43, 54),
        "detail_fg": (131, 148, 150),
        "alert_bg": (0, 43, 54),
        "alert_fg": (239, 111, 108),
        "ok_bg": (133, 153, 0),
        "ok_fg": (253, 246, 227),
        "warn_bg": (66, 26, 36),
        "warn_fg": (239, 111, 108),
        "dark_titlebar": True,
    },
}


def apply_windows_titlebar_theme(hwnd: int | None, is_dark: bool) -> None:
    """嘗試同步 Windows 視窗標題列深淺色（DWMWA_USE_IMMERSIVE_DARK_MODE）"""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        val = ctypes.c_int(1 if is_dark else 0)
        for attr in (20, 19):
            hr = dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                ctypes.c_ulong(attr),
                ctypes.byref(val),
                ctypes.sizeof(val),
            )
            if hr == 0:
                break
    except Exception:
        pass


def is_admin() -> bool:
    """檢查目前程序是否具有 Windows 系統管理員權限"""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """使用 UAC (runas) 以系統管理員權限重新啟動"""
    try:
        if getattr(sys, "frozen", False):
            executable = sys.executable
            params = " ".join(f'"{arg}"' for arg in sys.argv[1:])
        else:
            executable = sys.executable
            script_path = os.path.abspath(sys.argv[0])
            params = " ".join(f'"{arg}"' for arg in [script_path] + sys.argv[1:])

        ret = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            executable,
            params,
            os.getcwd(),
            1,
        )
        return int(ret) > 32
    except Exception:
        return False


class _SHELLEXECUTEINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("fMask", ctypes.c_ulong),
        ("hwnd", ctypes.c_void_p),
        ("lpVerb", ctypes.c_wchar_p),
        ("lpFile", ctypes.c_wchar_p),
        ("lpParameters", ctypes.c_wchar_p),
        ("lpDirectory", ctypes.c_wchar_p),
        ("nShow", ctypes.c_int),
        ("hInstApp", ctypes.c_void_p),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", ctypes.c_wchar_p),
        ("hkeyClass", ctypes.c_void_p),
        ("dwHotKey", ctypes.c_ulong),
        ("hIconOrMonitor", ctypes.c_void_p),
        ("hProcess", ctypes.c_void_p),
    ]


SEE_MASK_INVOKEIDLIST = 0x0000000C
SW_SHOWNORMAL = 1


def show_file_properties_dialog(file_path: str, hwnd: int | None = None) -> bool:
    """開啟 Windows 檔案的「內容」視窗"""
    if not file_path or not os.path.exists(file_path):
        return False
    try:
        sei = _SHELLEXECUTEINFO()
        sei.cbSize = ctypes.sizeof(_SHELLEXECUTEINFO)
        sei.fMask = SEE_MASK_INVOKEIDLIST
        sei.hwnd = hwnd
        sei.lpVerb = "properties"
        sei.lpFile = os.path.abspath(file_path)
        sei.nShow = SW_SHOWNORMAL
        return bool(ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)))
    except Exception:
        return False


def open_file_location_in_explorer(file_path: str) -> bool:
    """使用 Win32 SHOpenFolderAndSelectItems 在檔案總管開啟所在目錄並精準選取檔案"""
    if not file_path or not os.path.exists(file_path):
        return False
    abs_path = os.path.abspath(file_path)
    try:
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32

        ole32.CoInitialize(None)
        shell32.ILCreateFromPathW.argtypes = [ctypes.c_wchar_p]
        shell32.ILCreateFromPathW.restype = ctypes.c_void_p
        shell32.SHOpenFolderAndSelectItems.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_ulong,
        ]
        shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long
        shell32.ILFree.argtypes = [ctypes.c_void_p]
        shell32.ILFree.restype = None

        pidl = shell32.ILCreateFromPathW(abs_path)
        if not pidl:
            return False
        try:
            hr = shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
            return hr == 0
        finally:
            shell32.ILFree(pidl)
    except Exception:
        try:
            folder = os.path.dirname(abs_path)
            if os.path.isdir(folder):
                os.startfile(folder)
                return True
        except Exception:
            pass
        return False


def format_rate(bytes_per_sec: float) -> str:
    """將每秒位元組轉換為易讀的速率字串"""
    if bytes_per_sec < 0:
        bytes_per_sec = 0.0
    if bytes_per_sec >= 1024**3:
        return f"{bytes_per_sec / (1024 ** 3):.2f} GB/s"
    if bytes_per_sec >= 1024**2:
        return f"{bytes_per_sec / (1024 ** 2):.2f} MB/s"
    if bytes_per_sec >= 1024:
        return f"{bytes_per_sec / 1024:.1f} KB/s"
    return f"{bytes_per_sec:.0f} B/s"


def format_size(num_bytes: float) -> str:
    """將位元組數量轉換為易讀的累積容量字串"""
    if num_bytes < 0:
        num_bytes = 0.0
    if num_bytes >= 1024**3:
        return f"{num_bytes / (1024 ** 3):.2f} GB"
    if num_bytes >= 1024**2:
        return f"{num_bytes / (1024 ** 2):.2f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes:.0f} B"


def get_process_open_files_summary(
    proc: psutil.Process,
    max_items: int = 2,
    cache: dict[int, tuple[float, str]] | None = None,
    now_mono: float | None = None,
    pid: int | None = None,
) -> str:
    """取得程序目前開啟的檔案完整路徑摘要（支援短暫快取以降低 handle 枚舉開銷）"""
    if cache is not None and pid is not None and now_mono is not None:
        cached = cache.get(pid)
        if cached is not None and (now_mono - cached[0]) < OPEN_FILES_CACHE_TTL_SECONDS:
            return cached[1]
    try:
        open_files = proc.open_files()
        if not open_files:
            result = "-"
        else:
            paths: list[str] = []
            for f in open_files:
                p = getattr(f, "path", None)
                if p and p not in paths:
                    paths.append(p)
            if not paths:
                result = "-"
            else:
                shown = paths[:max_items]
                extra = len(paths) - len(shown)
                suffix = f" (+{extra})" if extra > 0 else ""
                result = "; ".join(shown) + suffix
    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
        result = "-"

    if cache is not None and pid is not None and now_mono is not None:
        cache[pid] = (now_mono, result)
    return result


def _score_open_file_path(path: str) -> int | None:
    """評估開啟檔案路徑是否可能是動態寫入目標；靜態資源回傳 None"""
    lower = path.lower()
    _, ext = os.path.splitext(lower)
    if ext in STATIC_OPEN_FILE_EXTS:
        return None
    if "\\windows\\fonts\\" in lower or "\\windows\\globalization\\" in lower:
        return None
    score = 10
    for kw, weight in OPEN_FILE_PRIORITY_KEYWORDS:
        if kw in lower:
            if weight > score:
                score = weight
    return score


def get_filtered_open_files_snapshot(
    pid: int,
    proc: psutil.Process | None = None,
    max_items: int = PROBE_MAX_SNAPSHOT_ITEMS,
) -> list[str]:
    """取得過濾靜態資源並依動態路徑優先排序的開啟檔案快照（非寫入證明）"""
    try:
        target = proc if proc is not None else psutil.Process(pid)
        open_files = target.open_files()
    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
        return []

    scored: list[tuple[int, str]] = []
    seen: set[str] = set()
    for f in open_files:
        path = getattr(f, "path", None)
        if not path:
            continue
        key = path.lower()
        if key in seen:
            continue
        score = _score_open_file_path(path)
        if score is None:
            continue
        seen.add(key)
        scored.append((-score, path))

    scored.sort(key=lambda item: (item[0], item[1].lower()))
    return [path for _, path in scored[:max_items]]


def get_base_dir() -> str:
    """取得程式或執行檔所在目錄"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_resource_candidates(filename: str) -> list[str]:
    """依優先順序回傳內嵌資源與本機檔案的候選路徑"""
    candidates: list[str] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, filename))
    candidates.append(os.path.join(get_base_dir(), filename))
    candidates.append(os.path.join(os.getcwd(), filename))
    return candidates


def create_fallback_status_icon(is_alert: bool) -> wx.Icon:
    """找不到外部或內嵌 ICO 時的備援動態圓點圖示"""
    size = 16
    bitmap = wx.Bitmap(size, size)
    dc = wx.MemoryDC(bitmap)
    dc.SetBackground(wx.Brush(wx.Colour(0, 0, 0, 0)))
    dc.Clear()

    gc = wx.GraphicsContext.Create(dc)
    if gc:
        color = wx.Colour(220, 38, 38) if is_alert else wx.Colour(22, 163, 74)
        border = wx.Colour(153, 27, 27) if is_alert else wx.Colour(21, 128, 61)
        gc.SetBrush(wx.Brush(color))
        gc.SetPen(wx.Pen(border, 2))
        gc.DrawEllipse(1.5, 1.5, size - 3, size - 3)
        del gc
    dc.SelectObject(wx.NullBitmap)

    icon = wx.Icon()
    icon.CopyFromBitmap(bitmap)
    return icon


def create_status_icon(is_alert: bool) -> wx.Icon:
    """載入 disk-green.ico（正常）或 disk-red.ico（警報），找不到時自動退回備援圖示"""
    ico_name = "disk-red.ico" if is_alert else "disk-green.ico"
    for path in get_resource_candidates(ico_name):
        if os.path.isfile(path):
            icon = wx.Icon(path, wx.BITMAP_TYPE_ICO)
            if icon.IsOk():
                return icon
    return create_fallback_status_icon(is_alert=is_alert)


class NumericValidator(wx.Validator):
    """限制 TextCtrl 僅能輸入純數字（可選允許小數點，並自動過濾貼上與輸入法組字）"""

    def __init__(self, allow_decimal: bool = False, bell_on_invalid: bool = False) -> None:
        super().__init__()
        self.allow_decimal = allow_decimal
        self.bell_on_invalid = bell_on_invalid
        self.Bind(wx.EVT_CHAR, self.on_char)
        self.Bind(wx.EVT_TEXT, self.on_text)

    def Clone(self) -> "NumericValidator":
        return NumericValidator(
            allow_decimal=self.allow_decimal,
            bell_on_invalid=self.bell_on_invalid,
        )

    def Validate(self, parent: wx.Window) -> bool:
        return True

    def TransferToWindow(self) -> bool:
        return True

    def TransferFromWindow(self) -> bool:
        return True

    def on_char(self, event: wx.KeyEvent) -> None:
        key = event.GetKeyCode()
        if key < wx.WXK_SPACE or key == wx.WXK_DELETE or key > 255:
            event.Skip()
            return
        if event.ControlDown() or event.AltDown():
            event.Skip()
            return
        ch = chr(key)
        if ch.isdigit():
            event.Skip()
            return
        if self.allow_decimal and ch == ".":
            ctrl = self.GetWindow()
            if isinstance(ctrl, wx.TextCtrl):
                val = ctrl.GetValue()
                sel_from, sel_to = ctrl.GetSelection()
                remaining = val[:sel_from] + val[sel_to:]
                if "." not in remaining:
                    event.Skip()
                    return
        if self.bell_on_invalid:
            wx.Bell()

    def on_text(self, event: wx.CommandEvent) -> None:
        ctrl = self.GetWindow()
        if isinstance(ctrl, wx.TextCtrl):
            raw = ctrl.GetValue()
            cleaned_chars: list[str] = []
            has_dot = False
            for ch in raw:
                if ch.isdigit():
                    cleaned_chars.append(ch)
                elif self.allow_decimal and ch == "." and not has_dot:
                    cleaned_chars.append(ch)
                    has_dot = True
            cleaned = "".join(cleaned_chars)
            if cleaned != raw:
                pos = ctrl.GetInsertionPoint()
                ctrl.ChangeValue(cleaned)
                ctrl.SetInsertionPoint(min(pos, len(cleaned)))
        event.Skip()


class VirtualDataListCtrl(wx.ListCtrl):
    """通用高效能虛擬清單，支援動態增減欄位與超標列高亮"""

    def __init__(
        self,
        parent: wx.Window,
        columns: Sequence[tuple[str, int, wx.ListColumnFormat, str]],
    ) -> None:
        super().__init__(
            parent,
            style=wx.LC_REPORT | wx.LC_VIRTUAL | wx.LC_SINGLE_SEL | wx.BORDER_SUNKEN,
        )
        self.rows: list[dict[str, Any]] = []
        self.col_keys: list[str] = []
        self.alert_attr = wx.ItemAttr()
        self.alert_attr.SetBackgroundColour(wx.Colour(254, 226, 226))
        self.alert_attr.SetTextColour(wx.Colour(153, 27, 27))

        self.set_columns(columns)

    def apply_theme(self, palette: dict[str, Any]) -> None:
        list_bg = wx.Colour(*palette["list_bg"])
        list_fg = wx.Colour(*palette["list_fg"])
        self.SetBackgroundColour(list_bg)
        self.SetForegroundColour(list_fg)
        self.alert_attr.SetBackgroundColour(wx.Colour(*palette["alert_bg"]))
        self.alert_attr.SetTextColour(wx.Colour(*palette["alert_fg"]))
        if self.rows:
            self.RefreshItems(0, len(self.rows) - 1)
        else:
            self.Refresh()

    def set_columns(
        self,
        columns: Sequence[tuple[str, int, wx.ListColumnFormat, str]],
    ) -> None:
        self.Freeze()
        self.DeleteAllColumns()
        self.col_keys = []
        for idx, (col_name, width, fmt, key) in enumerate(columns):
            self.InsertColumn(idx, col_name, format=fmt, width=width)
            self.col_keys.append(key)
        self.Thaw()
        if self.rows:
            self.RefreshItems(0, len(self.rows) - 1)
        else:
            self.Refresh()

    def set_rows(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.SetItemCount(len(rows))
        if rows:
            self.RefreshItems(0, len(rows) - 1)
        else:
            self.Refresh()

    def OnGetItemText(self, item: int, column: int) -> str:
        if item < 0 or item >= len(self.rows) or column >= len(self.col_keys):
            return ""
        key = self.col_keys[column]
        if key == "_spacer":
            return ""
        val = self.rows[item].get(key, "")
        return str(val)

    def OnGetItemAttr(self, item: int) -> wx.ItemAttr | None:
        if 0 <= item < len(self.rows) and self.rows[item].get("alert"):
            return self.alert_attr
        return None


class SSDTrayIcon(wx.adv.TaskBarIcon):
    """右下角系統匣圖示"""

    ID_RESTORE = wx.NewIdRef()
    ID_ADMIN = wx.NewIdRef()
    ID_MUTE_30M = wx.NewIdRef()
    ID_CLEAR_ALERT_HISTORY = wx.NewIdRef()
    ID_EXIT = wx.NewIdRef()

    def __init__(self, frame: "ProcessWriteMonitorFrame") -> None:
        super().__init__()
        self.frame = frame
        self.icon_normal = create_status_icon(is_alert=False)
        self.icon_alert = create_status_icon(is_alert=True)
        self.current_alert: bool = False
        self.last_tooltip: str = ""
        self._icon_initialized: bool = False
        self.update_state(is_alert=False, tooltip=f"{APP_TITLE} {__version__} - 正常")

        self.Bind(wx.adv.EVT_TASKBAR_LEFT_DCLICK, self.on_restore)
        self.Bind(wx.EVT_MENU, self.on_restore, id=self.ID_RESTORE)
        self.Bind(wx.EVT_MENU, self.on_admin, id=self.ID_ADMIN)
        self.Bind(wx.EVT_MENU, self.on_mute_30m, id=self.ID_MUTE_30M)
        self.Bind(wx.EVT_MENU, self.on_clear_alert_history, id=self.ID_CLEAR_ALERT_HISTORY)
        self.Bind(wx.EVT_MENU, self.on_exit, id=self.ID_EXIT)

    def update_state(self, is_alert: bool, tooltip: str) -> None:
        if not self._icon_initialized or self.current_alert != is_alert or self.last_tooltip != tooltip:
            icon = self.icon_alert if is_alert else self.icon_normal
            self.SetIcon(icon, tooltip)
            self.current_alert = is_alert
            self.last_tooltip = tooltip
            self._icon_initialized = True

    def CreatePopupMenu(self) -> wx.Menu:
        menu = wx.Menu()
        menu.Append(self.ID_RESTORE, "還原視窗")
        if not is_admin():
            menu.Append(self.ID_ADMIN, "使用系統管理員權限重新啟動")
        menu.AppendSeparator()
        mute_label = "取消暫停累積寫入通知" if self.frame.is_cum_alert_muted() else "暫停累積寫入通知（30 分鐘）"
        menu.Append(self.ID_MUTE_30M, mute_label)
        menu.Append(self.ID_CLEAR_ALERT_HISTORY, "清除累積寫入已通知紀錄")
        menu.AppendSeparator()
        menu.Append(self.ID_EXIT, "結束工具")
        return menu

    def on_restore(self, event: wx.Event) -> None:
        self.frame.restore_from_tray()

    def on_admin(self, event: wx.Event) -> None:
        self.frame.prompt_and_relaunch_admin(force_prompt=False)

    def on_mute_30m(self, event: wx.Event) -> None:
        self.frame.toggle_cum_alert_mute(minutes=30)

    def on_clear_alert_history(self, event: wx.Event) -> None:
        self.frame.reset_cum_alert_history()

    def on_exit(self, event: wx.Event) -> None:
        self.frame.force_close()


class ProcessWriteMonitorFrame(wx.Frame):
    """上下分割視窗：直接監測各一般程序與系統服務的磁碟寫入速率與累積寫入"""

    tray_icon: SSDTrayIcon | None = None

    ID_PROC_END_TASK = wx.NewIdRef()
    ID_PROC_END_TREE = wx.NewIdRef()
    ID_PROC_OPEN_LOCATION = wx.NewIdRef()
    ID_PROC_PROPERTIES = wx.NewIdRef()

    ID_SVC_STOP = wx.NewIdRef()
    ID_SVC_RESTART = wx.NewIdRef()

    SC_MANAGER_CONNECT = 0x0001
    SERVICE_STOP = 0x0020
    SERVICE_START = 0x0010
    SERVICE_CONTROL_STOP = 0x0001

    CRITICAL_SERVICES: set[str] = {
        "eventlog",
        "rpcss",
        "dcomlaunch",
        "lsm",
        "winmgmt",
        "schedule",
    }

    class _SERVICE_STATUS(ctypes.Structure):
        _fields_ = [
            ("dwServiceType", ctypes.c_ulong),
            ("dwCurrentState", ctypes.c_ulong),
            ("dwControlsAccepted", ctypes.c_ulong),
            ("dwWin32ExitCode", ctypes.c_ulong),
            ("dwServiceSpecificExitCode", ctypes.c_ulong),
            ("dwCheckPoint", ctypes.c_ulong),
            ("dwWaitHint", ctypes.c_ulong),
        ]

    BASE_PROC_COLUMNS: list[tuple[str, int, wx.ListColumnFormat, str]] = [
        ("程序名稱", 280, wx.LIST_FORMAT_LEFT, "name"),
        ("父程序", 60, wx.LIST_FORMAT_CENTER, "is_parent_str"),
        ("PID", 60, wx.LIST_FORMAT_RIGHT, "pid"),
        ("PPID", 60, wx.LIST_FORMAT_RIGHT, "ppid"),
        ("使用者名稱", 160, wx.LIST_FORMAT_LEFT, "username"),
        ("CPU", 60, wx.LIST_FORMAT_RIGHT, "cpu_str"),
        ("記憶體", 80, wx.LIST_FORMAT_RIGHT, "mem_str"),
        ("磁碟讀取", 80, wx.LIST_FORMAT_RIGHT, "read_str"),
        ("磁碟寫入", 80, wx.LIST_FORMAT_RIGHT, "write_str"),
        ("累積寫入", 80, wx.LIST_FORMAT_RIGHT, "cum_write_str"),
    ]

    BASE_SVC_COLUMNS: list[tuple[str, int, wx.ListColumnFormat, str]] = [
        ("服務名稱", 180, wx.LIST_FORMAT_LEFT, "svc_name"),
        ("顯示名稱", 260, wx.LIST_FORMAT_LEFT, "display_name"),
        ("啟動類型", 80, wx.LIST_FORMAT_LEFT, "start_type"),
        ("PID", 60, wx.LIST_FORMAT_RIGHT, "pid_str"),
        ("宿主程序", 160, wx.LIST_FORMAT_LEFT, "proc_name"),
        ("CPU", 60, wx.LIST_FORMAT_RIGHT, "cpu_str"),
        ("記憶體", 80, wx.LIST_FORMAT_RIGHT, "mem_str"),
        ("磁碟讀取", 80, wx.LIST_FORMAT_RIGHT, "read_str"),
        ("磁碟寫入", 80, wx.LIST_FORMAT_RIGHT, "write_str"),
        ("累積寫入", 80, wx.LIST_FORMAT_RIGHT, "cum_write_str"),
    ]

    PROC_KEY_SORT_INFO: dict[str, tuple[Any, bool]] = {
        "name": (lambda r: str(r.get("raw_name") or r["name"]).lower(), False),
        "is_parent_str": (lambda r: 1 if r.get("is_parent") else 0, True),
        "pid": (lambda r: r["pid"], True),
        "ppid": (lambda r: r["ppid"], True),
        "username": (lambda r: str(r["username"]).lower(), False),
        "cpu_str": (lambda r: r["cpu"], True),
        "mem_str": (lambda r: r["mem"], True),
        "read_str": (lambda r: r["read_bps"], True),
        "write_str": (lambda r: r["write_bps"], True),
        "cum_write_str": (lambda r: r["cum_write"], True),
    }

    SVC_KEY_SORT_INFO: dict[str, tuple[Any, bool]] = {
        "svc_name": (lambda r: str(r["svc_name"]).lower(), False),
        "display_name": (lambda r: str(r["display_name"]).lower(), False),
        "start_type": (lambda r: str(r["start_type"]).lower(), False),
        "pid_str": (lambda r: r["pid"], True),
        "proc_name": (lambda r: str(r["proc_name"]).lower(), False),
        "cpu_str": (lambda r: r["cpu"], True),
        "mem_str": (lambda r: r["mem"], True),
        "read_str": (lambda r: r["read_bps"], True),
        "write_str": (lambda r: r["write_bps"], True),
        "cum_write_str": (lambda r: r["cum_write"], True),
    }

    def __init__(self) -> None:
        style = wx.DEFAULT_FRAME_STYLE | wx.MINIMIZE_BOX | wx.MAXIMIZE_BOX | wx.RESIZE_BORDER
        super().__init__(
            None, title=f"{APP_TITLE} {__version__}", size=(APP_WINDOW_WIDTH, APP_WINDOW_HEIGHT), style=style
        )

        self.admin_mode: bool = is_admin()
        self.frame_icon_normal = create_status_icon(is_alert=False)
        self.frame_icon_alert = create_status_icon(is_alert=True)
        self.SetIcon(self.frame_icon_normal)

        self.prev_io_map: dict[int, tuple[float, float, float]] = {}
        self.cum_write_map: dict[int, float] = {}
        self.last_active_map: dict[int, float] = {}
        self.proc_cache: dict[int, psutil.Process] = {}
        self.proc_meta_cache: dict[int, tuple[str, int, str]] = {}
        self.open_files_cache: dict[int, tuple[float, str]] = {}
        self._probe_timer: wx.CallLater | None = None
        self._probe_token: int = 0
        self._probe_cancel_event: threading.Event | None = None
        self._probe_thread: threading.Thread | None = None
        self._probe_result_by_pid: dict[int, tuple[float, int, list[tuple[int, str, float]]]] = {}
        self._probe_status_text: str = ""
        self.last_io_poll_map: dict[int, float] = {}
        self.last_write_bps_map: dict[int, float] = {}
        self.last_write_time_map: dict[int, float] = {}
        self._last_known_proc_metrics: dict[int, dict[str, Any]] = {}
        self._cached_services: list[dict[str, Any]] = []
        self._last_svc_scan_mono: float = 0.0
        self._svc_start_type_cache: dict[str, str] = {}
        self._last_ui_sig: tuple[Any, ...] | None = None
        self.latest_proc_rows: list[dict[str, Any]] = []
        self.latest_svc_rows: list[dict[str, Any]] = []
        self.selected_source: str | None = None
        self.selected_pid: int | None = None
        self.selected_svc_name: str | None = None
        self.pinned_proc_pid: int | None = None
        self.pinned_proc_row_idx: int | None = None
        self._context_target_pid: int | None = None
        self._context_target_name: str = ""
        self._context_target_exe_path: str | None = None
        self._context_target_svc_name: str = ""
        self._context_target_svc_display: str = ""
        self._menu_popup_open: bool = False

        self.theme_mode: str = "Catppuccin Latte"
        self.active_theme: str = "catppuccin_latte"
        self.show_cpu: bool = False
        self.show_mem: bool = False

        self.proc_sort_key: str = "cum_write_str"
        self.proc_sort_desc: bool = True
        self.svc_sort_key: str = "cum_write_str"
        self.svc_sort_desc: bool = True

        self.poll_interval_ms: int = 1000
        self.active_hold_seconds: int = 30
        self.is_exiting: bool = False
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.lock = threading.Lock()
        self.last_badge_alert: bool | None = None
        self.tray_icon = None
        self._init_cum_alert_state()

        self._build_ui()
        self.tray_icon = SSDTrayIcon(self)
        self._update_title_and_admin_ui()

        self.Bind(wx.EVT_ICONIZE, self.on_minimize)
        self.Bind(wx.EVT_CLOSE, lambda event: self.force_close())
        self.proc_list.Bind(wx.EVT_LIST_COL_CLICK, self.on_proc_col_click)
        self.proc_list.Bind(wx.EVT_LIST_ITEM_SELECTED, self.on_proc_selected)
        self.proc_list.Bind(wx.EVT_CONTEXT_MENU, self.on_proc_context_menu)
        self.proc_list.Bind(wx.EVT_KILL_FOCUS, self._on_proc_list_kill_focus)
        self.svc_list.Bind(wx.EVT_LIST_COL_CLICK, self.on_svc_col_click)
        self.svc_list.Bind(wx.EVT_LIST_ITEM_SELECTED, self.on_svc_selected)
        self.svc_list.Bind(wx.EVT_CONTEXT_MENU, self.on_svc_context_menu)

        self.Bind(wx.EVT_MENU, self.on_proc_end_task, id=self.ID_PROC_END_TASK)
        self.Bind(wx.EVT_MENU, self.on_proc_end_tree, id=self.ID_PROC_END_TREE)
        self.Bind(wx.EVT_MENU, self.on_proc_open_location, id=self.ID_PROC_OPEN_LOCATION)
        self.Bind(wx.EVT_MENU, self.on_proc_properties, id=self.ID_PROC_PROPERTIES)

        self.Bind(wx.EVT_MENU, self.on_svc_stop, id=self.ID_SVC_STOP)
        self.Bind(wx.EVT_MENU, self.on_svc_restart, id=self.ID_SVC_RESTART)

        self.worker_thread = threading.Thread(target=self._background_poll_loop, daemon=True)
        self.worker_thread.start()

    def _filter_columns(
        self,
        base_cols: list[tuple[str, int, wx.ListColumnFormat, str]],
        show_cpu: bool,
        show_mem: bool,
    ) -> list[tuple[str, int, wx.ListColumnFormat, str]]:
        filtered: list[tuple[str, int, wx.ListColumnFormat, str]] = []
        for col in base_cols:
            key = col[3]
            if key == "cpu_str" and not show_cpu:
                continue
            if key == "mem_str" and not show_mem:
                continue
            filtered.append(col)
        return filtered

    def _get_current_proc_columns(self) -> list[tuple[str, int, wx.ListColumnFormat, str]]:
        return self._filter_columns(self.BASE_PROC_COLUMNS, self.show_cpu, self.show_mem)

    def _get_current_svc_columns(self) -> list[tuple[str, int, wx.ListColumnFormat, str]]:
        return self._filter_columns(self.BASE_SVC_COLUMNS, self.show_cpu, self.show_mem)

    def _build_ui(self) -> None:
        panel = wx.Panel(self)
        main_sizer = wx.BoxSizer(wx.VERTICAL)

        top_box = wx.StaticBoxSizer(wx.VERTICAL, panel, "監測設定與權限控制")
        row1 = wx.BoxSizer(wx.HORIZONTAL)

        row1.Add(wx.StaticText(panel, label="磁碟寫入警告閾值："), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.threshold_input = wx.TextCtrl(
            panel,
            value="5",
            size=(35, -1),
            validator=NumericValidator(allow_decimal=False),
        )
        self.threshold_input.SetMaxLength(3)
        row1.Add(self.threshold_input, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)

        self.unit_choice = wx.Choice(panel, choices=["KB/s", "MB/s"])
        self.unit_choice.SetSelection(1)
        row1.Add(self.unit_choice, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

        row1.Add(wx.StaticText(panel, label="偵測間隔 (ms)："), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.interval_input = wx.TextCtrl(
            panel,
            value="1000",
            size=(50, -1),
            validator=NumericValidator(allow_decimal=False),
        )
        self.interval_input.SetMaxLength(5)
        self.interval_input.Bind(wx.EVT_TEXT, self.on_interval_changed)
        row1.Add(self.interval_input, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

        row1.Add(wx.StaticText(panel, label="活動保留時長 (s)："), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.hold_input = wx.TextCtrl(
            panel,
            value=str(self.active_hold_seconds),
            size=(35, -1),
            validator=NumericValidator(allow_decimal=False),
        )
        self.hold_input.SetMaxLength(3)
        self.hold_input.Bind(wx.EVT_TEXT, self.on_hold_changed)
        row1.Add(self.hold_input, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

        self.cum_alert_cb = wx.CheckBox(panel, label="累積寫入通知")
        self.cum_alert_cb.SetValue(True)
        self.cum_alert_cb.Bind(wx.EVT_CHECKBOX, self.on_cum_alert_toggle)
        row1.Add(self.cum_alert_cb, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)

        self.cum_threshold_input = wx.TextCtrl(
            panel,
            value="100",
            size=(50, -1),
            validator=NumericValidator(allow_decimal=False),
        )
        self.cum_threshold_input.SetMaxLength(3)
        self.cum_threshold_input.Bind(wx.EVT_TEXT, self.on_cum_threshold_changed)
        row1.Add(self.cum_threshold_input, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)

        self.cum_unit_choice = wx.Choice(panel, choices=["MB", "GB"])
        self.cum_unit_choice.SetSelection(0)
        self.cum_unit_choice.Bind(wx.EVT_CHOICE, self.on_cum_threshold_changed)
        row1.Add(self.cum_unit_choice, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

        self.reset_cum_btn = wx.Button(panel, label="重設累積寫入")
        self.reset_cum_btn.Bind(wx.EVT_BUTTON, self.on_reset_cum_write)
        row1.Add(self.reset_cum_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

        self.admin_btn = wx.Button(panel, label="使用系統管理員權限重新啟動")
        self.admin_btn.Bind(wx.EVT_BUTTON, lambda event: self.prompt_and_relaunch_admin(force_prompt=False))
        row1.Add(self.admin_btn, 0, wx.ALIGN_CENTER_VERTICAL)

        row2 = wx.BoxSizer(wx.HORIZONTAL)

        row2.Add(wx.StaticText(panel, label="顯示欄位："), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.cpu_cb = wx.CheckBox(panel, label="CPU")
        self.cpu_cb.SetValue(self.show_cpu)
        self.cpu_cb.Bind(wx.EVT_CHECKBOX, self.on_column_toggle)
        row2.Add(self.cpu_cb, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)

        self.mem_cb = wx.CheckBox(panel, label="記憶體")
        self.mem_cb.SetValue(self.show_mem)
        self.mem_cb.Bind(wx.EVT_CHECKBOX, self.on_column_toggle)
        row2.Add(self.mem_cb, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

        row2.Add(wx.StaticText(panel, label="外觀主題："), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.theme_choice = wx.Choice(panel, choices=THEME_MODES)
        self.theme_choice.SetSelection(0)
        self.theme_choice.Bind(wx.EVT_CHOICE, self.on_theme_changed)
        row2.Add(self.theme_choice, 0, wx.ALIGN_CENTER_VERTICAL)

        top_box.Add(row1, 0, wx.ALL | wx.EXPAND, 8)
        top_box.Add(row2, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 8)
        main_sizer.Add(top_box, 0, wx.ALL | wx.EXPAND, 8)

        status_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.status_info_label = wx.StaticText(panel, label="正在初始化程序寫入監測...")
        font = self.status_info_label.GetFont()
        font.MakeBold()
        self.status_info_label.SetFont(font)
        status_sizer.Add(self.status_info_label, 1, wx.ALIGN_CENTER_VERTICAL)

        self.status_badge = wx.StaticText(panel, label=" 狀態：正常 ")
        self.status_badge.SetBackgroundColour(wx.Colour(22, 163, 74))
        self.status_badge.SetForegroundColour(wx.WHITE)
        self.status_badge.SetFont(font)
        status_sizer.Add(self.status_badge, 0, wx.ALIGN_CENTER_VERTICAL)
        main_sizer.Add(status_sizer, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 8)

        self.splitter = wx.SplitterWindow(panel, style=wx.SP_LIVE_UPDATE | wx.SP_3DSASH)
        self.splitter.SetMinimumPaneSize(125)

        top_pane = wx.Panel(self.splitter)
        top_pane_sizer = wx.BoxSizer(wx.VERTICAL)
        self.proc_header_label = wx.StaticText(
            top_pane,
            label=f"【一般程序 (Processes - 最近 {self.active_hold_seconds} 秒內活動)】",
        )
        self.proc_header_label.SetFont(font)
        top_pane_sizer.Add(self.proc_header_label, 0, wx.BOTTOM, 4)
        self.proc_list = VirtualDataListCtrl(top_pane, self._get_current_proc_columns())
        top_pane_sizer.Add(self.proc_list, 1, wx.EXPAND)
        top_pane.SetSizer(top_pane_sizer)

        bottom_pane = wx.Panel(self.splitter)
        bottom_pane_sizer = wx.BoxSizer(wx.VERTICAL)
        self.svc_header_label = wx.StaticText(
            bottom_pane,
            label=f"【系統服務 (Windows Services - 最近 {self.active_hold_seconds} 秒內活動)】",
        )
        self.svc_header_label.SetFont(font)
        bottom_pane_sizer.Add(self.svc_header_label, 0, wx.TOP | wx.BOTTOM, 4)
        self.svc_list = VirtualDataListCtrl(bottom_pane, self._get_current_svc_columns())
        bottom_pane_sizer.Add(self.svc_list, 1, wx.EXPAND)
        bottom_pane.SetSizer(bottom_pane_sizer)

        self.splitter.SplitHorizontally(top_pane, bottom_pane, sashPosition=SASH_POSITION)
        main_sizer.Add(self.splitter, 1, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 8)

        detail_box = wx.StaticBoxSizer(wx.VERTICAL, panel, "選取項目詳細資訊")
        detail_parent = detail_box.GetStaticBox()
        self.detail_text = wx.TextCtrl(
            detail_parent,
            value="點選上方「一般程序」或下方「系統服務」任一列，即可查看詳細資訊。",
            size=(-1, DETAIL_PANE_HEIGHT),
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_DONTWRAP,
        )
        mono_font = wx.Font(
            9,
            wx.FONTFAMILY_TELETYPE,
            wx.FONTSTYLE_NORMAL,
            wx.FONTWEIGHT_NORMAL,
        )
        if mono_font.IsOk():
            self.detail_text.SetFont(mono_font)
        detail_box.Add(self.detail_text, 1, wx.ALL | wx.EXPAND, 6)
        main_sizer.Add(detail_box, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 8)

        self._root_panel = panel
        self._top_box = top_box
        self._top_pane = top_pane
        self._bottom_pane = bottom_pane
        self._detail_box = detail_box

        panel.SetSizer(main_sizer)
        self._apply_theme(force=True)

    def _set_pinned_proc(self, pid: int | None, row_idx: int | None = None) -> None:
        """設定目前因左/右鍵點選而固定位置與保留的一般程序 PID"""
        resolved_idx: int | None = None
        if pid is not None:
            if row_idx is not None and 0 <= row_idx < len(self.proc_list.rows):
                if self.proc_list.rows[row_idx].get("pid") == pid:
                    resolved_idx = row_idx
            if resolved_idx is None:
                found_idx = next((i for i, r in enumerate(self.proc_list.rows) if r.get("pid") == pid), -1)
                if found_idx >= 0:
                    resolved_idx = found_idx
        with self.lock:
            changed = (self.pinned_proc_pid != pid) or (self.pinned_proc_row_idx != resolved_idx)
            self.pinned_proc_pid = pid
            self.pinned_proc_row_idx = resolved_idx
        if changed:
            self.wake_event.set()

    def _clear_pinned_proc_if_unfocused(self) -> None:
        """確認 proc_list 真的失去焦點後才解除固定與保留"""
        if self.is_exiting or self._menu_popup_open:
            return
        focus_win = wx.Window.FindFocus()
        if focus_win is self.proc_list:
            return
        if focus_win is not None and wx.GetTopLevelParent(focus_win) is self and self.proc_list.IsDescendant(focus_win):
            return

        with self.lock:
            had_pin = (self.pinned_proc_pid is not None) or (self.pinned_proc_row_idx is not None)
            self.pinned_proc_pid = None
            self.pinned_proc_row_idx = None
        if had_pin:
            self.wake_event.set()

    def _on_proc_list_kill_focus(self, event: wx.FocusEvent) -> None:
        """proc_list 失去焦點時，延後確認是否真的離開清單焦點"""
        wx.CallAfter(self._clear_pinned_proc_if_unfocused)
        event.Skip()

    def _build_proc_context_menu(self, pid: int, has_exe: bool) -> wx.Menu:
        menu = wx.Menu()
        menu.Append(self.ID_PROC_END_TASK, "結束程序")
        menu.Append(self.ID_PROC_END_TREE, "結束程序樹")
        menu.AppendSeparator()
        open_loc_item = menu.Append(self.ID_PROC_OPEN_LOCATION, "開啟檔案位置")
        props_item = menu.Append(self.ID_PROC_PROPERTIES, "內容")
        open_loc_item.Enable(has_exe)
        props_item.Enable(has_exe)
        return menu

    def _build_svc_context_menu(self) -> wx.Menu:
        menu = wx.Menu()
        menu.Append(self.ID_SVC_STOP, "停止服務")
        menu.Append(self.ID_SVC_RESTART, "重新啟動服務")
        return menu

    def _popup_proc_context_menu_for_row(self, row_idx: int, screen_pos: wx.Point | None = None) -> None:
        if self._menu_popup_open:
            return
        if row_idx < 0 or row_idx >= len(self.proc_list.rows):
            return

        self.proc_list.Select(row_idx)
        self.proc_list.Focus(row_idx)

        row = self.proc_list.rows[row_idx]
        pid_val = row.get("pid")
        if not isinstance(pid_val, int):
            return

        self.handle_proc_selected(pid_val, row_idx=row_idx)
        self._context_target_pid = pid_val
        self._context_target_name = str(row.get("name", f"PID {pid_val}"))

        exe_path = self._get_existing_exe_path(pid_val)
        self._context_target_exe_path = exe_path
        menu = self._build_proc_context_menu(pid_val, has_exe=bool(exe_path))

        self._menu_popup_open = True
        try:
            if screen_pos is not None:
                client_pos = self.proc_list.ScreenToClient(screen_pos)
                self.proc_list.PopupMenu(menu, client_pos)
            else:
                self.proc_list.PopupMenu(menu)
        finally:
            menu.Destroy()
            self._menu_popup_open = False
            self.proc_list.Refresh()
            self.proc_list.Update()
            wx.YieldIfNeeded()
            if not self.is_exiting and self.IsShownOnScreen():
                self.proc_list.SetFocus()

    def _popup_svc_context_menu_for_row(self, row_idx: int, screen_pos: wx.Point | None = None) -> None:
        if self._menu_popup_open:
            return
        if row_idx < 0 or row_idx >= len(self.svc_list.rows):
            return

        self.svc_list.Select(row_idx)
        self.svc_list.Focus(row_idx)

        row = self.svc_list.rows[row_idx]
        svc_name = str(row.get("svc_name", "")).strip()
        if not svc_name:
            return
        display_name = str(row.get("display_name", "")).strip() or svc_name

        self.selected_source = "svc"
        self.selected_svc_name = svc_name
        self.selected_pid = int(row.get("pid", 0))
        self._set_pinned_proc(None)
        self._refresh_detail_panel()

        self._context_target_svc_name = svc_name
        self._context_target_svc_display = display_name

        menu = self._build_svc_context_menu()

        self._menu_popup_open = True
        try:
            if screen_pos is not None:
                client_pos = self.svc_list.ScreenToClient(screen_pos)
                self.svc_list.PopupMenu(menu, client_pos)
            else:
                self.svc_list.PopupMenu(menu)
        finally:
            menu.Destroy()
            self._menu_popup_open = False
            self.svc_list.Refresh()
            self.svc_list.Update()
            wx.YieldIfNeeded()

    def on_proc_context_menu(self, event: wx.ContextMenuEvent) -> None:
        if self._menu_popup_open:
            return
        pos = event.GetPosition()
        if pos == wx.DefaultPosition:
            sel_idx = self.proc_list.GetFirstSelected()
            if sel_idx >= 0:
                self._popup_proc_context_menu_for_row(sel_idx)
            return
        client_pos = self.proc_list.ScreenToClient(pos)
        hit_idx, _ = self.proc_list.HitTest(client_pos)
        if hit_idx >= 0:
            self._popup_proc_context_menu_for_row(hit_idx, screen_pos=pos)

    def on_svc_context_menu(self, event: wx.ContextMenuEvent) -> None:
        if self._menu_popup_open:
            return
        pos = event.GetPosition()
        if pos == wx.DefaultPosition:
            sel_idx = self.svc_list.GetFirstSelected()
            if sel_idx >= 0:
                self._popup_svc_context_menu_for_row(sel_idx)
            return
        client_pos = self.svc_list.ScreenToClient(pos)
        hit_idx, _ = self.svc_list.HitTest(client_pos)
        if hit_idx >= 0:
            self._popup_svc_context_menu_for_row(hit_idx, screen_pos=pos)

    def _get_existing_exe_path(self, pid: int) -> str | None:
        exe = self._get_exe_path_label(pid)
        if exe and not exe.startswith("無法取得") and os.path.isfile(exe):
            return exe
        return None

    def _get_target_proc_info(self) -> tuple[int, str] | None:
        pid = self._context_target_pid if self._context_target_pid is not None else self.selected_pid
        if pid is None:
            return None
        name = self._context_target_name
        if not name:
            row = next((r for r in self.latest_proc_rows if r.get("pid") == pid), None)
            name = str(row.get("name", f"PID {pid}")) if row else f"PID {pid}"
        return pid, name

    def _get_target_svc_info(self) -> tuple[str, str] | None:
        svc_name = self._context_target_svc_name or (self.selected_svc_name or "")
        if not svc_name:
            return None
        display_name = self._context_target_svc_display
        if not display_name:
            row = next((r for r in self.latest_svc_rows if r.get("svc_name") == svc_name), None)
            display_name = str(row.get("display_name", "")).strip() if row else ""
        return svc_name, (display_name or svc_name)

    def _dispatch_target_action(self, target_getter, runner) -> None:
        target = target_getter()
        if target is not None:
            wx.CallAfter(runner, target[0], target[1])

    def on_proc_end_task(self, event: wx.CommandEvent) -> None:
        self._dispatch_target_action(self._get_target_proc_info, self._run_proc_end_task)

    def on_proc_end_tree(self, event: wx.CommandEvent) -> None:
        self._dispatch_target_action(self._get_target_proc_info, self._run_proc_end_tree)

    def on_proc_open_location(self, event: wx.CommandEvent) -> None:
        self._dispatch_target_action(self._get_target_proc_info, self._run_proc_open_location)

    def on_proc_properties(self, event: wx.CommandEvent) -> None:
        self._dispatch_target_action(self._get_target_proc_info, self._run_proc_properties)

    def on_svc_stop(self, event: wx.CommandEvent) -> None:
        self._dispatch_target_action(self._get_target_svc_info, self._run_svc_stop)

    def on_svc_restart(self, event: wx.CommandEvent) -> None:
        self._dispatch_target_action(self._get_target_svc_info, self._run_svc_restart)

    def _trigger_immediate_svc_refresh(self) -> None:
        with self.lock:
            self._last_svc_scan_mono = 0.0
        self.wake_event.set()

    def _wait_for_service_status(self, svc_name: str, target_statuses: set[str], timeout: float = 5.0) -> None:
        """輪詢等待 Windows 服務進入目標狀態"""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                status = psutil.win_service_get(svc_name).status()
                if status in target_statuses:
                    return
            except psutil.NoSuchProcess:
                return
            except Exception:
                return
            time.sleep(0.2)

    def _confirm_service_action(self, svc_name: str, display_name: str, action_label: str) -> bool:
        """執行停止或重新啟動服務前的 UAC 權限檢查、防呆確認與關鍵服務警告"""
        label = f"{display_name} ({svc_name})" if display_name != svc_name else svc_name
        if not self.admin_mode:
            dlg = wx.MessageDialog(
                self,
                f"目前為「一般權限」，{action_label}服務「{label}」通常需要系統管理員 (UAC) 權限。\n\n"
                "是否立即以系統管理員權限重新啟動？",
                "需要系統管理員權限 (UAC)",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
            )
            ans = dlg.ShowModal()
            dlg.Destroy()
            if ans == wx.ID_YES:
                self.prompt_and_relaunch_admin(force_prompt=False)
            return False

        is_critical = svc_name.lower() in self.CRITICAL_SERVICES
        warning_prefix = (
            "【高風險警告】此服務屬於系統核心或關鍵元件，停止或重新啟動可能導致系統異常或相依服務中斷！\n\n"
            if is_critical
            else ""
        )
        icon_flag = wx.ICON_WARNING if is_critical else wx.ICON_QUESTION
        dlg = wx.MessageDialog(
            self,
            f"{warning_prefix}確定要「{action_label}」服務：\n{label} 嗎？",
            f"確認{action_label}服務",
            wx.YES_NO | wx.NO_DEFAULT | icon_flag,
        )
        ans = dlg.ShowModal()
        dlg.Destroy()
        return ans == wx.ID_YES

    @classmethod
    def _scm_control_service(cls, svc_name: str, action: str) -> tuple[bool, str]:
        """透過 advapi32.dll 直接向 Windows SCM 發送停止或啟動服務指令"""
        advapi32 = ctypes.windll.advapi32
        kernel32 = ctypes.windll.kernel32

        advapi32.OpenSCManagerW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong]
        advapi32.OpenSCManagerW.restype = ctypes.c_void_p
        advapi32.OpenServiceW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_ulong]
        advapi32.OpenServiceW.restype = ctypes.c_void_p
        advapi32.ControlService.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(cls._SERVICE_STATUS)]
        advapi32.ControlService.restype = ctypes.c_int
        advapi32.StartServiceW.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
        advapi32.StartServiceW.restype = ctypes.c_int
        advapi32.CloseServiceHandle.argtypes = [ctypes.c_void_p]
        advapi32.CloseServiceHandle.restype = ctypes.c_int

        desired_access = cls.SERVICE_STOP if action == "stop" else cls.SERVICE_START
        scm_handle = advapi32.OpenSCManagerW(None, None, cls.SC_MANAGER_CONNECT)
        if not scm_handle:
            err = kernel32.GetLastError()
            return False, f"開啟服務管理員失敗（Win32 錯誤碼：{err}）"

        svc_handle = None
        try:
            svc_handle = advapi32.OpenServiceW(scm_handle, svc_name, desired_access)
            if not svc_handle:
                err = kernel32.GetLastError()
                return False, f"開啟服務控制代碼失敗（Win32 錯誤碼：{err}）"

            if action == "stop":
                status = cls._SERVICE_STATUS()
                ok = advapi32.ControlService(svc_handle, cls.SERVICE_CONTROL_STOP, ctypes.byref(status))
                if not ok:
                    err = kernel32.GetLastError()
                    return False, f"發送停止指令失敗（Win32 錯誤碼：{err}）"
                return True, ""

            if action == "start":
                ok = advapi32.StartServiceW(svc_handle, 0, None)
                if not ok:
                    err = kernel32.GetLastError()
                    return False, f"發送啟動指令失敗（Win32 錯誤碼：{err}）"
                return True, ""

            return False, f"不支援的操作：{action}"
        finally:
            if svc_handle:
                advapi32.CloseServiceHandle(svc_handle)
            if scm_handle:
                advapi32.CloseServiceHandle(scm_handle)

    def _run_svc_stop(self, svc_name: str, display_name: str) -> None:
        if not self._confirm_service_action(svc_name, display_name, "停止"):
            return
        label = f"{display_name} ({svc_name})" if display_name != svc_name else svc_name
        ok, err_msg = self._scm_control_service(svc_name, "stop")
        if ok:
            self._wait_for_service_status(svc_name, {"stopped"}, timeout=5.0)
            self._trigger_immediate_svc_refresh()
            return
        wx.MessageBox(f"停止服務 {label} 失敗：\n{err_msg}", "停止服務失敗", wx.OK | wx.ICON_WARNING, self)

    def _run_svc_restart(self, svc_name: str, display_name: str) -> None:
        if not self._confirm_service_action(svc_name, display_name, "重新啟動"):
            return
        label = f"{display_name} ({svc_name})" if display_name != svc_name else svc_name
        current_status = ""
        try:
            current_status = psutil.win_service_get(svc_name).status()
        except Exception:
            current_status = ""

        if current_status != "stopped":
            stop_ok, stop_err = self._scm_control_service(svc_name, "stop")
            if stop_ok:
                self._wait_for_service_status(svc_name, {"stopped"}, timeout=5.0)
            else:
                try:
                    latest_status = psutil.win_service_get(svc_name).status()
                except Exception:
                    latest_status = ""
                if latest_status != "stopped":
                    wx.MessageBox(
                        f"重新啟動服務 {label} 失敗（停止階段錯誤）：\n{stop_err}",
                        "錯誤",
                        wx.OK | wx.ICON_ERROR,
                        self,
                    )
                    return

        start_ok, start_err = self._scm_control_service(svc_name, "start")
        if start_ok:
            self._wait_for_service_status(svc_name, {"running"}, timeout=5.0)
            self._trigger_immediate_svc_refresh()
        else:
            wx.MessageBox(
                f"重新啟動服務 {label} 失敗（啟動階段錯誤）：\n{start_err}",
                "錯誤",
                wx.OK | wx.ICON_ERROR,
                self,
            )

    def _run_proc_end_task(self, pid: int, name: str) -> None:
        try:
            proc = psutil.Process(pid)
            try:
                children = proc.children(recursive=True)
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                children = []
            if children:
                dlg = wx.MessageDialog(
                    self,
                    f"程序 {name} (PID: {pid}) 目前底下有 {len(children)} 個子程序。\n\n"
                    "「結束程序」只會終止此程序本身，子程序不會一併結束。\n"
                    "若要連同子程序一起關閉，請取消並改選「結束程序樹」。\n\n"
                    "確定要只結束此程序嗎？",
                    "確認結束父程序",
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
                )
                ans = dlg.ShowModal()
                dlg.Destroy()
                if ans != wx.ID_YES:
                    return
            proc.terminate()
            try:
                proc.wait(timeout=1.5)
            except psutil.TimeoutExpired:
                pass
            self.wake_event.set()
        except psutil.NoSuchProcess:
            wx.MessageBox(f"程序 {name} (PID: {pid}) 已經結束。", "結束程序", wx.OK | wx.ICON_INFORMATION, self)
        except psutil.AccessDenied:
            wx.MessageBox(
                f"權限不足，無法結束程序 {name} (PID: {pid})。\n若為系統或受保護程序，請改以系統管理員權限執行。",
                "權限不足",
                wx.OK | wx.ICON_WARNING,
                self,
            )
        except Exception as exc:
            wx.MessageBox(f"結束程序 {name} (PID: {pid}) 失敗：{exc}", "錯誤", wx.OK | wx.ICON_ERROR, self)

    def _run_proc_end_tree(self, pid: int, name: str) -> None:
        try:
            root_proc = psutil.Process(pid)
        except psutil.NoSuchProcess:
            wx.MessageBox(f"程序 {name} (PID: {pid}) 已經結束。", "結束程序樹", wx.OK | wx.ICON_INFORMATION, self)
            return
        except psutil.AccessDenied:
            wx.MessageBox(
                f"權限不足，無法存取程序樹 {name} (PID: {pid})。",
                "權限不足",
                wx.OK | wx.ICON_WARNING,
                self,
            )
            return

        terminated_count = 0
        denied_pids: list[int] = []
        errors: list[str] = []

        try:
            children = root_proc.children(recursive=True)
        except Exception:
            children = []

        for child in reversed(children):
            try:
                child.terminate()
                terminated_count += 1
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied:
                denied_pids.append(child.pid)
            except Exception as exc:
                errors.append(f"PID {child.pid}: {exc}")

        try:
            root_proc.terminate()
            terminated_count += 1
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied:
            denied_pids.append(root_proc.pid)
        except Exception as exc:
            errors.append(f"PID {root_proc.pid}: {exc}")

        self.wake_event.set()

        if denied_pids or errors:
            msg_lines = [f"已嘗試終止 {terminated_count} 個程序。"]
            if denied_pids:
                msg_lines.append(f"權限不足無法結束的 PID：{', '.join(str(p) for p in denied_pids)}")
            if errors:
                msg_lines.extend(errors[:5])
            wx.MessageBox("\n".join(msg_lines), "結束程序樹", wx.OK | wx.ICON_WARNING, self)

    def _run_proc_open_location(self, pid: int, name: str) -> None:
        exe_path = self._context_target_exe_path or self._get_existing_exe_path(pid)
        if not exe_path or not os.path.isfile(exe_path):
            wx.MessageBox(
                f"無法取得程序 {name} (PID: {pid}) 的有效檔案路徑。", "開啟檔案位置", wx.OK | wx.ICON_INFORMATION, self
            )
            return
        if not open_file_location_in_explorer(exe_path):
            wx.MessageBox(f"無法開啟檔案位置：\n{exe_path}", "錯誤", wx.OK | wx.ICON_ERROR, self)

    def _run_proc_properties(self, pid: int, name: str) -> None:
        exe_path = self._context_target_exe_path or self._get_existing_exe_path(pid)
        if not exe_path or not os.path.isfile(exe_path):
            wx.MessageBox(
                f"無法取得程序 {name} (PID: {pid}) 的有效檔案路徑。", "內容", wx.OK | wx.ICON_INFORMATION, self
            )
            return
        hwnd = int(self.GetHandle()) if self.GetHandle() else None
        if not show_file_properties_dialog(exe_path, hwnd=hwnd):
            wx.MessageBox(f"無法開啟檔案內容視窗：\n{exe_path}", "錯誤", wx.OK | wx.ICON_ERROR, self)

    def on_column_toggle(self, event: wx.Event) -> None:
        show_cpu = bool(self.cpu_cb.GetValue())
        show_mem = bool(self.mem_cb.GetValue())
        with self.lock:
            self.show_cpu = show_cpu
            self.show_mem = show_mem
            if not show_cpu and self.proc_sort_key == "cpu_str":
                self.proc_sort_key = "cum_write_str"
                self.proc_sort_desc = True
            if not show_mem and self.proc_sort_key == "mem_str":
                self.proc_sort_key = "cum_write_str"
                self.proc_sort_desc = True
            if not show_cpu and self.svc_sort_key == "cpu_str":
                self.svc_sort_key = "cum_write_str"
                self.svc_sort_desc = True
            if not show_mem and self.svc_sort_key == "mem_str":
                self.svc_sort_key = "cum_write_str"
                self.svc_sort_desc = True

            proc_cols = self._get_current_proc_columns()
            svc_cols = self._get_current_svc_columns()
            proc_rows = [dict(r) for r in self.latest_proc_rows]
            svc_rows = list(self.svc_list.rows)
            p_key, p_desc = self.proc_sort_key, self.proc_sort_desc
            s_key, s_desc = self.svc_sort_key, self.svc_sort_desc

        self.proc_list.set_columns(proc_cols)
        if proc_rows:
            sorted_proc = self._sort_process_rows(proc_rows, p_key, p_desc)
            self.proc_list.set_rows(sorted_proc)
            self._sync_proc_selection(sorted_proc)

        self.svc_list.set_columns(svc_cols)
        if svc_rows:
            svc_rows.sort(key=self._get_svc_sort_key(s_key), reverse=s_desc)
            self.svc_list.set_rows(svc_rows)
            self._sync_svc_selection(svc_rows)

        self.wake_event.set()

    def on_reset_cum_write(self, event: wx.Event) -> None:
        with self.lock:
            for pid in list(self.cum_write_map.keys()):
                self.cum_write_map[pid] = 0.0
            self._cum_alert_history.clear()
        self.wake_event.set()

    def _update_title_and_admin_ui(self) -> None:
        role_text = "系統管理員" if self.admin_mode else "一般權限"
        self.SetTitle(f"{APP_TITLE} {__version__} [{role_text}]")
        if self.admin_mode:
            self.admin_btn.SetLabel("目前已是系統管理員權限")
            self.admin_btn.Enable(False)
        else:
            self.admin_btn.SetLabel("使用系統管理員權限重新啟動")
            self.admin_btn.Enable(True)

    def prompt_and_relaunch_admin(self, force_prompt: bool = False) -> None:
        if self.admin_mode:
            wx.MessageBox("目前已經以系統管理員權限執行。", "權限狀態", wx.OK | wx.ICON_INFORMATION, self)
            return

        if force_prompt:
            dlg = wx.MessageDialog(
                self,
                "部分系統服務與受保護程序需要系統管理員 (UAC) 權限才能完整讀取 I/O 與開啟檔案。\n\n"
                "是否立即以系統管理員權限重新啟動？",
                "需要系統管理員權限 (UAC)",
                wx.YES_NO | wx.ICON_WARNING,
            )
            ans = dlg.ShowModal()
            dlg.Destroy()
            if ans != wx.ID_YES:
                return

        if relaunch_as_admin():
            self.force_close()
        else:
            wx.MessageBox(
                "無法自動以系統管理員權限重新啟動，請對工具按右鍵選擇「以系統管理員身分執行」。",
                "重新啟動失敗",
                wx.OK | wx.ICON_ERROR,
                self,
            )

    def on_interval_changed(self, event: wx.Event) -> None:
        raw = self.interval_input.GetValue().strip()
        if not raw:
            return
        try:
            val = int(raw)
            val = max(100, min(99999, val))
            with self.lock:
                self.poll_interval_ms = val
            self.wake_event.set()
        except ValueError:
            pass

    def _resolve_theme_name(self) -> str:
        if self.theme_mode == "Catppuccin Latte":
            return "catppuccin_latte"
        if self.theme_mode == "Catppuccin Frappe":
            return "catppuccin_frappe"
        if self.theme_mode == "Catppuccin Macchiato":
            return "catppuccin_macchiato"
        if self.theme_mode == "Catppuccin Mocha":
            return "catppuccin_mocha"
        if self.theme_mode == "Modern Light":
            return "modern_light"
        if self.theme_mode == "Modern Dark":
            return "modern_dark"
        if self.theme_mode == "Nord Snow Storm":
            return "nord_snow_storm"
        if self.theme_mode == "Nord Polar Night":
            return "nord_polar_night"
        if self.theme_mode == "Rose Pine Dawn":
            return "rose_pine_dawn"
        if self.theme_mode == "Rose Pine Moon":
            return "rose_pine_moon"
        if self.theme_mode == "Solarized Light":
            return "solarized_light"
        if self.theme_mode == "Solarized Dark":
            return "solarized_dark"
        return "catppuccin_latte"

    def on_theme_changed(self, event: wx.Event) -> None:
        sel = self.theme_choice.GetStringSelection()
        if sel in THEME_MODES:
            self.theme_mode = sel
            self._apply_theme(force=True)

    def _apply_theme(self, force: bool = False) -> None:
        resolved = self._resolve_theme_name()
        if not force and resolved == self.active_theme:
            return
        self.active_theme = resolved
        palette = THEME_PALETTES.get(resolved, THEME_PALETTES["catppuccin_latte"])

        win_bg = wx.Colour(*palette["window_bg"])
        panel_bg = wx.Colour(*palette["panel_bg"])
        text_fg = wx.Colour(*palette["text_fg"])
        input_bg = wx.Colour(*palette["input_bg"])
        input_fg = wx.Colour(*palette["input_fg"])

        self.SetBackgroundColour(win_bg)
        self.SetForegroundColour(text_fg)
        self._root_panel.SetBackgroundColour(win_bg)
        self._root_panel.SetForegroundColour(text_fg)

        self._top_box.GetStaticBox().SetBackgroundColour(win_bg)
        self._top_box.GetStaticBox().SetForegroundColour(text_fg)
        self._detail_box.GetStaticBox().SetBackgroundColour(win_bg)
        self._detail_box.GetStaticBox().SetForegroundColour(text_fg)

        self._top_pane.SetBackgroundColour(panel_bg)
        self._top_pane.SetForegroundColour(text_fg)
        self._bottom_pane.SetBackgroundColour(panel_bg)
        self._bottom_pane.SetForegroundColour(text_fg)
        self.splitter.SetBackgroundColour(win_bg)

        for lbl in (
            self.status_info_label,
            self.proc_header_label,
            self.svc_header_label,
        ):
            lbl.SetForegroundColour(text_fg)

        for child in self._root_panel.GetChildren():
            if isinstance(child, wx.StaticText) and child is not self.status_badge:
                child.SetForegroundColour(text_fg)
            elif isinstance(child, wx.CheckBox):
                child.SetForegroundColour(text_fg)

        for ctrl in (
            self.threshold_input,
            self.interval_input,
            self.hold_input,
        ):
            ctrl.SetBackgroundColour(input_bg)
            ctrl.SetForegroundColour(input_fg)

        for choice_ctrl in (self.unit_choice, self.theme_choice, self.cum_unit_choice):
            choice_ctrl.SetBackgroundColour(input_bg)
            choice_ctrl.SetForegroundColour(input_fg)
        self.cum_threshold_input.SetBackgroundColour(input_bg)
        self.cum_threshold_input.SetForegroundColour(input_fg)

        detail_bg = wx.Colour(*palette["detail_bg"])
        detail_fg = wx.Colour(*palette["detail_fg"])
        self.detail_text.SetBackgroundColour(detail_bg)
        self.detail_text.SetForegroundColour(detail_fg)

        self.proc_list.apply_theme(palette)
        self.svc_list.apply_theme(palette)

        is_alert = bool(self.last_badge_alert)
        if is_alert:
            self.status_badge.SetBackgroundColour(wx.Colour(*palette["warn_bg"]))
            self.status_badge.SetForegroundColour(wx.Colour(*palette["warn_fg"]))
        else:
            self.status_badge.SetBackgroundColour(wx.Colour(*palette["ok_bg"]))
            self.status_badge.SetForegroundColour(wx.Colour(*palette["ok_fg"]))

        try:
            hwnd = int(self.GetHandle()) if self.GetHandle() else None
        except Exception:
            hwnd = None
        apply_windows_titlebar_theme(hwnd, bool(palette["dark_titlebar"]))

        self._root_panel.Refresh()
        self.Refresh()

    def on_hold_changed(self, event: wx.Event) -> None:
        raw = self.hold_input.GetValue().strip()
        if not raw:
            return
        try:
            val = int(raw)
            val = max(1, min(999, val))
            with self.lock:
                self.active_hold_seconds = val
            self.wake_event.set()
        except ValueError:
            pass

    def _get_threshold_bytes_per_sec(self) -> float:
        try:
            val = float(self.threshold_input.GetValue().strip())
            if val <= 0:
                return float("inf")
        except ValueError:
            return float("inf")

        unit = self.unit_choice.GetStringSelection()
        multiplier = {
            "KB/s": 1024.0,
            "MB/s": 1024.0**2,
        }.get(unit, 1024.0**2)
        return val * multiplier

    def on_proc_col_click(self, event: wx.ListEvent) -> None:
        col = event.GetColumn()
        with self.lock:
            cols = self._get_current_proc_columns()
            if col < 0 or col >= len(cols):
                return
            col_key = cols[col][3]
            if col_key == "_spacer" or col_key not in self.PROC_KEY_SORT_INFO:
                return
            if col_key == self.proc_sort_key:
                self.proc_sort_desc = not self.proc_sort_desc
            else:
                self.proc_sort_key = col_key
                self.proc_sort_desc = self.PROC_KEY_SORT_INFO[col_key][1]
            rows = list(self.proc_list.rows)
            sort_key = self.proc_sort_key
            sort_desc = self.proc_sort_desc

        if rows:
            with self.lock:
                pin_pid = self.pinned_proc_pid
                pin_idx = self.pinned_proc_row_idx
            sorted_rows = self._sort_process_rows(
                rows,
                sort_key,
                sort_desc,
                pinned_pid=pin_pid,
                pinned_row_idx=pin_idx,
            )
            if pin_pid is not None:
                actual_idx = next((i for i, r in enumerate(sorted_rows) if r.get("pid") == pin_pid), -1)
                with self.lock:
                    if self.pinned_proc_pid == pin_pid and actual_idx >= 0:
                        self.pinned_proc_row_idx = actual_idx
            self.proc_list.set_rows(sorted_rows)
            self._sync_proc_selection(sorted_rows)

    def on_svc_col_click(self, event: wx.ListEvent) -> None:
        col = event.GetColumn()
        with self.lock:
            cols = self._get_current_svc_columns()
            if col < 0 or col >= len(cols):
                return
            col_key = cols[col][3]
            if col_key == "_spacer" or col_key not in self.SVC_KEY_SORT_INFO:
                return
            if col_key == self.svc_sort_key:
                self.svc_sort_desc = not self.svc_sort_desc
            else:
                self.svc_sort_key = col_key
                self.svc_sort_desc = self.SVC_KEY_SORT_INFO[col_key][1]
            rows = list(self.svc_list.rows)
            sort_key = self.svc_sort_key
            sort_desc = self.svc_sort_desc

        if rows:
            rows.sort(key=self._get_svc_sort_key(sort_key), reverse=sort_desc)
            self.svc_list.set_rows(rows)
            self._sync_svc_selection(rows)

    @classmethod
    def _sort_process_rows(
        cls,
        proc_rows: list[dict[str, Any]],
        sort_key: str,
        sort_desc: bool,
        pinned_pid: int | None = None,
        pinned_row_idx: int | None = None,
    ) -> list[dict[str, Any]]:
        """依指定欄位對一般程序清單進行排序；若有固定目標程序，則盡量維持其原列位不隨數值跳動"""
        sort_info = cls.PROC_KEY_SORT_INFO.get(sort_key)
        sort_fn = sort_info[0] if sort_info is not None else cls.PROC_KEY_SORT_INFO["cum_write_str"][0]
        sorted_rows = sorted(proc_rows, key=sort_fn, reverse=sort_desc)
        if pinned_pid is None or not sorted_rows:
            return sorted_rows

        cur_idx = next((i for i, r in enumerate(sorted_rows) if r.get("pid") == pinned_pid), -1)
        if cur_idx < 0:
            return sorted_rows

        pinned_row = sorted_rows.pop(cur_idx)
        target_idx = pinned_row_idx if pinned_row_idx is not None else cur_idx
        target_idx = max(0, min(target_idx, len(sorted_rows)))
        sorted_rows.insert(target_idx, pinned_row)
        return sorted_rows

    @classmethod
    def _get_svc_sort_key(cls, col_key: str):
        info = cls.SVC_KEY_SORT_INFO.get(col_key)
        if info is not None:
            return info[0]
        return cls.SVC_KEY_SORT_INFO["cum_write_str"][0]

    SC_MANAGER_ENUMERATE_SERVICE = 0x0004
    SERVICE_WIN32 = 0x0030
    SERVICE_ACTIVE = 0x0001
    SC_ENUM_PROCESS_INFO = 0

    class _ENUM_SERVICE_STATUS_PROCESS(ctypes.Structure):
        _fields_ = [
            ("lpServiceName", ctypes.c_wchar_p),
            ("lpDisplayName", ctypes.c_wchar_p),
            ("dwServiceType", ctypes.c_ulong),
            ("dwCurrentState", ctypes.c_ulong),
            ("dwControlsAccepted", ctypes.c_ulong),
            ("dwWin32ExitCode", ctypes.c_ulong),
            ("dwServiceSpecificExitCode", ctypes.c_ulong),
            ("dwCheckPoint", ctypes.c_ulong),
            ("dwWaitHint", ctypes.c_ulong),
            ("dwProcessId", ctypes.c_ulong),
            ("dwServiceFlags", ctypes.c_ulong),
        ]

    def _query_service_start_type(self, svc_name: str) -> str:
        """查詢並快取單一服務的啟動類型，避免重複查詢"""
        if not svc_name:
            return ""
        key = svc_name.lower()
        with self.lock:
            if key in self._svc_start_type_cache:
                return self._svc_start_type_cache[key]
        try:
            val = str(psutil.win_service_get(svc_name).start_type() or "")
        except Exception:
            val = ""
        if val:
            with self.lock:
                self._svc_start_type_cache[key] = val
        return val

    def _enum_active_services_win32(self) -> list[dict[str, Any]] | None:
        """透過 Win32 EnumServicesStatusExW 單次列舉所有執行中（PID > 0）服務"""
        if sys.platform != "win32":
            return None
        try:
            advapi32 = ctypes.windll.advapi32
            advapi32.OpenSCManagerW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong]
            advapi32.OpenSCManagerW.restype = ctypes.c_void_p
            advapi32.EnumServicesStatusExW.argtypes = [
                ctypes.c_void_p,
                ctypes.c_ulong,
                ctypes.c_ulong,
                ctypes.c_ulong,
                ctypes.c_void_p,
                ctypes.c_ulong,
                ctypes.POINTER(ctypes.c_ulong),
                ctypes.POINTER(ctypes.c_ulong),
                ctypes.POINTER(ctypes.c_ulong),
                ctypes.c_wchar_p,
            ]
            advapi32.EnumServicesStatusExW.restype = ctypes.c_int
            advapi32.CloseServiceHandle.argtypes = [ctypes.c_void_p]
            advapi32.CloseServiceHandle.restype = ctypes.c_int

            scm = advapi32.OpenSCManagerW(None, None, self.SC_MANAGER_ENUMERATE_SERVICE)
            if not scm:
                return None

            try:
                bytes_needed = ctypes.c_ulong(0)
                services_returned = ctypes.c_ulong(0)
                resume_handle = ctypes.c_ulong(0)

                advapi32.EnumServicesStatusExW(
                    scm,
                    self.SC_ENUM_PROCESS_INFO,
                    self.SERVICE_WIN32,
                    self.SERVICE_ACTIVE,
                    None,
                    0,
                    ctypes.byref(bytes_needed),
                    ctypes.byref(services_returned),
                    ctypes.byref(resume_handle),
                    None,
                )
                if bytes_needed.value == 0:
                    return []

                buf = ctypes.create_string_buffer(bytes_needed.value)
                resume_handle.value = 0
                ok = advapi32.EnumServicesStatusExW(
                    scm,
                    self.SC_ENUM_PROCESS_INFO,
                    self.SERVICE_WIN32,
                    self.SERVICE_ACTIVE,
                    buf,
                    bytes_needed.value,
                    ctypes.byref(bytes_needed),
                    ctypes.byref(services_returned),
                    ctypes.byref(resume_handle),
                    None,
                )
                if not ok:
                    return None

                count = int(services_returned.value)
                entries = ctypes.cast(buf, ctypes.POINTER(self._ENUM_SERVICE_STATUS_PROCESS))
                results: list[dict[str, Any]] = []
                for idx in range(count):
                    item = entries[idx]
                    pid = int(item.dwProcessId or 0)
                    if pid <= 0:
                        continue
                    svc_name = str(item.lpServiceName or "")
                    if not svc_name:
                        continue
                    display_name = str(item.lpDisplayName or "") or svc_name
                    results.append(
                        {
                            "svc_name": svc_name,
                            "display_name": display_name,
                            "start_type": "",
                            "pid": pid,
                        }
                    )
                return results
            finally:
                advapi32.CloseServiceHandle(scm)
        except Exception:
            return None

    def _collect_windows_services(self) -> list[dict[str, Any]]:
        """優先以 Win32 EnumServicesStatusExW 單次列舉執行中服務，失敗時退回 psutil"""
        win32_services = self._enum_active_services_win32()
        if win32_services is not None:
            return win32_services

        services: list[dict[str, Any]] = []
        try:
            for svc in psutil.win_service_iter():
                try:
                    if svc.status() != "running":
                        continue
                    pid = int(svc.pid() or 0)
                    if pid <= 0:
                        continue
                    svc_name = str(svc.name() or "")
                    display_name = str(svc.display_name() or "") or svc_name
                    services.append(
                        {
                            "svc_name": svc_name,
                            "display_name": display_name,
                            "start_type": "",
                            "pid": pid,
                        }
                    )
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception:
            pass
        return services

    def _background_poll_loop(self) -> None:
        """背景執行緒依查詢間隔採集，並累計存活 PID 的寫入量"""
        num_cpus = psutil.cpu_count(logical=True) or 1
        enable_perf_log = bool(PRINT_PERF_DEBUG)

        while not self.stop_event.is_set():
            loop_start = time.monotonic()
            t0 = time.perf_counter()
            now = loop_start

            with self.lock:
                interval_ms = self.poll_interval_ms
                hold_seconds = self.active_hold_seconds

            t_svc_start = time.perf_counter()
            svc_scanned = False
            if (now - self._last_svc_scan_mono) >= SVC_SCAN_INTERVAL_SECONDS or not self._cached_services:
                self._cached_services = self._collect_windows_services()
                self._last_svc_scan_mono = now
                svc_scanned = True
            services = self._cached_services
            service_pids = {s["pid"] for s in services if s["pid"] > 0}
            t_svc_end = time.perf_counter()

            with self.lock:
                need_cpu = self.show_cpu
                need_mem = self.show_mem
                pinned_pid = self.pinned_proc_pid

            t_pids_start = time.perf_counter()
            current_pids = set(psutil.pids())
            with self.lock:
                for dead_pid in [pid for pid in self.cum_write_map if pid not in current_pids]:
                    self.cum_write_map.pop(dead_pid, None)
                if self.pinned_proc_pid is not None and self.pinned_proc_pid not in current_pids:
                    self.pinned_proc_pid = None
                    pinned_pid = None
            for dead_pid in [pid for pid in self.prev_io_map if pid not in current_pids]:
                self.prev_io_map.pop(dead_pid, None)
                self.last_active_map.pop(dead_pid, None)
                self.proc_cache.pop(dead_pid, None)
                self.proc_meta_cache.pop(dead_pid, None)
                self.open_files_cache.pop(dead_pid, None)
                self.last_io_poll_map.pop(dead_pid, None)
                self.last_write_bps_map.pop(dead_pid, None)
                self.last_write_time_map.pop(dead_pid, None)
                self._last_known_proc_metrics.pop(dead_pid, None)
            t_pids_end = time.perf_counter()

            t_proc_start = time.perf_counter()
            proc_metrics_by_pid: dict[int, dict[str, Any]] = {}
            active_proc_rows: list[dict[str, Any]] = []
            cum_write_updates: dict[int, float] = {}
            checked_pids_count = 0
            io_total_ms = 0.0
            meta_total_ms = 0.0
            cpu_total_ms = 0.0
            mem_total_ms = 0.0
            slow_pids: list[tuple[float, int, str, str]] = []

            for pid in current_pids:
                if pid == 0 or self.stop_event.is_set():
                    continue
                try:
                    is_pinned = pinned_pid is not None and pid == pinned_pid
                    last_act = self.last_active_map.get(pid)
                    is_recently_active = last_act is not None and (now - last_act) <= hold_seconds
                    prev_entry = self.prev_io_map.get(pid)

                    last_io_poll = self.last_io_poll_map.get(pid)
                    if not is_pinned and prev_entry is not None:
                        if is_recently_active:
                            is_hot = (
                                last_act is not None and (now - last_act) <= HOT_ACTIVE_SECONDS
                            ) or self.last_write_bps_map.get(pid, 0.0) > 0.0
                            if not is_hot and last_io_poll is not None:
                                med_interval = min(
                                    MAX_MEDIUM_ACTIVE_CHECK_INTERVAL,
                                    max(MEDIUM_ACTIVE_CHECK_INTERVAL, (interval_ms / 1000.0) * 3.0),
                                )
                                if (now - last_io_poll) < med_interval:
                                    last_write_t = self.last_write_time_map.get(pid)
                                    has_recent_write = last_write_t is not None and (now - last_write_t) <= hold_seconds
                                    if pid not in service_pids and cum_write_updates.get(pid, 0.0) == 0.0:
                                        cached_row = self._last_known_proc_metrics.get(pid)
                                        if cached_row:
                                            with self.lock:
                                                lock_cum_w = self.cum_write_map.get(pid)
                                            cur_cum_w = (
                                                float(lock_cum_w)
                                                if lock_cum_w is not None
                                                else float(cached_row.get("cum_write") or 0.0)
                                            )
                                            if cur_cum_w > 0.0 and has_recent_write:
                                                med_row = dict(cached_row)
                                                med_row["read_bps"] = 0.0
                                                med_row["read_str"] = format_rate(0.0)
                                                med_row["write_bps"] = 0.0
                                                med_row["write_str"] = format_rate(0.0)
                                                med_row["cum_write"] = cur_cum_w
                                                med_row["cum_write_str"] = format_size(cur_cum_w)
                                                med_row["alert"] = False
                                                active_proc_rows.append(med_row)
                                    continue
                        else:
                            idle_check_interval = 3 + (pid % 16) * 0.2
                            if (now - prev_entry[0]) < idle_check_interval:
                                continue

                    checked_pids_count += 1
                    t_item_start = time.perf_counter()
                    proc = self.proc_cache.get(pid)
                    is_new_proc = False
                    if proc is None:
                        proc = psutil.Process(pid)
                        if need_cpu:
                            proc.cpu_percent(interval=None)
                        self.proc_cache[pid] = proc
                        is_new_proc = True

                    self.last_io_poll_map[pid] = now
                    t_io_start = time.perf_counter()
                    io_counters = proc.io_counters()
                    t_io_end = time.perf_counter()
                    io_ms = (t_io_end - t_io_start) * 1000.0
                    io_total_ms += io_ms

                    read_bytes = float(io_counters.read_bytes)
                    write_bytes = float(io_counters.write_bytes)

                    read_bps = 0.0
                    write_bps = 0.0
                    write_delta = 0.0
                    if prev_entry is not None:
                        prev_t, prev_r, prev_w = prev_entry
                        dt = now - prev_t
                        if dt > 0.05:
                            read_bps = max(0.0, (read_bytes - prev_r) / dt)
                            write_delta = max(0.0, write_bytes - prev_w)
                            write_bps = write_delta / dt

                    self.prev_io_map[pid] = (now, read_bytes, write_bytes)
                    self.last_write_bps_map[pid] = write_bps

                    pending_delta = cum_write_updates.get(pid, 0.0)
                    prev_cum = self.cum_write_map.get(pid, 0.0) + pending_delta
                    cum_write = prev_cum + write_delta
                    if write_delta > 0.0 or pid not in self.cum_write_map:
                        cum_write_updates[pid] = pending_delta + write_delta

                    has_io_activity = read_bps > 0.0 or write_bps > 0.0
                    has_write_activity = write_delta > 0.0 or write_bps > 0.0
                    if has_write_activity:
                        self.last_write_time_map[pid] = now
                    if has_io_activity:
                        self.last_active_map[pid] = now
                    elif is_pinned and pid not in self.last_active_map:
                        self.last_active_map[pid] = now

                    last_write_t = self.last_write_time_map.get(pid)
                    has_recent_write = last_write_t is not None and (now - last_write_t) <= hold_seconds

                    if not is_pinned and not has_recent_write and (last_act is None or (now - last_act) > hold_seconds):
                        self.last_active_map.pop(pid, None)
                        self.proc_meta_cache.pop(pid, None)
                        self.open_files_cache.pop(pid, None)
                        if enable_perf_log:
                            item_ms = (time.perf_counter() - t_item_start) * 1000.0
                            if item_ms >= 5.0:
                                slow_pids.append((item_ms, pid, "idle_io", f"io={io_ms:.1f}ms"))
                        continue

                    meta = self.proc_meta_cache.get(pid)
                    meta_ms = 0.0
                    if meta is None or is_new_proc:
                        t_meta_start = time.perf_counter()
                        name = proc.name() or f"PID {pid}"
                        try:
                            ppid = int(proc.ppid())
                        except Exception:
                            ppid = 0
                        try:
                            username = proc.username() or ("SYSTEM" if self.admin_mode else "受限/系統")
                        except (psutil.AccessDenied, psutil.NoSuchProcess):
                            username = "SYSTEM" if self.admin_mode else "受限/系統"
                        meta = (name, ppid, username)
                        self.proc_meta_cache[pid] = meta
                        meta_ms = (time.perf_counter() - t_meta_start) * 1000.0
                        meta_total_ms += meta_ms
                    else:
                        name, ppid, username = meta

                    cpu_ms = 0.0
                    if need_cpu:
                        t_cpu_start = time.perf_counter()
                        cpu_val = float(proc.cpu_percent(interval=None)) / num_cpus
                        cpu_str = f"{cpu_val:.1f}%"
                        cpu_ms = (time.perf_counter() - t_cpu_start) * 1000.0
                        cpu_total_ms += cpu_ms
                    else:
                        cpu_val = 0.0
                        cpu_str = "0.0%"

                    mem_ms = 0.0
                    if need_mem:
                        t_mem_start = time.perf_counter()
                        mem_bytes = float(proc.memory_info().rss)
                        mem_str = format_size(mem_bytes)
                        mem_ms = (time.perf_counter() - t_mem_start) * 1000.0
                        mem_total_ms += mem_ms
                    else:
                        mem_bytes = 0.0
                        mem_str = "0 B"

                    if enable_perf_log:
                        item_ms = (time.perf_counter() - t_item_start) * 1000.0
                        if item_ms >= 5.0:
                            slow_pids.append(
                                (
                                    item_ms,
                                    pid,
                                    name,
                                    f"io={io_ms:.1f}/meta={meta_ms:.1f}/cpu={cpu_ms:.1f}/mem={mem_ms:.1f}ms",
                                )
                            )

                    cached_of = self.open_files_cache.get(pid)
                    open_files_summary = cached_of[1] if cached_of is not None else "-"

                    entry: dict[str, Any] = {
                        "raw_name": name,
                        "is_parent": False,
                        "is_parent_str": "",
                        "name": name,
                        "pid": pid,
                        "ppid": ppid,
                        "username": username,
                        "cpu": cpu_val,
                        "cpu_str": cpu_str,
                        "mem": mem_bytes,
                        "mem_str": mem_str,
                        "read_bps": read_bps,
                        "read_str": format_rate(read_bps),
                        "write_bps": write_bps,
                        "write_str": format_rate(write_bps),
                        "cum_write": cum_write,
                        "cum_write_str": format_size(cum_write),
                        "open_files": open_files_summary,
                        "alert": False,
                    }
                    proc_metrics_by_pid[pid] = entry
                    if cum_write > 0.0:
                        self._last_known_proc_metrics[pid] = dict(entry)

                    if pid not in service_pids and ((cum_write > 0.0 and has_recent_write) or is_pinned):
                        active_proc_rows.append(entry)

                except (psutil.NoSuchProcess, psutil.AccessDenied, AttributeError, OSError):
                    self.proc_cache.pop(pid, None)
                    self.prev_io_map.pop(pid, None)
                    self.last_active_map.pop(pid, None)
                    self.last_io_poll_map.pop(pid, None)
                    self.last_write_bps_map.pop(pid, None)
                    self.last_write_time_map.pop(pid, None)
                    self._last_known_proc_metrics.pop(pid, None)
                    continue

            with self.lock:
                for up_pid, delta in cum_write_updates.items():
                    if delta > 0.0:
                        self.cum_write_map[up_pid] = self.cum_write_map.get(up_pid, 0.0) + delta
                    elif up_pid not in self.cum_write_map:
                        self.cum_write_map[up_pid] = 0.0
            t_proc_end = time.perf_counter()

            t_svc_rows_start = time.perf_counter()
            active_service_rows: list[dict[str, Any]] = []
            for svc in services:
                spid = svc["pid"]
                if spid not in current_pids:
                    continue
                metrics = proc_metrics_by_pid.get(spid)
                if metrics is not None:
                    cum_w = float(metrics.get("cum_write", 0.0))
                    if cum_w > 0.0:
                        cached_m = dict(metrics)
                        cached_m["cum_write"] = cum_w
                        cached_m["cum_write_str"] = format_size(cum_w)
                        self._last_known_proc_metrics[spid] = cached_m
                    else:
                        self._last_known_proc_metrics.pop(spid, None)
                        continue
                else:
                    raw_cached_m: dict[str, Any] | None = self._last_known_proc_metrics.get(spid)
                    if not raw_cached_m:
                        continue
                    with self.lock:
                        lock_cum_w = self.cum_write_map.get(spid)
                    cur_cum_w = (
                        float(lock_cum_w) if lock_cum_w is not None else float(raw_cached_m.get("cum_write") or 0.0)
                    )
                    if cur_cum_w <= 0.0:
                        self._last_known_proc_metrics.pop(spid, None)
                        continue
                    metrics = dict(raw_cached_m)
                    metrics["write_bps"] = 0.0
                    metrics["write_str"] = format_rate(0.0)
                    metrics["read_bps"] = 0.0
                    metrics["read_str"] = format_rate(0.0)
                    metrics["cum_write"] = cur_cum_w
                    metrics["cum_write_str"] = format_size(cur_cum_w)

                last_write_t = self.last_write_time_map.get(spid)
                has_recent_write = last_write_t is not None and (now - last_write_t) <= hold_seconds
                if not has_recent_write:
                    continue

                svc_name_str = svc["svc_name"]
                start_type_str = str(svc.get("start_type") or "")
                if not start_type_str and svc_name_str:
                    start_type_str = self._query_service_start_type(svc_name_str)
                    svc["start_type"] = start_type_str

                active_service_rows.append(
                    {
                        "svc_name": svc_name_str,
                        "display_name": svc["display_name"],
                        "start_type": start_type_str,
                        "pid": spid,
                        "pid_str": str(spid),
                        "proc_name": metrics["name"],
                        "cpu": metrics["cpu"],
                        "cpu_str": metrics["cpu_str"],
                        "mem": metrics["mem"],
                        "mem_str": metrics["mem_str"],
                        "read_bps": metrics["read_bps"],
                        "read_str": metrics.get("read_str") or format_rate(metrics["read_bps"]),
                        "write_bps": metrics["write_bps"],
                        "write_str": metrics.get("write_str") or format_rate(metrics["write_bps"]),
                        "cum_write": metrics["cum_write"],
                        "cum_write_str": metrics.get("cum_write_str") or format_size(metrics["cum_write"]),
                        "open_files": metrics["open_files"],
                        "alert": False,
                    }
                )
            t_svc_rows_end = time.perf_counter()

            t_dispatch_start = time.perf_counter()
            if not self.stop_event.is_set():
                wx.CallAfter(
                    self._apply_poll_results,
                    active_proc_rows,
                    active_service_rows,
                    interval_ms,
                    hold_seconds,
                )
            t_dispatch_end = time.perf_counter()

            if enable_perf_log:
                svc_ms = (t_svc_end - t_svc_start) * 1000.0
                pids_ms = (t_pids_end - t_pids_start) * 1000.0
                proc_ms = (t_proc_end - t_proc_start) * 1000.0
                svc_rows_ms = (t_svc_rows_end - t_svc_rows_start) * 1000.0
                dispatch_ms = (t_dispatch_end - t_dispatch_start) * 1000.0
                total_ms = (t_dispatch_end - t0) * 1000.0
                svc_tag = " (scanned)" if svc_scanned else ""
                print(
                    f"[PERF] total={total_ms:.2f}ms | svc_scan{svc_tag}={svc_ms:.2f}ms | "
                    f"pids_cleanup={pids_ms:.2f}ms | proc_loop({checked_pids_count}/{len(current_pids)})={proc_ms:.2f}ms | "
                    f"svc_rows={svc_rows_ms:.2f}ms | callafter={dispatch_ms:.2f}ms",
                    flush=True,
                )
                if proc_ms > 150.0:
                    slow_pids.sort(reverse=True)
                    top_str = (
                        ", ".join(
                            f"PID {spid}({sname}):{sms:.1f}ms[{sdetail}]" for sms, spid, sname, sdetail in slow_pids[:3]
                        )
                        or "none>=5ms"
                    )
                    print(
                        f"[PERF-SLOW] checked={checked_pids_count} | io={io_total_ms:.2f}ms | "
                        f"meta={meta_total_ms:.2f}ms | cpu={cpu_total_ms:.2f}ms | mem={mem_total_ms:.2f}ms | "
                        f"top3={top_str}",
                        flush=True,
                    )

            elapsed = time.monotonic() - loop_start
            sleep_time = max(0.05, (interval_ms / 1000.0) - elapsed)
            self.wake_event.clear()
            self.wake_event.wait(sleep_time)

    def _sync_proc_selection(self, sorted_proc: list[dict[str, Any]]) -> None:
        """在清單重排或刷新後，維持藍底選取列與 selected_pid 一致"""
        if self.selected_source != "proc" or self.selected_pid is None:
            return
        new_idx = next((i for i, r in enumerate(sorted_proc) if r.get("pid") == self.selected_pid), -1)
        cur_idx = self.proc_list.GetFirstSelected()
        if new_idx >= 0 and new_idx != cur_idx:
            if cur_idx >= 0:
                self.proc_list.Select(cur_idx, on=0)
            self.proc_list.Select(new_idx, on=1)
            self.proc_list.Focus(new_idx)
        elif new_idx < 0 and cur_idx >= 0:
            self.proc_list.Select(cur_idx, on=0)

    def _sync_svc_selection(self, svc_rows: list[dict[str, Any]]) -> None:
        """在服務清單重排或刷新後，維持藍底選取列與 selected_svc_name 一致"""
        if self.selected_source != "svc" or not self.selected_svc_name:
            return
        new_idx = next((i for i, r in enumerate(svc_rows) if r.get("svc_name") == self.selected_svc_name), -1)
        cur_idx = self.svc_list.GetFirstSelected()
        if new_idx >= 0 and new_idx != cur_idx:
            if cur_idx >= 0:
                self.svc_list.Select(cur_idx, on=0)
            self.svc_list.Select(new_idx, on=1)
            self.svc_list.Focus(new_idx)
        elif new_idx < 0 and cur_idx >= 0:
            self.svc_list.Select(cur_idx, on=0)

    def _apply_poll_results(
        self,
        proc_rows: list[dict[str, Any]],
        svc_rows: list[dict[str, Any]],
        interval_ms: int,
        hold_seconds: int,
    ) -> None:
        if self.is_exiting or self._menu_popup_open:
            return

        self._apply_theme(force=False)
        palette = THEME_PALETTES.get(self.active_theme, THEME_PALETTES["catppuccin_latte"])

        threshold_bps = self._get_threshold_bytes_per_sec()
        alert_count = 0

        parent_pids = {
            r["ppid"]
            for r in proc_rows
            if isinstance(r.get("pid"), int) and isinstance(r.get("ppid"), int) and r["ppid"] != r["pid"]
        }

        for r in proc_rows:
            if r["write_bps"] > threshold_bps:
                r["alert"] = True
                alert_count += 1
            raw_name = str(r.get("raw_name") or r.get("name", ""))
            is_parent = r.get("pid") in parent_pids
            r["raw_name"] = raw_name
            r["is_parent"] = is_parent
            r["is_parent_str"] = "Yes" if is_parent else ""
            r["name"] = raw_name

        for r in svc_rows:
            if r["write_bps"] > threshold_bps:
                r["alert"] = True
                alert_count += 1

        any_alert = alert_count > 0

        with self.lock:
            p_key, p_desc = self.proc_sort_key, self.proc_sort_desc
            s_key, s_desc = self.svc_sort_key, self.svc_sort_desc
            pin_pid, pin_idx = self.pinned_proc_pid, self.pinned_proc_row_idx
            self.latest_proc_rows = [dict(r) for r in proc_rows]

        sorted_proc = self._sort_process_rows(
            proc_rows,
            p_key,
            p_desc,
            pinned_pid=pin_pid,
            pinned_row_idx=pin_idx,
        )
        if pin_pid is not None:
            actual_idx = next((i for i, r in enumerate(sorted_proc) if r.get("pid") == pin_pid), -1)
            with self.lock:
                if self.pinned_proc_pid == pin_pid:
                    self.pinned_proc_row_idx = actual_idx if actual_idx >= 0 else None
        svc_rows.sort(key=self._get_svc_sort_key(s_key), reverse=s_desc)
        self.latest_svc_rows = [dict(r) for r in svc_rows]

        self.proc_list.set_rows(sorted_proc)
        self._sync_proc_selection(sorted_proc)
        self.svc_list.set_rows(svc_rows)
        self._sync_svc_selection(svc_rows)
        self._refresh_detail_panel()

        cum_hits = self._collect_cum_threshold_hits(proc_rows)
        if cum_hits:
            self._dispatch_cum_alert_notification(cum_hits)

        hold_str = str(hold_seconds)
        limit_str = "未啟用" if threshold_bps == float("inf") else format_rate(threshold_bps)
        ui_sig = (len(proc_rows), len(svc_rows), interval_ms, hold_str, limit_str, alert_count, any_alert)
        if ui_sig != self._last_ui_sig:
            self._last_ui_sig = ui_sig
            self.proc_header_label.SetLabel(
                f"【一般程序 (Processes - 最近 {hold_str} 秒內活動)】共 {len(proc_rows)} 個"
            )
            self.svc_header_label.SetLabel(
                f"【系統服務 (Windows Services - 最近 {hold_str} 秒內活動)】共 {len(svc_rows)} 個"
            )
            self.status_info_label.SetLabel(
                f"偵測間隔：{interval_ms} ms | 磁碟寫入警告閾值：{limit_str} | 寫入超標項目：{alert_count} 個"
            )

        if any_alert:
            if self.last_badge_alert is not True:
                self.SetIcon(self.frame_icon_alert)
                self.status_badge.SetLabel(" 狀態：超過警報閾值 ")
                self.status_badge.SetBackgroundColour(wx.Colour(*palette["warn_bg"]))
                self.status_badge.SetForegroundColour(wx.Colour(*palette["warn_fg"]))
                parent = self.status_badge.GetParent()
                if parent is not None:
                    parent.Layout()
                self.last_badge_alert = True
            if self.tray_icon is not None:
                self.tray_icon.update_state(
                    is_alert=True,
                    tooltip=f"寫入警報！共 {alert_count} 個項目超過 {limit_str}",
                )
        else:
            if self.last_badge_alert is not False:
                self.SetIcon(self.frame_icon_normal)
                self.status_badge.SetLabel(" 狀態：正常 ")
                self.status_badge.SetBackgroundColour(wx.Colour(*palette["ok_bg"]))
                self.status_badge.SetForegroundColour(wx.Colour(*palette["ok_fg"]))
                parent = self.status_badge.GetParent()
                if parent is not None:
                    parent.Layout()
                self.last_badge_alert = False
            if self.tray_icon is not None:
                self.tray_icon.update_state(
                    is_alert=False,
                    tooltip=f"程序寫入監測正常 | 寫入閾值：{limit_str}",
                )

    def _init_cum_alert_state(self) -> None:
        self.cum_alert_enabled: bool = True
        self.cum_alert_threshold_bytes: int = 100 * 1024 * 1024
        self.cum_alert_mute_until: float = 0.0
        self._cum_alert_history: dict[tuple[int, str], dict[str, float | int]] = {}

    def is_cum_alert_muted(self) -> bool:
        with self.lock:
            return time.monotonic() < self.cum_alert_mute_until

    def toggle_cum_alert_mute(self, minutes: int = 30) -> None:
        now = time.monotonic()
        with self.lock:
            if now < self.cum_alert_mute_until:
                self.cum_alert_mute_until = 0.0
            else:
                self.cum_alert_mute_until = now + minutes * 60.0

    def reset_cum_alert_history(self) -> None:
        with self.lock:
            self._cum_alert_history.clear()

    def on_cum_alert_toggle(self, event: wx.Event) -> None:
        with self.lock:
            self.cum_alert_enabled = bool(self.cum_alert_cb.GetValue())

    def on_cum_threshold_changed(self, event: wx.Event) -> None:
        raw = self.cum_threshold_input.GetValue().strip()
        unit = self.cum_unit_choice.GetStringSelection()
        multiplier = 1024**3 if unit == "GB" else 1024**2
        if not raw:
            val = 1
        else:
            try:
                val = int(raw)
            except ValueError:
                return
            val = max(1, min(999, val))
        with self.lock:
            self.cum_alert_threshold_bytes = val * multiplier

    def _collect_cum_threshold_hits(self, proc_rows: list[dict[str, Any]]) -> list[tuple[str, int, float]]:
        now = time.monotonic()
        with self.lock:
            if not self.cum_alert_enabled or self.cum_alert_threshold_bytes < 1024**2:
                return []
            if now < self.cum_alert_mute_until:
                return []
            threshold = float(self.cum_alert_threshold_bytes)
            hits: list[tuple[str, int, float]] = []
            active_keys: set[tuple[int, str]] = set()

            for r in proc_rows:
                pid_val = r.get("pid")
                if not isinstance(pid_val, int):
                    continue
                raw_name = str(r.get("raw_name") or r.get("name") or "未知程序")
                cum_bytes = float(r.get("cum_write", 0.0) or 0.0)
                key = (pid_val, raw_name)
                active_keys.add(key)

                if cum_bytes < threshold:
                    continue

                prev = self._cum_alert_history.get(key)
                should_notify = False
                if prev is None:
                    should_notify = True
                else:
                    elapsed = now - float(prev["last_notified_ts"])
                    prev_bytes = float(prev["last_notified_bytes"])
                    crossed_step = cum_bytes >= prev_bytes * CUM_ALERT_STEP_RATIO
                    if elapsed >= CUM_ALERT_COOLDOWN_SECONDS or crossed_step:
                        should_notify = True

                if should_notify:
                    self._cum_alert_history[key] = {
                        "last_notified_ts": now,
                        "last_notified_bytes": cum_bytes,
                    }
                    hits.append((raw_name, pid_val, cum_bytes))

            for stale_key in [k for k in self._cum_alert_history if k not in active_keys]:
                del self._cum_alert_history[stale_key]

        hits.sort(key=lambda item: item[2], reverse=True)
        return hits

    def _dispatch_cum_alert_notification(self, hits: list[tuple[str, int, float]]) -> None:
        if not hits:
            return
        with self.lock:
            threshold_bytes = self.cum_alert_threshold_bytes
        threshold_str = format_size(threshold_bytes)
        top_hits = hits[:CUM_ALERT_MAX_ITEMS_IN_TOAST]
        lines = [f"{name} (PID {pid})：{format_size(cum_bytes)}" for name, pid, cum_bytes in top_hits]
        if len(hits) > CUM_ALERT_MAX_ITEMS_IN_TOAST:
            lines.append(f"...另有 {len(hits) - CUM_ALERT_MAX_ITEMS_IN_TOAST} 個程序超標")

        title = f"累積寫入超過閾值（{threshold_str}）"
        body = "\n".join(lines)

        if self.tray_icon is not None and hasattr(self.tray_icon, "ShowBalloon"):
            try:
                self.tray_icon.ShowBalloon(title, body, msec=8000, flags=wx.ICON_WARNING)
                return
            except Exception:
                pass
        notif = wx.adv.NotificationMessage(title, body, parent=self, flags=wx.ICON_WARNING)
        notif.Show(timeout=8)

    def _get_descendant_write_stats(self, root_pid: int) -> tuple[int, int, float, float]:
        """計算指定 PID 底下的 (直接子程序數, 全部子孫程序數, 子孫即時寫入速率加總, 子孫累積寫入加總)"""
        children_by_ppid: dict[int, list[dict[str, Any]]] = {}
        for r in self.latest_proc_rows:
            pid_val = r.get("pid")
            ppid_val = r.get("ppid")
            if isinstance(pid_val, int) and isinstance(ppid_val, int) and pid_val != ppid_val:
                children_by_ppid.setdefault(ppid_val, []).append(r)

        direct_children = children_by_ppid.get(root_pid, [])
        direct_count = len(direct_children)

        total_descendants = 0
        sum_write_bps = 0.0
        sum_cum_write = 0.0
        visited: set[int] = {root_pid}
        stack: list[dict[str, Any]] = list(direct_children)

        while stack:
            node = stack.pop()
            node_pid = node.get("pid")
            if not isinstance(node_pid, int) or node_pid in visited:
                continue
            visited.add(node_pid)
            total_descendants += 1
            sum_write_bps += float(node.get("write_bps", 0.0))
            sum_cum_write += float(node.get("cum_write", 0.0))
            stack.extend(children_by_ppid.get(node_pid, []))

        return direct_count, total_descendants, sum_write_bps, sum_cum_write

    def _get_parent_process_label(self, ppid: int) -> str:
        if ppid <= 0:
            return "0 (無/系統)"
        for r in self.latest_proc_rows:
            if r.get("pid") == ppid:
                return f"{r.get('raw_name') or r.get('name', '未知')} ({ppid})"
        proc = self.proc_cache.get(ppid)
        if proc is not None:
            try:
                pname = proc.name()
                if pname:
                    return f"{pname} ({ppid})"
            except Exception:
                pass
        try:
            pname = psutil.Process(ppid).name()
            if pname:
                return f"{pname} ({ppid})"
        except Exception:
            pass
        return f"未知/已結束 ({ppid})"

    def _get_exe_path_label(self, pid: int) -> str:
        proc = self.proc_cache.get(pid)
        if proc is not None:
            try:
                exe = proc.exe()
                if exe:
                    return exe
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                pass
        try:
            exe = psutil.Process(pid).exe()
            if exe:
                return exe
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            pass
        return "無法取得（權限受限或已結束）"

    def _resolve_detail_open_files(self, pid: int, fallback: str) -> str:
        """僅在詳細資訊面板顯示選取項目時查詢過濾排序後的開啟檔案快照，並使用 TTL 快取"""
        now_mono = time.monotonic()
        cached = self.open_files_cache.get(pid)
        if cached is not None and (now_mono - cached[0]) < OPEN_FILES_CACHE_TTL_SECONDS:
            return cached[1]
        proc = self.proc_cache.get(pid)
        if proc is None:
            try:
                proc = psutil.Process(pid)
            except Exception:
                return fallback
        filtered_paths = get_filtered_open_files_snapshot(pid, proc=proc, max_items=PROBE_MAX_SNAPSHOT_ITEMS)
        if not filtered_paths:
            summary = "-"
        else:
            shown = filtered_paths[:3]
            extra = len(filtered_paths) - len(shown)
            suffix = f" (+{extra})" if extra > 0 else ""
            summary = "; ".join(shown) + suffix
        self.open_files_cache[pid] = (now_mono, summary)
        return summary or fallback

    def _collect_pid_tree(self, root_pid: int) -> list[int]:
        """收集目標 PID 與其子孫 PID 樹"""
        pids: list[int] = [root_pid]
        seen: set[int] = {root_pid}
        try:
            proc = self.proc_cache.get(root_pid) or psutil.Process(root_pid)
            for child in proc.children(recursive=True):
                if child.pid not in seen:
                    seen.add(child.pid)
                    pids.append(child.pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            pass
        return pids

    def _cancel_probe(self) -> None:
        """取消尚未觸發的防抖計時器與執行中的 2 秒取樣執行緒"""
        self._probe_token += 1
        if self._probe_timer is not None:
            try:
                self._probe_timer.Stop()
            except Exception:
                pass
            self._probe_timer = None
        if self._probe_cancel_event is not None:
            self._probe_cancel_event.set()
            self._probe_cancel_event = None
        self._probe_thread = None

    def _schedule_probe_for_pid(self, pid: int) -> None:
        """以 350ms 防抖啟動 2 秒純 Python（psutil）單次取樣"""
        self._cancel_probe()
        token = self._probe_token
        self._probe_status_text = f"2 秒取樣：等待防抖啟動（PID {pid}）..."
        self._probe_timer = wx.CallLater(
            PROBE_DEBOUNCE_MS,
            self._start_probe_worker,
            pid,
            token,
        )

    def _start_probe_worker(self, pid: int, token: int) -> None:
        if self.is_exiting or token != self._probe_token:
            return
        cancel_event = threading.Event()
        self._probe_cancel_event = cancel_event
        self._probe_status_text = f"2 秒取樣：取樣中（PID {pid} 及子孫程序樹）..."
        self._refresh_detail_panel()
        t = threading.Thread(
            target=self._run_probe_worker,
            args=(pid, token, cancel_event),
            daemon=True,
        )
        self._probe_thread = t
        t.start()

    def _run_probe_worker(
        self,
        pid: int,
        token: int,
        cancel_event: threading.Event,
    ) -> None:
        tree_pids = self._collect_pid_tree(pid)
        start_map: dict[int, tuple[float, str]] = {}
        for p in tree_pids:
            try:
                proc = psutil.Process(p)
                io = proc.io_counters()
                start_map[p] = (float(io.write_bytes), proc.name())
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue

        deadline = time.monotonic() + PROBE_DURATION_SECONDS
        while time.monotonic() < deadline:
            if cancel_event.is_set() or self.is_exiting or token != self._probe_token:
                return
            time.sleep(0.1)

        if cancel_event.is_set() or self.is_exiting or token != self._probe_token:
            return

        total_delta = 0.0
        per_pid: list[tuple[int, str, float]] = []
        for p, (w0, name) in start_map.items():
            try:
                io = psutil.Process(p).io_counters()
                dw = max(0.0, float(io.write_bytes) - w0)
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue
            if dw > 0.0:
                total_delta += dw
                per_pid.append((p, name, dw))

        per_pid.sort(key=lambda item: item[2], reverse=True)
        if not cancel_event.is_set() and not self.is_exiting and token == self._probe_token:
            wx.CallAfter(self._on_probe_finished, pid, token, total_delta, len(tree_pids), per_pid)

    def _on_probe_finished(
        self,
        pid: int,
        token: int,
        total_delta: float,
        tree_count: int,
        per_pid: list[tuple[int, str, float]],
    ) -> None:
        if self.is_exiting or token != self._probe_token:
            return
        self._probe_result_by_pid[pid] = (total_delta, tree_count, per_pid)
        if total_delta > 0.0:
            top_str = ", ".join(f"{name}({p}): +{format_size(dw)}" for p, name, dw in per_pid[:3])
            self._probe_status_text = f"2 秒取樣完成（程序樹 {tree_count} 個）：+{format_size(total_delta)} [{top_str}]"
        else:
            self._probe_status_text = f"2 秒取樣完成（程序樹 {tree_count} 個）：期間無寫入增量（保留快照）"
        self._refresh_detail_panel()

    def _refresh_detail_panel(self) -> None:
        if self.selected_source == "proc" and self.selected_pid is not None:
            row = next((r for r in self.latest_proc_rows if r.get("pid") == self.selected_pid), None)
            if row is None:
                self.detail_text.SetValue(
                    f"[一般程序] PID {self.selected_pid} 目前已不在最近 {self.active_hold_seconds} 秒活躍清單中。"
                )
                return
            pid = int(row["pid"])
            ppid = int(row.get("ppid", 0))
            parent_label = self._get_parent_process_label(ppid)
            exe_path = self._get_exe_path_label(pid)
            alert_text = "超標警報" if row.get("alert") else "正常"
            direct_cnt, total_desc_cnt, _, desc_cum_w = self._get_descendant_write_stats(pid)
            self_cum_w = float(row.get("cum_write", 0.0))
            total_cum_w = self_cum_w + desc_cum_w
            cum_display_str = format_size(total_cum_w) if total_desc_cnt > 0 else str(row.get("cum_write_str", "-"))
            if total_desc_cnt > 0:
                child_summary = f"子程序：{direct_cnt} 個 (含子孫共 {total_desc_cnt} 個)"
            else:
                child_summary = "子程序：0 個"
            text = (
                f"類型：一般程序 (Process)    | 警報狀態：{alert_text}\n"
                f"名稱：{row.get('raw_name') or row.get('name', '-')}    | PID：{pid}    | 父程序：{parent_label}    | 使用者：{row.get('username', '-')}\n"
                f"CPU：{row.get('cpu_str', '-')}    | 記憶體：{row.get('mem_str', '-')}    | "
                f"磁碟讀取：{row.get('read_str', '-')}    | 磁碟寫入：{row.get('write_str', '-')}    | 累積寫入：{cum_display_str}\n"
                f"{child_summary}\n"
                f"檔案路徑：{exe_path}\n"
                f"開啟檔案（快照，非寫入證明）：{self._resolve_detail_open_files(pid, str(row.get('open_files', '-')))}"
            )
            if self._probe_status_text:
                text += f"\n{self._probe_status_text}"
            self.detail_text.SetValue(text)
            return

        if self.selected_source == "svc" and self.selected_svc_name:
            row = next(
                (r for r in self.latest_svc_rows if r.get("svc_name") == self.selected_svc_name),
                None,
            )
            if row is None:
                self.detail_text.SetValue(
                    f"[系統服務] {self.selected_svc_name} 目前已不在最近 {self.active_hold_seconds} 秒活躍清單中。"
                )
                return
            pid = int(row["pid"])
            svc_name_val = str(row.get("svc_name", ""))
            start_type_val = str(row.get("start_type") or "")
            if not start_type_val and svc_name_val:
                start_type_val = self._query_service_start_type(svc_name_val)
                row["start_type"] = start_type_val
            exe_path = self._get_exe_path_label(pid)
            alert_text = "超標警報" if row.get("alert") else "正常"
            text = (
                f"類型：系統服務 (Service)    | "
                f"啟動類型：{start_type_val or '-'}    | 警報狀態：{alert_text}\n"
                f"服務名稱：{row.get('svc_name', '-')}    | 顯示名稱：{row.get('display_name', '-')}    | "
                f"PID：{pid}    | 宿主程序：{row.get('proc_name', '-')}\n"
                f"CPU：{row.get('cpu_str', '-')}    | 記憶體：{row.get('mem_str', '-')}    | "
                f"磁碟讀取：{row.get('read_str', '-')}    | 磁碟寫入：{row.get('write_str', '-')}    | 累積寫入：{row.get('cum_write_str', '-')}\n"
                f"檔案路徑：{exe_path}\n"
                f"開啟檔案（快照，非寫入證明）：{self._resolve_detail_open_files(pid, str(row.get('open_files', '-')))}"
            )
            if self._probe_status_text:
                text += f"\n{self._probe_status_text}"
            self.detail_text.SetValue(text)
            return

        self.detail_text.SetValue("點選上方「一般程序」或下方「系統服務」任一列，即可查看詳細資訊。")

    def handle_proc_selected(self, pid: int | None, row_idx: int | None = None) -> None:
        if pid is not None:
            changed = (self.selected_source != "proc") or (self.selected_pid != pid)
            self.selected_source = "proc"
            self.selected_pid = pid
            self.selected_svc_name = None
            self._set_pinned_proc(pid, row_idx=row_idx)
            if changed:
                self._schedule_probe_for_pid(pid)
            self._refresh_detail_panel()

    def on_proc_selected(self, event: wx.ListEvent) -> None:
        idx = event.GetIndex()
        if 0 <= idx < len(self.proc_list.rows):
            row = self.proc_list.rows[idx]
            pid_val = row.get("pid")
            if isinstance(pid_val, int):
                self.handle_proc_selected(pid_val, row_idx=idx)

    def on_svc_selected(self, event: wx.ListEvent) -> None:
        idx = event.GetIndex()
        if 0 <= idx < len(self.svc_list.rows):
            row = self.svc_list.rows[idx]
            self.selected_source = "svc"
            self.selected_svc_name = str(row.get("svc_name", ""))
            self.selected_pid = int(row.get("pid", 0))
            self._set_pinned_proc(None)
            if self.selected_pid is not None and self.selected_pid > 0:
                self._schedule_probe_for_pid(self.selected_pid)
            self._refresh_detail_panel()

    def on_minimize(self, event: wx.IconizeEvent) -> None:
        if event.IsIconized() and not self.is_exiting:
            self.Hide()
        event.Skip()

    def restore_from_tray(self) -> None:
        if not self.IsShown():
            self.Show()
        if self.IsIconized():
            self.Iconize(False)
        self.Raise()

    def force_close(self) -> None:
        self.is_exiting = True
        self._cancel_probe()
        self.stop_event.set()
        self.wake_event.set()
        if self.tray_icon is not None:
            self.tray_icon.RemoveIcon()
            self.tray_icon.Destroy()
            self.tray_icon = None
        self.Destroy()


class ProcessWriteMonitorApp(wx.App):
    def OnInit(self) -> bool:
        frame = ProcessWriteMonitorFrame()
        frame.Show()
        return True


if __name__ == "__main__":
    app = ProcessWriteMonitorApp(False)
    app.SetAppName(APP_TITLE)
    app.MainLoop()
