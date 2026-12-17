"""B2 sticky board - one always-on-top window (PySide6) with three panes.

Layout (user decision 2026-12-10):
    TASKS TO BE DONE          <- editable, autosaves to notes\\tasks.md
    PERSONAL | PROFESSIONAL   <- mail notes; double-click a mail line to
                                 promote it into Tasks ("important")

48h expiry: brain.notes.purge_expired() drops untreated ## New mail lines
older than 48h on load and every refresh cycle.

SHOWS ON START (user spec 2026-12-17: open laptop -> see all updates; boot
also runs a digest catchup if 9:30 was missed). Ctrl+Alt+N or voice
"show me notes" / "open work" / "show my tasks" still toggles (gateway
writes sticky_cmd.flag = show|hide|toggle|important; polled every 2s).
Voice "this is important" = promote the line under the cursor (or the
newest mail line) in the last-focused mail pane.

EDITABLE (type directly, autosaves after 1s idle), RESIZABLE (QSizeGrip),
drag by the title bar. Refresh on file mtime - skipped while editing.

Runs as the DhoniSticky scheduled task (logon, pythonw). Logs to
D:\\dhoni-data\\logs\\sticky.log; quit-flag sticky_quit.flag = clean exit.
"""
import json
import os
import sys

LOG_PATH = r"D:\dhoni-data\logs\sticky.log"
CFG_PATH = r"D:\dhoni-data\config\sticky.json"
QUIT_FLAG = r"D:\dhoni-data\logs\sticky_quit.flag"
CMD_FLAG = r"D:\dhoni-data\logs\sticky_cmd.flag"  # show|hide|toggle|important
LOCK_PATH = r"D:\dhoni-data\logs\sticky.lock"
NOTE_DIR = r"D:\dhoni-data\notes"
REFRESH_MS = 30_000
POLL_MS = 2_000
HOTKEY_POLL_MS = 150
SAVE_DEBOUNCE_MS = 1_000
W0, H0 = 460, 560          # default board size
W_MIN, H_MIN = 280, 220    # resize floor
NOTES_HOTKEY_ID = 0xD11  # Ctrl+Alt+N (talk switch owns 0xD10)

# pane stems: tasks (top), then mail side-by-side
TASKS_STEM = "tasks"
MAIL_PANES = [  # (stem, title, accent)
    ("personal", "PERSONAL", "#c9a227"),
    ("professional", "PROFESSIONAL", "#7aa2f7"),
]
TASKS_TITLE, TASKS_ACCENT = "TASKS TO BE DONE", "#c9a227"

DEFAULT_TASKS = (
    "Type tasks here - they save automatically.\n"
    'From chat: say "remind me to ..." or "add task ..." and it lands here.\n'
    "Double-click a mail line below to move it to work."
)
DEFAULT_MAIL = ("No mail yet, boss.\n\nOnce the Gmail vault keys exist "
                "(README B1), the 9:30 digest and hourly trickle fill "
                "this note automatically.\n\nDouble-click a line to move "
                "it to Tasks.")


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


def note_text(stem, default):
    try:
        with open(note_path(stem), "r", encoding="utf-8") as f:
            t = f.read().strip()
        return t or default
    except Exception:
        return default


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


def _purge_expired():
    """48h mail expiry - delegate to brain.notes (shared with digest)."""
    try:
        sys.path.insert(0, r"D:\DHONI")
        from brain import notes as store
        n = store.purge_expired(base=NOTE_DIR)
        if n:
            print(f"[sticky] purged {n} expired mail line(s) (>48h)")
        return n
    except Exception as e:
        print(f"[sticky] purge failed: {e}")
        return 0


def _promote(stem, line):
    """Move a mail line into Tasks (double-click / voice important)."""
    try:
        sys.path.insert(0, r"D:\DHONI")
        from brain import notes as store
        ok = store.promote_from_note(stem, line, base=NOTE_DIR)
        print(f"[sticky] promote from {stem}: ok={ok} line={line[:60]!r}")
        return ok
    except Exception as e:
        print(f"[sticky] promote failed: {e}")
        return False


from PySide6.QtCore import Qt, QTimer, QPoint, QObject, QEvent, Signal  # noqa: E402
from PySide6.QtGui import QGuiApplication, QTextCursor  # noqa: E402
from PySide6.QtWidgets import (QApplication, QFrame, QLabel, QTextEdit,  # noqa: E402
                               QVBoxLayout, QHBoxLayout, QWidget, QSizeGrip)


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


class MailEdit(QTextEdit):
    """Mail pane: double-click a line -> promote it to Tasks."""
    line_promoted = Signal(str, str)  # (stem, line)

    def __init__(self, stem, parent=None):
        super().__init__(parent)
        self.stem = stem

    def mouseDoubleClickEvent(self, ev):
        cursor = self.cursorForPosition(ev.pos())
        cursor.select(QTextCursor.SelectionType.LineUnderCursor)
        line = cursor.selectedText()
        if line.strip().startswith("-"):
            self.line_promoted.emit(self.stem, line)
            return  # swallow: promotion replaces content via refresh
        super().mouseDoubleClickEvent(ev)


class BoardWindow(QFrame):
    def __init__(self, cfg):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.cfg_root = cfg
        self.bcfg = cfg.get("board") or {}
        self._dragging = False
        self._drag_off = QPoint()
        self._dirty = {TASKS_STEM: False,
                       **{s: False for s, _, _ in MAIL_PANES}}
        self._mtimes = {TASKS_STEM: 0.0,
                        **{s: 0.0 for s, _, _ in MAIL_PANES}}
        self._focus_stem = "personal"   # last-focused mail pane (voice important)
        self.setWindowTitle("DHONI Board")
        self.setMinimumSize(W_MIN, H_MIN)
        self.setStyleSheet(
            f"QFrame {{ background:#101018; border:1px solid {TASKS_ACCENT};"
            f"border-radius:8px; }}")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        lay.setSpacing(4)

        head = QLabel("  DHONI BOARD   (drag to move)")
        head.setStyleSheet(
            f"color:{TASKS_ACCENT}; font-weight:600; font-size:11px;"
            f"letter-spacing:2px; background:transparent; border:none;"
            f"padding:2px 0;")
        head.setCursor(Qt.CursorShape.OpenHandCursor)
        lay.addWidget(head)
        self._drag_filter = _DragFilter(self, head)
        head.installEventFilter(self._drag_filter)

        # ---- Tasks pane (top, full width) ----
        tlabel = QLabel(TASKS_TITLE)
        tlabel.setStyleSheet(
            f"color:{TASKS_ACCENT}; font-weight:600; font-size:10px;"
            f"letter-spacing:1px; background:transparent; border:none;")
        lay.addWidget(tlabel)
        self.tasks = QTextEdit()
        self._wire_edit(self.tasks, TASKS_STEM, DEFAULT_TASKS)
        lay.addWidget(self.tasks, 3)

        # ---- Mail panes (bottom, side-by-side) ----
        row = QHBoxLayout()
        row.setSpacing(6)
        self.mail_edits = {}
        for stem, title, accent in MAIL_PANES:
            col = QVBoxLayout()
            col.setSpacing(2)
            ml = QLabel(title)
            ml.setStyleSheet(
                f"color:{accent}; font-weight:600; font-size:10px;"
                f"letter-spacing:1px; background:transparent; border:none;")
            col.addWidget(ml)
            edit = MailEdit(stem)
            edit.installEventFilter(self)  # track focus for voice important
            edit.line_promoted.connect(self._on_promote)
            self._wire_edit(edit, stem, DEFAULT_MAIL)
            self.mail_edits[stem] = edit
            col.addWidget(edit, 1)
            row.addLayout(col, 1)
        lay.addLayout(row, 2)

        grip = QSizeGrip(self)
        grip.setStyleSheet("background:transparent;")
        lay.addWidget(grip, 0, Qt.AlignmentFlag.AlignRight)

        # load content + wire autosave (debounced, per pane)
        self._load_all()
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_DEBOUNCE_MS)
        self._save_timer.timeout.connect(self._flush_save)
        self._geom_timer = QTimer(self)
        self._geom_timer.setSingleShot(True)
        self._geom_timer.interval = 400
        self._geom_timer.timeout.connect(self._save_geom)

        # place / restore, clamped on-screen
        scr = QGuiApplication.primaryScreen().availableGeometry()
        w = int(self.bcfg.get("w", W0))
        h = int(self.bcfg.get("h", H0))
        x = int(self.bcfg.get("x", scr.x() + scr.width() - w - 24))
        y = int(self.bcfg.get("y", scr.y() + 24))
        self.resize(max(W_MIN, w), max(H_MIN, h))
        self.move(max(scr.x(), min(x, scr.x() + scr.width() - self.width())),
                  max(scr.y(), min(y, scr.y() + scr.height() - self.height())))

    def _wire_edit(self, edit, stem, default):
        edit.setAcceptRichText(False)
        edit.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        edit.setStyleSheet(
            "QTextEdit { background:transparent; border:none; color:#d8d4c8;"
            " font-size:12px; selection-background-color:#c9a227; }")
        edit.setPlainText(note_text(stem, default))
        self._mtimes[stem] = note_mtime(stem)
        edit.textChanged.connect(lambda s=stem: self._on_edited(s))

    # ---- focus tracking (voice 'this is important' target) ----
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.FocusIn:
            for stem, edit in self.mail_edits.items():
                if obj is edit:
                    self._focus_stem = stem
                    break
        return super().eventFilter(obj, ev)

    def _edit_for(self, stem):
        return self.tasks if stem == TASKS_STEM else self.mail_edits[stem]

    def _default_for(self, stem):
        return DEFAULT_TASKS if stem == TASKS_STEM else DEFAULT_MAIL

    def _load_all(self):
        for stem in [TASKS_STEM] + [s for s, _, _ in MAIL_PANES]:
            edit = self._edit_for(stem)
            if edit.hasFocus() or self._dirty[stem]:
                continue
            m = note_mtime(stem)
            if m == self._mtimes[stem]:
                continue
            self._mtimes[stem] = m
            edit.setPlainText(note_text(stem, self._default_for(stem)))

    # ---- edit / save ----
    def _on_edited(self, stem):
        self._dirty[stem] = True
        self._save_timer.start()

    def _flush_save(self):
        for stem in [TASKS_STEM] + [s for s, _, _ in MAIL_PANES]:
            if not self._dirty[stem]:
                continue
            edit = self._edit_for(stem)
            text = edit.toPlainText()
            if note_save(stem, text):
                self._dirty[stem] = False
                self._mtimes[stem] = note_mtime(stem)
                print(f"[sticky:{stem}] saved edit ({len(text)} chars)")

    # ---- promote (double-click / voice important) ----
    def _on_promote(self, stem, line):
        # flush pending edits first so the file matches what we promote from
        if self._dirty.get(stem):
            edit = self._edit_for(stem)
            if note_save(stem, edit.toPlainText()):
                self._dirty[stem] = False
                self._mtimes[stem] = note_mtime(stem)
        if _promote(stem, line):
            self._load_all()   # mtime changed on tasks + source note
            print(f"[sticky] moved to Tasks: {line[:70]!r}")

    def promote_voice(self):
        """Voice 'this is important': cursor line, else newest mail line."""
        stem = self._focus_stem
        edit = self.mail_edits[stem]
        cursor = edit.textCursor()
        if cursor.hasSelection():
            line = cursor.selectedText().splitlines()[0]
        else:
            cursor.select(QTextCursor.SelectionType.LineUnderCursor)
            line = cursor.selectedText()
        if not line.strip().startswith("-"):
            line = ""
            for l in edit.toPlainText().splitlines():
                if l.strip().startswith("- [") or (
                        l.strip().startswith("- ") and "[" in l):
                    line = l
                    break
        if line and line.strip().startswith("-"):
            self._on_promote(stem, line)
            return True
        print(f"[sticky] important: no mail line found in {stem}")
        return False

    # ---- refresh (never clobber in-progress edits) ----
    def refresh(self):
        _purge_expired()
        self._load_all()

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
        print(f"[sticky] moved to ({self.x()},{self.y()})")

    def _save_geom(self):
        self.bcfg["x"], self.bcfg["y"] = self.x(), self.y()
        self.bcfg["w"], self.bcfg["h"] = self.width(), self.height()
        self.cfg_root["board"] = self.bcfg
        save_cfg(self.cfg_root)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if hasattr(self, "_geom_timer"):
            self._geom_timer.start()


def _hotkey_thread(evt):
    """Ctrl+Alt+N -> evt: toggle board visibility (RegisterHotKey, no deps)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    MOD_CONTROL, MOD_ALT, MOD_NOREPEAT = 0x0002, 0x0001, 0x4000
    if not user32.RegisterHotKey(None, NOTES_HOTKEY_ID,
                                 MOD_CONTROL | MOD_ALT | MOD_NOREPEAT,
                                 ord("N")):
        print("[sticky] hotkey Ctrl+Alt+N FAILED to register (taken?)")
        return
    print("[sticky] hotkey armed: Ctrl+Alt+N = show/hide board")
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
    _purge_expired()
    cfg = load_cfg()
    board = BoardWindow(cfg)

    # 2026-12-17 user spec: open laptop -> SEE updates. Board shows on start
    # (was hidden-by-default); Ctrl+Alt+N / voice still toggles after that.
    # Boot catchup: if 9:30 digest was missed (PC off), fetch it now so the
    # board fills with fresh mail (idempotent with DhoniCatchup SYSTEM task).
    import threading
    hotkey_evt = threading.Event()
    threading.Thread(target=_hotkey_thread, args=(hotkey_evt,),
                     daemon=True).start()
    visible = {"on": False}

    def _boot_catchup():
        try:
            from brain import digest
            if digest.catchup_needed():
                r = digest.run_digest()
                print(f"[sticky] boot catchup digest: "
                      f"ok={r.get('ok')} skipped={r.get('skipped')} "
                      f"reason={r.get('reason', '-')} counts={r.get('counts')}")
                if visible["on"]:
                    board.refresh()
            else:
                print("[sticky] boot catchup: nothing due")
        except Exception as e:
            print(f"[sticky] boot catchup failed: {e}")

    threading.Thread(target=_boot_catchup, daemon=True).start()

    def _apply(show):
        visible["on"] = show
        if show:
            board.refresh()
            board.show()
            board.raise_()
            board.activateWindow()
        else:
            board.hide()
        print(f"[sticky] board {'shown' if show else 'hidden'}")

    def _set_visible(on, why):
        if on == visible["on"]:
            print(f"[sticky] already {'shown' if on else 'hidden'} ({why})")
            return
        _apply(on)

    # show ~2s after logon so the desktop settles first
    QTimer.singleShot(2000, lambda: _set_visible(True, "logon-updates"))

    refresh = QTimer()
    refresh.timeout.connect(board.refresh if visible["on"] else (lambda: None))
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
                elif cmd == "important":
                    if not visible["on"]:
                        _set_visible(True, "voice-important")
                    board.promote_voice()
                else:
                    _set_visible(not visible["on"], "voice")
        except Exception as e:
            print(f"[sticky] poll error: {e}")

    poll.timeout.connect(_poll)
    poll.start(POLL_MS)
    print(f"[sticky] board started (tasks + personal + professional, "
          f"SHOWS ON START for updates; Ctrl+Alt+N or voice toggles)")
    rc = app.exec()
    lock.unlock()
    print("[sticky] quit")
    return rc


if __name__ == "__main__":
    sys.exit(main())
