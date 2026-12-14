import os
import sys
import time
import ctypes
import threading
import psutil
import wx
import wx.adv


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


def create_status_icon(is_alert: bool) -> wx.Icon:
    """動態產生綠色（正常）或紅色（超過警報上限）系統匣圖示"""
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


class VirtualProcessListCtrl(wx.ListCtrl):
    """採用 wx.LC_VIRTUAL 的高效能虛擬列表，僅繪製可見範圍內的列"""

    def __init__(self, parent, columns):
        super().__init__(
            parent,
            style=wx.LC_REPORT | wx.LC_VIRTUAL | wx.LC_SINGLE_SEL | wx.BORDER_SUNKEN,
        )
        self.rows: list[dict] = []
        self.alert_attr = wx.ItemAttr()
        self.alert_attr.SetBackgroundColour(wx.Colour(254, 226, 226))
        self.alert_attr.SetTextColour(wx.Colour(153, 27, 27))

        for idx, (col_name, width, fmt) in enumerate(columns):
            self.InsertColumn(idx, col_name, format=fmt, width=width)

    def set_rows(self, rows: list[dict]):
        self.rows = rows
        self.SetItemCount(len(rows))
        if rows:
            self.RefreshItems(0, len(rows) - 1)
        else:
            self.Refresh()

    def OnGetItemText(self, item: int, column: int) -> str:
        if item < 0 or item >= len(self.rows):
            return ""
        r = self.rows[item]
        if column == 0:
            return r["name"]
        if column == 1:
            return str(r["pid"])
        if column == 2:
            return r["status"]
        if column == 3:
            return r["username"]
        if column == 4:
            return r["cpu_str"]
        if column == 5:
            return r["mem_str"]
        if column == 6:
            return r["read_str"]
        if column == 7:
            return r["write_str"]
        if column == 8:
            return r["total_str"]
        return ""

    def OnGetItemAttr(self, item: int):
        if 0 <= item < len(self.rows) and self.rows[item]["alert"]:
            return self.alert_attr
        return None


class SSDTrayIcon(wx.adv.TaskBarIcon):
    """右下角系統匣圖示（快取綠/紅圖示避免重複建立）"""

    ID_RESTORE = wx.NewIdRef()
    ID_ADMIN = wx.NewIdRef()
    ID_EXIT = wx.NewIdRef()

    def __init__(self, frame: "SSDTaskManagerFrame"):
        super().__init__()
        self.frame = frame
        self.icon_normal = create_status_icon(is_alert=False)
        self.icon_alert = create_status_icon(is_alert=True)
        self.current_alert = None
        self.last_tooltip = ""
        self.update_state(is_alert=False, tooltip="SSD 監測工具 - 正常")

        self.Bind(wx.adv.EVT_TASKBAR_LEFT_DCLICK, self.on_restore)
        self.Bind(wx.EVT_MENU, self.on_restore, id=self.ID_RESTORE)
        self.Bind(wx.EVT_MENU, self.on_admin, id=self.ID_ADMIN)
        self.Bind(wx.EVT_MENU, self.on_exit, id=self.ID_EXIT)

    def update_state(self, is_alert: bool, tooltip: str):
        if self.current_alert != is_alert or self.last_tooltip != tooltip:
            icon = self.icon_alert if is_alert else self.icon_normal
            self.SetIcon(icon, tooltip)
            self.current_alert = is_alert
            self.last_tooltip = tooltip

    def CreatePopupMenu(self) -> wx.Menu:
        menu = wx.Menu()
        menu.Append(self.ID_RESTORE, "還原視窗")
        if not is_admin():
            menu.Append(self.ID_ADMIN, "使用管理員權限重啟工具")
        menu.AppendSeparator()
        menu.Append(self.ID_EXIT, "結束工具")
        return menu

    def on_restore(self, event):
        self.frame.restore_from_tray()

    def on_admin(self, event):
        self.frame.prompt_and_relaunch_admin(force_prompt=False)

    def on_exit(self, event):
        self.frame.force_close()


class SSDTaskManagerFrame(wx.Frame):
    """Windows 工作管理員風格的 SSD 讀/寫監測主視窗"""

    COLUMNS = [
        ("程序名稱 (Name)", 210, wx.LIST_FORMAT_LEFT),
        ("PID", 75, wx.LIST_FORMAT_RIGHT),
        ("狀態 (Status)", 95, wx.LIST_FORMAT_LEFT),
        ("使用者名稱", 145, wx.LIST_FORMAT_LEFT),
        ("CPU", 75, wx.LIST_FORMAT_RIGHT),
        ("記憶體 (Memory)", 115, wx.LIST_FORMAT_RIGHT),
        ("磁碟讀取", 115, wx.LIST_FORMAT_RIGHT),
        ("磁碟寫入", 115, wx.LIST_FORMAT_RIGHT),
        ("磁碟總計", 115, wx.LIST_FORMAT_RIGHT),
    ]

    def __init__(self):
        style = wx.DEFAULT_FRAME_STYLE | wx.MINIMIZE_BOX | wx.MAXIMIZE_BOX | wx.RESIZE_BORDER
        super().__init__(None, title="SSD 讀/寫程序監測工具 (Task Manager)", size=(1060, 660), style=style)

        self.admin_mode = is_admin()
        self.prev_io_map: dict[int, tuple[float, int, int]] = {}
        self.proc_cache: dict[int, psutil.Process] = {}
        self.sort_col = 8
        self.sort_desc = True
        self.c_drive_warned = False
        self.is_exiting = False
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.last_badge_alert = None

        self._build_ui()
        self.tray_icon = SSDTrayIcon(self)
        self._update_title_and_admin_ui()

        self.Bind(wx.EVT_ICONIZE, self.on_minimize)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.list_ctrl.Bind(wx.EVT_LIST_COL_CLICK, self.on_col_click)

        wx.CallAfter(self._check_c_drive_uac_if_needed)

        # 啟動背景採集執行緒，完全不阻塞 UI 拖曳與操作
        self.worker_thread = threading.Thread(target=self._background_poll_loop, daemon=True)
        self.worker_thread.start()

    def _build_ui(self):
        panel = wx.Panel(self)
        main_sizer = wx.BoxSizer(wx.VERTICAL)

        top_box = wx.StaticBoxSizer(wx.VERTICAL, panel, "監測設定與權限控制")
        row1 = wx.BoxSizer(wx.HORIZONTAL)

        drives = self._get_available_drives()
        row1.Add(wx.StaticText(panel, label="目標 SSD 磁碟："), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.drive_choice = wx.Choice(panel, choices=drives)
        if "C:\\" in drives:
            self.drive_choice.SetStringSelection("C:\\")
        elif drives:
            self.drive_choice.SetSelection(0)
        self.drive_choice.Bind(wx.EVT_CHOICE, self.on_drive_changed)
        row1.Add(self.drive_choice, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 18)

        row1.Add(wx.StaticText(panel, label="讀/寫警報上限："), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.threshold_input = wx.TextCtrl(panel, value="500", size=(85, -1))
        row1.Add(self.threshold_input, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)

        self.unit_choice = wx.Choice(panel, choices=["KB/s", "MB/s", "GB/s"])
        self.unit_choice.SetSelection(1)
        row1.Add(self.unit_choice, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 18)

        self.admin_btn = wx.Button(panel, label="使用管理員權限重啟工具")
        self.admin_btn.Bind(wx.EVT_BUTTON, self.on_admin_btn_click)
        row1.Add(self.admin_btn, 0, wx.ALIGN_CENTER_VERTICAL)

        top_box.Add(row1, 0, wx.ALL | wx.EXPAND, 8)
        main_sizer.Add(top_box, 0, wx.ALL | wx.EXPAND, 8)

        summary_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.summary_label = wx.StaticText(panel, label="正在初始化 SSD I/O 數據...")
        font = self.summary_label.GetFont()
        font.MakeBold()
        self.summary_label.SetFont(font)
        summary_sizer.Add(self.summary_label, 1, wx.ALIGN_CENTER_VERTICAL)

        self.status_badge = wx.StaticText(panel, label=" 狀態：正常 ")
        self.status_badge.SetBackgroundColour(wx.Colour(22, 163, 74))
        self.status_badge.SetForegroundColour(wx.WHITE)
        self.status_badge.SetFont(font)
        summary_sizer.Add(self.status_badge, 0, wx.ALIGN_CENTER_VERTICAL)
        main_sizer.Add(summary_sizer, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 8)

        self.list_ctrl = VirtualProcessListCtrl(panel, self.COLUMNS)
        main_sizer.Add(self.list_ctrl, 1, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 8)
        panel.SetSizer(main_sizer)

    def _get_available_drives(self) -> list[str]:
        drives = []
        for part in psutil.disk_partitions(all=False):
            if "fixed" in part.opts.lower() or os.path.exists(part.mountpoint):
                drives.append(part.mountpoint)
        if not drives:
            drives = ["C:\\"]
        return sorted(set(drives))

    def _update_title_and_admin_ui(self):
        role_text = "系統管理員" if self.admin_mode else "一般權限"
        self.SetTitle(f"SSD 讀/寫程序監測工具 [{role_text}]")
        if self.admin_mode:
            self.admin_btn.SetLabel("目前已是管理員權限")
            self.admin_btn.Enable(False)
        else:
            self.admin_btn.SetLabel("使用管理員權限重啟工具")
            self.admin_btn.Enable(True)

    def _requires_admin_for_drive(self, drive_path: str) -> bool:
        norm = os.path.abspath(drive_path).upper()
        if norm.startswith("C:\\"):
            return os.path.isdir("C:\\Windows")
        return False

    def _check_c_drive_uac_if_needed(self):
        selected_drive = self.drive_choice.GetStringSelection()
        if self._requires_admin_for_drive(selected_drive) and not self.admin_mode and not self.c_drive_warned:
            self.c_drive_warned = True
            self.prompt_and_relaunch_admin(force_prompt=True)

    def prompt_and_relaunch_admin(self, force_prompt: bool = True):
        if self.admin_mode:
            wx.MessageBox("目前已經以系統管理員權限執行。", "權限狀態", wx.OK | wx.ICON_INFORMATION, self)
            return

        if force_prompt:
            dlg = wx.MessageDialog(
                self,
                "您目前選擇了 C 磁區（偵測到 Windows 目錄），部分系統程序與磁碟計數器需要系統管理員 (UAC) 權限才能完整存取。\n\n"
                "請按下「是」或使用工具列中的「使用管理員權限重啟工具」重新啟動。",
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

    def on_drive_changed(self, event):
        self._check_c_drive_uac_if_needed()

    def on_admin_btn_click(self, event):
        self.prompt_and_relaunch_admin(force_prompt=False)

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
            "GB/s": 1024.0**3,
        }.get(unit, 1024.0**2)
        return val * multiplier

    def on_col_click(self, event):
        col = event.GetColumn()
        with self.lock:
            if col == self.sort_col:
                self.sort_desc = not self.sort_desc
            else:
                self.sort_col = col
                self.sort_desc = col in (1, 4, 5, 6, 7, 8)
            current_rows = list(self.list_ctrl.rows)
            sort_col = self.sort_col
            sort_desc = self.sort_desc

        if current_rows:
            current_rows.sort(key=self._get_sort_key(sort_col), reverse=sort_desc)
            self.list_ctrl.set_rows(current_rows)

    @staticmethod
    def _get_sort_key(col_idx: int):
        sort_keys = [
            lambda r: r["name"].lower(),
            lambda r: r["pid"],
            lambda r: r["status"],
            lambda r: r["username"].lower(),
            lambda r: r["cpu"],
            lambda r: r["mem"],
            lambda r: r["read_bps"],
            lambda r: r["write_bps"],
            lambda r: r["total_bps"],
        ]
        return sort_keys[col_idx]

    def _background_poll_loop(self):
        """背景執行緒每 1 秒採集系統程序 I/O，不阻塞 UI 主執行緒"""
        num_cpus = psutil.cpu_count(logical=True) or 1

        while not self.stop_event.is_set():
            loop_start = time.monotonic()
            now = loop_start

            current_pids = set(psutil.pids())
            # 清理已結束程序的快取
            for stale_pid in [pid for pid in self.proc_cache if pid not in current_pids]:
                del self.proc_cache[stale_pid]
                self.prev_io_map.pop(stale_pid, None)

            raw_rows = []
            total_read_bps = 0.0
            total_write_bps = 0.0

            for pid in current_pids:
                if pid == 0 or self.stop_event.is_set():
                    continue
                try:
                    proc = self.proc_cache.get(pid)
                    if proc is None:
                        proc = psutil.Process(pid)
                        # 首次初始化 cpu_percent 基準
                        proc.cpu_percent(interval=None)
                        self.proc_cache[pid] = proc

                    with proc.oneshot():
                        io_counters = proc.io_counters()
                        read_bytes = float(io_counters.read_bytes)
                        write_bytes = float(io_counters.write_bytes)

                        read_bps = 0.0
                        write_bps = 0.0
                        if pid in self.prev_io_map:
                            prev_t, prev_r, prev_w = self.prev_io_map[pid]
                            dt = now - prev_t
                            if dt > 0.05:
                                read_bps = max(0.0, (read_bytes - prev_r) / dt)
                                write_bps = max(0.0, (write_bytes - prev_w) / dt)

                        self.prev_io_map[pid] = (now, read_bytes, write_bytes)
                        total_bps = read_bps + write_bps
                        total_read_bps += read_bps
                        total_write_bps += write_bps

                        name = proc.name() or f"PID {pid}"
                        status = str(proc.status() or "running")
                        try:
                            username = proc.username() or ("SYSTEM" if self.admin_mode else "受限/系統")
                        except (psutil.AccessDenied, psutil.NoSuchProcess):
                            username = "SYSTEM" if self.admin_mode else "受限/系統"

                        cpu_val = float(proc.cpu_percent(interval=None)) / num_cpus
                        mem_bytes = float(proc.memory_info().rss)

                    raw_rows.append(
                        {
                            "name": name,
                            "pid": pid,
                            "status": status,
                            "username": username,
                            "cpu": cpu_val,
                            "cpu_str": f"{cpu_val:.1f}%",
                            "mem": mem_bytes,
                            "mem_str": format_rate(mem_bytes).replace("/s", ""),
                            "read_bps": read_bps,
                            "read_str": format_rate(read_bps),
                            "write_bps": write_bps,
                            "write_str": format_rate(write_bps),
                            "total_bps": total_bps,
                            "total_str": format_rate(total_bps),
                            "alert": False,
                        }
                    )
                except (psutil.NoSuchProcess, psutil.AccessDenied, AttributeError, OSError):
                    self.proc_cache.pop(pid, None)
                    self.prev_io_map.pop(pid, None)
                    continue

            if not self.stop_event.is_set():
                wx.CallAfter(self._apply_poll_results, raw_rows, total_read_bps, total_write_bps)

            elapsed = time.monotonic() - loop_start
            sleep_time = max(0.1, 1.0 - elapsed)
            self.stop_event.wait(sleep_time)

    def _apply_poll_results(self, rows: list[dict], total_read_bps: float, total_write_bps: float):
        """在主執行緒快速套用虛擬列表與狀態列（耗時 < 2ms）"""
        if self.is_exiting:
            return

        threshold_bps = self._get_threshold_bytes_per_sec()
        selected_drive = self.drive_choice.GetStringSelection()
        any_alert = (total_read_bps > threshold_bps) or (total_write_bps > threshold_bps)

        for r in rows:
            if (r["read_bps"] > threshold_bps) or (r["write_bps"] > threshold_bps):
                r["alert"] = True
                any_alert = True

        with self.lock:
            sort_col = self.sort_col
            sort_desc = self.sort_desc

        rows.sort(key=self._get_sort_key(sort_col), reverse=sort_desc)
        self.list_ctrl.set_rows(rows)

        limit_str = "未啟用" if threshold_bps == float("inf") else format_rate(threshold_bps)
        self.summary_label.SetLabel(
            f"磁碟：{selected_drive} | 讀取：{format_rate(total_read_bps)} | "
            f"寫入：{format_rate(total_write_bps)} | 警報上限：{limit_str}"
        )

        if any_alert:
            if self.last_badge_alert is not True:
                self.status_badge.SetLabel(" 狀態：超過警報上限 ")
                self.status_badge.SetBackgroundColour(wx.Colour(220, 38, 38))
                self.status_badge.GetParent().Layout()
                self.last_badge_alert = True
            self.tray_icon.update_state(
                is_alert=True,
                tooltip=f"SSD 警報！讀 {format_rate(total_read_bps)} / 寫 {format_rate(total_write_bps)}（已超標）",
            )
        else:
            if self.last_badge_alert is not False:
                self.status_badge.SetLabel(" 狀態：正常 ")
                self.status_badge.SetBackgroundColour(wx.Colour(22, 163, 74))
                self.status_badge.GetParent().Layout()
                self.last_badge_alert = False
            self.tray_icon.update_state(
                is_alert=False,
                tooltip=f"SSD 監測正常 | 讀 {format_rate(total_read_bps)} / 寫 {format_rate(total_write_bps)}",
            )

    def on_minimize(self, event):
        if event.IsIconized() and not self.is_exiting:
            self.Hide()
        event.Skip()

    def restore_from_tray(self):
        if not self.IsShown():
            self.Show()
        if self.IsIconized():
            self.Iconize(False)
        self.Raise()

    def on_close(self, event):
        self.force_close()

    def force_close(self):
        self.is_exiting = True
        self.stop_event.set()
        if hasattr(self, "tray_icon") and self.tray_icon:
            self.tray_icon.RemoveIcon()
            self.tray_icon.Destroy()
            self.tray_icon = None
        self.Destroy()


class SSDMonitorApp(wx.App):
    def OnInit(self):
        frame = SSDTaskManagerFrame()
        frame.Show()
        return True


if __name__ == "__main__":
    app = SSDMonitorApp(False)
    app.MainLoop()
