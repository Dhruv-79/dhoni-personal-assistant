import os
import re
import requests
from datetime import datetime
from memory.memory_manager import search_vault, get_fact, set_fact
from brain.identity import identity_block

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
# DHONI_MODEL env overrides (used by benchmarks); identity.yaml records the deployed default
MODEL_NAME = os.environ.get("DHONI_MODEL", "qwen2.5:1.5b")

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

def query_llm(prompt, system_prompt="", history=None, summary=None, model=None):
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
        "stream": False,
        "options": {"num_predict": 512, "temperature": 0.2}
    }
    try:
        res = requests.post(OLLAMA_URL, json=payload, timeout=120)
        if res.status_code == 200:
            return res.json().get("message", {}).get("content", "").strip()
    except Exception as e:
        return f"[Error connecting to Ollama: {e}]"
    return "[Error: No response from model]"

def answer_with_vault(user_query, history=None, summary=None, model=None):
    snippets = search_vault(user_query)
    context_text = "\n\n".join([f"[{s['filename']}]: {s['snippet']}" for s in snippets])

    if context_text:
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
    response = query_llm(prompt, system, history=history, summary=summary, model=model)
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
