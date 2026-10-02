import requests
from memory.memory_manager import search_vault, get_fact, set_fact

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5:1.5b"

def query_llm(prompt, system_prompt=""):
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "system": system_prompt,
        "stream": False
    }
    try:
        res = requests.post(OLLAMA_URL, json=payload, timeout=30)
        if res.status_code == 200:
            return res.json().get("response", "").strip()
    except Exception as e:
        return f"[Error connecting to Ollama: {e}]"
    return "[Error: No response from model]"

def answer_with_vault(user_query):
    # Search local vault for context
    snippets = search_vault(user_query)
    context_text = "\n\n".join([f"[{s['filename']}]: {s['snippet']}" for s in snippets])
    
    system_prompt = (
        "You are DHONI, a personal local-only AI assistant running on EMPEROR-79. "
        "Use the provided local vault context if relevant to answer the user accurately."
    )
    
    prompt = f"User Query: {user_query}\n\nLocal Vault Context:\n{context_text}\n\nAnswer:"
    return query_llm(prompt, system_prompt)

if __name__ == "__main__":
    print("RAG engine ready.")
