"""B2 sticky-note store: Tasks / Personal / Professional board notes.

Mails land by ACCOUNT (user decision 2026-10-19): the personal Gmail account
writes Personal note, the work account writes Professional note. The sticky
widget (gateway/sticky_window.py) renders these files as one always-on-top
board (Tasks on top, Personal | Professional below); humans can also open
the .md files directly.

File format (owned by DHONI, section-based):
    # Personal
    ## Important today
    - sender - subject            <- digest-managed (replaced each morning)
    ## New mail
    - [YYYY-MM-DD HH:MM] sender - subject   <- trickle-appended, newest on top

Tasks board (D:\\dhoni-data\\notes\\tasks.md):
    # Tasks
    - [ ] task text               <- typed in the pane, chat "remind me to...",
                                      or a mail line promoted via "important"

Dedupe: sidecar .seen.json per note dir (hash -> append order, capped) so the
9:30 digest and the hourly trickle can both append without duplicates.

48h expiry (user decision 2026-12-10): mail lines under ## New mail older
than 48h that were NOT promoted to tasks are purged from Personal/Professional.
"""
import datetime
import hashlib
import json
import os
import re

NOTE_DIR = r"D:\dhoni-data\notes"
# account label (mail_check) -> (note stem, header)
ACCOUNT_NOTES = {
    "personal": ("personal", "# Personal"),
    "work": ("professional", "# Professional"),
}
SECTION_IMPORTANT = "## Important today"
SECTION_NEW = "## New mail"
TASKS_STEM = "tasks"
TASKS_HEADER = "# Tasks"
_EXPIRY_HOURS = 48
_SEEN_CAP = 400
_NEW_CAP = 40          # newest N kept under ## New mail
# mail line: - [YYYY-MM-DD HH:MM] sender - subject  (isoformat from mail_check)
_MAIL_LINE = re.compile(
    r"^- \[(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})\]\s*(.*)$")


def note_path(stem, base=NOTE_DIR):
    return os.path.join(base, f"{stem}.md")


def ensure_note(stem, base=NOTE_DIR, header=None):
    """Create the note with its header if missing."""
    os.makedirs(base, exist_ok=True)
    p = note_path(stem, base)
    if not os.path.exists(p):
        with open(p, "w", encoding="utf-8") as f:
            f.write((header or f"# {stem.capitalize()}") + "\n")
    return p


def _seen_path(base):
    return os.path.join(base, ".seen.json")


def _load_seen(base):
    try:
        with open(_seen_path(base), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_seen(base, seen):
    os.makedirs(base, exist_ok=True)
    with open(_seen_path(base), "w", encoding="utf-8") as f:
        json.dump(seen, f)


def mail_key(m):
    """Stable dedupe key for a parsed mail dict."""
    raw = "|".join([
        str(m.get("account", "")),
        str(m.get("sender_email", "") or "").lower(),
        str(m.get("subject", "") or "").strip().lower(),
    ])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _mail_line(m):
    when = str(m.get("date", ""))[:16].strip()          # keep it short on the note
    who = m.get("sender_email") or "?"
    subj = re.sub(r"\s+", " ", str(m.get("subject") or "(no subject)")).strip()
    prefix = f"[{when}] " if when else ""
    return f"- {prefix}{who} - {subj}"


def _split_sections(text):
    """markdown -> (header_lines, {section_title: [body_lines]})."""
    header, sections, cur = [], {}, None
    for line in text.splitlines():
        if line.startswith("## "):
            cur = line.strip()
            sections.setdefault(cur, [])
        elif cur is None:
            header.append(line)
        else:
            sections[cur].append(line)
    while header and not header[-1].strip():
        header.pop()
    return header, sections


def _render(header, sections, order):
    out = list(header) or ["# Notes"]
    for title in order:
        if title not in sections:
            continue
        body = [l for l in sections[title]]
        while body and not body[-1].strip():
            body.pop()
        if not body:
            continue
        out.append("")
        out.append(title)
        out.extend(body)
    return "\n".join(out) + "\n"


def _rewrite(stem, base, header, sections):
    order = [SECTION_IMPORTANT, SECTION_NEW] + [
        t for t in sections if t not in (SECTION_IMPORTANT, SECTION_NEW)]
    p = ensure_note(stem, base, header=(header[0] if header else None))
    with open(p, "w", encoding="utf-8") as f:
        f.write(_render(header, sections, order))
    return p


def append_mails(stem, mails, base=NOTE_DIR, cap=_NEW_CAP):
    """Append new (not-seen) mails under ## New mail, newest first.

    Returns the number actually added (0 for duplicates / empty)."""
    if not mails:
        return 0
    seen = _load_seen(base)
    keys = seen.get(stem) or []
    known = set(keys)
    fresh = []
    for m in mails:
        k = mail_key(m)
        if k in known:
            continue
        known.add(k)
        keys.append(k)
        fresh.append(_mail_line(m))
    if not fresh:
        return 0
    seen[stem] = keys[-_SEEN_CAP:]
    _save_seen(base, seen)

    p = ensure_note(stem, base)
    with open(p, "r", encoding="utf-8") as f:
        text = f.read()
    header, sections = _split_sections(text)
    existing = [l for l in sections.get(SECTION_NEW, []) if l.strip()]
    lines = fresh + existing
    sections[SECTION_NEW] = lines[:cap]
    _rewrite(stem, base, header, sections)
    return len(fresh)


def set_important(stem, day, lines, base=NOTE_DIR):
    """Replace the '## Important today' section (digest-managed)."""
    p = ensure_note(stem, base)
    with open(p, "r", encoding="utf-8") as f:
        text = f.read()
    header, sections = _split_sections(text)
    body = [f"- {day} digest"]
    body += [l if l.startswith("- ") else f"- {l}" for l in lines]
    sections[SECTION_IMPORTANT] = body
    _rewrite(stem, base, header, sections)
    return p


def clear_important(stem, base=NOTE_DIR):
    p = note_path(stem, base)
    if not os.path.exists(p):
        return
    with open(p, "r", encoding="utf-8") as f:
        text = f.read()
    header, sections = _split_sections(text)
    sections.pop(SECTION_IMPORTANT, None)
    _rewrite(stem, base, header, sections)


def read_note(stem, base=NOTE_DIR):
    p = note_path(stem, base)
    if not os.path.exists(p):
        return ""
    with open(p, "r", encoding="utf-8") as f:
        return f.read()


# ---- Tasks board (tasks.md) ----

def tasks_path(base=NOTE_DIR):
    return note_path(TASKS_STEM, base)


def ensure_tasks(base=NOTE_DIR):
    return ensure_note(TASKS_STEM, base, header=TASKS_HEADER)


def read_tasks(base=NOTE_DIR):
    p = tasks_path(base)
    if not os.path.exists(p):
        return ""
    with open(p, "r", encoding="utf-8") as f:
        return f.read()


def add_task(text, base=NOTE_DIR, source="chat"):
    """Append a task line under # Tasks. Returns True if stored.

    text: bare task string (no leading '- [ ]'). Duplicates (same text,
    case-insensitive) are ignored."""
    text = re.sub(r"\s+", " ", str(text or "")).strip().lstrip("-").strip()
    if not text:
        return False
    p = ensure_tasks(base)
    with open(p, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    needle = text.lower()
    for line in lines:
        body = re.sub(r"^-\s*\[[ xX]\]\s*", "", line).strip().lower()
        if body == needle:
            return False
    body = [l for l in lines if l.strip()]
    if not body or body[0].strip() != TASKS_HEADER:
        body = [TASKS_HEADER]
    body.append(f"- [ ] {text}")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(body) + "\n")
    return True


def promote_from_note(stem, line, base=NOTE_DIR):
    """Move one mail line out of a Personal/Professional note into tasks.md.

    line: raw markdown line from the note (e.g.
    '- [2026-12-10 09:00] a@b.c - Subject'). The line is removed from the
    note (Important or New mail) and added as a task. Returns True on move.
    """
    line = str(line or "").strip()
    if not line.startswith("-"):
        return False
    task_src = re.sub(r"^-\s*", "", line)
    task_src = re.sub(r"^\[[^\]]+\]\s*", "", task_src).strip()
    if not task_src:
        return False
    p = note_path(stem, base)
    if not os.path.exists(p):
        return False
    with open(p, "r", encoding="utf-8") as f:
        text = f.read()
    header, sections = _split_sections(text)
    hit = False
    for sec in list(sections):
        new_sec = [l for l in sections[sec] if l.strip() != line]
        if len(new_sec) != len(sections[sec]):
            hit = True
            sections[sec] = new_sec
    if not hit:
        return False
    _rewrite(stem, base, header, sections)
    return add_task(task_src, base=base, source="important")


def _parse_mail_ts(line):
    m = _MAIL_LINE.match(line.strip())
    if not m:
        return None
    try:
        return datetime.datetime.strptime(
            f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def purge_expired(base=NOTE_DIR, hours=_EXPIRY_HOURS, now=None):
    """Drop ## New mail lines older than `hours` that were not promoted.

    Important-today lines are digest-managed (replaced each morning) and are
    left alone. Returns the number of lines removed."""
    now = now or datetime.datetime.now()
    cutoff = now - datetime.timedelta(hours=hours)
    removed = 0
    for stem, _hdr in ACCOUNT_NOTES.values():
        p = note_path(stem, base)
        if not os.path.exists(p):
            continue
        with open(p, "r", encoding="utf-8") as f:
            text = f.read()
        header, sections = _split_sections(text)
        new_lines = sections.get(SECTION_NEW)
        if not new_lines:
            continue
        kept = []
        stem_removed = 0
        for line in new_lines:
            if not line.strip():
                continue
            ts = _parse_mail_ts(line)
            if ts is not None and ts < cutoff:
                stem_removed += 1
                continue
            kept.append(line)
        if stem_removed:
            sections[SECTION_NEW] = kept
            _rewrite(stem, base, header, sections)
            removed += stem_removed
    return removed
