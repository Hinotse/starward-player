"""Dark, Traditional Chinese (Taiwan) interface for Starward Player."""

from collections import deque
from datetime import datetime
from pathlib import Path
import copy
import json
import os
import queue
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from automatic_flow import MODE_LABELS
from update_service import UpdateService, ERRORS, RELEASES_URL
from app_paths import app_root
from sound_library import FOLDERS, apply_folder_lists, ensure_folders
from steam_setup import executable_path, steam_launch_option


BG = "#0d131b"
SIDE = "#101923"
PANEL = "#151f2b"
INPUT = "#0f1822"
HOVER = "#203142"
LINE = "#283647"
TEXT = "#eef4fa"
MUTED = "#95a6ba"
QUIET = "#60768c"
ACCENT = "#77e0cb"
ACCENT_BG = "#1c3c3b"
RED = "#ee91a4"
FONT = "Microsoft JhengHei UI"
STATES = [
    ("LOBBY", "大廳", "待在大廳時的配樂"),
    ("MATCHING", "配對中", "尋找對手時的配樂"),
    ("PREPARE", "確認對戰", "確認加入對戰時的配樂"),
    ("BAN", "禁用與選角", "禁用角色與選角時的配樂"),
    ("LOADING", "載入中", "進入戰場前的配樂"),
    ("IN_GAME", "對戰中", "每場對戰的主要配樂"),
    ("RESULT_WIN", "勝利", "最後一次擊倒後播放一次"),
    ("RESULT_LOSE", "敗北", "最後一次擊倒後播放一次"),
]
LABELS = {key: label for key, label, _ in STATES}


def time_text(seconds):
    if seconds is None or seconds < 0:
        return "--:--"
    seconds = int(seconds)
    return f"{seconds//60}:{seconds%60:02}"


class PlayerWindow:
    def __init__(self, core, config, config_path, dry_run=False, preview=False):
        self.core = core
        self.config = config
        self.config["monitor_mode"] = "auto"
        self.config.setdefault("battle_shuffle", True)
        self.config.setdefault("check_updates_on_start", True)
        self.config_path = Path(config_path)
        self.sound_root = Path(config.get("_sound_root", app_root()/"Sound"))
        apply_folder_lists(self.config, self.sound_root)
        self.folder_signature = None
        self.next_library_scan = 0
        self.updates = UpdateService(app_root(), self.config_path.parent)
        self.update_close_pending = False
        self.lifecycle = None
        self.preview = preview
        self.closed = False
        self.native_icons = []
        self.native_icons_applied = False
        self.root = tk.Tk()
        self.root.title("Starward Player｜星之翼配樂")
        self.root.configure(bg=BG)
        width = int(config.get("modern_window_width", 1080))
        height = int(config.get("modern_window_height", 760))
        self.root.geometry(f"{max(980,width)}x{max(740,height)}")
        self.root.minsize(980, 740)
        self.root.option_add("*Font", (FONT, 10))
        self.root.option_add("*tearOff", False)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        if config.get("_minimize_after_update"):
            self.root.iconify()
        self.events = queue.Queue()
        self.history = deque(maxlen=4)
        self.durations = {}
        self.selected_state = "IN_GAME"
        self.view = "overview"
        self.volume_job = None
        self.last_track = None
        self.last_connection = None
        self.last_obs = None
        self.listening = bool(config.get("direct_auto_start", True)) and not preview
        self.monitor = core.LogBgmMonitor(config, on_event=self.events.put, dry_run=dry_run, base_dir=self.config_path.parent)
        self.monitor.direct_commands = queue.Queue()
        self.monitor.direct_listening = self.listening
        self._style()
        self._icon()
        self._build()
        self.monitor.start()
        self._activity("已開啟播放器")
        self.root.after(100, self._poll)
        self.root.after(100, self._dark_title)
        self.root.after(120, self._apply_native_icons)
        self.root.bind("<space>", self._space)
        self.root.bind("<Control-o>", lambda _: self.open_music_folder())
        if not preview and not dry_run and self.config_path.parent.name == "profile" and config["check_updates_on_start"]:
            self.root.after(2000, self.check_updates)

    def _style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("SW.Horizontal.TProgressbar", background=ACCENT, troughcolor=LINE, borderwidth=0, lightcolor=ACCENT, darkcolor=ACCENT)
        style.configure("SW.Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, borderwidth=0, bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL, rowheight=38, font=(FONT, 10))
        style.layout("SW.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure("SW.Treeview.Heading", background=INPUT, foreground=MUTED, relief="flat", font=(FONT, 9), padding=(10, 10))
        style.map("SW.Treeview", background=[("selected", "#25463f")], foreground=[("selected", "#d9fff3")])
        style.map("SW.Treeview.Heading", background=[("active", HOVER)])
        style.configure("SW.Vertical.TScrollbar", troughcolor=INPUT, background=LINE, borderwidth=0, bordercolor=PANEL, lightcolor=LINE, darkcolor=LINE, arrowcolor=MUTED)

    def _icon(self):
        from support_paths import bundle_root
        assets = bundle_root()/"assets"
        try:
            self.app_icon = tk.PhotoImage(file=str(assets/"app-icon-64.png"))
            if os.name == "nt":
                self.root.iconbitmap(default=str(assets/"app-icon.ico"))
            self.root.iconphoto(True, self.app_icon)
            self.icon_loaded = True
            return
        except (tk.TclError, OSError):
            self.icon_loaded = False
        icon = tk.PhotoImage(width=48, height=48)
        icon.put(SIDE, to=(0, 0, 48, 48))
        for x, height in [(10, 13), (17, 23), (24, 31), (31, 19), (38, 9)]:
            icon.put(ACCENT, to=(x, (48-height)//2, x+3, (48+height)//2))
        self.root.iconphoto(True, icon)
        self.app_icon = icon

    def _dark_title(self):
        try:
            import ctypes as c
            user = c.WinDLL("user32")
            user.GetAncestor.argtypes = [c.c_void_p, c.c_uint]
            user.GetAncestor.restype = c.c_void_p
            hwnd = user.GetAncestor(self.root.winfo_id(), 2)
            dwm = c.WinDLL("dwmapi")
            dwm.DwmSetWindowAttribute.argtypes = [c.c_void_p, c.c_uint, c.c_void_p, c.c_uint]
            value = c.c_int(1)
            dwm.DwmSetWindowAttribute(hwnd, 20, c.byref(value), c.sizeof(value))
        except Exception:
            pass

    def _apply_native_icons(self):
        if self.closed or os.name != "nt":
            return
        import ctypes as c
        from support_paths import bundle_root
        user = c.WinDLL("user32", use_last_error=True)
        user.GetAncestor.argtypes = [c.c_void_p, c.c_uint]
        user.GetAncestor.restype = c.c_void_p
        user.LoadImageW.argtypes = [c.c_void_p, c.c_wchar_p, c.c_uint, c.c_int, c.c_int, c.c_uint]
        user.LoadImageW.restype = c.c_void_p
        user.SendMessageW.argtypes = [c.c_void_p, c.c_uint, c.c_size_t, c.c_ssize_t]
        user.SendMessageW.restype = c.c_ssize_t
        hwnd = user.GetAncestor(self.root.winfo_id(), 2)
        for kind, size in ((0, 16), (1, 32)):
            icon = user.LoadImageW(None, str(bundle_root()/"assets/app-icon.ico"), 1, size, size, 0x10)
            if not icon:
                return
            user.SendMessageW(hwnd, 0x80, kind, icon)
            self.native_icons.append(icon)
            if user.SendMessageW(hwnd, 0x7f, kind, 0) != icon:
                return
        self.native_icons_applied = True

    def text(self, parent, text="", size=10, color=TEXT, bold=False, **kwargs):
        return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=color, font=(FONT, size, "bold" if bold else "normal"), **kwargs)

    def button(self, parent, text, command, primary=False, small=False, **kwargs):
        return tk.Button(parent, text=text, command=command, font=(FONT, 9 if small else 10, "bold" if primary else "normal"),
                         bg=ACCENT if primary else HOVER, fg=BG if primary else TEXT,
                         activebackground="#a2efdf" if primary else "#2c4256", activeforeground=BG if primary else TEXT,
                         relief="flat", bd=0, cursor="hand2", padx=14, pady=8 if small else 10,
                         highlightthickness=0, disabledforeground=QUIET, **kwargs)

    def card(self, parent, **kwargs):
        return tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1, padx=20, pady=14, **kwargs)

    def _build(self):
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)
        sidebar = tk.Frame(self.root, bg=SIDE, width=184)
        sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.columnconfigure(0, weight=1)
        sidebar.rowconfigure(6, weight=1)
        brand = tk.Frame(sidebar, bg=SIDE)
        brand.grid(row=0, column=0, sticky="ew", padx=22, pady=(30, 32))
        if self.icon_loaded:
            self.brand_icon = self.app_icon.subsample(2, 2)
            tk.Label(brand, image=self.brand_icon, bg=SIDE, bd=0).pack(anchor="w", pady=(0, 8))
        self.text(brand, "Starward", 18, ACCENT, True).pack(anchor="w")
        self.text(brand, "Player", 13, TEXT, True).pack(anchor="w", pady=(0, 10))
        self.text(brand, "星之翼自訂配樂", 9, MUTED).pack(anchor="w")
        self.nav_buttons = {}
        for row, (key, label) in enumerate([("overview", "播放總覽"), ("playlists", "音樂資料夾"), ("settings", "偏好設定"), ("steam", "Steam 啟動"), ("updates", "軟體更新")], 1):
            button = self.button(sidebar, label, lambda k=key: self.show(k), anchor="w")
            button.grid(row=row, column=0, sticky="ew", padx=12, pady=4)
            self.nav_buttons[key] = button
        status = tk.Frame(sidebar, bg=SIDE)
        status.grid(row=7, column=0, sticky="ew", padx=22, pady=24)
        self.text(status, "即時勝敗", 10, TEXT, True).pack(anchor="w")
        self.connection_label = self.text(status, "● 等待遊戲", 9, MUTED, wraplength=145, justify="left")
        self.connection_label.pack(anchor="w", pady=(8, 7))
        self.text(status, "繁體中文 · 台灣", 8, QUIET).pack(anchor="w")
        self.work = tk.Frame(self.root, bg=BG, padx=26, pady=22)
        self.work.grid(row=0, column=1, sticky="nsew")
        self.work.columnconfigure(0, weight=1)
        self.work.rowconfigure(1, weight=1)
        top = tk.Frame(self.work, bg=BG)
        top.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        top.columnconfigure(0, weight=1)
        self.heading = self.text(top, "播放總覽", 21, TEXT, True)
        self.heading.grid(row=0, column=0, sticky="w")
        self.subtitle = self.text(top, "讓配樂跟上每一場對戰。", 10, MUTED)
        self.subtitle.grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.views = tk.Frame(self.work, bg=BG)
        self.views.grid(row=1, column=0, sticky="nsew")
        self.views.rowconfigure(0, weight=1)
        self.views.columnconfigure(0, weight=1)
        self.overview = tk.Frame(self.views, bg=BG)
        self.playlists_view = tk.Frame(self.views, bg=BG)
        self.settings_view = tk.Frame(self.views, bg=BG)
        self.updates_view = tk.Frame(self.views, bg=BG)
        self.steam_view = tk.Frame(self.views, bg=BG)
        self.pages = {"overview": self.overview, "playlists": self.playlists_view, "settings": self.settings_view, "steam": self.steam_view, "updates": self.updates_view}
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")
        self._overview()
        self._playlists()
        self._settings()
        self._steam_page()
        self._updates_page()
        self._transport()
        self.show("overview")

    def _art(self, parent, size=106):
        canvas = tk.Canvas(parent, width=size, height=size, bg="#183431", bd=0, highlightthickness=0)
        canvas.create_oval(15, 15, size-15, size-15, outline="#2d5e55", width=1)
        heights = [18, 34, 52, 66, 43, 26, 14]
        for index, height in enumerate(heights):
            x = size/2 - 27 + index*8
            canvas.create_line(x, (size-height)/2, x, (size+height)/2, fill=ACCENT if index < 4 else "#4eaa98", width=4, capstyle="round")
        return canvas

    def _overview(self):
        page = self.overview
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        now = self.card(page)
        now.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        now.columnconfigure(1, weight=1)
        self._art(now, size=90).grid(row=0, column=0, rowspan=3, padx=(0, 23), sticky="n")
        self.now_badge = self.text(now, "目前播放  /  等待配樂", 9, ACCENT, True)
        self.now_badge.grid(row=0, column=1, sticky="w", pady=(4, 8))
        self.now_title = self.text(now, "準備好你的下一場對戰", 19, TEXT, True, anchor="w")
        self.now_title.grid(row=1, column=1, sticky="ew")
        self.now_detail = self.text(now, "啟動遊戲後，將依進度自動播放配樂。", 10, MUTED, anchor="w")
        self.now_detail.grid(row=2, column=1, sticky="w", pady=(8, 4))
        progress = tk.Frame(now, bg=PANEL)
        progress.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        progress.columnconfigure(1, weight=1)
        self.elapsed_label = self.text(progress, "0:00", 9, MUTED)
        self.elapsed_label.grid(row=0, column=0, padx=(0, 12))
        self.progress = tk.DoubleVar(value=0)
        self.progress_canvas = tk.Canvas(progress, height=5, bg=LINE, bd=0, highlightthickness=0)
        self.progress_canvas.grid(row=0, column=1, sticky="ew")
        self.progress_fill = self.progress_canvas.create_rectangle(0, 0, 0, 5, fill=ACCENT, outline="")
        self.progress.trace_add("write", lambda *_: self._draw_progress())
        self.progress_canvas.bind("<Configure>", lambda _: self._draw_progress())
        self.duration_label = self.text(progress, "--:--", 9, MUTED)
        self.duration_label.grid(row=0, column=2, padx=(12, 0))
        bottom = tk.Frame(page, bg=BG)
        bottom.grid(row=1, column=0, sticky="nsew")
        bottom.columnconfigure(0, weight=1)
        bottom.columnconfigure(1, weight=1)
        cues = self.card(bottom)
        cues.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        cues.columnconfigure(0, weight=1)
        self.text(cues, "勝敗音樂", 12, TEXT, True).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        for row, state, color in [(1, "RESULT_WIN", ACCENT), (2, "RESULT_LOSE", RED)]:
            files = self._files(state)
            title = Path(files[0]).stem if files else "資料夾中沒有歌曲"
            self.text(cues, LABELS[state], 9, color, True).grid(row=row*2-1, column=0, sticky="w")
            label = self.text(cues, title, 10, TEXT, anchor="w")
            label.grid(row=row*2, column=0, sticky="ew", pady=(3, 9))
            setattr(self, "cue_"+state, label)
            self.button(cues, "試聽", lambda s=state: self.preview_state(s), small=True).grid(row=row*2-1, column=1, rowspan=2, padx=(10, 0))
        recent = self.card(bottom)
        recent.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.text(recent, "最近動態", 12, TEXT, True).pack(anchor="w", pady=(0, 10))
        self.history_label = self.text(recent, "等待遊戲開始", 9, MUTED, justify="left", anchor="nw")
        self.history_label.pack(fill="both", expand=True)

    def _playlists(self):
        page = self.playlists_view
        page.columnconfigure(1, weight=1)
        page.rowconfigure(0, weight=1)
        categories = tk.Frame(page, bg=SIDE, padx=10, pady=12, highlightbackground=LINE, highlightthickness=1)
        categories.grid(row=0, column=0, sticky="ns", padx=(0, 18))
        self.text(categories, "遊戲階段", 9, MUTED).pack(anchor="w", padx=10, pady=(0, 12))
        self.category_buttons = {}
        for state, label, _ in STATES:
            button = self.button(categories, label, lambda s=state: self.select_category(s), anchor="w", width=12)
            button.pack(fill="x", pady=3)
            self.category_buttons[state] = button
        content = self.card(page)
        content.grid(row=0, column=1, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(3, weight=1)
        heading = tk.Frame(content, bg=PANEL)
        heading.grid(row=0, column=0, sticky="ew")
        heading.columnconfigure(0, weight=1)
        self.list_heading = self.text(heading, "對戰中", 16, TEXT, True)
        self.list_heading.grid(row=0, column=0, sticky="w")
        self.loop_var = tk.BooleanVar()
        tk.Checkbutton(heading, text="循環播放", variable=self.loop_var, command=self.change_loop, bg=PANEL, fg=MUTED, activebackground=PANEL, activeforeground=TEXT, selectcolor=INPUT, bd=0, highlightthickness=0).grid(row=0, column=1)
        self.shuffle_var = tk.BooleanVar(value=self.config.get("battle_shuffle", True))
        self.shuffle_check = tk.Checkbutton(heading, text="隨機選曲", variable=self.shuffle_var, command=self.change_shuffle,
                                           bg=PANEL, fg=ACCENT, activebackground=PANEL, activeforeground=TEXT,
                                           selectcolor=INPUT, bd=0, highlightthickness=0)
        self.shuffle_check.grid(row=0, column=2, padx=(10, 0))
        self.list_description = self.text(content, "", 9, MUTED)
        self.list_description.grid(row=1, column=0, sticky="w", pady=(5, 14))
        toolbar = tk.Frame(content, bg=PANEL)
        toolbar.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        self.button(toolbar, "開啟此資料夾", self.open_music_folder, primary=True, small=True).pack(side="left", padx=(0, 7))
        self.button(toolbar, "開啟 Sound", self.open_sound_root, small=True).pack(side="left")
        self.rescan_button = self.button(toolbar, "重新掃描", lambda: self.refresh_library(force=True), small=True)
        self.rescan_button.pack(side="right")
        table = tk.Frame(content, bg=PANEL)
        table.grid(row=3, column=0, sticky="nsew")
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=("title", "kind", "status"), show="headings", selectmode="extended", style="SW.Treeview", height=7)
        self.tree.heading("title", text="曲目", anchor="w")
        self.tree.heading("kind", text="格式", anchor="w")
        self.tree.heading("status", text="狀態", anchor="w")
        self.tree.column("title", width=260, minwidth=150, stretch=True)
        self.tree.column("kind", width=60, minwidth=50, stretch=False)
        self.tree.column("status", width=80, minwidth=70, stretch=False)
        self.tree.tag_configure("missing", foreground=RED)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview, style="SW.Vertical.TScrollbar")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<Double-1>", lambda _: self.preview_selected())
        self.tree.bind("<<TreeviewSelect>>", lambda _: self._selected_detail())
        detail = tk.Frame(content, bg=PANEL)
        detail.grid(row=4, column=0, sticky="ew", pady=(14, 0))
        detail.columnconfigure(0, weight=1)
        self.list_detail = self.text(detail, "選取曲目以檢視位置，按兩下即可試聽。", 8, MUTED, wraplength=390, justify="left", anchor="w")
        self.list_detail.grid(row=0, column=0, sticky="w")
        self.text(content, "將 MP3、OGG、WAV 放入對應資料夾，程式會自動讀取。", 8, QUIET).grid(row=5, column=0, sticky="w", pady=(14, 0))
        self.select_category(self.selected_state)

    def _settings(self):
        page = self.settings_view
        page.columnconfigure(0, weight=1)
        connection = self.card(page)
        connection.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        connection.columnconfigure(0, weight=1)
        self.text(connection, "遊戲連線", 12, TEXT, True).grid(row=0, column=0, sticky="w", pady=(0, 12))
        self.text(connection, "星之翼安裝資料夾", 9, MUTED).grid(row=1, column=0, sticky="w", pady=(0, 7))
        roots = [s["game_root"] for s in self.config.get("log_sources", []) if s.get("game_root") and
                 any((Path(s["game_root"])/name).is_file() for name in ("XZYPlay.exe", "XzyjpLauncher.exe"))]
        roots += [s.get("game_root", "") for s in self.config.get("log_sources", []) if "Steam" in s.get("name", "")]
        self.game_root_var = tk.StringVar(value=roots[0] if roots else "")
        pathrow = tk.Frame(connection, bg=PANEL)
        pathrow.grid(row=2, column=0, sticky="ew")
        pathrow.columnconfigure(0, weight=1)
        self._entry(pathrow, self.game_root_var).grid(row=0, column=0, sticky="ew", ipady=8)
        self.button(pathrow, "瀏覽…", self.browse_game, small=True).grid(row=0, column=1, padx=(10, 0))
        accounts = self.card(page)
        accounts.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        accounts.columnconfigure(0, weight=1)
        accounts.columnconfigure(1, weight=1)
        self.text(accounts, "遊戲名稱", 12, TEXT, True).grid(row=0, column=0, columnspan=2, sticky="w")
        self.text(accounts, "用於一般勝敗偵測，請與遊戲內名稱一致。", 9, MUTED).grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 13))
        self.name_boxes = []
        for column, (key, label) in enumerate([("player_name", "主要帳號"), ("player_name_2", "第二帳號（選填）")]):
            self.text(accounts, label, 9, MUTED).grid(row=2, column=column, sticky="w", pady=(0, 7))
            box = tk.Text(accounts, height=2, width=20, bg=INPUT, fg=TEXT, insertbackground=ACCENT, selectbackground=ACCENT_BG, relief="flat", highlightbackground=LINE, highlightcolor=ACCENT, highlightthickness=1, padx=10, pady=7, undo=True)
            box.insert("1.0", self.config.get(key, ""))
            box.grid(row=3, column=column, sticky="ew", padx=(0, 10) if column == 0 else (0, 0))
            self.name_boxes.append(box)
        preferences = self.card(page)
        preferences.grid(row=2, column=0, sticky="ew", pady=(0, 16))
        preferences.columnconfigure(0, weight=1)
        self.text(preferences, "播放偏好", 12, TEXT, True).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 9))
        self.auto_var = tk.BooleanVar(value=self.config.get("direct_auto_start", True))
        tk.Checkbutton(preferences, text="啟動播放器時自動監聽", variable=self.auto_var, bg=PANEL, fg=TEXT, activebackground=PANEL, activeforeground=TEXT, selectcolor=INPUT, highlightthickness=0, bd=0).grid(row=1, column=0, rowspan=2, sticky="w", pady=2)
        self.text(preferences, "一般音樂切換淡入時間", 9, MUTED).grid(row=1, column=1, sticky="w")
        self.fade_var = tk.StringVar(value=str(self.config.get("crossfade_ms", 600)))
        fade = tk.Frame(preferences, bg=PANEL)
        fade.grid(row=2, column=1, sticky="w")
        self._entry(fade, self.fade_var, width=7).pack(side="left", ipady=6)
        self.text(fade, "毫秒", 9, MUTED).pack(side="left", padx=8)
        actions = tk.Frame(page, bg=BG)
        actions.grid(row=3, column=0, sticky="ew")
        self.settings_note = self.text(actions, "深色介面 · 繁體中文（台灣）", 9, QUIET)
        self.settings_note.pack(side="left")
        self.save_button = self.button(actions, "儲存設定", self.save_settings, primary=True)
        self.save_button.pack(side="right")
        self.licenses_button = self.button(actions, "授權資訊", self.show_licenses, small=True)
        self.licenses_button.pack(side="right", padx=(0, 8))

    def show_licenses(self):
        from support_paths import export_licenses
        os.startfile(str(export_licenses(app_root())))

    def _steam_page(self):
        page = self.steam_view
        page.columnconfigure(0, weight=1)
        card = self.card(page)
        card.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        card.columnconfigure(0, weight=1)
        self.text(card, "複製後貼到 Steam 啟動選項", 14, TEXT, True).grid(row=0, column=0, sticky="w")
        self.text(card, "程式可放在任意可寫入資料夾，無須放進遊戲資料夾。", 10, MUTED,
                  wraplength=600, justify="left").grid(row=1, column=0, sticky="w", pady=(8, 17))
        self.text(card, "目前程式位置", 9, MUTED).grid(row=2, column=0, sticky="w")
        self.steam_exe_var = tk.StringVar(value=str(executable_path()))
        self._entry(card, self.steam_exe_var, state="readonly", readonlybackground=INPUT).grid(row=3, column=0, sticky="ew", ipady=9, pady=(7, 15))
        self.text(card, "Steam 啟動選項", 9, MUTED).grid(row=4, column=0, sticky="w")
        self.steam_command_text = tk.Text(card, height=3, width=1, wrap="char", bg=INPUT, fg=ACCENT,
                                          font=("Consolas", 10), relief="flat", bd=0, padx=12, pady=12, highlightthickness=0)
        self.steam_command_text.grid(row=5, column=0, sticky="ew", pady=(7, 15))
        buttons = tk.Frame(card, bg=PANEL)
        buttons.grid(row=6, column=0, sticky="ew")
        self.copy_steam_button = self.button(buttons, "複製啟動選項", self.copy_steam_option, primary=True)
        self.copy_steam_button.pack(side="left")
        self.button(buttons, "複製程式路徑", self.copy_exe_path).pack(side="left", padx=(8, 0))
        self.steam_note = self.text(card, "移動 EXE 後，請重新複製並更新 Steam 啟動選項。", 9, MUTED,
                                    wraplength=600, justify="left")
        self.steam_note.grid(row=7, column=0, sticky="w", pady=(14, 0))
        guide = self.card(page)
        guide.grid(row=1, column=0, sticky="ew")
        self.text(guide, "在 Steam 貼上", 12, TEXT, True).pack(anchor="w")
        self.text(guide, "1. 開啟 Steam → 星之翼 → 內容 → 一般。\n2. 在「啟動選項」貼上剛才複製的整行指令。\n3. 從 Steam 開始遊戲，播放器便會一起啟動。", 10, MUTED,
                  justify="left", anchor="w", wraplength=600).pack(fill="x", pady=(10, 0))
        self._refresh_steam_option()

    def _refresh_steam_option(self):
        self.steam_exe_var.set(str(executable_path()))
        self.steam_command_text.configure(state="normal")
        self.steam_command_text.delete("1.0", "end")
        self.steam_command_text.insert("1.0", steam_launch_option())
        self.steam_command_text.configure(state="disabled")

    def _copy_steam_text(self, value, message):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(value)
            self.root.update_idletasks()
            self.steam_note.configure(text=message, fg=ACCENT)
        except tk.TclError:
            self.steam_note.configure(text="無法存取剪貼簿，請稍後再試。", fg=RED)

    def copy_steam_option(self):
        self._refresh_steam_option()
        self._copy_steam_text(steam_launch_option(), "已複製，請貼到 Steam 的「啟動選項」。")

    def copy_exe_path(self):
        self._copy_steam_text(str(executable_path()), "已複製目前 EXE 的完整路徑。")

    def _entry(self, parent, variable, **kwargs):
        return tk.Entry(parent, textvariable=variable, bg=INPUT, fg=TEXT, insertbackground=ACCENT, selectbackground=ACCENT_BG, relief="flat", highlightbackground=LINE, highlightcolor=ACCENT, highlightthickness=1, font=(FONT, 10), **kwargs)

    def _transport(self):
        bar = tk.Frame(self.root, bg=SIDE, padx=26, pady=19, highlightbackground=LINE, highlightthickness=1)
        bar.grid(row=1, column=1, sticky="ew")
        bar.columnconfigure(0, weight=1)
        title = tk.Frame(bar, bg=SIDE)
        title.grid(row=0, column=0, sticky="w")
        self.footer_title = self.text(title, "等待播放", 10, TEXT, True, anchor="w")
        self.footer_title.pack(anchor="w")
        self.footer_state = self.text(title, "選擇曲目，或啟動遊戲", 8, MUTED)
        self.footer_state.pack(anchor="w", pady=(4, 0))
        controls = tk.Frame(bar, bg=SIDE)
        controls.grid(row=0, column=1, padx=20)
        self.play_button = self.button(controls, "▶ 播放", self.toggle_play, primary=True)
        self.play_button.pack(side="left", padx=(0, 7))
        self.button(controls, "下一首", lambda: self.command("next"), small=True).pack(side="left", padx=3)
        self.button(controls, "■", lambda: self.command("stop_audio"), small=True).pack(side="left", padx=3)
        volume = tk.Frame(bar, bg=SIDE)
        volume.grid(row=0, column=2, sticky="e")
        self.volume_label = self.text(volume, "音量 10%", 8, MUTED)
        self.volume_label.pack(anchor="e")
        self.volume_var = tk.DoubleVar(value=round(self.config.get("volume", .1)*100))
        tk.Scale(volume, variable=self.volume_var, from_=0, to=100, orient="horizontal", command=self.set_volume,
                 bg=SIDE, fg=MUTED, troughcolor=LINE, activebackground=ACCENT, highlightthickness=0,
                 bd=0, showvalue=False, sliderrelief="flat", sliderlength=12, length=120, width=4).pack()
        self.volume_label.configure(text=f"音量 {int(self.volume_var.get())}%")

    def command(self, name, value=None):
        if not self.closed:
            self.monitor.submit_command(name, value)

    def _space(self, event):
        if not isinstance(self.root.focus_get(), (tk.Entry, tk.Text)):
            self.toggle_play()
            return "break"

    def toggle_play(self):
        player = self.monitor.player
        if player.current and (player.playing or player.paused):
            self.command("toggle_pause")
        else:
            self.command("next")

    def toggle_listening(self):
        self.listening = not self.listening
        self.command("listening", self.listening)
        self._activity("已開始自動切換" if self.listening else "已暫停自動切換")

    def _updates_page(self):
        page = self.updates_view
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        info = self.card(page)
        info.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        info.columnconfigure(0, weight=1)
        self.text(info, "Starward Player", 15, TEXT, True).grid(row=0, column=0, sticky="w")
        self.text(info, "目前版本  v"+self.updates.version, 10, MUTED).grid(row=1, column=0, sticky="w", pady=(5, 12))
        self.check_update_button = self.button(info, "檢查更新", self.check_updates, small=True)
        self.check_update_button.grid(row=0, column=1, rowspan=2, padx=(15, 0))
        self.update_auto_var = tk.BooleanVar(value=self.config["check_updates_on_start"])
        tk.Checkbutton(info, text="啟動時自動檢查更新", variable=self.update_auto_var, command=self.change_update_check,
                       bg=PANEL, fg=MUTED, activebackground=PANEL, activeforeground=TEXT, selectcolor=INPUT,
                       bd=0, highlightthickness=0).grid(row=2, column=0, columnspan=2, sticky="w")
        detail = self.card(page)
        detail.grid(row=1, column=0, sticky="nsew")
        detail.columnconfigure(0, weight=1)
        detail.rowconfigure(2, weight=1)
        self.update_status = self.text(detail, "尚未檢查更新", 13, TEXT, True, anchor="w", wraplength=620, justify="left")
        self.update_status.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.update_detail = self.text(detail, "從 GitHub Releases 取得最新的正式版本。", 9, MUTED, anchor="w", wraplength=620, justify="left")
        self.update_detail.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        notes = tk.Frame(detail, bg=INPUT)
        notes.grid(row=2, column=0, sticky="nsew")
        notes.columnconfigure(0, weight=1)
        notes.rowconfigure(0, weight=1)
        self.update_notes = tk.Text(notes, height=5, width=25, wrap="word", bg=INPUT, fg=MUTED, font=(FONT, 10),
                                    relief="flat", bd=0, padx=12, pady=10, highlightthickness=0, state="disabled")
        self.update_notes.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(notes, orient="vertical", command=self.update_notes.yview, style="SW.Vertical.TScrollbar")
        scroll.grid(row=0, column=1, sticky="ns")
        self.update_notes.configure(yscrollcommand=scroll.set)
        self.update_progress = ttk.Progressbar(detail, mode="indeterminate", style="SW.Horizontal.TProgressbar")
        self.update_progress.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        buttons = tk.Frame(detail, bg=PANEL)
        buttons.grid(row=4, column=0, sticky="ew", pady=(12, 0))
        self.update_action = self.button(buttons, "下載更新", self.update_action_click, primary=True, small=True)
        self.update_action.pack(side="left")
        self.button(buttons, "GitHub 發佈頁面 ↗", lambda: os.startfile(RELEASES_URL), small=True).pack(side="right")
        self.text(page, "更新會保留音樂與偏好設定。安裝前會備份原有程式。", 8, QUIET,
                  anchor="w", wraplength=620, justify="left").grid(row=2, column=0, sticky="ew", pady=(12, 0))
        self._render_updates()

    def change_update_check(self):
        self.config["check_updates_on_start"] = self.update_auto_var.get()
        self._save()

    def check_updates(self):
        if not self.closed and self.updates.check():
            self._render_updates()

    def update_action_click(self):
        if self.updates.state == "available":
            self.updates.download()
        elif self.updates.state == "ready":
            watch = self.lifecycle.watch if self.lifecycle else None
            current = self.monitor.player.current
            battle = getattr(self.monitor, "battle_id", None)
            resume = None
            if watch and battle and current and current.state == "IN_GAME":
                duration = self.durations.get(str(current.path))
                position = self.monitor.player.position_seconds()
                resume = {"battle_id": battle, "track": str(current.path),
                          "paused": self.monitor.player.paused, "position": position % duration if duration else 0}
            self.updates.install(watch.pid if watch else None, resume)
        self._render_updates()

    def _render_updates(self):
        service = self.updates
        version = service.release.get("version", "") if service.release else ""
        statuses = {
            "idle": ("尚未檢查更新", "從 GitHub Releases 取得最新的正式版本。"),
            "checking": ("正在檢查更新…", "正在連線至 GitHub，播放會繼續。"),
            "current": ("目前已是最新版本", "目前版本  v"+service.version),
            "available": ("有新版本可用  v"+version, "下載後，您可以選擇安裝更新。"),
            "downloading": ("正在下載並驗證更新…", "播放會繼續，完成後即可安裝。"),
            "ready": ("更新已準備就緒  v"+version, "只會重新啟動播放器，音樂會短暫中斷。您可以繼續遊玩。"),
            "scheduling": ("正在準備安裝…", "正在確認更新狀態。"),
            "scheduled": ("正在更新播放器…", "安裝完成後會自動重新啟動播放器，無須關閉遊戲。"),
            "installing": ("即將安裝更新…", "播放器正在儲存設定並關閉。"),
            "error": ("更新未完成", ERRORS.get(service.error, ERRORS["install_failed"])),
        }
        title, detail = statuses[service.state]
        if service.state == "idle" and service.last_result.get("status") == "installed":
            title, detail = "已更新至 v"+service.version, "您的音樂與設定已保留。"
        elif service.state == "idle" and service.last_result.get("status") == "error":
            title = "上次更新未完成"
            detail = ERRORS.get(service.last_result.get("code"), ERRORS["install_failed"])
        self.update_status.configure(text=title, fg=RED if service.state == "error" else TEXT)
        self.update_detail.configure(text=detail)
        working = service.state in ("checking", "downloading", "scheduling")
        if working:
            self.update_progress.grid()
            self.update_progress.start(12)
        else:
            self.update_progress.stop()
            self.update_progress.grid_remove()
        locked = working or service.state in ("scheduled", "installing")
        self.check_update_button.configure(state="disabled" if locked else "normal")
        self.update_action.configure(text="安裝更新" if service.state == "ready" else "下載更新",
                                     state="normal" if service.state in ("available", "ready") else "disabled")
        self.update_notes.configure(state="normal")
        self.update_notes.delete("1.0", "end")
        self.update_notes.insert("1.0", (service.release.get("notes") or "此版本未提供更新說明。") if service.release else "檢查更新後，這裡會顯示新版本的更新說明。")
        self.update_notes.configure(state="disabled")
        self.nav_buttons["updates"].configure(text="軟體更新  ●" if service.state in ("available", "ready") else "軟體更新")
        if service.state == "installing" and not self.update_close_pending:
            self.update_close_pending = True
            self.root.after(250, self.close)

    def show(self, view):
        self.view = view
        self.pages[view].tkraise()
        labels = {"overview": ("播放總覽", "讓配樂跟上每一場對戰。"), "playlists": ("音樂資料夾", "依 Sound 資料夾分類讀取，不需要匯入歌曲。"), "settings": ("偏好設定", "調整遊戲連線與播放方式。"), "steam": ("Steam 啟動", "複製目前位置的啟動指令，無須手動輸入路徑。"), "updates": ("軟體更新", "從 GitHub 取得 Starward Player 的最新版本。")}
        if view == "steam":
            self._refresh_steam_option()
        self.heading.configure(text=labels[view][0])
        self.subtitle.configure(text=labels[view][1])
        for key, button in self.nav_buttons.items():
            button.configure(bg=ACCENT_BG if key == view else SIDE, fg=ACCENT if key == view else MUTED)

    def _files(self, state=None):
        return list(self.config.get("tracks", {}).get(state or self.selected_state, {}).get("files", []))

    def select_category(self, state):
        self.selected_state = state
        self.list_heading.configure(text=LABELS[state])
        description = next(d for k, _, d in STATES if k == state)
        if state == "IN_GAME":
            description = "對戰、訓練與回放 · 隨機選曲" if self.config.get("battle_shuffle", True) else "對戰、訓練與回放 · 依檔名順序"
            self.shuffle_var.set(self.config.get("battle_shuffle", True))
            self.shuffle_check.grid()
        else:
            self.shuffle_check.grid_remove()
        self.list_description.configure(text=f"Sound/{FOLDERS[state]} · {description} · {len(self._files())} 首曲目")
        self.loop_var.set(self.config["tracks"][state].get("loop", False))
        for key, button in self.category_buttons.items():
            button.configure(text=f"{LABELS[key]}   {len(self._files(key))}", bg=ACCENT_BG if key == state else SIDE, fg=ACCENT if key == state else MUTED)
        self.tree.delete(*self.tree.get_children())
        for index, filename in enumerate(self._files()):
            path = Path(filename)
            exists = path.is_file()
            self.tree.insert("", "end", iid=str(index), values=(path.stem, path.suffix[1:].upper(), "可播放" if exists else "檔案遺失"), tags=() if exists else ("missing",))
        self.list_detail.configure(text="選取曲目以檢視位置，按兩下即可試聽。")

    def _selected_detail(self):
        selected = self.tree.selection()
        if selected:
            self.list_detail.configure(text=self._files()[int(selected[0])])

    def _save(self):
        self.core.save_config(self.config, str(self.config_path))

    def _playlist_changed(self):
        self._save()
        self.command("reload", copy.deepcopy(self.config))
        self.select_category(self.selected_state)
        for state in ("RESULT_WIN", "RESULT_LOSE"):
            files = self._files(state)
            getattr(self, "cue_"+state).configure(text=Path(files[0]).stem if files else "尚未加入曲目")

    def change_loop(self):
        self.config["tracks"][self.selected_state]["loop"] = self.loop_var.get()
        self._playlist_changed()

    def change_shuffle(self):
        self.config["battle_shuffle"] = self.shuffle_var.get()
        self._playlist_changed()
        self._activity("對戰配樂已設為隨機選曲" if self.shuffle_var.get() else "對戰配樂已設為檔名順序")

    def open_music_folder(self):
        ensure_folders(self.sound_root)
        os.startfile(str(self.sound_root/FOLDERS[self.selected_state]))

    def open_sound_root(self):
        ensure_folders(self.sound_root)
        os.startfile(str(self.sound_root))

    def refresh_library(self, force=False):
        apply_folder_lists(self.config, self.sound_root)
        signature = tuple((state, tuple(self._files(state))) for state, _, _ in STATES)
        if not force and signature == self.folder_signature:
            return
        self.folder_signature = signature
        self.command("reload", copy.deepcopy(self.config))
        self.select_category(self.selected_state)
        for state in ("RESULT_WIN", "RESULT_LOSE"):
            files = self._files(state)
            getattr(self, "cue_"+state).configure(text=Path(files[0]).stem if files else "資料夾中沒有歌曲")

    def preview_selected(self):
        selected = self.tree.selection()
        if selected:
            self.preview_path(self._files()[int(selected[0])], self.selected_state)

    def preview_state(self, state):
        files = self._files(state)
        if files:
            self.preview_path(files[0], state)
        else:
            self.show("playlists")
            self.select_category(state)

    def preview_path(self, filename, state):
        path = Path(filename)
        if not path.is_file():
            messagebox.showwarning("找不到歌曲", "歌曲檔案已移動，請檢查音樂資料夾並重新掃描。", parent=self.root)
            return
        track = self.core.Track(state=state, path=path, title=path.stem, loop=self.config["tracks"][state].get("loop", False))
        self.command("preview", track)

    def set_volume(self, value):
        volume = int(float(value))
        self.volume_label.configure(text=f"音量 {volume}%")
        self.config["volume"] = volume/100
        self.command("volume", volume/100)
        if self.volume_job:
            self.root.after_cancel(self.volume_job)
        self.volume_job = self.root.after(500, self._save_volume)

    def _save_volume(self):
        self.volume_job = None
        self._save()

    def browse_game(self):
        folder = filedialog.askdirectory(parent=self.root, title="選擇星之翼安裝資料夾", initialdir=self.game_root_var.get())
        if folder:
            self.game_root_var.set(folder)

    def save_settings(self):
        folder = Path(self.game_root_var.get().strip())
        if not (folder/"XZYPlay.exe").is_file() and not (folder/"XzyjpLauncher.exe").is_file():
            messagebox.showwarning("找不到遊戲", "請選擇包含星之翼啟動程式的安裝資料夾。", parent=self.root)
            return
        names = [box.get("1.0", "end-1c").strip() for box in self.name_boxes]
        if any(len(name.splitlines()) > 5 for name in names):
            messagebox.showwarning("名稱行數過多", "每個遊戲名稱最多可使用 5 行。", parent=self.root)
            return
        try:
            fade = int(self.fade_var.get())
            if not 0 <= fade <= 5000:
                raise ValueError
        except ValueError:
            messagebox.showwarning("請檢查淡入時間", "請輸入 0 至 5000 毫秒。", parent=self.root)
            return
        source_name = "StarWings Steam" if (folder/"XZYPlay.exe").is_file() else "XZYJP Launcher"
        for source in self.config["log_sources"]:
            if source["name"] == source_name:
                source["game_root"] = str(folder)
        self.config.update(player_name=names[0], player_name_2=names[1], crossfade_ms=fade,
                           direct_auto_start=self.auto_var.get(), ui_language="zh-TW", ui_theme="dark")
        self._save()
        self.command("configure", copy.deepcopy(self.config))
        self.settings_note.configure(text="設定已儲存", fg=ACCENT)
        self._activity("已儲存播放設定")

    def _activity(self, text):
        if self.history and self.history[0].endswith("  "+text):
            return
        self.history.appendleft(datetime.now().strftime("%H:%M")+"  "+text)
        self.history_label.configure(text="\n\n".join(self.history))

    def _short(self, text, length=32):
        return text if len(text) <= length else text[:length-1]+"…"

    def _draw_progress(self):
        self.progress_canvas.coords(self.progress_fill, 0, 0, self.progress_canvas.winfo_width()*self.progress.get()/100, 5)

    def _poll(self):
        if self.closed:
            return
        if time.monotonic() >= self.next_library_scan:
            self.refresh_library()
            self.next_library_scan = time.monotonic()+1
        if self.updates.poll():
            self._render_updates()
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if event.state in LABELS:
                self._activity("已切換至"+LABELS[event.state]+"配樂")
        status = self.core.direct_status.get("code", "waiting")
        if not self.listening:
            status = "paused"
        statuses = {"ready": ("● 已連線", ACCENT), "waiting": ("● 等待遊戲", MUTED), "fallback": ("● 一般偵測模式", "#e7c487"), "paused": ("● 已暫停自動切換", QUIET), "stopped": ("● 已停止", QUIET)}
        title, color = statuses.get(status, statuses["waiting"])
        self.connection_label.configure(text=title, fg=color)
        if status != self.last_connection:
            if status == "ready":
                self._activity("已連線至星之翼")
            self.last_connection = status
        player = self.monitor.player
        track = player.current
        if track:
            identity = str(track.path)
            if identity != self.last_track:
                self.last_track = identity
                self.now_title.configure(text=self._short(track.title, 34))
                self.footer_title.configure(text=self._short(track.title, 21))
            label = self._track_label(track)
            self.now_badge.configure(text="目前播放  /  "+label)
            order = " · 每場隨機選曲" if track.state == "IN_GAME" and self.config.get("battle_shuffle", True) else ""
            self.now_detail.configure(text=MODE_LABELS.get(getattr(self.monitor, "detected_mode", None), "自動偵測遊戲進度")+order+" · "+("循環播放" if track.loop else "單次播放"))
            self.footer_state.configure(text=label+(" · 已暫停" if player.paused else ""))
            duration = self.durations.get(identity)
            if identity not in self.durations:
                try:
                    duration = player.duration_seconds(track)
                except Exception:
                    duration = None
                self.durations[identity] = duration
            position = player.position_seconds() or 0
            self.elapsed_label.configure(text=time_text(position))
            self.duration_label.configure(text=time_text(duration))
            self.progress.set(min(100, position/duration*100) if duration else 0)
        else:
            self.last_track = None
            self.now_title.configure(text="準備好你的下一場對戰")
            self.now_badge.configure(text="目前播放  /  等待配樂")
            self.now_detail.configure(text="啟動遊戲後，將依進度自動播放配樂。")
            self.footer_title.configure(text="等待播放")
            self.footer_state.configure(text="選擇曲目，或啟動遊戲")
            self.elapsed_label.configure(text="0:00")
            self.duration_label.configure(text="--:--")
            self.progress.set(0)
        playing = player.playing and not player.paused
        self.play_button.configure(text="Ⅱ 暫停" if playing else "▶ 播放")
        self._update_obs(track, playing)
        self.root.after(150, self._poll)

    def _track_label(self, track):
        if track.state == "IN_GAME" and getattr(self.monitor, "detected_mode", None) == "replay":
            return MODE_LABELS["replay"]
        return LABELS.get(track.state, "手動播放")

    def _update_obs(self, track, playing):
        scene = self._track_label(track) if track else "待機"
        title = track.title if track else ""
        payload = (scene, title, playing)
        if payload == self.last_obs:
            return
        try:
            output = self.config_path.parent/"obs"
            output.mkdir(exist_ok=True)
            for filename, value in {"scene.txt": scene, "title.txt": title, "nowplaying.txt": title,
                                    "status.json": json.dumps({"scene": scene, "title": title, "playing": playing}, ensure_ascii=False, indent=2)}.items():
                temporary = output/(filename+".tmp")
                temporary.write_text(value, encoding="utf-8")
                temporary.replace(output/filename)
            self.last_obs = payload
        except OSError:
            pass

    def run(self):
        self.root.mainloop()

    def stop(self):
        self.monitor.stop()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.config["modern_window_width"] = self.root.winfo_width()
        self.config["modern_window_height"] = self.root.winfo_height()
        self.config["ui_language"] = "zh-TW"
        self.config["ui_theme"] = "dark"
        self._save()
        self.monitor.stop()
        self.root.destroy()
        if self.native_icons:
            import ctypes as c
            user = c.WinDLL("user32")
            user.DestroyIcon.argtypes = [c.c_void_p]
            for icon in self.native_icons:
                user.DestroyIcon(icon)
