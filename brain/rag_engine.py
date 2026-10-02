import requests
from datetime import datetime
from memory.memory_manager import search_vault, get_fact, set_fact

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
MODEL_NAME = "qwen2.5:1.5b"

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

def query_llm(prompt, system_prompt="", history=None):
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": MODEL_NAME,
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

def answer_with_vault(user_query, history=None):
    snippets = search_vault(user_query)
    context_text = "\n\n".join([f"[{s['filename']}]: {s['snippet']}" for s in snippets])

    if context_text:
        prompt = f"User Query: {user_query}\n\nLocal Vault Context:\n{context_text}\n\nAnswer:"
    else:
        prompt = user_query

    system = SYSTEM_PROMPT + "\n\n" + live_context()
    return query_llm(prompt, system, history)

if __name__ == "__main__":
    print("RAG engine ready.")
