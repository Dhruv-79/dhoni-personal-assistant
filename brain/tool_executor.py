import json
import os
import re
import subprocess
import shutil

# ---- system actions (Fix 3 / A1): allowlists, no shell strings, no injection ----
_BROWSER_CFG = r"D:\dhoni-data\config\browser.json"
_DEFAULT_CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
# Desktop is the A1 file root; A2 widens to Documents etc. via the same guard
_FILE_ROOTS = {"desktop": os.path.join(os.path.expanduser("~"), "Desktop")}
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]|^\.+$')


def _chrome_exe():
    try:
        with open(_BROWSER_CFG, "r", encoding="utf-8") as f:
            exe = (json.load(f).get("chrome") or "").strip()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    return _DEFAULT_CHROME if os.path.isfile(_DEFAULT_CHROME) else shutil.which("chrome")


def _browser_profile():
    try:
        with open(_BROWSER_CFG, "r", encoding="utf-8") as f:
            return (json.load(f).get("profile_directory") or "Default").strip()
    except Exception:
        return "Default"


def _do_browser_open(args):
    url = str(args.get("url") or "")
    if not url.startswith("https://"):
        return {"ok": False, "detail": "only https sites are allowed",
                "spoken": "I can only open approved https sites, boss."}
    exe = _chrome_exe()
    if not exe:
        return {"ok": False, "detail": "chrome not found",
                "spoken": "I could not find Chrome on this machine."}
    subprocess.Popen([exe, f"--profile-directory={_browser_profile()}", url],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True, "detail": f"opened {url}",
            "spoken": f"Done boss, opening {args.get('site', url)}."}


def _do_app_open(args):
    app = str(args.get("app") or "").lower()
    known = {
        "notepad": "notepad.exe",
        "calculator": "calc.exe", "calc": "calc.exe",
        "chrome": _chrome_exe() or "chrome.exe",
        "explorer": "explorer.exe", "file explorer": "explorer.exe",
        "edge": os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
                             "Microsoft", "Edge", "Application", "msedge.exe"),
        "spotify": os.path.join(os.environ.get("APPDATA", ""),
                                "Spotify", "Spotify.exe"),
        "vs code": os.path.join(os.environ.get("LOCALAPPDATA", ""),
                                "Programs", "Microsoft VS Code", "Code.exe"),
        "vscode": os.path.join(os.environ.get("LOCALAPPDATA", ""),
                               "Programs", "Microsoft VS Code", "Code.exe"),
        "code": os.path.join(os.environ.get("LOCALAPPDATA", ""),
                             "Programs", "Microsoft VS Code", "Code.exe"),
    }
    target = known.get(app)
    if not target:
        return {"ok": False, "detail": f"app not in allowlist: {app}",
                "spoken": f"{app} is not on my allowlist, boss."}
    if not (os.path.isfile(target) or shutil.which(target)):
        return {"ok": False, "detail": f"app not installed: {app}",
                "spoken": f"I could not find {app} on this machine."}
    subprocess.Popen([target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True, "detail": f"launched {app}",
            "spoken": f"Done boss, opening {app}."}


def _do_create_folder(args):
    name = str(args.get("name") or "").strip()
    parent = str(args.get("parent") or "desktop").lower()
    root = _FILE_ROOTS.get(parent)
    if not root:
        return {"ok": False, "detail": f"parent not allowed: {parent}",
                "spoken": "I can only create folders on the desktop right now."}
    if not name or _BAD_NAME.search(name) or len(name) > 64:
        return {"ok": False, "detail": f"bad folder name: {name!r}",
                "spoken": "That folder name is not valid, boss."}
    path = os.path.join(root, name)
    if os.path.commonpath([os.path.abspath(path), os.path.abspath(root)]) != os.path.abspath(root):
        return {"ok": False, "detail": "path escape blocked",
                "spoken": "That folder name is not valid, boss."}
    if os.path.exists(path):
        return {"ok": False, "detail": f"already exists: {path}",
                "spoken": f"A folder named {name} already exists, boss."}
    os.makedirs(path)
    return {"ok": True, "detail": f"created {path}", "spoken": f"Done boss, folder {name} created on your desktop."}


def execute_action(action, args):
    """Validated system action -> {ok, detail, spoken}. Never raises."""
    args = args or {}
    try:
        if action == "browser.open":
            return _do_browser_open(args)
        if action == "app.open":
            return _do_app_open(args)
        if action == "files.create_folder":
            return _do_create_folder(args)
        return {"ok": False, "detail": f"unknown action: {action}",
                "spoken": "I do not know how to do that yet, boss."}
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200],
                "spoken": "Something went wrong executing that, boss."}


def run_safe_command(cmd_name, args=None):
    if cmd_name == "disk_space":
        total, used, free = shutil.disk_usage("D:\\")
        return {
            "total_gb": round(total / (1024**3), 2),
            "free_gb": round(free / (1024**3), 2)
        }
    elif cmd_name == "list_vault":
        vault_dir = r"D:\dhoni-data\vault"
        if not os.path.exists(vault_dir):
            return []
        return os.listdir(vault_dir)
    elif cmd_name == "system_time":
        return {"time": subprocess.getoutput("time /t")}
    else:
        return {"error": f"Unknown tool: {cmd_name}"}

if __name__ == "__main__":
    print("Tool executor test:", run_safe_command("disk_space"))
