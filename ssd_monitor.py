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

__version__ = "1.0.0"
APP_TITLE = "程序大量寫入監測工具"
ACTIVE_HOLD_SECONDS = 5.0  # 保留最近 5 秒內有讀寫活動的程序與服務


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


def get_process_open_files_summary(proc: psutil.Process, max_items: int = 2) -> str:
    """取得程序目前開啟的檔案完整路徑摘要"""
    try:
        open_files = proc.open_files()
        if not open_files:
            return "-"
        paths: list[str] = []
        for f in open_files:
            p = getattr(f, "path", None)
            if p and p not in paths:
                paths.append(p)
        if not paths:
            return "-"
        shown = paths[:max_items]
        extra = len(paths) - len(shown)
        suffix = f" (+{extra})" if extra > 0 else ""
        return "; ".join(shown) + suffix
    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
        return "-"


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
        val = self.rows[item].get(self.col_keys[column], "")
        return str(val)

    def OnGetItemAttr(self, item: int) -> wx.ItemAttr | None:
        if 0 <= item < len(self.rows) and self.rows[item].get("alert"):
            return self.alert_attr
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
    """上下分割視窗：直接監測各程序與服務的磁碟寫入速率與累積寫入"""

    tray_icon: SSDTrayIcon | None = None

    BASE_PROC_COLUMNS: list[tuple[str, int, wx.ListColumnFormat, str]] = [
        ("程序名稱 (Name)", 190, wx.LIST_FORMAT_LEFT, "name"),
        ("PID", 65, wx.LIST_FORMAT_RIGHT, "pid"),
        ("狀態 (Status)", 85, wx.LIST_FORMAT_LEFT, "status"),
        ("使用者名稱", 135, wx.LIST_FORMAT_LEFT, "username"),
        ("CPU", 65, wx.LIST_FORMAT_RIGHT, "cpu_str"),
        ("記憶體", 100, wx.LIST_FORMAT_RIGHT, "mem_str"),
        ("磁碟讀取", 105, wx.LIST_FORMAT_RIGHT, "read_str"),
        ("磁碟寫入", 105, wx.LIST_FORMAT_RIGHT, "write_str"),
        ("磁碟總計", 105, wx.LIST_FORMAT_RIGHT, "total_str"),
        ("累積寫入", 115, wx.LIST_FORMAT_RIGHT, "cum_write_str"),
    ]
    OPEN_FILE_PROC_COL: tuple[str, int, wx.ListColumnFormat, str] = (
        "開啟檔案路徑",
        320,
        wx.LIST_FORMAT_LEFT,
        "open_files",
    )

    BASE_SVC_COLUMNS: list[tuple[str, int, wx.ListColumnFormat, str]] = [
        ("服務名稱 (Service)", 155, wx.LIST_FORMAT_LEFT, "svc_name"),
        ("顯示名稱 (Display Name)", 200, wx.LIST_FORMAT_LEFT, "display_name"),
        ("服務狀態", 85, wx.LIST_FORMAT_LEFT, "svc_status"),
        ("啟動類型", 85, wx.LIST_FORMAT_LEFT, "start_type"),
        ("PID", 65, wx.LIST_FORMAT_RIGHT, "pid_str"),
        ("宿主程序", 120, wx.LIST_FORMAT_LEFT, "proc_name"),
        ("CPU", 60, wx.LIST_FORMAT_RIGHT, "cpu_str"),
        ("記憶體", 90, wx.LIST_FORMAT_RIGHT, "mem_str"),
        ("磁碟讀取", 95, wx.LIST_FORMAT_RIGHT, "read_str"),
        ("磁碟寫入", 95, wx.LIST_FORMAT_RIGHT, "write_str"),
        ("磁碟總計", 95, wx.LIST_FORMAT_RIGHT, "total_str"),
        ("累積寫入", 110, wx.LIST_FORMAT_RIGHT, "cum_write_str"),
    ]
    OPEN_FILE_SVC_COL: tuple[str, int, wx.ListColumnFormat, str] = (
        "開啟檔案路徑",
        300,
        wx.LIST_FORMAT_LEFT,
        "open_files",
    )

    def __init__(self) -> None:
        style = wx.DEFAULT_FRAME_STYLE | wx.MINIMIZE_BOX | wx.MAXIMIZE_BOX | wx.RESIZE_BORDER
        super().__init__(None, title=f"{APP_TITLE} v{__version__}", size=(1360, 780), style=style)

        self.admin_mode: bool = is_admin()
        self.frame_icon_normal = create_status_icon(is_alert=False)
        self.frame_icon_alert = create_status_icon(is_alert=True)
        self.SetIcon(self.frame_icon_normal)

        self.prev_io_map: dict[int, tuple[float, float, float]] = {}
        self.cum_write_map: dict[int, float] = {}
        self.last_active_map: dict[int, float] = {}
        self.proc_cache: dict[int, psutil.Process] = {}

        self.proc_sort_col: int = 7  # 預設依「磁碟寫入」由高到低排序
        self.proc_sort_desc: bool = True
        self.svc_sort_col: int = 9  # 預設依「磁碟寫入」由高到低排序
        self.svc_sort_desc: bool = True

        self.poll_interval_ms: int = 1000
        self.show_open_files: bool = False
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
        self.svc_list.Bind(wx.EVT_LIST_COL_CLICK, self.on_svc_col_click)

        self.worker_thread = threading.Thread(target=self._background_poll_loop, daemon=True)
        self.worker_thread.start()

    def _get_current_proc_columns(self, include_open_files: bool) -> list[tuple[str, int, wx.ListColumnFormat, str]]:
        cols = list(self.BASE_PROC_COLUMNS)
        if include_open_files:
            cols.append(self.OPEN_FILE_PROC_COL)
        return cols

    def _get_current_svc_columns(self, include_open_files: bool) -> list[tuple[str, int, wx.ListColumnFormat, str]]:
        cols = list(self.BASE_SVC_COLUMNS)
        if include_open_files:
            cols.append(self.OPEN_FILE_SVC_COL)
        return cols

    def _build_ui(self) -> None:
        panel = wx.Panel(self)
        main_sizer = wx.BoxSizer(wx.VERTICAL)

        top_box = wx.StaticBoxSizer(wx.VERTICAL, panel, "監測設定與權限控制")
        row1 = wx.BoxSizer(wx.HORIZONTAL)

        row1.Add(wx.StaticText(panel, label="寫入警報上限："), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.threshold_input = wx.TextCtrl(panel, value="5", size=(75, -1))
        row1.Add(self.threshold_input, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)

        self.unit_choice = wx.Choice(panel, choices=["KB/s", "MB/s"])
        self.unit_choice.SetSelection(1)
        row1.Add(self.unit_choice, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

        row1.Add(wx.StaticText(panel, label="週期 (ms)："), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.interval_spin = wx.SpinCtrl(
            panel,
            value="1000",
            min=50,
            max=3600000,
            initial=1000,
            size=(85, -1),
        )
        self.interval_spin.Bind(wx.EVT_SPINCTRL, self.on_interval_changed)
        self.interval_spin.Bind(wx.EVT_TEXT, self.on_interval_changed)
        row1.Add(self.interval_spin, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

        self.open_files_chk = wx.CheckBox(panel, label="顯示程序正在開啟的檔案")
        self.open_files_chk.SetValue(False)
        self.open_files_chk.Bind(wx.EVT_CHECKBOX, self.on_toggle_open_files)
        row1.Add(self.open_files_chk, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)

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
        self.splitter.SetMinimumPaneSize(140)

        top_pane = wx.Panel(self.splitter)
        top_pane_sizer = wx.BoxSizer(wx.VERTICAL)
        self.proc_header_label = wx.StaticText(
            top_pane,
            label=f"【一般程序 (Processes - 最近 {int(ACTIVE_HOLD_SECONDS)} 秒內活動)】",
        )
        self.proc_header_label.SetFont(font)
        top_pane_sizer.Add(self.proc_header_label, 0, wx.BOTTOM, 4)
        self.proc_list = VirtualDataListCtrl(top_pane, self._get_current_proc_columns(False))
        top_pane_sizer.Add(self.proc_list, 1, wx.EXPAND)
        top_pane.SetSizer(top_pane_sizer)

        bottom_pane = wx.Panel(self.splitter)
        bottom_pane_sizer = wx.BoxSizer(wx.VERTICAL)
        self.svc_header_label = wx.StaticText(
            bottom_pane,
            label=f"【系統服務 (Windows Services - 最近 {int(ACTIVE_HOLD_SECONDS)} 秒內活動)】",
        )
        self.svc_header_label.SetFont(font)
        bottom_pane_sizer.Add(self.svc_header_label, 0, wx.TOP | wx.BOTTOM, 4)
        self.svc_list = VirtualDataListCtrl(bottom_pane, self._get_current_svc_columns(False))
        bottom_pane_sizer.Add(self.svc_list, 1, wx.EXPAND)
        bottom_pane.SetSizer(bottom_pane_sizer)

        self.splitter.SplitHorizontally(top_pane, bottom_pane, sashPosition=310)
        main_sizer.Add(self.splitter, 1, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 8)
        panel.SetSizer(main_sizer)

    def on_reset_cum_write(self, event: wx.Event) -> None:
        with self.lock:
            for pid in list(self.cum_write_map.keys()):
                self.cum_write_map[pid] = 0.0
        self.wake_event.set()

    def on_toggle_open_files(self, event: wx.Event) -> None:
        enabled = bool(self.open_files_chk.GetValue())
        with self.lock:
            self.show_open_files = enabled
            max_proc_col = len(self._get_current_proc_columns(enabled)) - 1
            max_svc_col = len(self._get_current_svc_columns(enabled)) - 1
            if self.proc_sort_col > max_proc_col:
                self.proc_sort_col = 7
            if self.svc_sort_col > max_svc_col:
                self.svc_sort_col = 9

        self.proc_list.set_columns(self._get_current_proc_columns(enabled))
        self.svc_list.set_columns(self._get_current_svc_columns(enabled))
        self.proc_list.set_rows([])
        self.svc_list.set_rows([])
        self.wake_event.set()

    def _update_title_and_admin_ui(self) -> None:
        role_text = "系統管理員" if self.admin_mode else "一般權限"
        self.SetTitle(f"{APP_TITLE} v{__version__} [{role_text}]")
        if self.admin_mode:
            self.admin_btn.SetLabel("目前已是管理員權限")
            self.admin_btn.Enable(False)
        else:
            self.admin_btn.SetLabel("使用管理員權限重啟工具")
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
        try:
            val = int(self.interval_spin.GetValue())
            val = max(50, min(3600000, val))
            with self.lock:
                self.poll_interval_ms = val
            self.wake_event.set()
        except Exception:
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
            max_col = len(self._get_current_proc_columns(self.show_open_files)) - 1
            if col < 0 or col > max_col:
                return
            if col == self.proc_sort_col:
                self.proc_sort_desc = not self.proc_sort_desc
            else:
                self.proc_sort_col = col
                self.proc_sort_desc = col in (1, 4, 5, 6, 7, 8, 9)
            rows = list(self.proc_list.rows)
            sort_col = self.proc_sort_col
            sort_desc = self.proc_sort_desc

        if rows:
            rows.sort(key=self._get_proc_sort_key(sort_col), reverse=sort_desc)
            self.proc_list.set_rows(rows)

    def on_svc_col_click(self, event: wx.ListEvent) -> None:
        col = event.GetColumn()
        with self.lock:
            max_col = len(self._get_current_svc_columns(self.show_open_files)) - 1
            if col < 0 or col > max_col:
                return
            if col == self.svc_sort_col:
                self.svc_sort_desc = not self.svc_sort_desc
            else:
                self.svc_sort_col = col
                self.svc_sort_desc = col in (4, 6, 7, 8, 9, 10, 11)
            rows = list(self.svc_list.rows)
            sort_col = self.svc_sort_col
            sort_desc = self.svc_sort_desc

        if rows:
            rows.sort(key=self._get_svc_sort_key(sort_col), reverse=sort_desc)
            self.svc_list.set_rows(rows)

    @staticmethod
    def _get_proc_sort_key(col_idx: int):
        keys = [
            lambda r: str(r["name"]).lower(),
            lambda r: r["pid"],
            lambda r: str(r["status"]),
            lambda r: str(r["username"]).lower(),
            lambda r: r["cpu"],
            lambda r: r["mem"],
            lambda r: r["read_bps"],
            lambda r: r["write_bps"],
            lambda r: r["total_bps"],
            lambda r: r["cum_write"],
            lambda r: str(r["open_files"]).lower(),
        ]
        return keys[min(col_idx, len(keys) - 1)]

    @staticmethod
    def _get_svc_sort_key(col_idx: int):
        keys = [
            lambda r: str(r["svc_name"]).lower(),
            lambda r: str(r["display_name"]).lower(),
            lambda r: str(r["svc_status"]).lower(),
            lambda r: str(r["start_type"]).lower(),
            lambda r: r["pid"],
            lambda r: str(r["proc_name"]).lower(),
            lambda r: r["cpu"],
            lambda r: r["mem"],
            lambda r: r["read_bps"],
            lambda r: r["write_bps"],
            lambda r: r["total_bps"],
            lambda r: r["cum_write"],
            lambda r: str(r["open_files"]).lower(),
        ]
        return keys[min(col_idx, len(keys) - 1)]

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
                            "svc_status": str(info.get("status") or "unknown"),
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

        while not self.stop_event.is_set():
            loop_start = time.monotonic()
            now = loop_start

            with self.lock:
                include_open_files = self.show_open_files
                interval_ms = self.poll_interval_ms

            services = self._collect_windows_services()
            service_pids = {s["pid"] for s in services if s["pid"] > 0}

            current_pids = set(psutil.pids())
            with self.lock:
                for dead_pid in [pid for pid in self.cum_write_map if pid not in current_pids]:
                    self.cum_write_map.pop(dead_pid, None)
            for dead_pid in [pid for pid in self.prev_io_map if pid not in current_pids]:
                self.prev_io_map.pop(dead_pid, None)
                self.last_active_map.pop(dead_pid, None)
                self.proc_cache.pop(dead_pid, None)

            proc_metrics_by_pid: dict[int, dict[str, Any]] = {}
            active_proc_rows: list[dict[str, Any]] = []

            for pid in current_pids:
                if pid == 0 or self.stop_event.is_set():
                    continue
                try:
                    proc = self.proc_cache.get(pid)
                    if proc is None:
                        proc = psutil.Process(pid)
                        proc.cpu_percent(interval=None)
                        self.proc_cache[pid] = proc

                    with proc.oneshot():
                        io_counters = proc.io_counters()
                        read_bytes = float(io_counters.read_bytes)
                        write_bytes = float(io_counters.write_bytes)

                        read_bps = 0.0
                        write_bps = 0.0
                        write_delta = 0.0
                        if pid in self.prev_io_map:
                            prev_t, prev_r, prev_w = self.prev_io_map[pid]
                            dt = now - prev_t
                            if dt > 0.05:
                                read_bps = max(0.0, (read_bytes - prev_r) / dt)
                                write_delta = max(0.0, write_bytes - prev_w)
                                write_bps = write_delta / dt

                        self.prev_io_map[pid] = (now, read_bytes, write_bytes)

                        with self.lock:
                            cum_write = self.cum_write_map.get(pid, 0.0) + write_delta
                            self.cum_write_map[pid] = cum_write

                        total_bps = read_bps + write_bps

                        if read_bps > 0.0 or write_bps > 0.0:
                            self.last_active_map[pid] = now

                        last_act = self.last_active_map.get(pid)
                        if last_act is None or (now - last_act) > ACTIVE_HOLD_SECONDS:
                            self.last_active_map.pop(pid, None)
                            continue

                        name = proc.name() or f"PID {pid}"
                        status = str(proc.status() or "running")
                        try:
                            username = proc.username() or ("SYSTEM" if self.admin_mode else "受限/系統")
                        except (psutil.AccessDenied, psutil.NoSuchProcess):
                            username = "SYSTEM" if self.admin_mode else "受限/系統"

                        cpu_val = float(proc.cpu_percent(interval=None)) / num_cpus
                        mem_bytes = float(proc.memory_info().rss)

                    open_files_summary = get_process_open_files_summary(proc) if include_open_files else "-"

                    entry: dict[str, Any] = {
                        "name": name,
                        "pid": pid,
                        "status": status,
                        "username": username,
                        "cpu": cpu_val,
                        "cpu_str": f"{cpu_val:.1f}%",
                        "mem": mem_bytes,
                        "mem_str": format_size(mem_bytes),
                        "read_bps": read_bps,
                        "read_str": format_rate(read_bps),
                        "write_bps": write_bps,
                        "write_str": format_rate(write_bps),
                        "total_bps": total_bps,
                        "total_str": format_rate(total_bps),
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
                        "svc_status": svc["svc_status"],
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
                        "total_bps": metrics["total_bps"],
                        "total_str": metrics["total_str"],
                        "cum_write": metrics["cum_write"],
                        "cum_write_str": metrics["cum_write_str"],
                        "open_files": metrics["open_files"],
                        "alert": False,
                    }
                )

            if not self.stop_event.is_set():
                wx.CallAfter(
                    self._apply_poll_results,
                    active_proc_rows,
                    active_service_rows,
                    interval_ms,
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
            p_col, p_desc = self.proc_sort_col, self.proc_sort_desc
            s_col, s_desc = self.svc_sort_col, self.svc_sort_desc

        proc_rows.sort(key=self._get_proc_sort_key(p_col), reverse=p_desc)
        svc_rows.sort(key=self._get_svc_sort_key(s_col), reverse=s_desc)

        self.proc_list.set_rows(proc_rows)
        self.svc_list.set_rows(svc_rows)

        hold_sec_int = int(ACTIVE_HOLD_SECONDS)
        self.proc_header_label.SetLabel(
            f"【一般程序 (Processes - 最近 {hold_sec_int} 秒內活動)】共 {len(proc_rows)} 個"
        )
        self.svc_header_label.SetLabel(
            f"【系統服務 (Windows Services - 最近 {hold_sec_int} 秒內活動)】共 {len(svc_rows)} 個"
        )

        limit_str = "未啟用" if threshold_bps == float("inf") else format_rate(threshold_bps)
        self.status_info_label.SetLabel(
            f"週期：{interval_ms} ms | 寫入警報上限：{limit_str} | 寫入超標項目：{alert_count} 個"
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
