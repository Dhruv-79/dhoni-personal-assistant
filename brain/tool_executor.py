import json
import os
import re
import subprocess
import shutil
import time

# ---- system actions (Fix 3 / A1-A2): allowlists, no shell strings, no injection ----
_BROWSER_CFG = r"D:\dhoni-data\config\browser.json"
_DEFAULT_CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
# A2: file ops allowed under Desktop/Documents/Downloads only (same guard as A1)
def _default_file_roots():
    home = os.path.expanduser("~")
    return {"desktop": os.path.join(home, "Desktop"),
            "documents": os.path.join(home, "Documents"),
            "downloads": os.path.join(home, "Downloads")}

_FILE_ROOTS = _default_file_roots()
_TRASH_DIR = r"D:\dhoni-data\trash"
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


# ---- A2 file ops: resolve names under allowlisted roots; never raise, never shell ----
def _under_root(path, root):
    try:
        return os.path.commonpath([os.path.abspath(path),
                                   os.path.abspath(root)]) == os.path.abspath(root)
    except ValueError:
        return False


def _resolve_src(name, roots):
    """User-spoken name -> absolute path under an allowed root, or None.

    Accepts a bare name (searched case-insensitively, top-level, per root in
    priority order) or a path that must already sit inside an allowed root.
    Refuses the roots themselves (cannot move the Desktop into Documents).
    """
    name = (name or "").strip().strip('"').strip("'")
    if not name:
        return None
    root_paths = [p for p in roots.values() if p]
    if os.path.isabs(name) or os.sep in name or "/" in name:
        cand = os.path.abspath(name.replace("/", os.sep))
        for rp in root_paths:
            if _under_root(cand, rp) and os.path.abspath(cand) != os.path.abspath(rp) \
                    and os.path.exists(cand):
                return cand
        return None
    for rp in root_paths:
        try:
            entries = os.listdir(rp)
        except OSError:
            continue
        low = name.lower()
        for entry in entries:
            if entry.lower() == low:
                path = os.path.join(rp, entry)
                if os.path.abspath(path) != os.path.abspath(rp):
                    return path
    return None


def _resolve_dest(dest, roots):
    """Destination keyword -> allowed root path (desktop/documents/downloads)."""
    return roots.get((dest or "").lower().strip())


def _do_delete(args, roots):
    path = _resolve_src(args.get("name"), roots)
    if not path:
        return {"ok": False, "detail": f"not found under allowed folders: {args.get('name')!r}",
                "spoken": f"I could not find {args.get('name', 'that')} in your folders, boss."}
    try:
        os.makedirs(_TRASH_DIR, exist_ok=True)
        base = os.path.basename(path.rstrip("\\/"))
        dest = os.path.join(_TRASH_DIR, f"{int(time.time())}_{base}")
        shutil.move(path, dest)
        return {"ok": True, "detail": f"trashed {path} -> {dest}",
                "spoken": f"Done boss, {base} moved to the DHONI trash."}
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200],
                "spoken": f"I could not delete that, boss. {str(e)[:80]}"}


def _do_rename(args, roots):
    path = _resolve_src(args.get("name"), roots)
    new_name = str(args.get("new_name") or "").strip()
    if not path:
        return {"ok": False, "detail": f"not found: {args.get('name')!r}",
                "spoken": f"I could not find {args.get('name', 'that')} in your folders, boss."}
    if not new_name or _BAD_NAME.search(new_name) or len(new_name) > 64:
        return {"ok": False, "detail": f"bad name: {new_name!r}",
                "spoken": "That new name is not valid, boss."}
    dest = os.path.join(os.path.dirname(path), new_name)
    if os.path.exists(dest):
        return {"ok": False, "detail": f"already exists: {dest}",
                "spoken": f"{new_name} already exists, boss."}
    os.rename(path, dest)
    return {"ok": True, "detail": f"renamed {path} -> {dest}",
            "spoken": f"Done boss, renamed to {new_name}."}


def _do_move_copy(args, roots, copy):
    path = _resolve_src(args.get("name"), roots)
    dest_root = _resolve_dest(args.get("dest"), roots)
    verb = "copied" if copy else "moved"
    if not path:
        return {"ok": False, "detail": f"not found: {args.get('name')!r}",
                "spoken": f"I could not find {args.get('name', 'that')} in your folders, boss."}
    if not dest_root or not os.path.isdir(dest_root):
        return {"ok": False, "detail": f"dest not allowed: {args.get('dest')!r}",
                "spoken": "I can only use desktop, documents, or downloads, boss."}
    base = os.path.basename(path.rstrip("\\/"))
    dest = os.path.join(dest_root, base)
    if os.path.abspath(dest) == os.path.abspath(path):
        return {"ok": False, "detail": "source and destination are the same",
                "spoken": f"That file is already in {args.get('dest')}, boss."}
    if os.path.exists(dest):
        return {"ok": False, "detail": f"would overwrite: {dest}",
                "spoken": f"{base} already exists in {args.get('dest')}, boss. I will not overwrite it."}
    if copy:
        if os.path.isdir(path):
            shutil.copytree(path, dest)
        else:
            shutil.copy2(path, dest)
    else:
        shutil.move(path, dest)
    return {"ok": True, "detail": f"{verb} {path} -> {dest}",
            "spoken": f"Done boss, {base} {verb} to {args.get('dest')}."}


def execute_action(action, args, roots=None):
    """Validated system action -> {ok, detail, spoken}. Never raises.

    roots: optional {keyword: path} override for tests; production uses
    the user's Desktop/Documents/Downloads.
    """
    args = args or {}
    roots = roots or _FILE_ROOTS
    try:
        if action == "browser.open":
            return _do_browser_open(args)
        if action == "app.open":
            return _do_app_open(args)
        if action == "files.create_folder":
            return _do_create_folder(args)
        if action == "files.delete":
            return _do_delete(args, roots)
        if action == "files.rename":
            return _do_rename(args, roots)
        if action == "files.move":
            return _do_move_copy(args, roots, copy=False)
        if action == "files.copy":
            return _do_move_copy(args, roots, copy=True)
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
