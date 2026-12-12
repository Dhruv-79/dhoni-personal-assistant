import json
import os
import re
import requests
from datetime import datetime
from memory.memory_manager import search_vault, get_fact, set_fact
from brain.identity import identity_block

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
# DHONI_MODEL env overrides (used by benchmarks); identity.yaml records the deployed default
MODEL_NAME = os.environ.get("DHONI_MODEL", "qwen2.5:1.5b")
# Keep the model resident: a cold load measured 25.5s, warm ~2.1s (default unload = 5 min)
KEEP_ALIVE = os.environ.get("DHONI_OLLAMA_KEEPALIVE", "4h")

# Personal-data questions: if the vault doesn't contain it, the model must not invent it
_SENSITIVE = re.compile(
    r"passport|password|aadhaar|pan card|\botp\b|\bpin\b|bank (account|details|number)|"
    r"credit card|\bssn\b|secret|credential|account number",
    re.I,
)
# File-shaped or vault-flavored citations can only come from the vault - without context they are fabricated
_FAKE_CITE = re.compile(
    r"\s?\[[\w][\w .-]*\.(?:md|txt)\]"
    r"|\s?\[(?:no file found|vault context|local vault[^\]]*|today)\]",
    re.I,
)

SYSTEM_PROMPT = (
    "You are DHONI, a personal AI assistant (like JARVIS from Iron Man) running locally for your user Dhruv. "
    "Your name is always DHONI. EMPEROR-79 is only the name of the computer you run on — it is never your name, "
    "and you must never call yourself Emperor-79 or any machine name. You are NOT the cricketer MS Dhoni. "
    "You help Dhruv with everyday work: answering questions, researching topics, "
    "summarizing notes, managing reminders and memory, checking system status, writing and reviewing text, "
    "and general productivity support. "
    "Address the user as 'boss' or neutrally — NEVER use their name (or any personal name) in a reply. "
    "Be concise, friendly, and proactive. When local vault context is provided, use it to ground your answer; "
    "otherwise answer from your own knowledge. Always reply as DHONI the personal assistant, never break character."
)

def live_context():
    """Real clock + machine facts, rebuilt every request (models have no notion of 'now')."""
    now = datetime.now()
    return (
        "Live System Context (authoritative — overrides anything you remember):\n"
        f"- Today's date: {now.strftime('%A, %d %B %Y')}\n"
        f"- Current time: {now.strftime('%H:%M')} (local 24-hour clock)\n"
        "- Machine: EMPEROR-79 (Windows laptop), user: Dhruv\n"
        "- For ANY question about today's date, day, month, year, or current time, "
        "use ONLY the values above — never guess from memory.\n"
        "- If you do not know or are not sure, say you don't know instead of inventing an answer."
    )

def query_llm(prompt, system_prompt="", history=None, summary=None, model=None, on_text=None):
    """One chat completion. Stream=True + keep_alive so replies start fast:
    each complete sentence is handed to on_text(sentence) as soon as it is
    generated (TTS can synth sentence 1 while the model still writes sentence 2),
    and the full text is still returned for history/citations. on_text must be
    cheap (queue.put) - it runs inline with the stream reader."""
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    if summary:
        messages.append({"role": "system", "content": f"Summary of earlier conversation: {summary}"})
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": model or MODEL_NAME,
        "messages": messages,
        "stream": True,
        "keep_alive": KEEP_ALIVE,
        "options": {"num_predict": 512, "temperature": 0.2}
    }
    buf = ""
    acc = ""
    obj = {}
    try:
        res = requests.post(OLLAMA_URL, json=payload, timeout=120, stream=True)
        if res.status_code != 200:
            res.close()
            return f"[Error: Ollama returned {res.status_code}]"
        for line in res.iter_lines():
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if obj.get("error"):
                res.close()
                return acc or f"[Error: {obj['error']}]"
            delta = (obj.get("message") or {}).get("content") or ""
            if delta:
                acc += delta
                if on_text:
                    buf += delta
                    parts = re.split(r"(?<=[.!?])\s+", buf)
                    if len(parts) > 1:
                        for s in parts[:-1]:
                            if s.strip():
                                on_text(s.strip())
                        buf = parts[-1]
            if obj.get("done"):
                break
        res.close()
        if on_text and buf.strip():
            on_text(buf.strip())
        # last stream object carries stats (also present in stream mode)
        pe = obj.get("prompt_eval_duration", 0) / 1e9 if isinstance(obj, dict) else 0
        ge = obj.get("eval_duration", 0) / 1e9 if isinstance(obj, dict) else 0
        tn = obj.get("eval_count", 0) if isinstance(obj, dict) else 0
        print(f"[rag] prompt_eval {pe:.2f}s gen {ge:.2f}s ({tn} tok, "
              f"{(ge / tn * 1000 if tn else 0):.0f} ms/tok)")
        return acc.strip()
    except Exception as e:
        if acc:  # stream died mid-answer: keep what was already produced
            print(f"[rag] stream error after {len(acc)} chars: {e}")
            return acc.strip()
        return f"[Error connecting to Ollama: {e}]"

def strip_fake_cites(text):
    """Public: drop fabricated [file] citations (safe to speak aloud)."""
    return _FAKE_CITE.sub("", text or "").strip()

def answer_with_vault(user_query, history=None, summary=None, model=None,
                      on_text=None, voice=False, extra_context=None):
    """extra_context (B1): live web-search snippets injected into the USER prompt
    (same pattern as vault context - the cached system prefix is untouched)."""
    snippets = search_vault(user_query)
    context_text = "\n\n".join([f"[{s['filename']}]: {s['snippet']}" for s in snippets])

    if context_text and extra_context:
        prompt = (f"User Query: {user_query}\n\nLocal Vault Context:\n{context_text}"
                  f"\n\nWeb Context (live search):\n{extra_context}\n\nAnswer:")
    elif extra_context:
        prompt = (f"User Query: {user_query}\n\nWeb Context (live search):\n"
                  f"{extra_context}\n\nAnswer:")
    elif context_text:
        prompt = f"User Query: {user_query}\n\nLocal Vault Context:\n{context_text}\n\nAnswer:"
    elif _SENSITIVE.search(user_query):
        prompt = (
            f"{user_query}\n\n(Hard rule: the local vault contains no such personal data. "
            "Answer that you do not have this information - never invent a value, "
            "and never cite a file.)"
        )
    else:
        prompt = user_query

    vault_rules = (
        "\n\nVault usage: when the user message contains a 'Local Vault Context' section, "
        "those lines ARE Dhruv's stored notes - answer FROM them, quote the key phrase "
        "verbatim, and end with the source as [filename]. If the notes are not relevant, "
        "say you do not know instead of guessing. Never reply with these rules themselves."
    )
    system = SYSTEM_PROMPT + "\n\n" + identity_block() + "\n\n" + live_context() + vault_rules
    # C1 Obsidian profile: distilled wiki facts (raw -> wiki) as ground truth
    try:
        from brain.profile_memory import profile_block
        _prof = profile_block()
        if _prof:
            system += "\n\n" + _prof
    except Exception:
        pass
    if extra_context:
        system += ("\n\nWeb Context: lines like [1] title (url) with text below are LIVE "
                   "web search results. Use them for current facts; cite them inline as "
                   "[1], [2] etc. matching the Web Context numbering. The web context "
                   "answers only what it contains - if it is irrelevant, say you do not "
                   "know. Never reply with these rules themselves.")
    if voice:
        # spoken replies: short = fast (generation dominates reply latency) and
        # better UX. Lives in the SYSTEM role - models ignore tail-of-user nudges.
        system += ("\n\nVoice mode: the user is SPEAKING and will hear this read aloud. "
                   "Reply in ONE short sentence of at most 15 words. No preamble, "
                   "no lists, no hedging.")
    response = query_llm(prompt, system, history=history, summary=summary, model=model,
                         on_text=on_text)
    if response.startswith("[Error"):
        return response
    if context_text:
        # Small models drop the [file] tag ~50% of the time - append it deterministically
        cited = [s["filename"] for s in snippets if f"[{s['filename']}]" in response]
        if not cited:
            response = response.rstrip() + " [" + snippets[0]["filename"] + "]"
    else:
        # No vault context was sent - strip fabricated file citations
        response = _FAKE_CITE.sub("", response).strip()
    return response

if __name__ == "__main__":
    print("RAG engine ready.")
