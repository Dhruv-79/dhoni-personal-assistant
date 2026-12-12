"""Intent router for system actions (Fix 3 / A1).

route_intent(text) -> {"action": str, "args": dict, "source": "regex"|"llm"}
                   or None when the text is ordinary conversation.

Fast deterministic regex path for known command families; a strict local
Ollama fallback (JSON-only) interprets free-form phrasings. Both paths feed
brain.tool_executor.execute_action, which re-validates everything against
allowlists (defense in depth: router proposes, executor decides).
"""
import json
import re

KNOWN_SITES = {
    "google": "https://www.google.com",
    "google.com": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "youtube.com": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "mail.google.com": "https://mail.google.com",
}

ALLOWED_APPS = {
    "notepad", "calculator", "calc", "chrome", "explorer",
    "file explorer", "spotify", "vs code", "vscode", "code", "edge",
}

_ACTION_VERBS = re.compile(
    r"\b(open|launch|start|create|make|new|delete|remove|rename|move|copy|list|trash|"
    r"read|check)\b", re.I)

_MAIL_READ = re.compile(
    r"(?:\b(?:read|check|see|fetch|open|any)\b[^.?!]{0,25}?\b(?:my\s+)?(?:mail|emails?|inbox)\b"
    r"|\ban?y\s+(?:new|unread|fresh)\s+(?:mail|emails?)\b"
    r"|\b(?:new|unread)\s+(?:mail|emails?)\b(?:\s+in\s+my\s+(?:inbox|mail))?)",
    re.I)

# B2: sticky-note windows (gateway writes sticky_cmd.flag; sticky daemon polls)
# also covers the unified board: "open work" / "show my tasks" = show board
_NOTES_SHOW = re.compile(
    r"\b(?:show|open|display|bring(?:\s+up)?|pull\s+up|reveal)\b[^.?!]{0,20}?"
    r"\b(?:my\s+)?(?:sticky\s+)?notes?\b"
    r"|\b(?:show|open|display|bring(?:\s+up)?|pull\s+up)\b[^.?!]{0,20}?"
    r"\b(?:my\s+)?(?:work|tasks?|to-?dos?)\b", re.I)
_NOTES_HIDE = re.compile(
    r"\b(?:hide|close|dismiss|remove|put\s+away|shut)\b[^.?!]{0,20}?"
    r"\b(?:my\s+)?(?:sticky\s+)?notes?\b"
    r"|\b(?:hide|close|dismiss|put\s+away)\b[^.?!]{0,20}?"
    r"\b(?:my\s+)?(?:work|tasks?|to-?dos?)\b", re.I)
# chat -> tasks.md ("remind me to X" / "add task X" / "todo: X")
_TASK_ADD = re.compile(
    r"\b(?:remind\s+me\s+to|add\s+(?:a\s+)?task(?:\s*:)?|todos?:|to-dos?:|"
    r"note\s+to\s+self|don'?t\s+forget\s+to)\s*(?P<text>[^.?!]{1,120})",
    re.I)
# "this is important" / "move to work" -> promote current mail line to tasks
_IMPORTANT = re.compile(
    r"\b(?:this\s+is\s+important|mark\s+(?:it\s+|this\s+)?as\s+important|"
    r"move\s+(?:it\s+|this\s+)?to\s+work|add\s+(?:it\s+|this\s+)?to\s+tasks?)\b",
    re.I)

# C1 Obsidian memory bridge: remember/show/update profile
# "don't forget X" (no "to") = remember; "don't forget to X" stays a task
_REMEMBER = re.compile(
    r"^\s*(?:please\s+)?(?:remember(?:\s+that)?|note\s+that|save\s+that|keep\s+in\s+mind|"
    r"my\s+name\s+is|don'?t\s+forget\b(?!\s+to))\s*[:,]?\s*"
    r"(?P<text>[^.?!]{2,200})", re.I)
_PROFILE_SHOW = re.compile(
    r"(?:what\s+do\s+you\s+(?:know|remember)\s+about\s+me"
    r"|tell\s+me\s+what\s+you\s+know\s+about\s+me"
    r"|show\s+(?:me\s+)?(?:my\s+)?profile)", re.I)
_PROFILE_UPDATE = re.compile(
    r"(?:update\s+(?:your\s+|the\s+)?(?:profile|what\s+you\s+know)"
    r"|rebuild\s+(?:your\s+|the\s+)?profile"
    r"|refresh\s+(?:your\s+|the\s+)?profile)", re.I)

_OPEN_SITE = re.compile(
    r"\b(?:open|launch|start|show|bring up|pull up|fire up)\b[^.?!]{0,40}?"
    r"\b(google|youtube|gmail|google\.com|youtube\.com|mail\.google\.com)\b",
    re.I)

_OPEN_APP = re.compile(
    r"\b(?:open|launch|start)\b[^.?!]{0,20}?\b("
    + "|".join(sorted(ALLOWED_APPS, key=len, reverse=True))
    + r")\b", re.I)

# greedy name + backtracking: "Work Files" must not stop at "Work"; the name
# group is REQUIRED in p1/p2 (a nameless phrase is caught by p3 below)
_CREATE_FOLDER = re.compile(
    r"\b(?:create|make|new)\b[^.?!]{0,20}?\bfolder\b[^.?!]{0,10}?"
    r"(?:called|named|with name)\s+(?P<name1>[A-Za-z0-9][A-Za-z0-9 _\-]{0,59})"
    r"[^.?!]{0,40}?\bon\s+(?:the\s+)?desktop\b",
    re.I)

_CREATE_FOLDER_ALT = re.compile(
    r"\b(?:create|make|new)\b[^.?!]{0,20}?\bfolder\b[^.?!]{0,30}?\bon\s+(?:the\s+)?desktop\b"
    r"[^.?!]{0,40}?(?:called|named|with name)\s+(?P<name2>[A-Za-z0-9][A-Za-z0-9 _\-]{0,59})",
    re.I)

_CREATE_FOLDER_NAMELESS = re.compile(
    r"\b(?:create|make|new)\b[^.?!]{0,20}?\bfolder\b[^.?!]{0,30}?\bon\s+(?:the\s+)?desktop\b",
    re.I)

# ---- A2 file ops: lazy name + lookahead so "delete report from desktop"
# captures "report", not "report from desktop" (spaces are name chars) ----
_LEAD = r"(?:the\s+|a\s+|an\s+|file\s+|folder\s+|directory\s+)*"
_FNAME = r"[A-Za-z0-9][A-Za-z0-9 _.\-]{0,59}"
_FNAME_LAZY = r"[A-Za-z0-9][A-Za-z0-9 _.\-]{0,59}?"
_ROOT_KW = r"(?:desktop|documents|downloads)"

_DELETE = re.compile(
    r"\b(?:delete|remove|trash)\b[^.?!]{0,20}?" + _LEAD + r"(?P<name>" + _FNAME_LAZY +
    r")(?=\s+from\s+(?:the\s+)?" + _ROOT_KW + r"\b|\s*$)"
    r"(?:\s+from\s+(?:the\s+)?(?P<root>" + _ROOT_KW + r"))?",
    re.I)

_RENAME = re.compile(
    r"\brename\b[^.?!]{0,20}?" + _LEAD + r"(?P<name>" + _FNAME_LAZY +
    r")(?=\s+to\s)[^.?!]{0,5}?\bto\b\s+(?P<new>" + _FNAME + r")",
    re.I)

_MOVE = re.compile(
    r"\bmove\b[^.?!]{0,20}?" + _LEAD + r"(?P<name>" + _FNAME_LAZY +
    r")(?=\s+to\s)[^.?!]{0,5}?\bto\s+(?:the\s+)?(?:folder\s+)?(?P<dest>" + _ROOT_KW + r")\b",
    re.I)

_COPY = re.compile(
    r"\bcopy\b[^.?!]{0,20}?" + _LEAD + r"(?P<name>" + _FNAME_LAZY +
    r")(?=\s+to\s)[^.?!]{0,5}?\bto\s+(?:the\s+)?(?:folder\s+)?(?P<dest>" + _ROOT_KW + r")\b",
    re.I)


def _regex_route(text):
    t = (text or "").strip()
    m = _OPEN_SITE.search(t)
    if m:
        key = m.group(1).lower()
        return {"action": "browser.open",
                "args": {"site": key, "url": KNOWN_SITES[key]},
                "source": "regex"}
    m = _OPEN_APP.search(t)
    if m:
        return {"action": "app.open",
                "args": {"app": m.group(1).lower()},
                "source": "regex"}
    # B2: sticky-note windows - BEFORE file ops so "remove notes" never
    # becomes a files.delete intent (gateway writes sticky_cmd.flag inline)
    if _NOTES_HIDE.search(t):
        return {"action": "notes.hide", "args": {}, "source": "regex"}
    if _NOTES_SHOW.search(t):
        return {"action": "notes.show", "args": {}, "source": "regex"}
    # board: chat -> tasks.md, and promote mail line to work (also before
    # file ops: "move to work" must not become files.move)
    m = _TASK_ADD.search(t)
    if m:
        return {"action": "notes.add_task",
                "args": {"text": m.group("text").strip()},
                "source": "regex"}
    if _IMPORTANT.search(t):
        return {"action": "notes.important", "args": {}, "source": "regex"}
    # C1 Obsidian memory bridge (after notes so "remind me to" stays a task)
    if _PROFILE_UPDATE.search(t):
        return {"action": "memory.update", "args": {}, "source": "regex"}
    if _PROFILE_SHOW.search(t):
        return {"action": "memory.show", "args": {}, "source": "regex"}
    m = _REMEMBER.search(t)
    if m:
        return {"action": "memory.remember",
                "args": {"text": m.group("text").strip()},
                "source": "regex"}
    # both orders ("named X on desktop" / "on desktop named X"); prefer the
    # match that actually captured a name over the nameless fallback
    names = []
    for pat in (_CREATE_FOLDER, _CREATE_FOLDER_ALT, _CREATE_FOLDER_NAMELESS):
        m = pat.search(t)
        if m:
            names.append(next((v for v in m.groupdict().values() if v), "").strip())
    if names:
        return {"action": "files.create_folder",
                "args": {"name": next((n for n in names if n), ""),
                         "parent": "desktop"},
                "source": "regex"}
    # A2 file ops — rename before move (both use "X to Y")
    m = _RENAME.search(t)
    if m:
        return {"action": "files.rename",
                "args": {"name": m.group("name").strip(),
                         "new_name": m.group("new").strip()},
                "source": "regex"}
    m = _MOVE.search(t)
    if m:
        return {"action": "files.move",
                "args": {"name": m.group("name").strip(),
                         "dest": m.group("dest").lower()},
                "source": "regex"}
    m = _COPY.search(t)
    if m:
        return {"action": "files.copy",
                "args": {"name": m.group("name").strip(),
                         "dest": m.group("dest").lower()},
                "source": "regex"}
    m = _DELETE.search(t)
    if m:
        return {"action": "files.delete",
                "args": {"name": m.group("name").strip(),
                         "root": (m.groupdict().get("root") or "").lower()},
                "source": "regex"}
    # B1: on-demand mail check (gateway handles IMAP inline - no runner needed)
    if _MAIL_READ.search(t):
        return {"action": "mail.read", "args": {}, "source": "regex"}
    return None


_LLM_SYSTEM = (
    'You translate a user command into ONE action JSON. Reply with ONLY JSON, '
    'no prose. Schema: {"action": "<name>", "args": {..}} or {"action": null}. '
    'Allowed actions: '
    '{"action":"browser.open","args":{"site":"google|youtube|gmail","url":"<canonical>"}} '
    '{"action":"app.open","args":{"app":"<one of: '+", ".join(sorted(ALLOWED_APPS))+'>"}} '
    '{"action":"files.create_folder","args":{"name":"<folder name>","parent":"desktop"}} '
    '{"action":"files.delete","args":{"name":"<file or folder name>","root":"desktop|documents|downloads|<empty>"}} '
    '{"action":"files.rename","args":{"name":"<current name>","new_name":"<new name>"}} '
    '{"action":"files.move","args":{"name":"<name>","dest":"desktop|documents|downloads"}} '
    '{"action":"files.copy","args":{"name":"<name>","dest":"desktop|documents|downloads"}} '
    '{"action":"mail.read","args":{}} '
    '{"action":"notes.show","args":{}} '
    '{"action":"notes.hide","args":{}} '
    '{"action":"notes.add_task","args":{"text":"<task text>"}} '
    '{"action":"notes.important","args":{}} '
    '{"action":"memory.remember","args":{"text":"<fact>"}} '
    '{"action":"memory.show","args":{}} '
    '{"action":"memory.update","args":{}} '
    'If the command is not one of these, or you are unsure, reply {"action": null}.'
)


def _llm_route(text):
    try:
        from brain.rag_engine import query_llm
        raw = query_llm(f"Command: {text.strip()[:200]}", system_prompt=_LLM_SYSTEM)
        raw = raw.strip()
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            return None
        obj = json.loads(m.group(0))
        action = obj.get("action")
        if not action or not isinstance(obj.get("args"), dict):
            return None
        return {"action": action, "args": obj["args"], "source": "llm"}
    except Exception as e:
        print(f"[action] llm fallback failed: {e}")
        return None


def validate(intent):
    """Schema/allowlist check shared by router output (executor re-checks)."""
    if not isinstance(intent, dict):
        return None
    a = intent.get("action")
    args = intent.get("args") or {}
    if a == "browser.open":
        url = str(args.get("url") or KNOWN_SITES.get(str(args.get("site", "")).lower(), ""))
        site = str(args.get("site") or "").lower()
        if url not in KNOWN_SITES.values() or site not in KNOWN_SITES:
            return None
        return {"action": a, "args": {"site": site, "url": url},
                "source": intent.get("source")}
    if a == "app.open":
        app = str(args.get("app", "")).lower().strip()
        if app not in ALLOWED_APPS:
            return None
        return {"action": a, "args": {"app": app}, "source": intent.get("source")}
    if a == "files.create_folder":
        name = str(args.get("name", "")).strip()
        parent = str(args.get("parent", "")).lower()
        if parent != "desktop" or not name:
            return None
        return {"action": a, "args": {"name": name, "parent": parent},
                "source": intent.get("source")}
    if a == "files.delete":
        name = str(args.get("name", "")).strip()
        root = str(args.get("root", "") or "").lower().strip()
        if not name or (root and root not in ("desktop", "documents", "downloads")):
            return None
        return {"action": a, "args": {"name": name, "root": root},
                "source": intent.get("source")}
    if a == "files.rename":
        name = str(args.get("name", "")).strip()
        new_name = str(args.get("new_name", "")).strip()
        if not name or not new_name:
            return None
        return {"action": a, "args": {"name": name, "new_name": new_name},
                "source": intent.get("source")}
    if a in ("files.move", "files.copy"):
        name = str(args.get("name", "")).strip()
        dest = str(args.get("dest", "")).lower().strip()
        if not name or dest not in ("desktop", "documents", "downloads"):
            return None
        return {"action": a, "args": {"name": name, "dest": dest},
                "source": intent.get("source")}
    if a == "mail.read":
        return {"action": a, "args": {}, "source": intent.get("source")}
    if a in ("notes.show", "notes.hide", "notes.important"):
        return {"action": a, "args": {}, "source": intent.get("source")}
    if a == "notes.add_task":
        text = str(args.get("text") or "").strip()
        if not text:
            return None
        return {"action": a, "args": {"text": text},
                "source": intent.get("source")}
    if a in ("memory.show", "memory.update"):
        return {"action": a, "args": {}, "source": intent.get("source")}
    if a == "memory.remember":
        text = str(args.get("text") or "").strip()
        if not text:
            return None
        return {"action": a, "args": {"text": text},
                "source": intent.get("source")}
    return None


# destructive ops hold for a spoken yes/no before running (gateway owns the ask)
CONFIRM_ACTIONS = {"files.delete"}


def requires_confirmation(intent):
    """True when the user's voice must confirm before execution (ask-tier)."""
    return isinstance(intent, dict) and intent.get("action") in CONFIRM_ACTIONS


def confirm_prompt(intent):
    """Short spoken ask for the pending-confirmation flow."""
    a = (intent or {}).get("action")
    args = (intent or {}).get("args") or {}
    if a == "files.delete":
        return f"Shall I delete {args.get('name', 'that')}, boss? Yes or no."
    return f"Shall I run {a}, boss? Yes or no."


def route_intent(text, use_llm=True):
    """Command text -> validated intent dict, or None (ordinary chat)."""
    if not text or not text.strip():
        return None
    hit = validate(_regex_route(text))
    if hit:
        return hit
    # LLM fallback only for short utterances that contain an action verb -
    # keeps normal conversation out of the action pipeline
    if use_llm and _ACTION_VERBS.search(text) and len(text.split()) <= 15:
        return validate(_llm_route(text))
    return None


if __name__ == "__main__":
    import sys
    q = " ".join(sys.argv[1:]) or "open youtube on my account"
    print(json.dumps(route_intent(q, use_llm=False), indent=2))
