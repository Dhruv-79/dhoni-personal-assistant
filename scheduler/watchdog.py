import os
import time
import subprocess
import requests

def check_ollama():
    try:
        res = requests.get("http://localhost:11434/api/tags", timeout=3)
        return res.status_code == 200
    except Exception:
        return False

def main_loop():
    print("DHONI Watchdog started...")
    while True:
        if not check_ollama():
            print("[WARNING] Ollama is down! Attempting restart...")
            try:
                subprocess.Popen(["ollama", "serve"], creationflags=subprocess.DETACHED_PROCESS)
            except Exception as e:
                print(f"[ERROR] Failed to start Ollama: {e}")
        time.sleep(300) # every 5 minutes

if __name__ == "__main__":
    main_loop()
