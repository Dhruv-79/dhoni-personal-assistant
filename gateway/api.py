import os
import sys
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

@app.post("/chat")
def chat_endpoint(req: ChatRequest):
    response = answer_with_vault(req.prompt)
    return {"response": response}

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

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
