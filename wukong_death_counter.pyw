"""Black Myth: Wukong death counter overlay.

A small always-on-top, click-through counter that sits over the game.
Hotkeys work while the game has focus (set the game to Borderless / Windowed
fullscreen; exclusive fullscreen hides every overlay).

Auto mode (default): the count is the death count the game itself keeps in the
save being played (the newest ArchiveSaveFile), read-only, updated when the game
saves. If no save is found it falls back to manual counting with F8.
Set "mode": "manual" in deaths.json to always count by hand.

For a stream, the same counter is a web page with a clear background: add
http://127.0.0.1:8717 as an OBS Browser source ("stream_port" in deaths.json; 0 = off).

Default hotkeys (change them in deaths.json):
    F8              +1 death (manual mode)
    Shift+F8        undo (-1, only deaths added this session; manual mode)
    F9              show / hide
    F10             unlock to move (drag, mouse wheel = size, right-click = menu)
    Ctrl+Shift+F10  quit
The counter also has a small window, minimised in the taskbar, with the same actions;
closing that window closes the counter. Only one counter runs at a time.
"""

import ctypes
import json
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from ctypes import wintypes
from pathlib import Path
from tkinter import ttk

import stream_page
import updater
import wukong_save

APP_DIR = Path(sys.argv[0]).resolve().parent
DATA_FILE = APP_DIR / "deaths.json"
TITLE = "Wukong Death Counter"

DEFAULT_HOTKEYS = {
    "add": "F8",
    "undo": "shift+F8",
    "toggle": "F9",
    "move": "F10",
    "quit": "ctrl+shift+F10",
}

# Look
KEY_COLOR = "#010203"          # painted pixels of this colour are see-through
GOLD = "#F2C14E"
GOLD_DIM = "#C9A45C"
EMBER = "#E0452B"
OUTLINE = "#0B0806"
UNLOCKED_BG = "#1A1410"
ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI"}

user32 = ctypes.windll.user32
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT, WS_EX_LAYERED = 0x20, 0x80000
WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80, 0x08000000
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10

user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_uint]

NAMED_KEYS = {
    "pause": 0x13, "scrolllock": 0x91, "insert": 0x2D, "delete": 0x2E, "home": 0x24,
    "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "numadd": 0x6B, "numsub": 0x6D,
    "nummul": 0x6A, "numdiv": 0x6F, "space": 0x20,
}


def parse_hotkey(text):
    """'ctrl+shift+F10' -> (modifiers, virtual key code)."""
    mods, vk = 0, None
    for part in text.lower().replace(" ", "").split("+"):
        if part in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "win":
            mods |= MOD_WIN
        elif part.startswith("f") and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            vk = 0x70 + int(part[1:]) - 1
        elif part.startswith("num") and part[3:].isdigit() and len(part) == 4:
            vk = 0x60 + int(part[3:])
        elif part in NAMED_KEYS:
            vk = NAMED_KEYS[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        else:
            raise ValueError(f"unknown key '{part}' in hotkey '{text}'")
    if vk is None:
        raise ValueError(f"hotkey '{text}' has no key")
    return mods, vk


class HotkeyThread(threading.Thread):
    """Registers global hotkeys and forwards presses to a queue."""

    def __init__(self, hotkeys, out_queue):
        super().__init__(daemon=True)
        self.hotkeys = hotkeys
        self.out = out_queue
        self.thread_id = None

    def run(self):
        self.thread_id = kernel32.GetCurrentThreadId()
        ids = {}
        for i, (action, combo) in enumerate(self.hotkeys.items(), start=1):
            try:
                mods, vk = parse_hotkey(combo)
            except ValueError as e:
                self.out.put(("error", str(e)))
                continue
            if user32.RegisterHotKey(None, i, mods | MOD_NOREPEAT, vk):
                ids[i] = action
            else:
                self.out.put(("error", f"{combo} is already used by another program"))
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam in ids:
                self.out.put(("hotkey", ids[msg.wParam]))
        for i in ids:
            user32.UnregisterHotKey(None, i)

    def stop(self):
        if self.thread_id:
            user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)


class DeathCounter:
    BASE_W, BASE_H = 230, 150

    def __init__(self):
        self.data = self.load()
        self.session = 0
        self.unlocked = False
        self.visible = True
        self.flash = 0.0
        self.show_hint = True          # hotkey reminder for the first few seconds
        self.notice = None             # short message shown in the hint line
        self.events = queue.Queue()
        self.problems = []
        self.update = None             # newer release, once one is found

        # auto mode: death count read from the game's save
        self.auto = False              # True once a save has been read
        self.save_folders = []
        self.save_path = None
        self.save_sig = None           # (mtime, size) of the last read
        self.game_total = 0
        self.baseline = None           # game count when this save was first read
        self.chapters = {}             # {chapter number: deaths} from the save
        self.chapter = None            # chapter shown: where the latest death happened
        self.polls = 0

        self.stream = None             # web page for OBS
        self.stream_error = None
        if self.data["stream_port"]:
            try:
                self.stream = stream_page.StreamPage(int(self.data["stream_port"]))
            except (OSError, OverflowError, TypeError, ValueError):
                self.stream_error = f"OBS link off: port {self.data['stream_port']} is in use or not valid"

        self.root = tk.Tk()
        self.root.title(TITLE + " overlay")
        self.set_icon()
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-transparentcolor", KEY_COLOR)
        self.root.configure(bg=KEY_COLOR)
        self.dpi = self.root.winfo_fpixels("1i") / 96.0

        self.canvas = tk.Canvas(self.root, bg=KEY_COLOR, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self.drag_start)
        self.canvas.bind("<B1-Motion>", self.drag_move)
        self.canvas.bind("<ButtonRelease-1>", lambda e: self.save())
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Button-3>", self.menu)

        self.apply_geometry(first=True)
        self.root.deiconify()
        self.root.update_idletasks()
        self.hwnd = user32.GetAncestor(self.canvas.winfo_id(), 2) or self.root.winfo_id()
        self.set_click_through(True)
        self.build_control_window()
        self.draw()

        self.hotkeys = HotkeyThread(self.data["hotkeys"], self.events)
        self.hotkeys.start()
        self.root.after(50, self.poll)
        self.root.after(2000, self.keep_on_top)
        self.root.after(12000, self.hide_hint)
        self.check_save()
        if self.stream_error:
            self.report_problem(self.stream_error)
        if updater.FROZEN:
            threading.Thread(target=updater.remove_old_version, daemon=True).start()
        if self.data["check_updates"]:
            self.check_updates(quiet=True)

    # ---------- data ----------
    def load(self):
        data = {"mode": "auto", "total": 0, "x": None, "y": None, "scale": 1.25,
                "save_dirs": [], "stream_port": 8717, "check_updates": True, "hotkeys": dict(DEFAULT_HOTKEYS)}
        if DATA_FILE.exists():
            try:
                saved = json.loads(DATA_FILE.read_text(encoding="utf-8"))
                data.update({k: v for k, v in saved.items() if k != "hotkeys"})
                # Keep only known actions (older saves had a reset hotkey).
                data["hotkeys"].update({k: v for k, v in saved.get("hotkeys", {}).items()
                                        if k in DEFAULT_HOTKEYS})
            except (OSError, ValueError):
                pass
        return data

    def save(self):
        self.data["x"], self.data["y"] = self.root.winfo_x(), self.root.winfo_y()
        try:
            tmp = DATA_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            tmp.replace(DATA_FILE)
        except OSError:
            pass

    # ---------- window ----------
    @property
    def show_chapter(self):
        return self.auto and self.chapter is not None

    @property
    def base_h(self):
        return self.BASE_H + (22 if self.show_chapter else 0)

    @property
    def s(self):
        return self.data["scale"] * self.dpi

    def apply_geometry(self, first=False):
        w, h = int(self.BASE_W * self.s), int(self.base_h * self.s)
        if first and self.data["x"] is None:
            x = self.root.winfo_screenwidth() - w - int(40 * self.dpi)
            y = int(40 * self.dpi)
        elif first:
            x, y = self.data["x"], self.data["y"]
        else:
            x, y = self.root.winfo_x(), self.root.winfo_y()
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.canvas.config(width=w, height=h)

    def set_icon(self):
        # The exe carries its own icon; the script uses icon.ico next to it.
        icon = sys.executable if getattr(sys, "frozen", False) else APP_DIR / "icon.ico"
        try:
            self.root.iconbitmap(default=str(icon))
        except tk.TclError:
            pass

    def build_control_window(self):
        """A normal window, minimised in the taskbar, so the counter is easy to find and close."""
        win = self.control = tk.Toplevel(self.root)
        win.title(TITLE)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.quit)
        box = ttk.Frame(win, padding=14)
        box.pack()
        ttk.Label(box, text="The counter is running.\n"
                            "Minimise this window to keep it. Close it to quit.").pack(anchor="w", pady=(0, 8))
        self.problem_text = tk.StringVar()
        self.problem_label = ttk.Label(box, textvariable=self.problem_text, foreground="#B3261E", wraplength=330)
        keys = {k: "+".join(part.capitalize() for part in v.split("+")) for k, v in self.data["hotkeys"].items()}
        buttons = [(f"Show / hide on screen ({keys['toggle']})", lambda: self.do("toggle")),
                   (f"Move / lock ({keys['move']})", lambda: self.do("move"))]
        if self.stream:
            buttons.append(("Copy OBS link", self.copy_link))
        buttons.append(("Check for updates", self.update_clicked))
        buttons.append((f"Quit ({keys['quit']})", self.quit))
        for text, command in buttons:
            button = ttk.Button(box, text=text, command=command, width=44)
            button.pack(fill="x", pady=2)
            if command == self.update_clicked:
                self.update_button = button
        ttk.Label(box, text=f"Version {updater.VERSION}", foreground="#777777").pack(anchor="e", pady=(6, 0))
        win.iconify()

    def report_problem(self, text):
        """Problems go in the control window, never in a pop-up: one hidden behind the game would block the hotkeys."""
        self.problems.append(text)
        self.problem_text.set("\n".join(self.problems) + "\nIf another counter is open, close it and start this one again.")
        self.problem_label.pack(anchor="w", pady=(0, 8), before=self.control.winfo_children()[0].winfo_children()[2])
        self.control.deiconify()

    def set_click_through(self, on):
        style = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        style |= WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        style = style | WS_EX_TRANSPARENT if on else style & ~WS_EX_TRANSPARENT
        user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, style)

    def keep_on_top(self):
        # Games can push themselves above other windows; reclaim the top spot.
        if self.visible:
            user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        self.root.after(2000, self.keep_on_top)

    # ---------- drawing ----------
    def text(self, x, y, txt, size, color, weight="bold", family="Palatino Linotype", outline=2):
        font = (family, -max(6, int(size)), weight)
        o = max(1, int(outline * self.s))
        for dx in (-o, 0, o):
            for dy in (-o, 0, o):
                if dx or dy:
                    self.canvas.create_text(x + dx, y + dy, text=txt, font=font, fill=OUTLINE)
        self.canvas.create_text(x, y, text=txt, font=font, fill=color)

    @staticmethod
    def mix(c1, c2, t):
        a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
        return "#" + "".join(f"{int(a[i] + (b[i] - a[i]) * t):02x}" for i in range(3))

    def draw(self):
        c, s = self.canvas, self.s
        c.delete("all")
        w, h = int(self.BASE_W * s), int(self.base_h * s)
        cx = w / 2

        if self.unlocked:
            c.create_rectangle(1, 1, w - 2, h - 2, fill=UNLOCKED_BG, outline=GOLD_DIM, dash=(4, 3))
            c.create_text(cx, h - 9 * s, text=self.notice or "drag · wheel = size · right-click · F10 = lock",
                          font=("Segoe UI", -max(6, int(9 * s))), fill=GOLD_DIM)

        # header: small rule lines around the title
        hy = 20 * s
        c.create_line(cx - 92 * s, hy, cx - 50 * s, hy, fill=GOLD_DIM, width=max(1, int(s)))
        c.create_line(cx + 50 * s, hy, cx + 92 * s, hy, fill=GOLD_DIM, width=max(1, int(s)))
        self.text(cx, hy, "D E A T H S", 12 * s, GOLD_DIM, outline=1)

        # the big number (flashes ember red and swells on a new death)
        if self.auto:
            total, session = self.game_total, max(0, self.game_total - (self.baseline or 0))
        else:
            total, session = self.data["total"], self.session

        if self.stream:
            self.stream.state = {
                "total": total, "session": session,
                "chapter": ROMAN.get(self.chapter, str(self.chapter)) if self.show_chapter else None,
                "chapter_deaths": self.chapters.get(self.chapter, 0),
            }

        size = 62 * s * (1 + 0.22 * self.flash)
        color = self.mix(GOLD, EMBER, self.flash)
        self.text(cx, 66 * s, str(total), size, color, outline=2.5)

        self.text(cx, 118 * s, f"S E S S I O N   {session}", 11 * s, GOLD_DIM, outline=1)

        if self.show_chapter:
            roman = ROMAN.get(self.chapter, str(self.chapter))
            self.text(cx, 140 * s, f"C H A P T E R  {roman}   {self.chapters.get(self.chapter, 0)}",
                      11 * s, GOLD_DIM, outline=1)

        if self.unlocked:
            return
        hint = self.notice
        if hint is None and self.show_hint:
            hk = {k: "+".join(p.capitalize() if p.isalpha() and len(p) > 1 else p.upper() for p in v.split("+"))
                  for k, v in self.data["hotkeys"].items()}
            if self.auto:
                hint = f"auto · reading your save · {hk['move']} move"
            else:
                hint = f"{hk['add']} death · {hk['undo']} undo · {hk['move']} move"
        if hint:
            self.text(cx, h - 9 * s, hint, 9 * s, GOLD_DIM, weight="normal", family="Segoe UI", outline=1)

    def hide_hint(self):
        self.show_hint = False
        self.draw()

    def show_notice(self, text, ms=3000):
        self.notice = text
        self.draw()
        if getattr(self, "_notice_job", None):
            self.root.after_cancel(self._notice_job)
        self._notice_job = self.root.after(ms, self.clear_notice)

    def clear_notice(self):
        self.notice = None
        self._notice_job = None
        self.draw()

    # ---------- auto mode ----------
    def check_save(self):
        """Every 1.5 s: find the save being played and re-read it when the game has written it."""
        if self.data.get("mode", "auto") != "manual":
            try:
                if self.polls % 20 == 0:           # re-scan for save folders every ~30 s
                    self.save_folders = wukong_save.save_folders(self.data.get("save_dirs") or [])
                self.polls += 1
                path = wukong_save.newest_save(self.save_folders)
                if path is not None:
                    if path != self.save_path:       # another character or profile: new session base
                        self.save_path, self.save_sig, self.baseline = path, None, None
                    st = path.stat()
                    sig = (st.st_mtime_ns, st.st_size)
                    if sig != self.save_sig:
                        count, chapters = wukong_save.read_deaths(path)
                        self.save_sig = sig
                        fresh = self.baseline is None
                        had_line = self.show_chapter
                        if fresh:
                            self.baseline = count
                            # no death seen yet: show the furthest chapter with deaths
                            self.chapter = max(chapters) if chapters else None
                        else:
                            grew = [c for c, n in chapters.items() if n > self.chapters.get(c, 0)]
                            if grew:
                                self.chapter = max(grew)
                            elif self.chapter not in chapters:
                                self.chapter = max(chapters) if chapters else None
                        self.chapters = chapters
                        went_up = self.auto and not fresh and count > self.game_total
                        self.game_total = count
                        self.auto = True
                        if self.show_chapter != had_line:
                            self.apply_geometry()
                        self.animate_flash() if went_up else self.draw()
            except (OSError, ValueError, IndexError):
                pass                                 # save is being written; try again next time
        self.root.after(1500, self.check_save)

    def animate_flash(self, step=0):
        frames = 18
        self.flash = 1 - step / frames
        self.draw()
        if step < frames:
            self.root.after(30, self.animate_flash, step + 1)

    # ---------- updates ----------
    def in_background(self, work, done):
        """Run work() off the window's thread, then done(result, error) on it."""
        def job():
            result = error = None
            try:
                result = work()
            except updater.UpdateError as e:
                error = str(e)
            self.events.put(("call", lambda: done(result, error)))
        threading.Thread(target=job, daemon=True).start()

    def set_update_button(self, text, enabled=True):
        self.update_button.config(text=text, state="normal" if enabled else "disabled")

    def check_updates(self, quiet=False):
        def done(update, error):
            self.update = update
            if update:
                self.set_update_button(f"Update to version {update['version']}")
                if quiet:
                    self.show_notice("update ready · open it in the taskbar", 8000)
            elif quiet:
                self.set_update_button("Check for updates")
            else:
                self.set_update_button(f"{error}. Try again" if error else "You have the latest version")
        self.set_update_button("Checking for updates...", False)
        self.in_background(updater.find_update, done)

    def update_clicked(self):
        if not self.update:
            self.check_updates()
            return
        if not updater.FROZEN:                   # running the script: nothing to replace
            webbrowser.open(updater.RELEASES_PAGE)
            return

        def done(_, error):
            if error:
                self.set_update_button(f"{error}. Try again")
                return
            self.save()
            try:
                updater.start_new_version()
            except OSError:
                self.set_update_button("Updated. Close and reopen the counter", False)
                return
            self.quit()
        self.set_update_button(f"Downloading version {self.update['version']}...", False)
        self.in_background(lambda: updater.install(self.update), done)

    # ---------- actions ----------
    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "hotkey":
                    self.do(value)
                elif kind == "call":
                    value()                      # work handed over by a background thread
                else:
                    self.report_problem(f"Hotkey off: {value}")
        except queue.Empty:
            pass
        self.root.after(30, self.poll)

    def do(self, action):
        if action in ("add", "undo") and self.auto:
            self.show_notice("auto mode: counted from your save")
            return
        if action == "add":
            self.data["total"] += 1
            self.session += 1
            self.save()
            self.animate_flash()
        elif action == "undo":
            # Only takes back deaths added in this session, so it can't be used as a reset.
            if self.session > 0 and self.data["total"] > 0:
                self.data["total"] -= 1
                self.session -= 1
                self.save()
                self.draw()
        elif action == "toggle":
            self.visible = not self.visible
            (self.root.deiconify if self.visible else self.root.withdraw)()
            if self.visible:
                self.root.after(10, lambda: self.set_click_through(not self.unlocked))
        elif action == "move":
            self.unlocked = not self.unlocked
            if self.unlocked and not self.visible:
                self.do("toggle")
            self.set_click_through(not self.unlocked)
            self.draw()
            self.save()
        elif action == "quit":
            self.quit()

    def drag_start(self, e):
        self._drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def drag_move(self, e):
        if self.unlocked:
            dx, dy = self._drag
            self.root.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    def wheel(self, e):
        if not self.unlocked:
            return
        step = 0.1 if e.delta > 0 else -0.1
        self.data["scale"] = round(min(3.0, max(0.5, self.data["scale"] + step)), 2)
        self.apply_geometry()
        self.draw()
        self.save()

    def menu(self, e):
        if not self.unlocked:
            return
        # No reset here on purpose: the total can only be changed by editing deaths.json.
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="Lock position (F10)", command=lambda: self.do("move"))
        if self.stream:
            m.add_command(label="Copy OBS link", command=self.copy_link)
        m.add_command(label="Quit", command=self.quit)
        m.tk_popup(e.x_root, e.y_root)

    def copy_link(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.stream.url)
        self.show_notice("copied: add it in OBS as a Browser source")

    def quit(self):
        self.save()
        self.hotkeys.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def already_running():
    """True if a counter is open; its window is brought up instead of starting a second one."""
    global _mutex                      # held until the program ends
    # Started by the updater: the old version is still closing, so give it a moment.
    deadline = time.monotonic() + (15 if "--updated" in sys.argv else 0)
    while True:
        _mutex = kernel32.CreateMutexW(None, False, "WukongDeathCounter")
        if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
            return False
        if time.monotonic() >= deadline:
            break
        kernel32.CloseHandle(_mutex)
        time.sleep(0.2)
    hwnd = user32.FindWindowW("TkTopLevel", TITLE)
    if hwnd:
        user32.ShowWindow(hwnd, 9)      # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
    return True


if __name__ == "__main__":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WukongDeathCounter")
    if not already_running():
        DeathCounter().run()
