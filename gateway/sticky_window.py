"""B2 sticky notes - two always-on-top mini-windows (PySide6) on the desktop.

Personal (right-top) and Professional (right-below) render the markdown notes
in D:\\dhoni-data\\notes\\ (written by the 9:30 digest and hourly trickle).
EDITABLE (type directly, autosaves back to the .md after 1s idle), RESIZABLE
(QSizeGrip bottom-right, size remembered), drag by the title bar area.
Auto-refresh on file mtime - skipped while you are editing (focus guard).

HIDDEN by default - Ctrl+Alt+N (same RegisterHotKey pattern as the talk
switch Ctrl+Alt+T) or the voice command "show me notes" / "hide notes"
(gateway writes sticky_cmd.flag = show|hide|toggle; polled every 2s)
brings the notes up / puts them away.

Runs as the DhoniSticky scheduled task (logon, pythonw, no console).
Logs to D:\\dhoni-data\\logs\\sticky.log; quit-flag sticky_quit.flag = clean
exit (watchdog/task must not relaunch).
"""
import json
import os
import sys

LOG_PATH = r"D:\dhoni-data\logs\sticky.log"
CFG_PATH = r"D:\dhoni-data\config\sticky.json"
QUIT_FLAG = r"D:\dhoni-data\logs\sticky_quit.flag"
CMD_FLAG = r"D:\dhoni-data\logs\sticky_cmd.flag"  # show|hide|toggle (voice)
LOCK_PATH = r"D:\dhoni-data\logs\sticky.lock"
NOTE_DIR = r"D:\dhoni-data\notes"
REFRESH_MS = 30_000
POLL_MS = 2_000
HOTKEY_POLL_MS = 150
SAVE_DEBOUNCE_MS = 1_000
W0, H0 = 320, 260          # default size
W_MIN, H_MIN = 220, 160    # resize floor
NOTES_HOTKEY_ID = 0xD11  # Ctrl+Alt+N (talk switch owns 0xD10)

NOTES = [  # (stem, title, accent)
    ("personal", "PERSONAL", "#c9a227"),
    ("professional", "PROFESSIONAL", "#7aa2f7"),
]
DEFAULT_TEXT = ("No mail yet, boss.\n\nOnce the Gmail vault keys exist "
                "(README B1), the 9:30 digest and hourly trickle fill "
                "this note automatically.\n\nYou can type here - edits "
                "save automatically.")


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
    sys.stdout = Tee(sys.stdout, f)
    sys.stderr = Tee(sys.stderr, f)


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


def note_path(stem):
    return os.path.join(NOTE_DIR, f"{stem}.md")


def note_text(stem):
    try:
        with open(note_path(stem), "r", encoding="utf-8") as f:
            t = f.read().strip()
        return t or DEFAULT_TEXT
    except Exception:
        return DEFAULT_TEXT


def note_mtime(stem):
    try:
        return os.path.getmtime(note_path(stem))
    except Exception:
        return 0.0


def note_save(stem, text):
    try:
        os.makedirs(NOTE_DIR, exist_ok=True)
        with open(note_path(stem), "w", encoding="utf-8") as f:
            f.write(text.rstrip() + "\n")
        return True
    except Exception as e:
        print(f"[sticky:{stem}] save failed: {e}")
        return False


from PySide6.QtCore import Qt, QTimer, QPoint, QObject, QEvent  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import (QApplication, QFrame, QLabel, QTextEdit,  # noqa: E402
                               QVBoxLayout, QWidget, QSizeGrip)


class _DragFilter(QObject):
    """Title-bar drag: press/move on the header moves the whole window."""

    def __init__(self, win, label):
        super().__init__(label)
        self._win = win
        self._label = label

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
            self._win._begin_drag(ev.globalPosition().toPoint())
            return True
        if t == QEvent.Type.MouseMove and self._win._dragging:
            self._win._move_drag(ev.globalPosition().toPoint())
            return True
        if t == QEvent.Type.MouseButtonRelease and self._win._dragging:
            self._win._end_drag()
            return True
        return False


class NoteWindow(QFrame):
    def __init__(self, stem, title, accent, cfg):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.stem = stem
        self.cfg_root = cfg
        self.ncfg = (cfg.get(stem) or {})
        self.accent = accent
        self._dragging = False
        self._drag_off = QPoint()
        self._mtime = 0.0
        self._dirty = False
        self.setWindowTitle(f"DHONI {title}")
        self.setMinimumSize(W_MIN, H_MIN)
        self.setStyleSheet(
            f"QFrame {{ background:#101018; border:1px solid {accent};"
            f"border-radius:8px; }}")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        lay.setSpacing(4)
        head = QLabel(f"  {title}   (drag to move)")
        head.setStyleSheet(
            f"color:{accent}; font-weight:600; font-size:11px;"
            f"letter-spacing:2px; background:transparent; border:none;"
            f"padding:2px 0;")
        head.setCursor(Qt.CursorShape.OpenHandCursor)
        lay.addWidget(head)
        self._drag_filter = _DragFilter(self, head)
        head.installEventFilter(self._drag_filter)

        self.body = QTextEdit()
        self.body.setAcceptRichText(False)
        self.body.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.body.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.body.setStyleSheet(
            "QTextEdit { background:transparent; border:none; color:#d8d4c8;"
            " font-size:12px; selection-background-color:#c9a227; }")
        lay.addWidget(self.body, 1)

        grip = QSizeGrip(self)
        grip.setStyleSheet("background:transparent;")
        lay.addWidget(grip, 0, Qt.AlignmentFlag.AlignRight)

        # load content + wire autosave (debounced)
        self.body.setPlainText(note_text(self.stem))
        self._mtime = note_mtime(self.stem)
        self.body.textChanged.connect(self._on_edited)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_DEBOUNCE_MS)
        self._save_timer.timeout.connect(self._flush_save)
        self._geom_timer = QTimer(self)
        self._geom_timer.setSingleShot(True)
        self._geom_timer.setInterval(400)
        self._geom_timer.timeout.connect(self._save_geom)

        # place / restore, clamped on-screen
        scr = QGuiApplication.primaryScreen().availableGeometry()
        w = int(self.ncfg.get("w", W0))
        h = int(self.ncfg.get("h", H0))
        x = int(self.ncfg.get("x", scr.x() + scr.width() - w - 24))
        y = int(self.ncfg.get("y", scr.y() + 24 + NOTES.index(
            (stem, title, accent)) * (h + 12)))
        self.resize(max(W_MIN, w), max(H_MIN, h))
        self.move(max(scr.x(), min(x, scr.x() + scr.width() - self.width())),
                  max(scr.y(), min(y, scr.y() + scr.height() - self.height())))

    # ---- edit / save ----
    def _on_edited(self):
        self._dirty = True
        self._save_timer.start()

    def _flush_save(self):
        if not self._dirty:
            return
        text = self.body.toPlainText()
        if note_save(self.stem, text):
            self._dirty = False
            self._mtime = note_mtime(self.stem)
            print(f"[sticky:{self.stem}] saved edit ({len(text)} chars)")

    # ---- refresh (never clobber in-progress edits) ----
    def refresh(self):
        if self.body.hasFocus() or self._dirty:
            return
        m = note_mtime(self.stem)
        if m == self._mtime:
            return
        self._mtime = m
        self.body.setPlainText(note_text(self.stem))
        print(f"[sticky:{self.stem}] refreshed (mtime={m:.0f})")

    # ---- drag ----
    def _begin_drag(self, gp):
        self._dragging = True
        self._drag_off = gp - self.pos()

    def _move_drag(self, gp):
        p = gp - self._drag_off
        scr = QGuiApplication.primaryScreen().availableGeometry()
        p.setX(max(scr.x(), min(p.x(), scr.x() + scr.width() - self.width())))
        p.setY(max(scr.y(), min(p.y(), scr.y() + scr.height() - self.height())))
        self.move(p)

    def _end_drag(self):
        self._dragging = False
        self._save_geom()
        print(f"[sticky:{self.stem}] moved to ({self.x()},{self.y()})")

    def _save_geom(self):
        self.ncfg["x"], self.ncfg["y"] = self.x(), self.y()
        self.ncfg["w"], self.ncfg["h"] = self.width(), self.height()
        self.cfg_root[self.stem] = self.ncfg
        save_cfg(self.cfg_root)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if hasattr(self, "_geom_timer"):
            self._geom_timer.start()


def _hotkey_thread(evt):
    """Ctrl+Alt+N -> evt: toggle note visibility (RegisterHotKey, no deps).

    Same pattern as the talk switch Ctrl+Alt+T in listen_daemon.py.
    """
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    MOD_CONTROL, MOD_ALT, MOD_NOREPEAT = 0x0002, 0x0001, 0x4000
    if not user32.RegisterHotKey(None, NOTES_HOTKEY_ID,
                                 MOD_CONTROL | MOD_ALT | MOD_NOREPEAT,
                                 ord("N")):
        print("[sticky] hotkey Ctrl+Alt+N FAILED to register (taken?)")
        return
    print("[sticky] hotkey armed: Ctrl+Alt+N = show/hide notes")
    msg = wintypes.MSG()
    try:
        while True:
            r = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r in (0, -1):
                break
            if msg.message == 0x0312 and msg.wParam == NOTES_HOTKEY_ID:
                evt.set()
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    finally:
        user32.UnregisterHotKey(None, NOTES_HOTKEY_ID)


def main():
    _init_log()
    from PySide6.QtCore import QLockFile
    lock = QLockFile(LOCK_PATH)
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        print("[sticky] another instance running - exiting")
        return 0
    try:
        if os.path.exists(QUIT_FLAG):
            os.remove(QUIT_FLAG)
        if os.path.exists(CMD_FLAG):
            os.remove(CMD_FLAG)
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    cfg = load_cfg()
    windows = [NoteWindow(stem, title, accent, cfg)
               for stem, title, accent in NOTES]

    # hidden until Ctrl+Alt+N or "show me notes" (voice) brings them up
    import threading
    hotkey_evt = threading.Event()
    threading.Thread(target=_hotkey_thread, args=(hotkey_evt,),
                     daemon=True).start()
    visible = {"on": False}

    def _apply(show):
        visible["on"] = show
        for w in windows:
            if show:
                w.refresh()
                w.show()
                w.raise_()
            else:
                w.hide()
        print(f"[sticky] notes {'shown' if show else 'hidden'}")

    def _set_visible(on, why):
        if on == visible["on"]:
            print(f"[sticky] already {'shown' if on else 'hidden'} ({why})")
            return
        _apply(on)

    refresh = QTimer()
    refresh.timeout.connect(lambda: [w.refresh() for w in windows]
                            if visible["on"] else None)
    refresh.start(REFRESH_MS)

    hotkey_check = QTimer()

    def _check_hotkey():
        if hotkey_evt.is_set():
            hotkey_evt.clear()
            _set_visible(not visible["on"], "hotkey")

    hotkey_check.timeout.connect(_check_hotkey)
    hotkey_check.start(HOTKEY_POLL_MS)

    poll = QTimer()

    def _poll():
        try:
            if os.path.exists(QUIT_FLAG):
                print("[sticky] quit flag seen - exiting")
                app.quit()
                return
            if os.path.exists(CMD_FLAG):
                with open(CMD_FLAG, "r", encoding="utf-8") as f:
                    cmd = (f.read() or "toggle").strip().lower()
                try:
                    os.remove(CMD_FLAG)
                except OSError:
                    pass
                if cmd == "show":
                    _set_visible(True, "voice")
                elif cmd == "hide":
                    _set_visible(False, "voice")
                else:
                    _set_visible(not visible["on"], "voice")
        except Exception:
            pass

    poll.timeout.connect(_poll)
    poll.start(POLL_MS)
    print(f"[sticky] started ({len(windows)} notes, hidden, editable; "
          f"Ctrl+Alt+N or voice to show)")
    rc = app.exec()
    lock.unlock()
    print("[sticky] quit")
    return rc


if __name__ == "__main__":
    sys.exit(main())
