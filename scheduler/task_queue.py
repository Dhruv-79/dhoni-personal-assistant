import os
import time
import json
from datetime import datetime

QUEUE_PATH = r"D:\dhoni-data\task_queue.json"

def enqueue_task(task_type, payload):
    os.makedirs(os.path.dirname(QUEUE_PATH), exist_ok=True)
    tasks = []
    if os.path.exists(QUEUE_PATH):
        try:
            with open(QUEUE_PATH, "r", encoding="utf-8") as f:
                tasks = json.load(f)
        except Exception:
            tasks = []
    
    tasks.append({
        "id": datetime.now().strftime("%Y%m%d%H%M%S%f"),
        "type": task_type,
        "payload": payload,
        "status": "pending",
        "created_at": datetime.now().isoformat()
    })
    
    with open(QUEUE_PATH, "w", encoding="utf-8") as f:
        json.dump(tasks, f, indent=2)

def process_tasks():
    if not os.path.exists(QUEUE_PATH):
        return []
    
    try:
        with open(QUEUE_PATH, "r", encoding="utf-8") as f:
            tasks = json.load(f)
    except Exception:
        return []
    
    processed = []
    for t in tasks:
        if t["status"] == "pending":
            # Simulate processing task
            t["status"] = "completed"
            t["completed_at"] = datetime.now().isoformat()
            processed.append(t)
            
    with open(QUEUE_PATH, "w", encoding="utf-8") as f:
        json.dump(tasks, f, indent=2)
        
    return processed

if __name__ == "__main__":
    enqueue_task("index_vault", {"path": r"D:\dhoni-data\vault"})
    print("Processed tasks:", process_tasks())
