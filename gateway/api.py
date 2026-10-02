import os
import sys
import json
import time
import urllib.request
from datetime import datetime
# Ensure project root is in sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from brain.rag_engine import answer_with_vault, query_llm
from memory.memory_manager import get_fact, set_fact
from brain.tool_executor import run_safe_command
from scheduler.task_queue import enqueue_task, process_tasks
from gateway.mount import mount_dashboard

app = FastAPI(title="DHONI Gateway", version="0.1.0")

# Mount static web dashboard at /dashboard
mount_dashboard(app)

class ChatRequest(BaseModel):
    prompt: str

# In-memory conversation history (per session)
chat_history = []
MAX_HISTORY = 20

class FactRequest(BaseModel):
    category: str
    key: str
    value: str

class ToolRequest(BaseModel):
    name: str
    args: dict = None

class TaskRequest(BaseModel):
    type: str
    payload: dict

@app.get("/")
def read_root():
    return {"status": "online", "assistant": "DHONI", "device": "EMPEROR-79"}

def _url_up(url, timeout=3):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False

@app.get("/status")
def status_endpoint():
    # Use 127.0.0.1 (not localhost): IPv6/localhost resolution costs ~2s on this machine
    ollama_up = False
    ollama_models = []
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:
            ollama_up = r.status == 200
            ollama_models = [m.get("name") for m in json.load(r).get("models", [])]
    except Exception:
        pass

    queue_path = r"D:\dhoni-data\task_queue.json"
    pending = 0
    queue_exists = os.path.exists(queue_path)
    if queue_exists:
        try:
            with open(queue_path, "r", encoding="utf-8") as f:
                pending = sum(1 for t in json.load(f) if t.get("status") == "pending")
        except Exception:
            pass

    vault_dir = r"D:\dhoni-data\vault"
    vault_files = 0
    if os.path.isdir(vault_dir):
        for _, _, files in os.walk(vault_dir):
            vault_files += sum(1 for fn in files if fn.endswith(".md"))

    last_heartbeat = None
    hb_path = r"D:\dhoni-data\logs\heartbeat.log"
    if os.path.exists(hb_path):
        try:
            with open(hb_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
            if lines:
                last_heartbeat = json.loads(lines[-1])
        except Exception:
            pass

    return {
        "gateway": "online",
        "ollama": "online" if ollama_up else "offline",
        "ollama_models": ollama_models,
        "scheduler": {"exists": queue_exists, "pending": pending},
        "vault": {"dir_exists": os.path.isdir(vault_dir), "notes": vault_files},
        "last_heartbeat": last_heartbeat,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }

@app.post("/chat")
def chat_endpoint(req: ChatRequest):
    try:
        response = answer_with_vault(req.prompt, history=chat_history.copy())
        if response.startswith("[Error"):
            raise RuntimeError(response)
        chat_history.append({"role": "user", "content": req.prompt})
        chat_history.append({"role": "assistant", "content": response})
        if len(chat_history) > MAX_HISTORY:
            del chat_history[: len(chat_history) - MAX_HISTORY]
        return {"response": response}
    except Exception as e:
        return {"response": f"[Error: {e}]"}

@app.post("/memory/set")
def set_memory_endpoint(req: FactRequest):
    set_fact(req.category, req.key, req.value)
    return {"status": "success", "key": req.key}

@app.get("/memory/get/{key}")
def get_memory_endpoint(key: str):
    fact = get_fact(key)
    if not fact:
        raise HTTPException(status_code=404, detail="Fact not found")
    return fact

@app.post("/tool/run")
def run_tool_endpoint(req: ToolRequest):
    result = run_safe_command(req.name, req.args)
    return {"status": "success", "result": result}

@app.post("/tasks/enqueue")
def enqueue_task_endpoint(req: TaskRequest):
    enqueue_task(req.type, req.payload)
    return {"status": "queued"}

@app.get("/tasks/process")
def process_tasks_endpoint():
    processed = process_tasks()
    return {"processed": processed}

def wait_for_ollama(max_seconds=180):
    """Block until Ollama answers before accepting chats. Start it if needed."""
    from scheduler.watchdog import ensure_ollama, OLLAMA_URL, GATEWAY_LOG
    started = False
    deadline = time.time() + max_seconds
    while time.time() < deadline:
        if _url_up(OLLAMA_URL):
            print(f"[gateway] Ollama ready after {int(max_seconds - (deadline - time.time()))}s wait")
            return True
        if not started:
            ensure_ollama()
            started = True
        time.sleep(2)
    print("[gateway] WARNING: Ollama not answering after wait; serving anyway (chat will report warm-up)")
    return False

def _init_file_log():
    r"""Mirror stdout/stderr to gateway.log (task runs without cmd redirect)."""
    log_path = r"D:\dhoni-data\logs\gateway.log"
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    f = open(log_path, "a", encoding="utf-8", buffering=1)

    class Tee:
        def __init__(self, orig, out):
            self.orig, self.out = orig, out
        def write(self, s):
            try:
                self.out.write(s)
            except Exception:
                pass
            try:
                self.orig.write(s)
            except Exception:
                pass
        def flush(self):
            try:
                self.out.flush()
            except Exception:
                pass
        def isatty(self):
            try:
                return self.orig.isatty()
            except Exception:
                return False
        def fileno(self):
            return self.orig.fileno()

    sys.stdout = Tee(sys.__stdout__, f)
    sys.stderr = Tee(sys.__stderr__, f)
    print(f"[gateway] log started at {datetime.now().isoformat(timespec='seconds')}")

if __name__ == "__main__":
    _init_file_log()
    wait_for_ollama()
    uvicorn.run(app, host="0.0.0.0", port=8000)
