"""DHONI orb - native frameless transparent always-on-top window (PySide6).

A2: crystal-only window, draggable, remembers position, sizes S/M/L,
    left click = open dashboard, right menu = Open dashboard / Mute voice /
    Lite mode / Size / Quit, single instance (QLockFile).
A3: heartbeat states - idle 60bpm pulse, listening faster + ripples (mic level),
    thinking rotating shimmer, speaking pulse follows level, alert fast pulse +
    color shift. 30 fps cap, pauses when screen is locked, lite mode = low fps
    and no glow layer.
Logs to D:\\dhoni-data\\logs\\orb.log; runs under pythonw (no console).
"""
import json
import math
import os
import sys
import time

LOG_PATH = r"D:\dhoni-data\logs\orb.log"
STATE_PATH = r"D:\dhoni-data\logs\orb_state.json"
HB_PATH = r"D:\dhoni-data\logs\orb_hb.txt"
QUIT_FLAG = r"D:\dhoni-data\logs\orb_quit.flag"
CFG_PATH = r"D:\dhoni-data\config\orb_window.json"
SVG_PATH = r"D:\DHONI\gateway\static\orb.svg"
DASH_URL = "http://127.0.0.1:8000/dashboard/"
LOCK_PATH = r"D:\dhoni-data\logs\orb.lock"
SIZES = {"small": 128, "medium": 176, "large": 232}
POLL_MS = 500


def _init_log():
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    os.makedirs(os.path.dirname(CFG_PATH), exist_ok=True)

    class Tee:
        def __init__(self, *streams):
            self.streams = streams

        def write(self, s):
            for st in self.streams:
                try:
                    st.write(s)
                    st.flush()
                except Exception:
                    pass
            return len(s)

        def flush(self):
            for st in self.streams:
                try:
                    st.flush()
                except Exception:
                    pass

    f = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    real_out, real_err = sys.stdout, sys.stderr
    sys.stdout = Tee(real_out, f)
    sys.stderr = Tee(real_err, f)


def screen_locked():
    """True when the Winlogon/lock screen is up (LogonUI.exe running)."""
    import ctypes
    from ctypes import wintypes
    TH32CS_SNAPPROCESS = 0x2
    PROCESSENTRY32 = type("PROCESSENTRY32", (ctypes.Structure,), {
        "_fields_": [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                     ("th32ProcessID", wintypes.DWORD),
                     ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                     ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                     ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                     ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * 260)]})
    snap = ctypes.windll.kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap in (0, -1):
        return False
    pe = PROCESSENTRY32()
    pe.dwSize = ctypes.sizeof(PROCESSENTRY32)
    found = False
    try:
        if ctypes.windll.kernel32.Process32First(snap, ctypes.byref(pe)):
            while True:
                if pe.szExeFile.lower() == b"logonui.exe":
                    found = True
                    break
                if not ctypes.windll.kernel32.Process32Next(snap, ctypes.byref(pe)):
                    break
    finally:
        ctypes.windll.kernel32.CloseHandle(snap)
    return found


def load_cfg():
    try:
        with open(CFG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(cfg):
    try:
        with open(CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


def read_state():
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            s = json.load(f)
        if time.time() - float(s.get("ts", 0)) < 30:
            s.setdefault("state", "idle")
            s.setdefault("level", 0.0)
            return s
    except Exception:
        pass
    return {"state": "idle", "level": 0.0, "ts": 0}


from PySide6.QtCore import Qt, QTimer, QPoint, QUrl, QRectF, QLockFile
from PySide6.QtGui import (QAction, QActionGroup, QColor, QDesktopServices,
                           QGuiApplication, QIcon, QPainter, QPen, QPixmap)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QMenu, QWidget


def heartbeat(phase):
    """One heartbeat cycle, phase in [0,1). Double-thump, ~60 BPM feel."""
    p1 = math.exp(-(((phase - 0.10) % 1.0) ** 2) / (2 * 0.055 ** 2))
    p2 = 0.55 * math.exp(-(((phase - 0.34) % 1.0) ** 2) / (2 * 0.075 ** 2))
    return min(1.0, p1 + p2)


class OrbWindow(QWidget):
    def __init__(self, cfg):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowIcon(QIcon(os.path.join(os.path.dirname(SVG_PATH), "orb.ico")))
        self.cfg = cfg
        self.size_name = cfg.get("size", "medium")
        self.muted = bool(cfg.get("muted", False))
        self.lite = bool(cfg.get("lite", False))
        self.setWindowTitle("DHONI Orb")
        self.setFixedSize(SIZES[self.size_name], SIZES[self.size_name])
        if "x" in cfg and "y" in cfg:
            self.move(int(cfg["x"]), int(cfg["y"]))
        else:
            screen = QGuiApplication.primaryScreen().availableGeometry()
            self.move(screen.x() + 24, screen.y() + 24)
        # never restore off-screen (stale/corrupt config)
        scr = QGuiApplication.primaryScreen().availableGeometry()
        sz = SIZES[self.size_name]
        self.move(max(scr.x(), min(self.x(), scr.x() + scr.width() - sz)),
                  max(scr.y(), min(self.y(), scr.y() + scr.height() - sz)))

        self.renderer = QSvgRenderer(SVG_PATH)
        self._svg_mtime = os.path.getmtime(SVG_PATH) if os.path.exists(SVG_PATH) else 0
        self._base = None
        try:
            if os.path.exists(QUIT_FLAG):
                os.remove(QUIT_FLAG)
        except Exception:
            pass

        self.dragging = False
        self.drag_offset = QPoint()
        self.press_pos = None
        self.t0 = time.monotonic()
        self.state = read_state()
        self._lock_check = 0.0
        self._locked = False
        self._last_state_read = 0.0
        self._hb_next = 0.0

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(33)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.poll_state)
        self.poll.start(POLL_MS)
        print(f"[orb] started size={self.size_name} pos=({self.x()},{self.y()}) "
              f"lite={self.lite} muted={self.muted}")

    # ---------- A2: interaction ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.dragging = True
            self.press_pos = e.globalPosition().toPoint()
            self.drag_offset = self.press_pos - self.pos()
            e.accept()
        elif e.button() == Qt.MouseButton.RightButton:
            self.open_menu(e.globalPosition().toPoint())
            e.accept()

    def mouseMoveEvent(self, e):
        if self.dragging:
            p = e.globalPosition().toPoint() - self.drag_offset
            scr = QGuiApplication.primaryScreen().availableGeometry()
            sz = self.width()
            p.setX(max(scr.x(), min(p.x(), scr.x() + scr.width() - sz)))
            p.setY(max(scr.y(), min(p.y(), scr.y() + scr.height() - sz)))
            self.move(p)
            e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.dragging:
            self.dragging = False
            moved = (e.globalPosition().toPoint() - self.press_pos).manhattanLength()
            if moved < 6:
                self.open_dashboard()
            else:
                self.persist()
            e.accept()

    def open_dashboard(self):
        print("[orb] open dashboard")
        QDesktopServices.openUrl(QUrl(DASH_URL))

    def persist(self):
        self.cfg.update({"x": self.x(), "y": self.y(), "size": self.size_name,
                         "muted": self.muted, "lite": self.lite})
        save_cfg(self.cfg)

    def open_menu(self, pos):
        m = QMenu(self)
        a_open = QAction("Open dashboard", self)
        a_open.triggered.connect(self.open_dashboard)
        m.addAction(a_open)
        a_mute = QAction("Mute voice", self)
        a_mute.setCheckable(True)
        a_mute.setChecked(self.muted)
        a_mute.toggled.connect(self.set_muted)
        m.addAction(a_mute)
        a_lite = QAction("Lite mode", self)
        a_lite.setCheckable(True)
        a_lite.setChecked(self.lite)
        a_lite.toggled.connect(self.set_lite)
        m.addAction(a_lite)
        sz = m.addMenu("Size")
        grp = QActionGroup(self)
        for name in ("small", "medium", "large"):
            a = QAction(name.capitalize(), self)
            a.setCheckable(True)
            a.setChecked(name == self.size_name)
            grp.addAction(a)
            a.triggered.connect(lambda _=False, n=name: self.set_size(n))
            sz.addAction(a)
        m.addSeparator()
        a_quit = QAction("Quit", self)
        a_quit.triggered.connect(self.close)
        m.addAction(a_quit)
        m.exec(pos)

    def set_muted(self, v):
        self.muted = v
        print(f"[orb] mute voice = {v}")
        self.persist()

    def set_lite(self, v):
        self.lite = v
        print(f"[orb] lite mode = {v}")
        self.persist()

    def set_size(self, name):
        self.size_name = name
        self.setFixedSize(SIZES[name], SIZES[name])
        self._base = None
        print(f"[orb] size = {name}")
        self.persist()
        self.update()

    def closeEvent(self, e):
        self.persist()
        try:
            with open(QUIT_FLAG, "w", encoding="utf-8") as f:
                f.write(str(time.time()))
        except Exception:
            pass
        print("[orb] quit")
        super().closeEvent(e)

    # ---------- A3: state + heartbeat ----------
    def poll_state(self):
        now = time.monotonic()
        if now - self._last_state_read > (2.0 if self.lite else 0.4):
            self._last_state_read = now
            self.state = read_state()
        if now - self._lock_check > 2.0:
            self._lock_check = now
            self._locked = screen_locked()
        want = 1000 if self._locked else (100 if self.lite else 33)
        if not self.timer.isActive():
            self.timer.start(want)
            print("[orb] unlocked - animation resumed")
        elif self.timer.interval() != want:
            self.timer.setInterval(want)
            print("[orb] screen locked - slowed to 1 Hz (heartbeat kept)" if self._locked
                  else "[orb] unlocked - animation resumed")

    def tick(self):
        self.update()
        if time.monotonic() >= self._hb_next:
            self._hb_next = time.monotonic() + 2.0
            try:
                with open(HB_PATH, "w", encoding="utf-8") as f:
                    f.write(str(time.time()))
            except Exception:
                pass

    def _pulse(self, now):
        st = self.state.get("state", "idle")
        lvl = max(0.0, min(1.0, float(self.state.get("level", 0.0))))
        if st == "listening":
            rate, amp = 1.8, 0.06 + 0.04 * lvl
        elif st == "thinking":
            rate, amp = 1.4, 0.05
        elif st == "speaking":
            rate, amp = 1.6, 0.03 + 0.06 * lvl
        elif st in ("alert", "capturing"):
            rate, amp = 2.4, 0.07
        else:
            # idle = static crystal: no visible heartbeat until DHONI is working
            return 1.0, 0.0, lvl
        phase = ((now - self.t0) * rate) % 1.0
        h = heartbeat(phase)
        scale = 1.0 + amp * h
        return scale, h, lvl

    def paintEvent(self, _):
        if not self.renderer.isValid():
            return
        now = time.monotonic()
        try:
            m = os.path.getmtime(SVG_PATH)
            if m != self._svg_mtime:
                self._svg_mtime = m
                self.renderer = QSvgRenderer(SVG_PATH)
                self._base = None
        except Exception:
            pass
        w = self.width()
        if self._base is None or self._base.width() != w * 2:
            from PySide6.QtCore import QSize
            self._base = QPixmap(w * 2, w * 2)
            self._base.fill(Qt.GlobalColor.transparent)
            p = QPainter(self._base)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.renderer.render(p, QRectF(0, 0, w * 2, w * 2))
            p.end()

        scale, h, lvl = self._pulse(now)
        st = self.state.get("state", "idle")
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        if st == "thinking" and not self.lite:
            p.translate(w / 2, w / 2)
            p.rotate(((now - self.t0) * 45) % 360)
            p.translate(-w / 2, -w / 2)

        target = w * scale
        off = (w - target) / 2
        if not self.lite:
            p.setOpacity(0.35 + 0.35 * h)
            g = target * 1.10
            go = (w - g) / 2
            p.drawPixmap(QRectF(go, go, g, g), self._base,
                         QRectF(0, 0, self._base.width(), self._base.height()))
        p.setOpacity(1.0)
        p.drawPixmap(QRectF(off, off, target, target), self._base,
                     QRectF(0, 0, self._base.width(), self._base.height()))

        if st in ("listening", "speaking") and (lvl > 0.02 or st == "listening"):
            rings = 2 if self.lite else 3
            for i in range(rings):
                rp = ((now - self.t0) * 1.3 + i / rings) % 1.0
                rr = (w * 0.42) * (1.0 + 0.55 * rp)
                alpha = max(0.0, (1.0 - rp)) * (0.5 * (lvl if lvl > 0.02 else 0.25))
                if alpha <= 0.02:
                    continue
                pen = QPen(QColor(196, 132, 252, int(255 * alpha)))
                pen.setWidthF(1.6)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QRectF(w / 2 - rr, w / 2 - rr, rr * 2, rr * 2))

        if st in ("alert", "capturing"):
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
            p.fillRect(self.rect(), QColor(255, 95, 158, int(60 + 60 * h)))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        if st != "idle":
            label = {"thinking": "thinking", "listening": "listening",
                     "speaking": "speaking", "capturing": "capturing screen",
                     "alert": "alert"}.get(st, st)
            p.setPen(QPen(QColor(230, 220, 255, 215)))
            f = self.font()
            f.setPointSizeF(7.0)
            p.setFont(f)
            p.drawText(self.rect().adjusted(0, 0, 0, -4), Qt.AlignmentFlag.AlignHCenter
                       | Qt.AlignmentFlag.AlignBottom, label)
        p.end()


def main():
    _init_log()
    lock = QLockFile(LOCK_PATH)
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        print("[orb] another instance running - exiting")
        return 0
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    cfg = load_cfg()
    w = OrbWindow(cfg)
    w.setWindowIcon(QIcon(os.path.join(os.path.dirname(SVG_PATH), "orb.ico")))
    w.show()
    rc = app.exec()
    lock.unlock()
    return rc


if __name__ == "__main__":
    sys.exit(main())
