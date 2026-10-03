"""DHONI orb widget - small always-on-top box pinned to the top-left corner.

- Pulsing purple orb, black box, slight golden border (same language as the dashboard)
- Drag anywhere to reposition; click the orb to open/foreground the dashboard
- SCREEN button asks the local vision model what is on the user's screen
- Taskbar icon = gateway/static/orb.ico (the orb art, requirement 4)
Run as the DhoniOrb scheduled task at log on. Exit code 0 = clean quit (no restart).
"""
import json
import math
import os
import subprocess
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser

from PIL import Image, ImageTk

try:
    import ctypes
    from ctypes import wintypes
except ImportError:
    ctypes = None
    wintypes = None

GOLD = "#d4af37"
GOLD_DIM = "#7a6320"
BLACK = "#050505"
W, H = 244, 312

ORB_PNG = os.path.join(os.path.dirname(__file__), "static", "orb.png")
ORB_ICO = os.path.join(os.path.dirname(__file__), "static", "orb.ico")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
DASH_URL = "http://127.0.0.1:8000/dashboard/?v=4"
STATUS_URL = "http://127.0.0.1:8000/status"
SCREEN_URL = "http://127.0.0.1:8000/screen"

try:
    from ctypes import windll
except ImportError:
    windll = None

# Physical pixel coords: without this Tk reports virtualized (scaled) geometry
# and the window lands in the wrong corner on high-DPI displays.
if windll is not None:
    try:
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    # argtypes are required: passing -1 (HWND_TOPMOST) as a bare int through
    # ctypes yields an invalid handle (error 1400) and the call fails silently.
    if wintypes is not None:
        windll.user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND,
                                               ctypes.c_int, ctypes.c_int,
                                               ctypes.c_int, ctypes.c_int,
                                               wintypes.UINT]
        windll.user32.SetWindowPos.restype = wintypes.BOOL

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010


def _set_window_pos(hwnd, x=None, y=None, topmost=False):
    if not hwnd or windll is None or ctypes is None:
        return
    flags = SWP_NOACTIVATE
    if x is None:
        flags |= SWP_NOMOVE
    if y is None:
        flags |= SWP_NOMOVE
    after = ctypes.c_void_p(-1) if topmost else ctypes.c_void_p(-2)
    windll.user32.SetWindowPos(hwnd, after,
                               x if x is not None else 0,
                               y if y is not None else 0, 0, 0, flags)


def _orb_base(size=170):
    """Center-cropped square of the orb wallpaper, resized."""
    img = Image.open(ORB_PNG).convert("RGBA")
    side = min(img.size)
    left = (img.width - side) // 2
    top = (img.height - side) // 2
    img = img.crop((left, top, left + side, top + side))
    return img.resize((size, size), Image.LANCZOS)


def _find_window(title):
    if windll is None:
        return 0
    return windll.user32.FindWindowW(None, title)


def open_dashboard():
    hwnd = _find_window("DHONI")
    if hwnd and windll is not None:
        windll.user32.SetForegroundWindow(hwnd)
        return
    if os.path.exists(CHROME):
        subprocess.Popen([CHROME, f"--app={DASH_URL}", "--window-size=1300,820",
                          "--window-position=110,30"])
    else:
        webbrowser.open(DASH_URL)


class OrbWidget:
    def __init__(self, root):
        self.root = root
        root.title("DHONI Orb")
        try:
            root.iconbitmap(ORB_ICO)
        except Exception:
            pass
        root.resizable(False, False)
        root.attributes("-topmost", True)
        root.configure(bg=BLACK)
        root.geometry(f"{W}x{H}+8+8")

        # 1px golden border: gold frame with a black frame packed inside
        border = tk.Frame(root, bg=GOLD, padx=1, pady=1)
        border.pack(fill="both", expand=True)
        inner = tk.Frame(border, bg=BLACK)
        inner.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(inner, width=W - 4, height=182, bg=BLACK,
                                highlightthickness=0, bd=0)
        self.canvas.pack(pady=(10, 0))

        self.base = _orb_base()
        self._angle = 0.0
        self._photo = None
        self._orb_item = self.canvas.create_image((W - 4) // 2, 88, image=None)

        tk.Label(inner, text="D H O N I", font=("Segoe UI", 12, "bold"),
                 fg=GOLD, bg=BLACK).pack(pady=(4, 2))
        tk.Label(inner, text="always watching - local only", font=("Segoe UI", 8),
                 fg="#6f5e2e", bg=BLACK).pack()

        self.screen_btn = tk.Button(inner, text="SCREEN", command=self.screen_peek,
                                    font=("Segoe UI", 9, "bold"), fg=GOLD, bg="#151205",
                                    activebackground="#221c07", activeforeground=GOLD,
                                    bd=1, relief="solid",
                                    highlightthickness=1, highlightbackground=GOLD_DIM,
                                    cursor="hand2", width=22)
        self.screen_btn.pack(pady=(10, 4))

        status_row = tk.Frame(inner, bg=BLACK)
        status_row.pack(fill="x", padx=12, pady=(6, 0))
        self.dot = tk.Canvas(status_row, width=10, height=10, bg=BLACK,
                             highlightthickness=0, bd=0)
        self.dot_item = self.dot.create_oval(1, 1, 9, 9, fill="#7bd88f", outline="")
        self.dot.pack(side="left")
        self.status_lbl = tk.Label(status_row, text="checking...", font=("Segoe UI", 8),
                                   fg="#8f7a3c", bg=BLACK)
        self.status_lbl.pack(side="left", padx=6)
        self.clock_lbl = tk.Label(status_row, text="", font=("Consolas", 9),
                                  fg=GOLD, bg=BLACK)
        self.clock_lbl.pack(side="right")

        # drag vs click
        self._press = None
        for wdg in (self.canvas,):
            wdg.bind("<Button-1>", self._on_press)
            wdg.bind("<B1-Motion>", self._on_drag)
            wdg.bind("<ButtonRelease-1>", self._on_release)

        menu = tk.Menu(root, tearoff=0, bg="#0a0a0a", fg=GOLD,
                       activebackground="#221c07", activeforeground=GOLD,
                       bd=1, relief="solid")
        menu.add_command(label="Open dashboard", command=open_dashboard)
        menu.add_command(label="Watch screen", command=self.screen_peek)
        menu.add_separator()
        menu.add_command(label="Quit orb", command=root.destroy)
        self.menu = menu
        root.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))

        self._pulse()
        self._tick_clock()
        threading.Thread(target=self._status_loop, daemon=True).start()
        root.after(400, self._pin_top_left)
        root.after(2000, self._pin_top_left)

    def _pin_top_left(self):
        """Force the true top-left corner once (geometry can land off on DPI)."""
        try:
            hwnd = _find_window("DHONI Orb")
            _set_window_pos(hwnd, x=8, y=8, topmost=True)
        except Exception:
            pass

    def _keep_topmost(self):
        try:
            _set_window_pos(_find_window("DHONI Orb"), topmost=True)
        except Exception:
            pass

    # --- animations / clocks ---
    def _pulse(self):
        self._angle += 0.22
        scale = 1.0 + 0.035 * math.sin(self._angle)
        size = int(170 * scale)
        img = self.base.resize((size, size), Image.LANCZOS)
        self._photo = ImageTk.PhotoImage(img)
        self.canvas.itemconfig(self._orb_item, image=self._photo)
        self.root.after(150, self._pulse)

    def _tick_clock(self):
        self.clock_lbl.config(text=time.strftime("%H:%M:%S"))
        self.root.after(1000, self._tick_clock)

    # --- status dot (gateway up?) ---
    def _status_loop(self):
        while True:
            up = False
            try:
                with urllib.request.urlopen(STATUS_URL, timeout=2) as r:
                    up = r.status == 200 and json.load(r).get("gateway") == "online"
            except Exception:
                pass
            try:
                self.root.after(0, self._set_status, up)
            except Exception:
                return
            self._keep_topmost()
            time.sleep(15)

    def _set_status(self, up):
        try:
            self.dot.itemconfig(self.dot_item,
                                fill="#7bd88f" if up else "#e07a7a")
            self.status_lbl.config(text="online" if up else "gateway down",
                                   fg="#7bd88f" if up else "#e07a7a")
        except Exception:
            pass

    # --- drag / click ---
    def _on_press(self, e):
        self._press = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y())

    def _on_drag(self, e):
        if not self._press:
            return
        px, py, gx, gy = self._press
        dx, dy = e.x_root - px, e.y_root - py
        if abs(dx) > 4 or abs(dy) > 4:
            self.root.geometry(f"+{gx + dx}+{gy + dy}")

    def _on_release(self, e):
        if not self._press:
            return
        px, py, gx, gy = self._press
        self._press = None
        if abs(e.x_root - px) <= 4 and abs(e.y_root - py) <= 4:
            open_dashboard()

    # --- screen peek ---
    def screen_peek(self):
        if self.screen_btn["state"] == "disabled":
            return
        self.screen_btn.config(state="disabled", text="WATCHING...")
        threading.Thread(target=self._screen_worker, daemon=True).start()

    def _screen_worker(self):
        answer = None
        try:
            # capture here (user session has a desktop; the gateway SYSTEM does not)
            import base64 as b64mod
            import io
            from PIL import ImageGrab
            img = ImageGrab.grab(all_screens=True)
            img.thumbnail((1024, 1024))
            buf = io.BytesIO()
            img.save(buf, "PNG")
            image = b64mod.b64encode(buf.getvalue()).decode("ascii")
            payload = json.dumps({"question": "", "image": image}).encode("utf-8")
            req = urllib.request.Request(SCREEN_URL, data=payload,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=480) as r:
                answer = json.load(r).get("response", "(no answer)")
        except Exception as e:
            answer = f"[screen error: {e}]"
        try:
            self.root.after(0, self._show_screen_answer, answer)
        except Exception:
            pass

    def _show_screen_answer(self, answer):
        try:
            self.screen_btn.config(state="normal", text="SCREEN")
        except Exception:
            return
        win = tk.Toplevel(self.root)
        win.title("DHONI sees")
        win.configure(bg=BLACK)
        win.attributes("-topmost", True)
        try:
            win.iconbitmap(ORB_ICO)
        except Exception:
            pass
        frame = tk.Frame(win, bg=GOLD, padx=1, pady=1)
        frame.pack(fill="both", expand=True)
        body = tk.Frame(frame, bg=BLACK, padx=10, pady=10)
        body.pack(fill="both", expand=True)
        tk.Label(body, text="WHAT I SEE", font=("Segoe UI", 9, "bold"),
                 fg=GOLD, bg=BLACK).pack(anchor="w")
        txt = tk.Text(body, wrap="word", width=56, height=10, bg="#0a0a0a",
                      fg="#e8dcc0", relief="solid", bd=1, highlightthickness=1,
                      highlightbackground=GOLD_DIM, font=("Segoe UI", 10))
        txt.pack(fill="both", expand=True, pady=(6, 8))
        txt.insert("1.0", answer)
        txt.config(state="disabled")
        tk.Button(body, text="CLOSE", command=win.destroy, fg=GOLD, bg="#151205",
                  activebackground="#221c07", bd=1, relief="solid",
                  highlightthickness=1, highlightbackground=GOLD_DIM,
                  font=("Segoe UI", 9, "bold"), cursor="hand2").pack(anchor="e")
        win.geometry(f"+{self.root.winfo_x()}+{self.root.winfo_y() + H + 6}")


def main():
    if _find_window("DHONI Orb"):
        return  # already running (task restarted while alive)
    root = tk.Tk()
    OrbWidget(root)
    root.mainloop()


if __name__ == "__main__":
    main()
