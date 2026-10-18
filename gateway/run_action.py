"""System-action runner for the DhoniAction scheduled task (Fix 3 / A1).

The gateway runs as SYSTEM (session 0) where a launched Chrome would be
invisible, so it writes a job file and triggers this task - which runs in the
logged-on user's session, executes the allowlisted action, writes the result
file + appends the audit log (single writer), and leaves speaking to the
gateway (POST /speak, warm engine).
"""
import json
import os
import sys
import time
from datetime import datetime

sys.path.append(r"D:\DHONI")
from brain.tool_executor import execute_action  # noqa: E402

JOB_PATH = r"D:\dhoni-data\logs\action_job.json"
RESULT_PATH = r"D:\dhoni-data\logs\action_result.json"
AUDIT_PATH = r"D:\dhoni-data\logs\actions.jsonl"


def _audit(record):
    try:
        os.makedirs(os.path.dirname(AUDIT_PATH), exist_ok=True)
        with open(AUDIT_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[action] audit failed: {e}")


def run_job():
    try:
        with open(JOB_PATH, "r", encoding="utf-8") as f:
            job = json.load(f)
    except Exception as e:
        print(f"[action] no/bad job file: {e}")
        return
    action = job.get("action")
    args = job.get("args") or {}
    t0 = time.time()
    result = execute_action(action, args)
    out = {
        "action": action,
        "args": args,
        "ok": bool(result.get("ok")),
        "detail": result.get("detail", ""),
        "spoken": result.get("spoken", ""),
        "seconds": round(time.time() - t0, 2),
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }
    try:
        with open(RESULT_PATH, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
    except Exception as e:
        print(f"[action] result write failed: {e}")
    _audit({"ts": out["finished_at"], "source": job.get("source", "unknown"),
            "action": action, "args": args, "ok": out["ok"], "detail": out["detail"]})
    # consume the job so a stale file cannot re-fire on next trigger
    try:
        os.remove(JOB_PATH)
    except Exception:
        pass
    print(f"[action] {action} {args} -> ok={out['ok']} ({out['seconds']}s) {out['detail']}")


if __name__ == "__main__":
    run_job()
