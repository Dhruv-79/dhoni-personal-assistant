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
    r"\b(open|launch|start|create|make|new|delete|remove|rename|move|list)\b", re.I)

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
    return None


_LLM_SYSTEM = (
    'You translate a user command into ONE action JSON. Reply with ONLY JSON, '
    'no prose. Schema: {"action": "<name>", "args": {..}} or {"action": null}. '
    'Allowed actions: '
    '{"action":"browser.open","args":{"site":"google|youtube|gmail","url":"<canonical>"}} '
    '{"action":"app.open","args":{"app":"<one of: '+", ".join(sorted(ALLOWED_APPS))+'>"}} '
    '{"action":"files.create_folder","args":{"name":"<folder name>","parent":"desktop"}} '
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
    return None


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
