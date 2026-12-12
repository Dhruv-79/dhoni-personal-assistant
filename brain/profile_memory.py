"""Obsidian shared-memory bridge (user spec 2026-12-12, reel-inspired).

Vault layout (D:\\Obsidian\\DhoniVault, opened in Obsidian as a vault):
    raw/     append-only facts Dhruv tells DHONI ("remember that ...")
    wiki/    distilled profile DHONI builds FROM raw (Profile.md)
    output/  generated plans/digests (reserved)

Flow: remember -> raw/facts.md; rebuild_profile() asks the local LLM to
distill raw into wiki/Profile.md; profile_block() injects wiki into the
chat system prompt so every reply knows Dhruv's context.
"""
import datetime
import os

VAULT = r"D:\Obsidian\DhoniVault"
RAW_NAME = os.path.join("raw", "facts.md")
WIKI_NAME = os.path.join("wiki", "Profile.md")
PROFILE_CAP = 2500          # max chars of wiki injected into system prompt
_SHOW_CAP = 600             # max chars returned by "what do you know about me"
_RAW_CAP = 400              # max raw fact lines kept


def _path(rel, base=VAULT):
    return os.path.join(base, rel)


def ensure_vault(base=VAULT):
    for sub in ("raw", "wiki", "output"):
        os.makedirs(os.path.join(base, sub), exist_ok=True)


def remember(text, base=VAULT):
    """Append one fact to raw/facts.md. Returns True if newly stored."""
    text = " ".join(str(text or "").split())
    if not text:
        return False
    ensure_vault(base)
    p = _path(RAW_NAME, base)
    existing = ""
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            existing = f.read()
    line = f"- {text}\n"
    if line in existing.splitlines(keepends=True):
        return False
    if not existing:
        existing = "# Raw facts (append-only, spoken to DHONI)\n"
    existing += line
    lines = existing.splitlines(keepends=True)
    if len(lines) > _RAW_CAP + 1:   # +1 header
        lines = lines[:1] + lines[-_RAW_CAP:]
    with open(p, "w", encoding="utf-8") as f:
        f.writelines(lines)
    return True


def raw_text(base=VAULT):
    p = _path(RAW_NAME, base)
    if not os.path.exists(p):
        return ""
    with open(p, encoding="utf-8") as f:
        return f.read()


def load_profile(base=VAULT):
    """Distilled wiki profile text ('' when never built)."""
    p = _path(WIKI_NAME, base)
    if not os.path.exists(p):
        return ""
    with open(p, encoding="utf-8") as f:
        return f.read().strip()


def profile_block(base=VAULT):
    """System-prompt block for answer_with_vault; '' when empty/unreadable."""
    try:
        text = load_profile(base)
    except Exception:
        return ""
    if not text:
        return ""
    if len(text) > PROFILE_CAP:
        text = text[:PROFILE_CAP].rsplit("\n", 1)[0]
    return (
        "Profile of Dhruv (distilled from his own notes - treat as ground "
        "truth about his preferences/goals; use naturally, never quote "
        "the whole block back):\n" + text
    )


def show_profile(base=VAULT):
    """Spoken/typed answer for 'what do you know about me'."""
    text = load_profile(base)
    if not text:
        return ("I do not have a profile on you yet, boss. "
                "Tell me things to remember, then say update your profile.")
    if len(text) > _SHOW_CAP:
        text = text[:_SHOW_CAP].rsplit("\n", 1)[0] + " ... (full note in Obsidian)"
    return text


_REBUILD_PROMPT = (
    "You are building a personal profile of Dhruv from raw facts he told his "
    "assistant. Write ONE Obsidian-friendly markdown note with sections:\n"
    "# Profile\n## About\n## Preferences\n## Goals\n## Ongoing\n"
    "Keep only facts present in the raw list; merge duplicates; no invented "
    "details; terse bullets. Raw facts:\n{raw}"
)


def rebuild_profile(base=VAULT, llm_fn=None):
    """Distill raw/facts.md into wiki/Profile.md via the local LLM.

    Returns (ok: bool, message: str). llm_fn(prompt) injectable for tests.
    """
    raw = raw_text(base)
    facts = [ln[2:].strip() for ln in raw.splitlines()
             if ln.startswith("- ")]
    if not facts:
        return False, "Nothing to distill yet, boss. Tell me facts first."
    if llm_fn is None:
        from brain.rag_engine import query_llm
        llm_fn = lambda p: query_llm(p)  # noqa: E731
    try:
        out = llm_fn(_REBUILD_PROMPT.format(raw="\n".join(f"- {f}" for f in facts)))
    except Exception as e:
        return False, f"Profile rebuild failed: {e}"
    if not out or out.startswith("[Error"):
        return False, "Profile rebuild failed, boss."
    out = out.strip()
    if not out.startswith("#"):
        out = "# Profile\n" + out
    ensure_vault(base)
    p = _path(WIKI_NAME, base)
    with open(p, "w", encoding="utf-8") as f:
        f.write(out + "\n")
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    return True, f"Profile updated ({len(facts)} facts, {stamp}), boss."


if __name__ == "__main__":
    ensure_vault()
    print("vault:", VAULT)
    print("profile chars:", len(load_profile()))
