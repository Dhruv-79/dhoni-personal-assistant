import os
import sys
import json
import time
import subprocess
import urllib.request
from datetime import datetime

LOG_DIR = r"D:\dhoni-data\logs"
HEARTBEAT_LOG = os.path.join(LOG_DIR, "heartbeat.log")
GATEWAY_LOG = os.path.join(LOG_DIR, "gateway.log")
OLLAMA_LOG = os.path.join(LOG_DIR, "ollama.log")

GATEWAY_URL = "http://127.0.0.1:8000/"
OLLAMA_URL = "http://127.0.0.1:11434/api/tags"
# SYSTEM's LOCALAPPDATA is systemprofile (wrong) - always check the real user path first
# 2026-10-23: "ollama app.exe" (Wails GUI) fails with "Unable to init instance"
# after app-state corruption -> prefer the plain CLI `ollama serve` (no mutex, no UI)
OLLAMA_EXE_CANDIDATES = [
    r"C:\Users\dell\AppData\Local\Programs\Ollama\ollama.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", r"C:\Users\dell\AppData\Local"),
                 "Programs", "Ollama", "ollama.exe"),
]
OLLAMA_APP_FALLBACK = r"C:\Users\dell\AppData\Local\Programs\Ollama\ollama app.exe"
OLLAMA_MODELS = r"D:\ollama\models"
GATEWAY_SCRIPT = r"D:\DHONI\gateway\api.py"
GATEWAY_PID = r"D:\dhoni-data\gateway.pid"
ORB_SCRIPT = r"D:\DHONI\gateway\orb_window.py"
ORB_TASK = "DhoniOrb"
PYTHON = sys.executable
INTERVAL = 300  # 5 minutes


def find_ollama_exe():
    for p in OLLAMA_EXE_CANDIDATES:
        if os.path.exists(p):
            return p
    if os.path.exists(OLLAMA_APP_FALLBACK):
        return OLLAMA_APP_FALLBACK
    return None


def log_line(msg):
    os.makedirs(LOG_DIR, exist_ok=True)
    entry = {"ts": datetime.now().isoformat(timespec="seconds"), "msg": msg}
    with open(HEARTBEAT_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def is_up(url, timeout=5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _detached_start(cmd, env=None, log_path=None):
    kwargs = {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW}
    if env:
        full_env = dict(os.environ)
        full_env.update(env)
        kwargs["env"] = full_env
    if log_path:
        f = open(log_path, "a", encoding="utf-8")
        kwargs["stdout"] = f
        kwargs["stderr"] = f
        subprocess.Popen(cmd, **kwargs)
    else:
        subprocess.Popen(cmd, **kwargs)


def ensure_ollama():
    if is_up(OLLAMA_URL):
        return True
    exe = find_ollama_exe()
    if exe:
        # CLI binary takes "serve"; the GUI app takes no args
        cmd = [exe, "serve"] if exe.lower().endswith("ollama.exe") else [exe]
        _detached_start(cmd, env={"OLLAMA_MODELS": OLLAMA_MODELS}, log_path=OLLAMA_LOG)
        log_line("watchdog started Ollama (%s)" % " ".join(cmd))
    else:
        log_line("watchdog: Ollama executable not found; tried: " + "; ".join(OLLAMA_EXE_CANDIDATES))
    return False


def _pid_alive(pid):
    if not pid:
        return False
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


def _gateway_starting():
    """True if a gateway process was recently spawned (pidfile alive) but not serving yet."""
    try:
        with open(GATEWAY_PID, "r") as f:
            return _pid_alive(int(f.read().strip()))
    except Exception:
        return False


def ensure_gateway():
    if is_up(GATEWAY_URL):
        return True
    if _gateway_starting():
        return False  # already starting up (warm-up in progress)
    _detached_start([PYTHON, GATEWAY_SCRIPT], log_path=GATEWAY_LOG)
    log_line("watchdog started gateway")
    return False


def check_vault():
    vault = r"D:\dhoni-data\vault"
    return os.path.isdir(vault)


def _orb_running():
    """True if the PySide6 orb (user session) has a live process. SYSTEM can see processes cross-session."""
    ps = ("Get-CimInstance Win32_Process | Where-Object { ($_.Name -eq 'pythonw.exe' -or $_.Name -eq 'python.exe') "
          "-and $_.CommandLine -match 'orb_window.py' } | Measure-Object | Select-Object -ExpandProperty Count")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                           capture_output=True, text=True, timeout=25,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        return r.stdout.strip() not in ("", "0")
    except Exception:
        return True  # cannot verify - never fight the desktop


def ensure_orb():
    """Fallback: ask Task Scheduler to (re)start the orb in the user session."""
    if os.path.exists(r"D:\dhoni-data\logs\orb_quit.flag"):
        log_line("watchdog: orb quit-requested flag present - not restarting")
        return False
    r = subprocess.run(["schtasks", "/run", "/tn", ORB_TASK],
                       capture_output=True, text=True, timeout=20,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    log_line("watchdog restarted orb (rc=%s %s)" % (r.returncode, (r.stdout + r.stderr).strip()[:120]))
    return False


def heartbeat_once():
    ollama = is_up(OLLAMA_URL)
    gateway = is_up(GATEWAY_URL)
    vault = check_vault()
    orb = _orb_running()
    if not ollama:
        ensure_ollama()
    if not gateway:
        ensure_gateway()
    if not orb:
        ensure_orb()
    log_line(json.dumps({"gateway": gateway, "ollama": ollama, "vault": vault, "orb": orb}))
    return {"gateway": gateway, "ollama": ollama, "vault": vault, "orb": orb}


def main_loop():
    log_line("watchdog started (interval=%ss, pid=%s)" % (INTERVAL, os.getpid()))
    while True:
        try:
            heartbeat_once()
        except Exception as e:
            log_line("watchdog error: %s" % e)
        time.sleep(INTERVAL)


def _init_file_log():
    r"""Mirror stdout/stderr to watchdog.log (task runs without cmd redirect)."""
    import sys as _sys
    os.makedirs(LOG_DIR, exist_ok=True)
    f = open(os.path.join(LOG_DIR, "watchdog.log"), "a", encoding="utf-8", buffering=1)

    class Tee:
        def __init__(self, orig, out):
            self.orig, self.out = orig, out
        def write(self, s):
            try:
                self.out.write(s)
            except Exception:
                pass
            try:
                self.orig.write(s)
            except Exception:
                pass
        def flush(self):
            try:
                self.out.flush()
            except Exception:
                pass
        def isatty(self):
            try:
                return self.orig.isatty()
            except Exception:
                return False
        def fileno(self):
            return self.orig.fileno()

    _sys.stdout = Tee(_sys.__stdout__, f)
    _sys.stderr = Tee(_sys.__stderr__, f)


if __name__ == "__main__":
    _init_file_log()
    if len(sys.argv) > 1 and sys.argv[1] == "once":
        print(json.dumps(heartbeat_once()))
    else:
        main_loop()
