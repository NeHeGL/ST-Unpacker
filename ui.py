"""ST Unpacker window (tkinter only: no third-party packages).

The window knows nothing about individual packers: everything it shows comes from the
format registry, so a new plugin appears here by itself.  Drag-and-drop uses the plain
Windows shell message (WM_DROPFILES) through ctypes, so it needs no extra library.
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, ttk

# ---- palette: deep teal with a mint accent and amber highlight (matches icon.png) --------
BG, PANEL, PANEL2 = "#162828", "#1F3637", "#27403F"
TEXT, MUTED = "#E6F2EF", "#86A09B"
ACCENT, ACCENT_DK = "#5FD6C3", "#2E6F68"
OK, BAD, WARN = "#7BE0A0", "#F0766B", "#F2B84B"
STATUS_COLOR = {"verified": OK, "partial": WARN, "untested": MUTED}

FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")
FONT_H = ("Segoe UI", 18, "bold")
FONT_S = ("Segoe UI", 9)
MONO = ("Consolas", 10)

_HIDDEN_INFO = {"summary", "unpacked_size", "offset"}


def _planned() -> list[str]:
    try:
        from formats._planned import PLANNED
        return list(PLANNED)
    except Exception:
        return []


def _fmt(n: int) -> str:
    return f"{n:,}"


class App:
    def __init__(self, registry, root: tk.Tk | None = None):
        self._dpi_aware()
        self.reg = registry
        self.root = root or tk.Tk()
        self.rows: dict[str, dict] = {}          # tree item id -> row state
        self.busy = False
        self.out_dir: Path | None = None         # None = beside each source file
        self.events: queue.Queue = queue.Queue()
        self._build()
        self._enable_file_drop()

    # ------------------------------------------------------------------ setup -----
    @staticmethod
    def _dpi_aware() -> None:
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass
            try:  # own taskbar identity, so Windows shows our icon and not python's
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NeHe.STUnpacker")
            except Exception:
                pass

    def _win_icon(self, ico: Path) -> None:
        """Hand Windows the icon directly (title bar and taskbar), whatever Tk did with it."""
        if sys.platform != "win32" or not ico.exists():
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            u.LoadImageW.restype = ctypes.c_void_p
            u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
            self.root.update_idletasks()
            hwnd = u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            for kind, size in ((1, 48), (0, 16)):   # ICON_BIG, ICON_SMALL
                h = u.LoadImageW(None, str(ico), 1, size, size, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
                if h:
                    u.SendMessageW(hwnd, 0x80, kind, h)                 # WM_SETICON
        except Exception:
            pass

    @staticmethod
    def _dark_titlebar(win) -> None:
        """Ask Windows for a dark title bar (and, on Windows 11, one in the window colour)."""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            from ctypes import wintypes
            win.update_idletasks()
            user32 = ctypes.windll.user32
            user32.GetParent.restype = wintypes.HWND
            user32.GetParent.argtypes = [wintypes.HWND]
            hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
            dwm = ctypes.windll.dwmapi

            def put(attr: int, value: int) -> None:
                v = ctypes.c_int(value)
                dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(v), 4)

            for attr in (20, 19):                      # DWMWA_USE_IMMERSIVE_DARK_MODE (new / old id)
                put(attr, 1)
            put(35, 0x00282816)                         # DWMWA_CAPTION_COLOR  = the window colour (BGR)
            put(36, 0x00EFF2E6)                         # DWMWA_TEXT_COLOR
            put(34, 0x00282816)                         # DWMWA_BORDER_COLOR
        except Exception:
            pass

    def _build(self) -> None:
        r = self.root
        r.title("ST Unpacker")
        r.configure(bg=BG)
        scale = max(1.0, r.winfo_fpixels("1i") / 96.0)
        w = min(int(1040 * scale), int(r.winfo_screenwidth() * 0.92))
        h = min(int(720 * scale), int(r.winfo_screenheight() * 0.90))
        r.geometry(f"{w}x{h}")
        r.minsize(min(int(840 * scale), w), min(int(600 * scale), h))
        icon = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "icon.ico"
        if icon.exists():
            try:
                r.iconbitmap(default=str(icon))
            except tk.TclError:
                pass
        png = icon.with_name("icon.png")
        if png.exists():
            try:
                self._icon_img = tk.PhotoImage(file=str(png))
                r.iconphoto(True, self._icon_img)
            except tk.TclError:
                pass
        self._win_icon(icon)
        self._styles()
        self._dark_titlebar(r)

        # header
        head = tk.Frame(r, bg=BG)
        head.pack(fill="x", padx=18, pady=(14, 4))
        tk.Label(head, text="ST Unpacker", bg=BG, fg=TEXT, font=FONT_H).pack(side="left")
        self.count_lbl = tk.Label(head, text="", bg=BG, fg=ACCENT, font=FONT)
        self.count_lbl.pack(side="left", padx=14, pady=(8, 0))
        tk.Label(r, text="Decompress packed Atari ST programs and data files. Drop files anywhere in this window.",
                 bg=BG, fg=MUTED, font=FONT_S, anchor="w").pack(fill="x", padx=18)

        # toolbar
        bar = tk.Frame(r, bg=BG)
        bar.pack(fill="x", padx=18, pady=(12, 8))
        self.b_add = ttk.Button(bar, text="Add files\u2026", command=self.add_dialog)
        self.b_remove = ttk.Button(bar, text="Remove", command=self.remove_selected, state="disabled")
        self.b_clear = ttk.Button(bar, text="Clear all", command=self.clear_all, state="disabled")
        for b in (self.b_add, self.b_remove, self.b_clear):
            b.pack(side="left", padx=(0, 6))
        self.b_formats = ttk.Button(bar, text="Supported formats", command=self.show_formats)
        self.b_exit = ttk.Button(bar, text="Exit", command=r.destroy)
        self.b_exit.pack(side="right")
        self.b_formats.pack(side="right", padx=(0, 6))

        # bottom panel: where to save + show-in-folder, then progress; Unpack button spans both rows
        foot = tk.Frame(self.root, bg=PANEL)
        foot.pack(side="bottom", fill="x", padx=18, pady=(10, 14))
        g = tk.Frame(foot, bg=PANEL)
        g.pack(fill="x", padx=14, pady=12)
        g.columnconfigure(1, weight=1)
        tk.Label(g, text="Save to", bg=PANEL, fg=MUTED, font=FONT_S).grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.out_var = tk.StringVar(value=self.SAME)
        self.out_box = ttk.Combobox(g, textvariable=self.out_var, state="readonly",
                                    values=[self.SAME, self.CHOOSE], style="Dark.TCombobox", font=FONT_S)
        self.out_box.grid(row=0, column=1, sticky="ew")
        self.out_box.bind("<<ComboboxSelected>>", self._out_changed)
        r.option_add("*TCombobox*Listbox.background", PANEL2)
        r.option_add("*TCombobox*Listbox.foreground", TEXT)
        r.option_add("*TCombobox*Listbox.selectBackground", ACCENT_DK)
        self.b_open = ttk.Button(g, text="Show in folder", command=self.open_output, state="disabled", style="Small.TButton")
        self.b_open.grid(row=0, column=2, sticky="e", padx=(10, 0))
        self.progress = ttk.Progressbar(g, mode="determinate", style="Blue.Horizontal.TProgressbar")
        self.progress.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        self.status = tk.Label(g, text="Add one or more packed files to begin.", bg=PANEL, fg=MUTED, font=FONT_S, anchor="w")
        self.status.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        self.b_go = ttk.Button(g, text="Unpack", command=self.unpack_all, state="disabled", style="Accent.TButton")
        self.b_go.grid(row=0, column=3, rowspan=3, sticky="nsew", padx=(16, 0))

        # main area: queue (left) + details (right)
        main = tk.Frame(r, bg=BG)
        main.pack(fill="both", expand=True, padx=18)
        main.columnconfigure(0, weight=3, uniform="cols")
        main.columnconfigure(1, weight=2, uniform="cols", minsize=300)
        main.rowconfigure(0, weight=1)

        left = tk.Frame(main, bg=PANEL)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        cols = ("detected", "size", "unpacked", "state")
        self.tree = ttk.Treeview(left, columns=cols, selectmode="extended", show="headings tree")
        self.tree.heading("#0", text="File", anchor="w")
        self.tree.heading("detected", text="Detected", anchor="w")
        self.tree.heading("size", text="Size", anchor="e")
        self.tree.heading("unpacked", text="Unpacked", anchor="e")
        self.tree.heading("state", text="Status", anchor="w")
        self.tree.column("#0", width=210, minwidth=120)
        self.tree.column("detected", width=170, minwidth=100)
        self.tree.column("size", width=110, minwidth=80, anchor="e")
        self.tree.column("unpacked", width=110, minwidth=80, anchor="e")
        self.tree.column("state", width=130, minwidth=120)
        for tag, col in (("ready", TEXT), ("done", OK), ("failed", BAD), ("none", MUTED), ("busy", ACCENT)):
            self.tree.tag_configure(tag, foreground=col)
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.pack(side="left", fill="both", expand=True)

        def _scroll(lo, hi):  # the bar only appears once the list is longer than the window
            sb.set(lo, hi)
            if float(lo) <= 0.001 and float(hi) >= 0.999:
                sb.pack_forget()
            elif not sb.winfo_ismapped():
                sb.pack(side="right", fill="y", before=self.tree)
        self.tree.configure(yscrollcommand=_scroll)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())
        self.drop_hint = tk.Label(
            left, bg=PANEL, fg=MUTED, font=("Segoe UI", 12), justify="center",
            text="Drop packed programs here\n\nor press  Add files\u2026\n\n"
                 "Each file is identified straight away.")
        self.drop_hint.place(relx=0.5, rely=0.5, anchor="center")

        right = tk.Frame(main, bg=PANEL)
        right.grid(row=0, column=1, sticky="nsew")
        tk.Label(right, text="Details", bg=PANEL, fg=MUTED, font=FONT_S, anchor="w").pack(fill="x", padx=12, pady=(10, 0))
        self.detail = tk.Text(right, bg=PANEL, fg=TEXT, relief="flat", wrap="word", font=FONT,
                              padx=12, pady=6, state="disabled", cursor="arrow", height=10, width=10, borderwidth=0,
                              highlightthickness=0, spacing1=2, spacing3=2, tabs=("165p",))
        self.detail.pack(fill="both", expand=True)
        for name, kw in (("h", {"font": FONT_B, "foreground": ACCENT}),
                         ("k", {"foreground": MUTED}),
                         ("ok", {"foreground": OK}), ("bad", {"foreground": BAD}),
                         ("warn", {"foreground": WARN}), ("mono", {"font": MONO}),
                         ("big", {"font": ("Segoe UI", 12, "bold")})):
            self.detail.tag_configure(name, **kw)

        r.bind("<Delete>", lambda e: self.remove_selected())
        r.bind("<Control-o>", lambda e: self.add_dialog())
        r.bind("<Control-a>", lambda e: self.tree.selection_set(self.tree.get_children()))
        self._set_detail_welcome()
        self._refresh()

    def _styles(self) -> None:
        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=28,
                     borderwidth=0, font=FONT)
        st.configure("Treeview.Heading", background=PANEL2, foreground=MUTED, relief="flat", font=FONT_S, padding=6)
        st.map("Treeview", background=[("selected", ACCENT_DK)], foreground=[("selected", "#FFFFFF")])
        st.map("Treeview.Heading", background=[("active", PANEL2)])
        st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("TButton", background=ACCENT_DK, foreground="#FFFFFF", padding=(14, 7), borderwidth=0,
                     font=FONT, focuscolor=ACCENT_DK)
        st.map("TButton", background=[("active", "#3B8780"), ("disabled", "#1F3736")],
               foreground=[("disabled", "#5E7A75")])
        st.configure("Small.TButton", padding=(10, 4), font=FONT_S)
        st.configure("Dark.TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=TEXT,
                     arrowcolor=ACCENT, bordercolor=PANEL2, lightcolor=PANEL2, darkcolor=PANEL2,
                     selectbackground=PANEL2, selectforeground=TEXT)
        st.map("Dark.TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", TEXT)],
               selectbackground=[("readonly", PANEL2)], selectforeground=[("readonly", TEXT)])
        st.configure("Dark.TCheckbutton", background=PANEL, foreground=MUTED, font=FONT_S, focuscolor=PANEL)
        st.map("Dark.TCheckbutton", background=[("active", PANEL)], foreground=[("active", TEXT)],
               indicatorcolor=[("selected", ACCENT), ("!selected", PANEL2)],
               indicatorbackground=[("selected", ACCENT), ("!selected", PANEL2)])
        st.configure("Accent.TButton", background="#2F9E7A", padding=(26, 9), font=FONT_B, focuscolor="#2F9E7A")
        st.map("Accent.TButton", background=[("active", "#38B58C"), ("disabled", "#2B4846")],
               foreground=[("disabled", "#5E7A75")])
        st.configure("Blue.Horizontal.TProgressbar", troughcolor=PANEL2, background=ACCENT, borderwidth=0,
                     lightcolor=ACCENT, darkcolor=ACCENT, thickness=8)
        st.configure("Vertical.TScrollbar", background=ACCENT_DK, troughcolor=PANEL, bordercolor=PANEL,
                     lightcolor=ACCENT_DK, darkcolor=ACCENT_DK, arrowcolor=TEXT, relief="flat", arrowsize=14)
        st.map("Vertical.TScrollbar", background=[("active", "#3B8780")], lightcolor=[("active", "#3B8780")],
               darkcolor=[("active", "#3B8780")])

    # -------------------------------------------------------------- drag and drop -----
    def _enable_file_drop(self) -> None:
        """Accept files dropped on the window (Windows shell WM_DROPFILES, no extra library)."""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            from ctypes import wintypes
            self.root.update_idletasks()
            user32, shell32 = ctypes.windll.user32, ctypes.windll.shell32
            user32.GetParent.restype = wintypes.HWND
            user32.GetParent.argtypes = [wintypes.HWND]
            hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            LRESULT = ctypes.c_ssize_t
            WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
            user32.SetWindowLongPtrW.restype = ctypes.c_void_p
            user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            user32.CallWindowProcW.restype = LRESULT
            user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT,
                                               wintypes.WPARAM, wintypes.LPARAM]
            shell32.DragQueryFileW.restype = wintypes.UINT
            shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
            shell32.DragFinish.argtypes = [wintypes.HANDLE]
            WM_DROPFILES, GWL_WNDPROC = 0x0233, -4
            old = []

            def proc(h, msg, wp, lp):
                if msg == WM_DROPFILES:
                    count = shell32.DragQueryFileW(wp, 0xFFFFFFFF, None, 0)
                    paths = []
                    for i in range(count):
                        n = shell32.DragQueryFileW(wp, i, None, 0) + 1
                        buf = ctypes.create_unicode_buffer(n)
                        shell32.DragQueryFileW(wp, i, buf, n)
                        paths.append(Path(buf.value))
                    shell32.DragFinish(wp)
                    self.root.after(10, lambda p=paths: self.add_paths(p))
                    return 0
                return user32.CallWindowProcW(old[0], h, msg, wp, lp)

            self._wndproc = WNDPROC(proc)                      # keep a reference alive
            old.append(user32.SetWindowLongPtrW(hwnd, GWL_WNDPROC, ctypes.cast(self._wndproc, ctypes.c_void_p)))
            shell32.DragAcceptFiles(hwnd, True)
            self._hwnd = hwnd
        except Exception:                                      # drag-and-drop is a convenience only
            pass

    # ------------------------------------------------------------------ queue --------
    def add_dialog(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Choose packed programs or data files",
            filetypes=[("Atari files", "*.prg *.tos *.ttp *.app *.acc *.dat *.bin *.pak *.pck"), ("All files", "*.*")])
        self.add_paths([Path(p) for p in paths])

    def add_paths(self, paths: list[Path]) -> None:
        if self.busy:
            return
        files: list[Path] = []
        from_folder: set[Path] = set()
        for p in paths:
            if p.is_dir():
                for sub in sorted(p.rglob("*")):
                    if sub.is_file():
                        files.append(sub)
                        from_folder.add(sub)
            elif p.is_file():
                files.append(p)
        known = {r["path"] for r in self.rows.values()}
        added = skipped = 0
        for n, f in enumerate(files):
            if f in known:
                continue
            try:
                data = f.read_bytes()
            except OSError as exc:
                self._add_row(f, 0, [], f"Could not read this file: {exc}")
                added += 1
                continue
            hits = self.reg.identify(data)
            if not hits and f in from_folder:
                skipped += 1                      # a folder only contributes files that are actually packed
                continue
            self._add_row(f, len(data), hits, "")
            added += 1
            if n % 25 == 24:
                self.root.update_idletasks()
        if added:
            first = self.tree.get_children()[-added]
            self.tree.selection_set(first)
            self.tree.see(first)
        self._refresh()
        if skipped:
            self.status.configure(text=f"Added {added} file(s); skipped {skipped} in the folder that are not packed.", fg=MUTED)

    def _add_row(self, path: Path, size: int, hits, err: str) -> None:
        if err:
            label, tag, state = "unreadable", "failed", "Error"
        elif hits and hits[0].info.get("unsupported"):
            label, tag, state = hits[0].summary, "failed", "Not supported"
        elif hits:
            label, tag, state = hits[0].summary, "ready", "Ready"
        else:
            label, tag, state = "not packed", "none", "Nothing to do"
        iid = self.tree.insert("", "end", text=path.name, values=(label, f"{_fmt(size)} B" if size else "",
                                           self._expected(hits) if hits and not hits[0].info.get("unsupported") else (f"{_fmt(size)} B" if size and not hits and not err else ""),
                                           state), tags=(tag,))
        self.rows[iid] = {"path": path, "size": size, "hits": hits,
                          "state": "failed" if err else ("unsupported" if hits and hits[0].info.get("unsupported")
                                                       else "ready" if hits else "none"),
                          "log": err, "out": None, "out_size": None, "steps": []}

    @staticmethod
    def _expected(hits) -> str:
        """The unpacked size the packed file's own header announces (shown with a tilde until the real one is known)."""
        n = hits[0].info.get("unpacked_size") if hits else None
        return f"\u2248 {_fmt(n)} B" if isinstance(n, int) and n > 0 else ""

    def remove_selected(self) -> None:
        if self.busy:
            return
        for iid in self.tree.selection():
            self.rows.pop(iid, None)
            self.tree.delete(iid)
        self._refresh()

    def clear_all(self) -> None:
        if self.busy:
            return
        for iid in list(self.rows):
            self.tree.delete(iid)
        self.rows.clear()
        self.progress.configure(value=0)
        self._refresh()

    def _refresh(self) -> None:
        n = len(self.rows)
        ready = sum(1 for r in self.rows.values() if r["state"] == "ready")
        self.count_lbl.configure(text=f"{len(self.reg.formats)} formats supported")
        if n:
            self.drop_hint.place_forget()
        else:
            self.drop_hint.place(relx=0.5, rely=0.5, anchor="center")
        idle = not self.busy
        self.b_go.configure(state="normal" if ready and idle else "disabled",
                            text=f"Unpack {ready} file{'s' if ready != 1 else ''}" if ready else "Unpack")
        self.b_clear.configure(state="normal" if n and idle else "disabled")
        self.b_add.configure(state="normal" if idle else "disabled")
        if idle:
            if not n:
                self.status.configure(text="Add one or more packed files to begin.", fg=MUTED)
            else:
                packed = sum(1 for r in self.rows.values() if r["hits"] and r["state"] != "unsupported")
                self.status.configure(
                    text=f"{n} file{'s' if n != 1 else ''} added, {packed} recognised as packed.", fg=MUTED)
        self._on_select()

    # ----------------------------------------------------------------- details --------
    def _detail(self, parts: list[tuple[str, str]]) -> None:
        d = self.detail
        d.configure(state="normal")
        d.delete("1.0", "end")
        for text, tag in parts:
            if tag:
                d.insert("end", text, tag)
            else:
                d.insert("end", text)
        d.configure(state="disabled")

    def _set_detail_welcome(self) -> None:
        self._detail([("Nothing selected\n\n", "h"),
                      ("Select a file in the list to see what was detected, how big it will be, and where "
                       "the result goes.\n\nOriginals are never changed or overwritten: results are saved as a new file.\n\n"
                       "Press Supported formats to see every packer this program understands.", "k")])

    @staticmethod
    def _kind(path: Path) -> str:
        """'Atari program' when the file starts with the GEMDOS program header, otherwise 'Data file'."""
        try:
            with open(path, "rb") as fh:
                return "Atari program" if fh.read(2) == b"\x60\x1a" else "Data file"
        except OSError:
            return ""

    def _tech_parts(self, row: dict) -> list[tuple[str, str]]:
        """The raw header facts, two to a line, always shown below the main details."""
        pairs = [(k.replace("_", " "), str(v)) for k, v in row["hits"][0].info.items()
                 if k not in _HIDDEN_INFO and k != "unsupported" and not isinstance(v, (bytes, bytearray, list, dict))]
        out: list[tuple[str, str]] = [("\nTechnical details\n", "h")]
        for i in range(0, len(pairs), 2):
            row_ = pairs[i:i + 2]
            for j, (k, v) in enumerate(row_):
                out += [(k + ": ", "k"), (v, "")]
                out.append(("\t" if j == 0 and len(row_) > 1 else "\n", ""))
        return out

    def _on_select(self) -> None:
        sel = self.tree.selection()
        self.b_remove.configure(state="normal" if sel and not self.busy else "disabled")
        row = self.rows.get(sel[0]) if sel else None
        self.b_open.configure(state="normal" if row and row["out"] else "disabled")
        if not row:
            self._set_detail_welcome()
            return
        p = row["path"]
        kind = self._kind(p)
        parts: list[tuple[str, str]] = [(p.name + "\n", "big"), (kind + "\n\n", "k")]
        if row["state"] == "done":
            parts += [("Unpacked\n", "ok"),
                      (f"{_fmt(row['size'])} \u2192 {_fmt(row['out_size'])} bytes\n", ""),
                      ("Steps: ", "k"), (" \u2192 ".join(row["steps"]) + "\n", ""),
                      ("Saved as: ", "k"), (Path(row["out"]).name + "\n", "")]
            if row["log"]:
                parts += [("\nNote: " + row["log"] + "\n", "warn")]
            if row["hits"]:
                parts += self._tech_parts(row)
        elif row["state"] == "failed":
            parts += [("Could not unpack\n", "bad"), (row["log"] + "\n", "")]
            if row["hits"]:
                parts += [("\nDetected as ", "k"), (row["hits"][0].summary + "\n", "")]
                parts += self._tech_parts(row)
        elif row["state"] == "unsupported":
            h = row["hits"][0]
            parts += [("Detected\n", "h"), (h.fmt.description + "\n", "big"),
                      ("Cannot be unpacked yet\n", "bad"), (h.info["unsupported"] + "\n", "")]
            parts += self._tech_parts(row)
        elif row["hits"]:
            h = row["hits"][0]
            parts += [("Detected\n", "h"), (h.fmt.description + "\n", "big"),
                      ("Ready to unpack\n", "ok")]
            if h.info.get("unpacked_size"):
                parts += [("Unpacks to about ", "k"), (f"{_fmt(h.info['unpacked_size'])} bytes\n", "")]
            if len(row["hits"]) > 1:
                parts += [("\nAlso looks like: ", "k"), (", ".join(x.fmt.description for x in row["hits"][1:]) + "\n", "")]
            parts += self._tech_parts(row)
        else:
            parts += [("Nothing to unpack\n", "warn"),
                      ("No supported packer was recognised. The file may already be unpacked, or use a packer "
                       "that is not supported yet (see Supported formats).\n", "k")]
        self._detail(parts)

    # --------------------------------------------------------------- output paths ----
    SAME = "Next to each original file"
    CHOOSE = "Choose a folder\u2026"

    def _out_changed(self, _event=None) -> None:
        pick = self.out_var.get()
        if pick == self.CHOOSE:
            d = filedialog.askdirectory(title="Save unpacked files in\u2026")
            if d:
                self.out_dir = Path(d)
                self.out_box.configure(values=[self.SAME, str(self.out_dir), self.CHOOSE])
                self.out_var.set(str(self.out_dir))
            else:  # cancelled: put the previous choice back
                self.out_var.set(str(self.out_dir) if self.out_dir else self.SAME)
        elif pick == self.SAME:
            self.out_dir = None
        else:
            self.out_dir = Path(pick)
        self.out_box.selection_clear()

    def _out_path(self, src: Path, new_ext: str | None = None) -> Path:
        folder = self.out_dir or src.parent
        ext = src.suffix or ".prg"
        if new_ext:                                # e.g. a compressed picture unpacks to an uncompressed one
            ext = new_ext if ext.isupper() else new_ext.lower()
        out = folder / f"{src.stem}-unpacked{ext}"
        n = 2
        while out.exists():                        # never overwrite anything
            out = folder / f"{src.stem}-unpacked-{n}{ext}"
            n += 1
        return out

    def open_output(self) -> None:
        sel = self.tree.selection()
        row = self.rows.get(sel[0]) if sel else None
        if not row or not row["out"]:
            return
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", str(row["out"])])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(row["out"])])
            else:
                subprocess.Popen(["xdg-open", str(Path(row["out"]).parent)])
        except OSError:
            pass

    # ---------------------------------------------------------------- unpacking -------
    def unpack_all(self) -> None:
        todo = [i for i, r in self.rows.items() if r["state"] == "ready"]
        if not todo or self.busy:
            return
        self.busy = True
        self.progress.configure(maximum=len(todo), value=0)
        self._refresh()
        threading.Thread(target=self._worker, args=(todo,), daemon=True).start()
        self.root.after(40, self._poll)

    def _worker(self, todo: list[str]) -> None:
        ok = bad = 0
        for n, iid in enumerate(todo, 1):
            row = self.rows[iid]
            self.events.put(("start", iid, n, len(todo)))
            try:
                data = row["path"].read_bytes()
                res = self.reg.unpack(data)
                if not res.steps:
                    raise ValueError(res.error or "Nothing could be unpacked.")
                out = self._out_path(row["path"], res.steps[-1].detection.info.get("out_ext"))
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(res.data)
                self.events.put(("done", iid, n, str(out), len(res.data),
                                 [s.detection.summary for s in res.steps], res.error))
                ok += 1
            except Exception as exc:                  # noqa: BLE001
                self.events.put(("fail", iid, n, str(exc)))
                bad += 1
        self.events.put(("end", ok, bad))

    def _poll(self) -> None:
        """Runs on the Tk thread: apply what the worker reported."""
        while True:
            try:
                ev = self.events.get_nowait()
            except queue.Empty:
                break
            kind, iid = ev[0], ev[1]
            if kind == "end":
                self.busy = False
                ok, bad = ev[1], ev[2]
                self._refresh()
                self.status.configure(
                    text=f"Finished: {ok} unpacked" + (f", {bad} failed" if bad else "") + ".",
                    fg=BAD if bad else OK)
                return
            if kind == "start":
                _, _, n, total = ev
                self.tree.set(iid, "state", "Unpacking\u2026")
                self.tree.item(iid, tags=("busy",))
                self.tree.see(iid)
                self.status.configure(text=f"Unpacking {n} of {total}:  {self.rows[iid]['path'].name}", fg=TEXT)
            elif kind == "done":
                _, _, n, out, size, steps, warn = ev
                row = self.rows[iid]
                row.update(state="done", out=out, out_size=size, steps=steps, log=warn)
                self.tree.set(iid, "state", "Done")
                self.tree.set(iid, "unpacked", f"{_fmt(size)} B")
                self.tree.item(iid, tags=("done",))
                self.progress.configure(value=n)
            elif kind == "fail":
                _, _, n, msg = ev
                self.rows[iid].update(state="failed", log=msg)
                self.tree.set(iid, "state", "Failed")
                self.tree.item(iid, tags=("failed",))
                self.progress.configure(value=n)
            sel = self.tree.selection()
            if sel and sel[0] == iid:
                self._on_select()
        self.root.after(40, self._poll)

    # ----------------------------------------------------------- supported formats ----
    def show_formats(self) -> None:
        w = tk.Toplevel(self.root)
        w.title("Supported formats")
        w.configure(bg=BG)
        scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        gw = min(int(720 * scale), int(self.root.winfo_screenwidth() * 0.9))
        gh = min(int(640 * scale), int(self.root.winfo_screenheight() * 0.9))
        w.geometry(f"{gw}x{gh}")
        w.minsize(min(int(520 * scale), gw), min(int(420 * scale), gh))
        w.transient(self.root)
        self._dark_titlebar(w)
        icon = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "icon.ico"
        if icon.exists():
            try:
                w.iconbitmap(str(icon))
            except tk.TclError:
                pass
        tk.Label(w, text="Supported formats", bg=BG, fg=TEXT, font=FONT_H).pack(anchor="w", padx=18, pady=(14, 8))
        ttk.Button(w, text="Close", command=w.destroy).pack(side="bottom", anchor="e", padx=18, pady=12)
        note = tk.Text(w, height=3, bg=BG, fg=MUTED, relief="flat", font=FONT_S, wrap="word", borderwidth=0,
                       highlightthickness=0, cursor="arrow")
        note.pack(side="bottom", fill="x", padx=18, pady=(8, 0))
        note.tag_configure("link", foreground=ACCENT, underline=True)
        note.insert("end", "An Atari ST file that is packed but not listed here, or one that is listed and will not unpack? "
                           "Please get in touch, ideally with the file: ")
        for i, (label, url) in enumerate((("github.com/NeHeGL", "https://github.com/NeHeGL"), ("nehe.me", "https://nehe.me"))):
            if i:
                note.insert("end", " or ")
            tag = f"l{i}"
            note.insert("end", label, ("link", tag))
            note.tag_bind(tag, "<Button-1>", lambda e, u=url: webbrowser.open(u))
            note.tag_bind(tag, "<Enter>", lambda e: note.configure(cursor="hand2"))
            note.tag_bind(tag, "<Leave>", lambda e: note.configure(cursor="arrow"))
        note.insert("end", ".")
        note.configure(state="disabled")
        frame = tk.Frame(w, bg=PANEL)
        frame.pack(fill="both", expand=True, padx=18)
        sb = ttk.Scrollbar(frame, orient="vertical")

        def _scroll(lo, hi):  # show the bar only when the text really is longer than the window
            sb.set(lo, hi)
            if float(lo) <= 0.001 and float(hi) >= 0.999:
                sb.pack_forget()
            elif not sb.winfo_ismapped():
                sb.pack(side="right", fill="y", before=t)
        t = tk.Text(frame, bg=PANEL, fg=TEXT, relief="flat", wrap="word", font=FONT, padx=16, pady=10,
                    borderwidth=0, highlightthickness=0, cursor="arrow", yscrollcommand=_scroll,
                    spacing1=3, spacing3=3)
        t.pack(side="left", fill="both", expand=True)
        sb.configure(command=t.yview)
        t.tag_configure("name", font=("Segoe UI", 11, "bold"), foreground=TEXT)
        t.tag_configure("head", foreground=ACCENT, font=FONT_B, spacing1=16)
        t.tag_configure("plan", foreground=MUTED, lmargin1=18, lmargin2=32)
        for f in self.reg.formats:
            t.insert("end", f.description + "\n", "name")
        planned = _planned()
        if planned:
            t.insert("end", "Not supported yet\n", "head")
            for p in planned:
                t.insert("end", "\u2022  " + p + "\n", "plan")
        t.configure(state="disabled")


def run_gui(registry) -> None:
    app = App(registry)
    app.root.mainloop()
