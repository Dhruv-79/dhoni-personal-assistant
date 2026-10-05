"""Plays queued TTS wavs in the USER session (DhoniSpeak task, pythonw, no console).

The gateway (SYSTEM, session 0) synthesizes into D:\\dhoni-data\\tts\\queue but has no
audio device - this process plays each wav via winsound, drives the orb 'speaking'
heartbeat (level = playback progress), then deletes the file.
Double-gates: orb 'muted' flag and tts quiet hours (skip + delete + log).
"""
import glob
import json
import os
import sys
import threading
import time
import wave

QUEUE_DIR = r"D:\dhoni-data\tts\queue"
STATE_PATH = r"D:\dhoni-data\logs\orb_state.json"
CFG_PATH = r"D:\dhoni-data\config\tts.json"
ORB_CFG_PATH = r"D:\dhoni-data\config\orb_window.json"
LOG_PATH = r"D:\dhoni-data\logs\speak.log"
LOCK_PATH = r"D:\dhoni-data\logs\speak.lock"
POLL_S = 0.15


def _init_log():
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    os.makedirs(os.path.dirname(LOCK_PATH), exist_ok=True)

    class Tee:
        def __init__(self, orig, out):
            self.orig, self.out = orig, out
        def write(self, s):
            for w in (self.out, self.orig):
                try:
                    w.write(s)
                except Exception:
                    pass
        def flush(self):
            for w in (self.out, self.orig):
                try:
                    w.flush()
                except Exception:
                    pass
        def isatty(self):
            return False

    f = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    sys.stdout = Tee(sys.__stdout__, f)
    sys.stderr = Tee(sys.__stderr__, f)


def _pid_alive(pid):
    try:
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if h:
            ctypes.windll.kernel32.CloseHandle(h)
            return True
        return False
    except Exception:
        return False


def _take_lock():
    try:
        fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        try:
            with open(LOCK_PATH, "r", encoding="utf-8") as f:
                old_pid = f.read().strip()
            stale = (not old_pid.isdigit() or not _pid_alive(int(old_pid))) or \
                    (time.time() - os.path.getmtime(LOCK_PATH) > 180)
            if stale:
                os.remove(LOCK_PATH)
                return _take_lock()
        except Exception:
            pass
        return False


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _quiet_hours():
    cfg = _read_json(CFG_PATH, {})
    s, e = int(cfg.get("quiet_start", 0)), int(cfg.get("quiet_end", 7))
    if s == e:
        return False
    h = time.localtime().tm_hour
    return (s <= h < e) if s < e else (h >= s or h < e)


def _muted():
    return bool(_read_json(ORB_CFG_PATH, {}).get("muted", False))


def _set_state(state, level=0.0):
    tmp = STATE_PATH + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"state": state, "level": round(float(level), 3), "ts": time.time()}, f)
        os.replace(tmp, STATE_PATH)
    except Exception:
        pass


def _wav_seconds(path):
    try:
        with wave.open(path, "rb") as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except Exception:
        return 0.0


def _play(path, dur):
    import winsound
    t0 = time.time()
    done = threading.Event()

    def _run():
        try:
            # no SND_ASYNC flag => PlaySound blocks until the wav finishes
            winsound.PlaySound(path, winsound.SND_FILENAME)
        except Exception as e:
            print(f"[speak] play error: {e}")
        finally:
            done.set()

    _set_state("speaking", 0.0)
    th = threading.Thread(target=_run, daemon=True)
    th.start()
    while not done.is_set():
        time.sleep(0.25)
        if not done.is_set():
            el = time.time() - t0
            _set_state("speaking", min(1.0, el / dur) if dur > 0 else 0.5)
    th.join(timeout=2)
    return time.time() - t0


def main():
    _init_log()
    if not _take_lock():
        print("[speak] another player running - exiting")
        return
    print(f"[speak] player started pid={os.getpid()} queue={QUEUE_DIR}")
    was_speaking = False
    try:
        while True:
            wavs = sorted(glob.glob(os.path.join(QUEUE_DIR, "q_*.wav")))
            if not wavs:
                if was_speaking:
                    _set_state("idle", 0.0)
                    was_speaking = False
                time.sleep(POLL_S)
                continue
            path = wavs[0]
            name = os.path.basename(path)
            if _muted():
                print(f"[speak] skip (muted): {name}")
                try:
                    os.remove(path)
                except Exception:
                    pass
                continue
            if _quiet_hours():
                print(f"[speak] skip (quiet hours): {name}")
                try:
                    os.remove(path)
                except Exception:
                    pass
                time.sleep(1.0)
                continue
            dur = _wav_seconds(path)
            played = _play(path, dur)
            was_speaking = True
            print(f"[speak] played {name} ({dur:.2f}s audio in {played:.2f}s)")
            try:
                os.remove(path)
            except Exception:
                pass
    except KeyboardInterrupt:
        pass
    finally:
        try:
            os.remove(LOCK_PATH)
        except Exception:
            pass
        print("[speak] player stopped")


if __name__ == "__main__":
    main()
