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

__version__ = "1.2.3"
APP_TITLE = "磁碟大量寫入監測工具"
APP_WINDOW_WIDTH = 1180
APP_WINDOW_HEIGHT = 660
SVC_SCAN_INTERVAL_SECONDS = 5.0  # Windows 服務清單重掃間隔秒數
SASH_POSITION = 220  # 分割線位置
DETAIL_PANE_HEIGHT = 100  # 詳細資訊面板高度
PRINT_PERF_DEBUG = True  # 是否在控制台輸出效能除錯資訊


def is_admin() -> bool:
    """檢查目前程序是否具有 Windows 系統管理員權限"""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """使用 UAC (runas) 以系統管理員權限重新啟動目前工具"""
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


OPEN_FILES_CACHE_TTL_SECONDS = 3.0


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
    """通用高效能虛擬列表，支援動態增減欄位與超標列高亮"""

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


class ProcessListCtrl(VirtualDataListCtrl):
    """一般程序虛擬清單：支援欄位點擊排序、選取連動與超標列高亮"""

    def __init__(
        self,
        parent: wx.Window,
        columns: Sequence[tuple[str, int, wx.ListColumnFormat, str]],
    ) -> None:
        super().__init__(parent, columns)

    def get_selected_pid(self) -> int | None:
        idx = self.GetFirstSelected()
        if 0 <= idx < len(self.rows):
            pid_val = self.rows[idx].get("pid")
            if isinstance(pid_val, int):
                return pid_val
        return None


class SSDTrayIcon(wx.adv.TaskBarIcon):
    """右下角系統匣圖示"""

    ID_RESTORE = wx.NewIdRef()
    ID_ADMIN = wx.NewIdRef()
    ID_EXIT = wx.NewIdRef()

    def __init__(self, frame: "ProcessWriteMonitorFrame") -> None:
        super().__init__()
        self.frame = frame
        self.icon_normal = create_status_icon(is_alert=False)
        self.icon_alert = create_status_icon(is_alert=True)
        self.current_alert: bool = False
        self.last_tooltip: str = ""
        self._icon_initialized: bool = False
        self.update_state(is_alert=False, tooltip=f"{APP_TITLE} v{__version__} - 正常")

        self.Bind(wx.adv.EVT_TASKBAR_LEFT_DCLICK, self.on_restore)
        self.Bind(wx.EVT_MENU, self.on_restore, id=self.ID_RESTORE)
        self.Bind(wx.EVT_MENU, self.on_admin, id=self.ID_ADMIN)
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
            menu.Append(self.ID_ADMIN, "使用管理員權限重啟工具")
        menu.AppendSeparator()
        menu.Append(self.ID_EXIT, "結束工具")
        return menu

    def on_restore(self, event: wx.Event) -> None:
        self.frame.restore_from_tray()

    def on_admin(self, event: wx.Event) -> None:
        self.frame.prompt_and_relaunch_admin(force_prompt=False)

    def on_exit(self, event: wx.Event) -> None:
        self.frame.force_close()


class ProcessWriteMonitorFrame(wx.Frame):
    """上下分割視窗：直接監測各一般程序與系統服務的磁碟寫入速率與累積寫入"""

    tray_icon: SSDTrayIcon | None = None

    BASE_PROC_COLUMNS: list[tuple[str, int, wx.ListColumnFormat, str]] = [
        ("程序名稱", 280, wx.LIST_FORMAT_LEFT, "name"),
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
        "name": (lambda r: str(r["name"]).lower(), False),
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
            None, title=f"{APP_TITLE} v{__version__}", size=(APP_WINDOW_WIDTH, APP_WINDOW_HEIGHT), style=style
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
        self._cached_services: list[dict[str, Any]] = []
        self._last_svc_scan_mono: float = 0.0
        self._last_ui_sig: tuple[Any, ...] | None = None
        self.latest_proc_rows: list[dict[str, Any]] = []
        self.latest_svc_rows: list[dict[str, Any]] = []
        self.selected_source: str | None = None
        self.selected_pid: int | None = None
        self.selected_svc_name: str | None = None

        self.show_cpu: bool = False
        self.show_mem: bool = False

        self.proc_sort_key: str = "cum_write_str"  # 預設依「累積寫入」由高到低排序
        self.proc_sort_desc: bool = True
        self.svc_sort_key: str = "cum_write_str"  # 預設依「累積寫入」由高到低排序
        self.svc_sort_desc: bool = True

        self.poll_interval_ms: int = 1000
        self.active_hold_seconds: int = 30
        self.is_exiting: bool = False
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.lock = threading.Lock()
        self.last_badge_alert: bool | None = None
        self.tray_icon = None

        self._build_ui()
        self.tray_icon = SSDTrayIcon(self)
        self._update_title_and_admin_ui()

        self.Bind(wx.EVT_ICONIZE, self.on_minimize)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.proc_list.Bind(wx.EVT_LIST_COL_CLICK, self.on_proc_col_click)
        self.proc_list.Bind(wx.EVT_LIST_ITEM_SELECTED, self.on_proc_selected)
        self.svc_list.Bind(wx.EVT_LIST_COL_CLICK, self.on_svc_col_click)
        self.svc_list.Bind(wx.EVT_LIST_ITEM_SELECTED, self.on_svc_selected)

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

        row1.Add(wx.StaticText(panel, label="顯示欄位："), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.cpu_cb = wx.CheckBox(panel, label="CPU")
        self.cpu_cb.SetValue(self.show_cpu)
        self.cpu_cb.Bind(wx.EVT_CHECKBOX, self.on_column_toggle)
        row1.Add(self.cpu_cb, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)

        self.mem_cb = wx.CheckBox(panel, label="記憶體")
        self.mem_cb.SetValue(self.show_mem)
        self.mem_cb.Bind(wx.EVT_CHECKBOX, self.on_column_toggle)
        row1.Add(self.mem_cb, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

        self.reset_cum_btn = wx.Button(panel, label="重設累積寫入")
        self.reset_cum_btn.Bind(wx.EVT_BUTTON, self.on_reset_cum_write)
        row1.Add(self.reset_cum_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

        self.admin_btn = wx.Button(panel, label="使用管理員權限重啟工具")
        self.admin_btn.Bind(wx.EVT_BUTTON, self.on_admin_btn_click)
        row1.Add(self.admin_btn, 0, wx.ALIGN_CENTER_VERTICAL)

        top_box.Add(row1, 0, wx.ALL | wx.EXPAND, 8)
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
        self.proc_list = ProcessListCtrl(top_pane, self._get_current_proc_columns())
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

        panel.SetSizer(main_sizer)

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

        self.svc_list.set_columns(svc_cols)
        if svc_rows:
            svc_rows.sort(key=self._get_svc_sort_key(s_key), reverse=s_desc)
            self.svc_list.set_rows(svc_rows)

        self.wake_event.set()

    def on_reset_cum_write(self, event: wx.Event) -> None:
        with self.lock:
            for pid in list(self.cum_write_map.keys()):
                self.cum_write_map[pid] = 0.0
        self.wake_event.set()

    def _update_title_and_admin_ui(self) -> None:
        role_text = "系統管理員" if self.admin_mode else "一般權限"
        self.SetTitle(f"{APP_TITLE} v{__version__} [{role_text}]")
        if self.admin_mode:
            self.admin_btn.SetLabel("目前已是管理員權限")
            self.admin_btn.Enable(False)
        else:
            self.admin_btn.SetLabel("使用系統管理員權限重啟")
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
                "無法自動以系統管理員權限重啟，請對工具按右鍵選擇「以系統管理員身分執行」。",
                "重啟失敗",
                wx.OK | wx.ICON_ERROR,
                self,
            )

    def on_admin_btn_click(self, event: wx.Event) -> None:
        self.prompt_and_relaunch_admin(force_prompt=False)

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
            rows.sort(key=self._get_proc_sort_key(sort_key), reverse=sort_desc)
            self.proc_list.set_rows(rows)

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

    @classmethod
    def _get_proc_sort_key(cls, col_key: str):
        info = cls.PROC_KEY_SORT_INFO.get(col_key)
        if info is not None:
            return info[0]
        return cls.PROC_KEY_SORT_INFO["cum_write_str"][0]

    @classmethod
    def _sort_process_rows(
        cls,
        proc_rows: list[dict[str, Any]],
        sort_key: str,
        sort_desc: bool,
    ) -> list[dict[str, Any]]:
        """依指定欄位對一般程序清單進行排序"""
        sort_fn = cls._get_proc_sort_key(sort_key)
        return sorted(proc_rows, key=sort_fn, reverse=sort_desc)

    @classmethod
    def _get_svc_sort_key(cls, col_key: str):
        info = cls.SVC_KEY_SORT_INFO.get(col_key)
        if info is not None:
            return info[0]
        return cls.SVC_KEY_SORT_INFO["cum_write_str"][0]

    def _collect_windows_services(self) -> list[dict[str, Any]]:
        """取得所有運行中（有 PID）的 Windows 服務清單"""
        services: list[dict[str, Any]] = []
        try:
            for svc in psutil.win_service_iter():
                try:
                    info = svc.as_dict()
                    pid = int(info.get("pid") or 0)
                    if pid <= 0:
                        continue
                    services.append(
                        {
                            "svc_name": str(info.get("name") or ""),
                            "display_name": str(info.get("display_name") or ""),
                            "start_type": str(info.get("start_type") or ""),
                            "pid": pid,
                        }
                    )
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception:
            pass
        return services

    def _background_poll_loop(self) -> None:
        """背景執行緒依設定週期採集，並累計存活 PID 的寫入量"""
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
                sel_pid = self.selected_pid

            t_pids_start = time.perf_counter()
            current_pids = set(psutil.pids())
            with self.lock:
                for dead_pid in [pid for pid in self.cum_write_map if pid not in current_pids]:
                    self.cum_write_map.pop(dead_pid, None)
            for dead_pid in [pid for pid in self.prev_io_map if pid not in current_pids]:
                self.prev_io_map.pop(dead_pid, None)
                self.last_active_map.pop(dead_pid, None)
                self.proc_cache.pop(dead_pid, None)
                self.proc_meta_cache.pop(dead_pid, None)
                self.open_files_cache.pop(dead_pid, None)
            t_pids_end = time.perf_counter()

            t_proc_start = time.perf_counter()
            proc_metrics_by_pid: dict[int, dict[str, Any]] = {}
            active_proc_rows: list[dict[str, Any]] = []
            cum_write_updates: dict[int, float] = {}
            idle_check_interval = 3.0

            for pid in current_pids:
                if pid == 0 or self.stop_event.is_set():
                    continue
                try:
                    last_act = self.last_active_map.get(pid)
                    is_recently_active = last_act is not None and (now - last_act) <= hold_seconds
                    prev_entry = self.prev_io_map.get(pid)

                    # 對長期無 I/O 活動的閒置 PID 降頻抽查 io_counters()，降低單輪迴圈開銷
                    if not is_recently_active and prev_entry is not None:
                        if (now - prev_entry[0]) < idle_check_interval:
                            continue

                    proc = self.proc_cache.get(pid)
                    is_new_proc = False
                    if proc is None:
                        proc = psutil.Process(pid)
                        if need_cpu:
                            proc.cpu_percent(interval=None)
                        self.proc_cache[pid] = proc
                        is_new_proc = True

                    io_counters = proc.io_counters()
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

                    prev_cum = self.cum_write_map.get(pid, 0.0) + cum_write_updates.get(pid, 0.0)
                    cum_write = prev_cum + write_delta
                    if write_delta > 0.0 or pid not in self.cum_write_map:
                        cum_write_updates[pid] = cum_write_updates.get(pid, 0.0) + write_delta

                    has_io_activity = read_bps > 0.0 or write_bps > 0.0
                    if has_io_activity:
                        self.last_active_map[pid] = now

                    last_act = self.last_active_map.get(pid)
                    if last_act is None or (now - last_act) > hold_seconds:
                        self.last_active_map.pop(pid, None)
                        self.proc_meta_cache.pop(pid, None)
                        self.open_files_cache.pop(pid, None)
                        continue

                    meta = self.proc_meta_cache.get(pid)
                    if meta is None or is_new_proc:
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
                    else:
                        name, ppid, username = meta

                    if need_cpu:
                        cpu_val = float(proc.cpu_percent(interval=None)) / num_cpus
                        cpu_str = f"{cpu_val:.1f}%"
                    else:
                        cpu_val = 0.0
                        cpu_str = "0.0%"

                    if need_mem and (has_io_activity or is_new_proc or pid not in self.proc_meta_cache):
                        mem_bytes = float(proc.memory_info().rss)
                        mem_str = format_size(mem_bytes)
                    elif need_mem and pid in self.proc_cache:
                        mem_bytes = float(proc.memory_info().rss)
                        mem_str = format_size(mem_bytes)
                    else:
                        mem_bytes = 0.0
                        mem_str = "0 B"

                    if sel_pid == pid:
                        open_files_summary = get_process_open_files_summary(
                            proc,
                            cache=self.open_files_cache,
                            now_mono=now,
                            pid=pid,
                        )
                    else:
                        cached_of = self.open_files_cache.get(pid)
                        open_files_summary = cached_of[1] if cached_of is not None else "-"

                    entry: dict[str, Any] = {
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

                    if pid not in service_pids:
                        active_proc_rows.append(entry)

                except (psutil.NoSuchProcess, psutil.AccessDenied, AttributeError, OSError):
                    self.proc_cache.pop(pid, None)
                    self.prev_io_map.pop(pid, None)
                    self.last_active_map.pop(pid, None)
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
                metrics = proc_metrics_by_pid.get(spid)
                if not metrics:
                    continue

                active_service_rows.append(
                    {
                        "svc_name": svc["svc_name"],
                        "display_name": svc["display_name"],
                        "start_type": svc["start_type"],
                        "pid": spid,
                        "pid_str": str(spid),
                        "proc_name": metrics["name"],
                        "cpu": metrics["cpu"],
                        "cpu_str": metrics["cpu_str"],
                        "mem": metrics["mem"],
                        "mem_str": metrics["mem_str"],
                        "read_bps": metrics["read_bps"],
                        "read_str": metrics["read_str"],
                        "write_bps": metrics["write_bps"],
                        "write_str": metrics["write_str"],
                        "cum_write": metrics["cum_write"],
                        "cum_write_str": metrics["cum_write_str"],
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
                    f"pids_cleanup={pids_ms:.2f}ms | proc_loop({len(current_pids)})={proc_ms:.2f}ms | "
                    f"svc_rows={svc_rows_ms:.2f}ms | callafter={dispatch_ms:.2f}ms",
                    flush=True,
                )

            elapsed = time.monotonic() - loop_start
            sleep_time = max(0.05, (interval_ms / 1000.0) - elapsed)
            self.wake_event.clear()
            self.wake_event.wait(sleep_time)

    def _apply_poll_results(
        self,
        proc_rows: list[dict[str, Any]],
        svc_rows: list[dict[str, Any]],
        interval_ms: int,
        hold_seconds: int,
    ) -> None:
        if self.is_exiting:
            return

        threshold_bps = self._get_threshold_bytes_per_sec()
        alert_count = 0

        for r in proc_rows:
            if r["write_bps"] > threshold_bps:
                r["alert"] = True
                alert_count += 1

        for r in svc_rows:
            if r["write_bps"] > threshold_bps:
                r["alert"] = True
                alert_count += 1

        any_alert = alert_count > 0

        with self.lock:
            p_key, p_desc = self.proc_sort_key, self.proc_sort_desc
            s_key, s_desc = self.svc_sort_key, self.svc_sort_desc
            self.latest_proc_rows = [dict(r) for r in proc_rows]

        sorted_proc = self._sort_process_rows(proc_rows, p_key, p_desc)
        svc_rows.sort(key=self._get_svc_sort_key(s_key), reverse=s_desc)
        self.latest_svc_rows = [dict(r) for r in svc_rows]

        self.proc_list.set_rows(sorted_proc)
        self.svc_list.set_rows(svc_rows)
        self._refresh_detail_panel()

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
                self.status_badge.SetLabel(" 狀態：超過警報上限 ")
                self.status_badge.SetBackgroundColour(wx.Colour(220, 38, 38))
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
                self.status_badge.SetBackgroundColour(wx.Colour(22, 163, 74))
                parent = self.status_badge.GetParent()
                if parent is not None:
                    parent.Layout()
                self.last_badge_alert = False
            if self.tray_icon is not None:
                self.tray_icon.update_state(
                    is_alert=False,
                    tooltip=f"程序寫入監測正常 | 寫入上限：{limit_str}",
                )

    def _get_descendant_write_stats(self, root_pid: int) -> tuple[int, int, float, float]:
        """計算指定 PID 底下的 (直接子進程數, 全部子孫進程數, 子孫即時寫入速率加總, 子孫累積寫入加總)"""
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
            return f"0 (無/系統)"
        for r in self.latest_proc_rows:
            if r.get("pid") == ppid:
                return f"{r.get('name', '未知')} ({ppid})"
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
        """僅在詳細資訊面板顯示選取項目時查詢開啟檔案，並使用 TTL 快取"""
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
        summary = get_process_open_files_summary(
            proc,
            cache=self.open_files_cache,
            now_mono=now_mono,
            pid=pid,
        )
        return summary or fallback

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
                child_summary = f"子進程：{direct_cnt} 個 (含子孫共 {total_desc_cnt} 個)"
            else:
                child_summary = "子進程：0 個"
            text = (
                f"類型：一般程序 (Process)    | 警報狀態：{alert_text}\n"
                f"名稱：{row.get('name', '-')}    | PID：{pid}    | 父處理程序：{parent_label}    | 使用者：{row.get('username', '-')}\n"
                f"CPU：{row.get('cpu_str', '-')}    | 記憶體：{row.get('mem_str', '-')}    | "
                f"磁碟讀取：{row.get('read_str', '-')}    | 磁碟寫入：{row.get('write_str', '-')}    | 累積寫入：{cum_display_str}\n"
                f"{child_summary}\n"
                f"映像檔路徑：{exe_path}\n"
                f"開啟檔案：{self._resolve_detail_open_files(pid, str(row.get('open_files', '-')))}"
            )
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
            exe_path = self._get_exe_path_label(pid)
            alert_text = "超標警報" if row.get("alert") else "正常"
            text = (
                f"類型：系統服務 (Service)    | "
                f"啟動類型：{row.get('start_type', '-')}    | 警報狀態：{alert_text}\n"
                f"服務名稱：{row.get('svc_name', '-')}    | 顯示名稱：{row.get('display_name', '-')}    | "
                f"PID：{pid}    | 宿主程序：{row.get('proc_name', '-')}\n"
                f"CPU：{row.get('cpu_str', '-')}    | 記憶體：{row.get('mem_str', '-')}    | "
                f"磁碟讀取：{row.get('read_str', '-')}    | 磁碟寫入：{row.get('write_str', '-')}    | 累積寫入：{row.get('cum_write_str', '-')}\n"
                f"映像檔路徑：{exe_path}\n"
                f"開啟檔案：{self._resolve_detail_open_files(pid, str(row.get('open_files', '-')))}"
            )
            self.detail_text.SetValue(text)
            return

        self.detail_text.SetValue("點選上方「一般程序」或下方「系統服務」任一列，即可查看詳細資訊。")

    def handle_proc_selected(self, pid: int | None) -> None:
        if pid is not None:
            self.selected_source = "proc"
            self.selected_pid = pid
            self.selected_svc_name = None
            self._refresh_detail_panel()

    def on_proc_selected(self, event: wx.ListEvent) -> None:
        idx = event.GetIndex()
        if 0 <= idx < len(self.proc_list.rows):
            row = self.proc_list.rows[idx]
            pid_val = row.get("pid")
            if isinstance(pid_val, int):
                self.handle_proc_selected(pid_val)

    def on_svc_selected(self, event: wx.ListEvent) -> None:
        idx = event.GetIndex()
        if 0 <= idx < len(self.svc_list.rows):
            row = self.svc_list.rows[idx]
            self.selected_source = "svc"
            self.selected_svc_name = str(row.get("svc_name", ""))
            self.selected_pid = int(row.get("pid", 0))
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

    def on_close(self, event: wx.CloseEvent) -> None:
        self.force_close()

    def force_close(self) -> None:
        self.is_exiting = True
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
    app.MainLoop()
