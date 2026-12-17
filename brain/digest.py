"""B2 daily digest + hourly trickle (SILENT - user decision 2026-10-19: the
morning digest never speaks; it writes a digest file + updates the Personal /
Professional sticky notes).

Schedule (Windows tasks registered by install_tasks.ps1):
  DhoniDigest   - daily at 09:30 -> run_digest()
  DhoniCatchup  - at startup     -> run_digest() (runs only if 09:30 passed
                  today AND today's digest marker is missing: PC was off/asleep)
  DhoniTrickle  - hourly         -> run_trickle() (new mail appended to notes,
                  silent, deduped against the note store)

Data lives under D:\\dhoni-data\\digests\\YYYY-MM-DD.md with a .done marker so
re-triggers are idempotent. Mail mapping is BY ACCOUNT (personal -> Personal
note, work -> Professional note) per user decision.
"""
import os
from datetime import datetime

CFG_PATH = r"D:\dhoni-data\config\digest.json"
DIGEST_DIR = r"D:\dhoni-data\digests"
DONE_DIR = os.path.join(DIGEST_DIR, ".done")


def load_cfg():
    import json
    try:
        with open(CFG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def digest_time(cfg=None):
    cfg = cfg or load_cfg()
    return int(cfg.get("digest_hour", 9)), int(cfg.get("digest_minute", 30))


def _done_path(day, done_dir=DONE_DIR):
    return os.path.join(done_dir, f"{day}.done")


def digest_done(day, done_dir=DONE_DIR):
    return os.path.exists(_done_path(day, done_dir))


def _mark_done(day, done_dir=DONE_DIR):
    os.makedirs(done_dir, exist_ok=True)
    with open(_done_path(day, done_dir), "w", encoding="utf-8") as f:
        f.write(datetime.now().isoformat(timespec="seconds"))


def digest_due(now=None, cfg=None):
    now = now or datetime.now()
    hh, mm = digest_time(cfg)
    return (now.hour, now.minute) >= (hh, mm)


def catchup_needed(now=None, cfg=None, done_dir=DONE_DIR):
    """True when today's 9:30 digest was missed (PC off/asleep) and is due."""
    now = now or datetime.now()
    return digest_due(now, cfg) and not digest_done(now.date().isoformat(), done_dir)


def _configured_accounts():
    """[(label, user, app_password)] for accounts with vault creds present."""
    from brain.mail_check import ACCOUNTS
    from brain.vault_manager import get_secret
    out = []
    for label, uk, pk in ACCOUNTS:
        u = (get_secret(uk) or "").strip()
        p = (get_secret(pk) or "").strip()
        if u and p:
            out.append((label, u, p))
    return out


def _fetch_all(fetch_fn=None, since_days=2):
    """Fetch every configured account -> (by_account, errors, skipped_promos)."""
    from brain.mail_check import fetch_account
    accounts = _configured_accounts()
    if not accounts:
        return {}, ["no mail credentials configured (vault keys missing)"], 0
    by_account, errors, skipped = {}, [], 0
    for label, u, p in accounts:
        try:
            msgs, err = (fetch_fn or fetch_account)(u, p, since_days=since_days)
        except Exception as e:
            msgs, err = [], f"{label}: {e}"
        if err:
            errors.append(err)
        good = [m for m in msgs if m.get("kind") != "promo"]
        skipped += sum(1 for m in msgs if m.get("kind") == "promo")
        by_account[label] = good
    return by_account, errors, skipped


def _summary_brief(all_mails, skipped):
    """Local LLM paragraph for the digest file (never spoken)."""
    from brain.rag_engine import query_llm
    lines = []
    for m in all_mails[:10]:
        lines.append(f"- [{m.get('account', '?')}] {m.get('sender_email')} | "
                     f"{m.get('subject')}")
    prompt = (
        f"Mails:\n" + "\n".join(lines) + "\n\n"
        f"Write a morning briefing for DHONI's owner in at most 80 words. "
        f"Start with totals. Mark IMPORTANT mails (action needed, money, "
        f"deadline, personal) one short line each; group the rest in one line. "
        f"Only use the given mails - no invented details.")
    return query_llm(prompt, system_prompt=(
        "You are DHONI writing a silent morning digest. Output plain text only."))


def _important_lines(msgs):
    return [f"{m.get('sender_email')} - {m.get('subject')}" for m in msgs]


def run_digest(now=None, fetch_fn=None, brief_fn=None,
               digest_dir=DIGEST_DIR, done_dir=DONE_DIR, note_dir=None):
    """Idempotent morning digest. Returns a summary dict; NEVER speaks."""
    from brain import notes
    now = now or datetime.now()
    day = now.date().isoformat()
    if digest_done(day, done_dir):
        return {"ok": True, "skipped": True, "day": day, "reason": "already done"}
    if not digest_due(now):
        return {"ok": True, "skipped": True, "day": day, "reason": "not due yet"}

    nd = note_dir or notes.NOTE_DIR
    by_account, errors, skipped = _fetch_all(fetch_fn)
    all_mails = [m for msgs in by_account.values() for m in msgs]
    all_mails.sort(key=lambda m: str(m.get("date", "")), reverse=True)
    configured = bool(by_account)

    summary = ""
    if all_mails and configured:
        bf = brief_fn or _summary_brief
        try:
            summary = bf(all_mails, skipped)
        except Exception as e:
            errors.append(f"brief failed: {e}")
            summary = (f"{len(all_mails)} new mails since yesterday "
                       f"({skipped} promos skipped).")
    elif not configured:
        summary = ("Mailbox not configured yet - run the 4 vault commands "
                   "(README B1 section). Digest file created; notes untouched.")
    else:
        summary = f"No new mail in the last 2 days ({skipped} promos skipped)."

    os.makedirs(digest_dir, exist_ok=True)
    path = os.path.join(digest_dir, f"{day}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# Digest {day}\n\n")
        f.write(f"_Generated {now.strftime('%H:%M')} (silent mode)_\n\n")
        f.write(f"{summary}\n\n")
        if all_mails and configured:
            f.write(f"Counts: {len(all_mails)} mails, {skipped} promos skipped.\n\n")
            for label, msgs in by_account.items():
                stem = notes.ACCOUNT_NOTES.get(label, (label, ""))[0]
                f.write(f"## {label.title()} ({len(msgs)})\n")
                for line in _important_lines(msgs[:8]):
                    f.write(f"- {line}\n")
                f.write("\n")
        if errors:
            f.write("## Errors\n")
            for e in errors:
                f.write(f"- {e}\n")
        # notes update: per account (mapping by account), important pinned +
        # all fetched mails appended (dedupe makes digest+trickle coexist)
        if configured:
            for label, msgs in by_account.items():
                if label not in notes.ACCOUNT_NOTES:
                    continue
                stem = notes.ACCOUNT_NOTES[label][0]
                notes.set_important(stem, day, _important_lines(msgs[:5]), base=nd)
                notes.append_mails(stem, msgs, base=nd)
    # 2026-12-17: a total fetch failure (0 mails + errors) must NOT mark done -
    # Dec 15 digest died with errors=2 and was never retried that day.
    # Unconfigured vault is a final state (honest file) - still marks done.
    if configured and errors and not all_mails:
        return {"ok": False, "skipped": False, "day": day, "file": path,
                "counts": {"mails": 0, "promos_skipped": skipped},
                "errors": errors, "configured": configured,
                "reason": "fetch failed - not marked done"}
    _mark_done(day, done_dir)
    return {"ok": not errors, "skipped": False, "day": day, "file": path,
            "counts": {"mails": len(all_mails), "promos_skipped": skipped},
            "errors": errors, "configured": configured}


def run_trickle(fetch_fn=None, note_dir=None):
    """Hourly: append new non-promo mails to the notes. Silent, deduped."""
    from brain import notes
    nd = note_dir or notes.NOTE_DIR
    by_account, errors, skipped = _fetch_all(fetch_fn, since_days=1)
    added = {}
    for label, msgs in by_account.items():
        if label not in notes.ACCOUNT_NOTES:
            continue
        stem = notes.ACCOUNT_NOTES[label][0]
        added[stem] = notes.append_mails(stem, msgs, base=nd)
    return {"ok": not errors, "added": added, "errors": errors,
            "promos_skipped": skipped}
