import os
import sys
import json
import time
import threading
import urllib.request
from datetime import datetime
# Ensure project root is in sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from brain.rag_engine import answer_with_vault, query_llm, strip_fake_cites
from memory.memory_manager import get_fact, set_fact
from brain.tool_executor import run_safe_command
from scheduler.task_queue import enqueue_task, process_tasks
from gateway.mount import mount_dashboard

app = FastAPI(title="DHONI Gateway", version="0.1.0")

# Mount static web dashboard at /dashboard
mount_dashboard(app)

@app.middleware("http")
async def no_store_dashboard(request, call_next):
    # no-store: Chrome must never serve a stale cached dashboard (hit this once - old green UI via 304)
    response = await call_next(request)
    if request.url.path.startswith("/dashboard"):
        response.headers["Cache-Control"] = "no-store"
    return response

# ---- orb heartbeat state (read by gateway/orb_window.py + dashboard) ----
ORB_STATE_PATH = r"D:\dhoni-data\logs\orb_state.json"
ORB_HB_PATH = r"D:\dhoni-data\logs\orb_hb.txt"
ORB_QUIT_FLAG = r"D:\dhoni-data\logs\orb_quit.flag"
ORB_ALIVE_WINDOW = 8  # orb rewrites hb every 2s; stale beyond 8s = dead
_orb_state = {"state": "idle", "level": 0.0}


def _orb_alive():
    try:
        return (time.time() - os.path.getmtime(ORB_HB_PATH)) < ORB_ALIVE_WINDOW
    except Exception:
        return False


def _orb_quit_requested():
    return os.path.exists(ORB_QUIT_FLAG)


def _orb_watch_loop():
    """Relaunch a crashed orb within seconds - independent of the dashboard being open."""
    print(f"[orb-watch] started at {datetime.now().isoformat(timespec='seconds')} (interval=5s)")
    while True:
        time.sleep(5)
        try:
            if _orb_quit_requested() or _orb_alive():
                continue
            import subprocess
            subprocess.run(["schtasks", "/run", "/tn", "DhoniOrb"],
                           capture_output=True, timeout=15,
                           creationflags=subprocess.CREATE_NO_WINDOW)
            print(f"[orb-watch] {datetime.now().isoformat(timespec='seconds')} relaunched orb (hb stale)")
            time.sleep(20)  # cooldown while it boots
        except Exception as e:
            print(f"[orb-watch] error: {e}")

def _set_orb_state(state: str, level: float = None):
    global _orb_state
    _orb_state["state"] = state
    if level is not None:
        _orb_state["level"] = max(0.0, min(1.0, float(level)))
    if state == "idle":
        _orb_state["level"] = 0.0
    try:
        os.makedirs(os.path.dirname(ORB_STATE_PATH), exist_ok=True)
        tmp = ORB_STATE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({**_orb_state, "ts": time.time()}, f)
        os.replace(tmp, ORB_STATE_PATH)
    except Exception:
        pass


def _warm_tts():
    """Pre-load Kokoro at request start so the reply's first sentence is warm (<3s)."""
    try:
        from brain import tts
        tts.warm()
    except Exception as e:
        print(f"[tts] warm failed: {e}")


def _warm_stt():
    """Pre-load faster-whisper (hotword wake / mic button overlap the load)."""
    try:
        from brain import stt
        stt.warm()
    except Exception as e:
        print(f"[stt] warm failed: {e}")


def _speak_async(text):
    """Queue reply speech (never blocks the HTTP response; gates live in tts.speak)."""
    try:
        from brain import tts
        r = tts.speak(text)
        if r.get("skipped"):
            print(f"[tts] not spoken: {r.get('reason')}")
    except Exception as e:
        print(f"[tts] speak failed: {e}")


def _boot_ready_sequence():
    """Boot-time readiness: pre-load the TTS engine, then announce it.

    Runs once at gateway start so the user never pays the ~35s RVC/ONNX
    engine load at first speak — and hears the ready phrase as confirmation
    that the voice module is up. Config in tts.json: ready_on_start /
    ready_phrase. speak() still applies enabled/quiet-hours gates.
    """
    try:
        from brain import tts
        cfg = tts.load_cfg()
    except Exception as e:
        print(f"[boot] ready-sequence cfg failed: {e}")
        cfg = {}
    if not cfg.get("ready_on_start", True):
        return
    # give logon-triggered tasks (player, orb, listen) a head start so the
    # ready phrase is played as soon as the user session is up
    time.sleep(20)
    t0 = time.time()
    _warm_tts()
    print(f"[boot] tts warm done in {time.time() - t0:.1f}s")
    phrase = str(cfg.get("ready_phrase") or "Ready boss, lets get going").strip()
    if phrase:
        print(f"[boot] announcing readiness: {phrase!r}")
        _speak_async(phrase)


# ---- progressive speech: sentences stream out of the LLM into this queue ----
# Worker synthesizes+enqueues each sentence as it arrives (sentence 1 speaks while
# the model is still generating the rest) - saves ~3-5s vs waiting for the full reply.
import queue as _queue
_SPOKEN_Q = _queue.Queue()
_SPQ_STARTED = False
_SPQ_LOCK = threading.Lock()


def _spoken_worker():
    while True:
        s = _SPOKEN_Q.get()
        if s is None:
            continue
        try:
            from brain import tts
            tts.speak(s)  # gates re-checked inside; per-sentence enqueue keeps order
        except Exception as e:
            print(f"[tts] speak failed: {e}")


def _ensure_spoken_worker():
    global _SPQ_STARTED
    with _SPQ_LOCK:
        if not _SPQ_STARTED:
            threading.Thread(target=_spoken_worker, daemon=True).start()
            _SPQ_STARTED = True


def _tts_gate_reason():
    """Why speech would be skipped right now, or None if speech is allowed."""
    try:
        from brain import tts
        cfg = tts.load_cfg()
        if not cfg.get("enabled", True):
            return "disabled"
        if tts.quiet_hours_now(cfg):
            return "quiet_hours"
        if tts.muted():
            return "muted"
        return None
    except Exception as e:
        return f"error: {e}"

_set_orb_state("idle")

@app.get("/orb/state")
def orb_state_endpoint():
    try:
        with open(ORB_STATE_PATH, "r", encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        st = {"state": "idle", "level": 0.0, "ts": 0}
    st["alive"] = None if _orb_quit_requested() else _orb_alive()
    return st


ORB_STATES = {"idle", "listening", "thinking", "speaking", "alert", "capturing"}


@app.post("/orb/state")
def orb_state_set_endpoint(st: dict):
    """User-session clients (mic button, hotword daemon) drive the orb visually."""
    state = str(st.get("state", "idle"))
    if state not in ORB_STATES:
        raise HTTPException(status_code=400, detail="unknown state")
    _set_orb_state(state, st.get("level"))
    return {"state": state}


@app.post("/speak")
def speak_endpoint(payload: dict):
    """Queue spoken text through the gateway's warm TTS engine (wake acks, hooks)."""
    from brain import tts
    text = str((payload or {}).get("text") or "").strip()
    if not text:
        return {"queued": 0, "skipped": True, "reason": "empty"}
    r = tts.speak(text)
    print(f"[speak] {text[:60]!r} -> {r}")
    return r


@app.post("/orb/relaunch")
def orb_relaunch_endpoint():
    """Dashboard calls this when the orb heartbeat goes stale; restarts the orb task."""
    if _orb_quit_requested():
        return {"relaunched": False, "reason": "quit requested"}
    if _orb_alive():
        return {"relaunched": False, "reason": "orb already alive"}
    import subprocess
    try:
        r = subprocess.run(["schtasks", "/run", "/tn", "DhoniOrb"],
                           capture_output=True, text=True, timeout=15,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        ok = r.returncode == 0
        return {"relaunched": ok, "detail": (r.stdout + r.stderr).strip()[:200]}
    except Exception as e:
        return {"relaunched": False, "detail": str(e)[:200]}

class ChatRequest(BaseModel):
    prompt: str

# ---- voice intent (hotword flow: command text -> action, no dashboard open needed) ----
import re
_OPEN_INTENT = re.compile(r"\b(open|show|bring up|launch|start)\b[^.?!]*\b(chat|dashboard|hud|orb|interface)\b", re.I)
_DHONI_VOICE = re.compile(r"\b(dhoni voice|dhoni mask|use dhoni|switch to dhoni|sound like dhoni)\b", re.I)
_PIPER_VOICE = re.compile(r"\b(piper voice|normal voice|regular voice|switch to piper|use piper)\b", re.I)

_STICKY_CMD = r"D:\dhoni-data\logs\sticky_cmd.flag"


def _sticky_notes(verb):
    """B2: tell the sticky daemon to show/hide/promote on the board (flag file)."""
    try:
        os.makedirs(os.path.dirname(_STICKY_CMD), exist_ok=True)
        with open(_STICKY_CMD, "w", encoding="utf-8") as f:
            f.write(verb)
        spoken = ("Notes are up, boss." if verb == "show"
                  else "Notes put away, boss." if verb == "hide"
                  else "Marked important, boss.")
        print(f"[sticky] cmd flag -> {verb}")
        return spoken
    except Exception as e:
        print(f"[sticky] cmd flag failed: {e}")
        return "I could not reach the notes, boss."


def _handle_notes_intent(intent):
    """Dispatch board intents: show/hide/important -> sticky flag, add_task -> store."""
    action = intent["action"]
    if action == "notes.add_task":
        text = str((intent.get("args") or {}).get("text") or "").strip()
        try:
            sys.path.insert(0, r"D:\DHONI")
            from brain import notes as notes_store
            ok = notes_store.add_task(text)
        except Exception as e:
            print(f"[notes] add_task failed: {e}")
            return "I could not save that task, boss."
        if not ok:
            return "That task is already on the list, boss."
        return "Task added, boss."
    return _sticky_notes(action.split(".")[1])


def _handle_memory_intent(intent):
    """C1 Obsidian memory: remember -> raw/, show -> wiki, update -> rebuild."""
    action = intent["action"]
    try:
        sys.path.insert(0, r"D:\DHONI")
        from brain import profile_memory as pm
        if action == "memory.remember":
            text = str((intent.get("args") or {}).get("text") or "").strip()
            ok = pm.remember(text)
            return ("Noted, boss." if ok else "I already have that noted, boss.")
        if action == "memory.show":
            return pm.show_profile()
        if action == "memory.update":
            ok, msg = pm.rebuild_profile()
            return msg if ok else msg
    except Exception as e:
        print(f"[memory] {action} failed: {e}")
        return "I could not reach the profile, boss."
    return "I could not do that, boss."


def _voice_intent(text):
    """Return an action name if the transcribed text is a control command, else None."""
    if not text:
        return None
    if _OPEN_INTENT.search(text):
        return "open_dashboard"
    if _DHONI_VOICE.search(text):
        return "voice_dhoni"
    if _PIPER_VOICE.search(text):
        return "voice_piper"
    return None


def _set_voice_engine(engine):
    """Switch TTS engine in config. Returns the new engine name."""
    import json as _json
    cfg_path = r"D:\dhoni-data\config\tts.json"
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = _json.load(f)
    except Exception:
        cfg = {}
    cfg["engine"] = engine
    with open(cfg_path, "w", encoding="utf-8") as f:
        _json.dump(cfg, f)
    print(f"[voice] engine -> {engine}")
    return engine


# ---- system actions (Fix 3 / A1): intent -> user-session runner -> spoken confirm ----
_ACTION_JOB = r"D:\dhoni-data\logs\action_job.json"
_ACTION_RESULT = r"D:\dhoni-data\logs\action_result.json"


def _dispatch_action(intent):
    """Hand a validated intent to the DhoniAction user-session task and wait
    briefly for its result so the spoken confirmation is truthful."""
    action = intent.get("action")
    args = intent.get("args") or {}
    source = intent.get("source", "unknown")
    try:
        import subprocess
        os.makedirs(os.path.dirname(_ACTION_JOB), exist_ok=True)
        try:
            os.remove(_ACTION_RESULT)
        except OSError:
            pass
        with open(_ACTION_JOB, "w", encoding="utf-8") as f:
            json.dump({"action": action, "args": args, "source": source,
                       "ts": time.time()}, f)
        subprocess.run(["schtasks", "/run", "/tn", "DhoniAction"],
                       capture_output=True, timeout=15,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.time() + 12
        spoken = "On it, boss."
        ok = False
        while time.time() < deadline:
            try:
                with open(_ACTION_RESULT, "r", encoding="utf-8") as f:
                    res = json.load(f)
                spoken = res.get("spoken") or ("Done boss." if res.get("ok")
                                               else "That failed, boss.")
                ok = bool(res.get("ok"))
                break
            except Exception:
                time.sleep(0.25)
        print(f"[action] {datetime.now().isoformat(timespec='seconds')} "
              f"{action} {args} src={source} ok={ok}")
        threading.Thread(target=_speak_async, args=(spoken,), daemon=True).start()
        return spoken
    except Exception as e:
        print(f"[action] dispatch failed: {e}")
        threading.Thread(target=_speak_async,
                         args=("I could not run that action, boss.",),
                         daemon=True).start()
        return f"[Error: {e}]"


# ---- A2 ask-tier: destructive actions hold for a spoken yes/no (STOP cancels) ----
_PENDING = {"intent": None, "ts": 0.0}
_PENDING_TTL = 60  # seconds before an unanswered ask auto-expires
_YES = re.compile(r"^(?:yes|yeah|yep|yup|sure|do it|go ahead|confirm|affirmative|please do|that's right)\b",
                  re.I)
_NO = re.compile(r"^(?:no|nope|nah|don'?t|do not|cancel|stop|never ?mind|nevermind|abort|forget it)\b",
                 re.I)


def _ask_or_run(intent):
    """Non-destructive -> run now. Destructive -> hold + spoken ask (A2)."""
    global _PENDING
    from brain.actions import requires_confirmation, confirm_prompt
    if requires_confirmation(intent):
        _PENDING = {"intent": intent, "ts": time.time()}
        prompt = confirm_prompt(intent)
        print(f"[action] ask-tier pending: {intent['action']} {intent.get('args')} -> {prompt!r}")
        threading.Thread(target=_speak_async, args=(prompt,), daemon=True).start()
        return prompt
    return _dispatch_action(intent)


def _resolve_pending(text):
    """A yes/no/stop utterance answering a held action -> spoken result, else None."""
    global _PENDING
    held = _PENDING.get("intent")
    if not held:
        return None
    t = (text or "").strip()
    if time.time() - _PENDING["ts"] > _PENDING_TTL:
        _PENDING = {"intent": None, "ts": 0.0}
        print("[action] pending confirm expired")
        return None
    if _NO.match(t):
        _PENDING = {"intent": None, "ts": 0.0}
        spoken = "Cancelled, boss."
        print(f"[action] user declined: {held['action']}")
        threading.Thread(target=_speak_async, args=(spoken,), daemon=True).start()
        return spoken
    if _YES.match(t):
        _PENDING = {"intent": None, "ts": 0.0}
        print(f"[action] user confirmed: {held['action']}")
        return _dispatch_action(held)
    return None  # unrelated text - the ask stays pending until yes/no/TTL


@app.post("/listen")
async def listen_endpoint(request: Request):
    """Audio bytes -> transcript (+ voice action when from the hotword daemon).

    Sources: dashboard mic button (audio/webm, user press) and the DhoniListen
    hotword daemon (audio/wav, header X-Source: hotword). Free/local only.
    """
    body = await request.body()
    source = request.headers.get("x-source", "mic")
    if request.headers.get("x-warm") == "1":
        # hotword daemon woke up: overlap the whisper load AND the Kokoro engine
        # load with the user's speaking/recording time (saves ~6s at reply time)
        threading.Thread(target=_warm_stt, daemon=True).start()
        threading.Thread(target=_warm_tts, daemon=True).start()
        return {"text": "", "action": None, "warmed": True}
    if not body:
        return {"text": "", "action": None, "seconds": 0.0}
    _set_orb_state("thinking")
    try:
        from brain import stt
        r = stt.transcribe(body)
        text = r["text"]
        # manual = the Ctrl+Alt+T switch (no catchphrase): same voice intents as hotword
        action = _voice_intent(text) if source in ("hotword", "manual") else None
        if action == "open_dashboard":
            import subprocess
            subprocess.run(["schtasks", "/run", "/tn", "DhoniDashboard"],
                           capture_output=True, timeout=15,
                           creationflags=subprocess.CREATE_NO_WINDOW)
            threading.Thread(target=_speak_async,
                             args=("Opening the dashboard, sir.",), daemon=True).start()
            print(f"[listen] {datetime.now().isoformat(timespec='seconds')} hotword action=open_dashboard {text[:60]!r}")
        elif action == "voice_dhoni":
            _set_voice_engine("rvc")
            threading.Thread(target=_speak_async,
                             args=("Dhoni voice enabled, sir.",), daemon=True).start()
            print(f"[listen] {datetime.now().isoformat(timespec='seconds')} voice -> rvc")
        elif action == "voice_piper":
            _set_voice_engine("piper")
            threading.Thread(target=_speak_async,
                             args=("Normal voice restored, sir.",), daemon=True).start()
            print(f"[listen] {datetime.now().isoformat(timespec='seconds')} voice -> piper")
        else:
            print(f"[listen] {datetime.now().isoformat(timespec='seconds')} {source} -> {text[:60]!r} in {r['seconds']}s")
        return {"text": text, "action": action, "seconds": r["seconds"]}
    except Exception as e:
        print(f"[listen] ERROR {e}")
        return {"text": "", "action": None, "error": str(e)[:200], "seconds": 0.0}
    finally:
        _set_orb_state("idle")


# Ollama endpoint: 127.0.0.1 (never localhost - IPv6 resolution costs ~2s here)
OLLAMA_TAGS = "http://127.0.0.1:11434/api/tags"
ollama_ready = False

# In-memory conversation history (per session): last 6 turns kept raw,
# older turns compressed into a rolling text digest (chat_summary).
# NOTE: an LLM-based summary was tried first, but Ollama serializes requests, so the
# fold ran ahead of the answer and cost 6-10s on every other message. Digest is ~0s.
chat_history = []
chat_summary = ""
MAX_HISTORY = 12  # 6 user + 6 assistant


def _trim_history():
    """Keep last MAX_HISTORY messages; fold the rest into a rolling digest."""
    global chat_summary
    if len(chat_history) <= MAX_HISTORY:
        return
    drop_count = len(chat_history) - MAX_HISTORY
    dropped = chat_history[:drop_count]
    del chat_history[:drop_count]
    pieces = [f"{m['role']}: {m['content'][:150]}" for m in dropped]
    chat_summary = (chat_summary + "\n" + "\n".join(pieces))[-1200:]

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
        with urllib.request.urlopen(OLLAMA_TAGS, timeout=3) as r:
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
        "ollama_warmup": not ollama_ready,
        "ollama_models": ollama_models,
        "scheduler": {"exists": queue_exists, "pending": pending},
        "vault": {"dir_exists": os.path.isdir(vault_dir), "notes": vault_files},
        "last_heartbeat": last_heartbeat,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }

@app.post("/chat")
def chat_endpoint(req: ChatRequest, request: Request):
    global ollama_ready
    if not ollama_ready:
        if _url_up(OLLAMA_TAGS, timeout=2):
            ollama_ready = True
        else:
            return {"response": "[DHONI is warming up Ollama - wait ~10 seconds and resend]"}
    t0 = time.time()
    _set_orb_state("thinking")
    threading.Thread(target=_warm_tts, daemon=True).start()  # idempotent; overlaps prompt eval
    # voice = hotword/Ctrl+Alt+T/MIC: short answers cut generation ~3x and suit
    # speaking (typed chats keep full-length replies)
    is_voice = (request.headers.get("x-source") or "").lower() == "voice"
    try:
        _trim_history()
        # progressive speech: sentences queue into the worker as the LLM streams them
        gate = _tts_gate_reason()
        if gate:
            print(f"[tts] not spoken: {gate}")
        else:
            _ensure_spoken_worker()

        def _on_sentence(s):
            s = strip_fake_cites(s)
            if s:
                _SPOKEN_Q.put(s)

        # voice: keep only the last 2 turns (history tokens are re-evaluated every
        # call and are NOT part of the cached system prefix) - voice commands are
        # short and rarely need long context; typed chats keep full history
        history = chat_history.copy()
        summary = chat_summary or None
        if is_voice:
            history = history[-2:]
            summary = None
        # system actions (Fix 3): routed BEFORE the LLM - regex is instant and
        # the LLM fallback only fires for short utterances with action verbs.
        # A2: a held destructive ask is answered first (yes/no/stop), so a bare
        # "yes" never reaches the LLM while a confirmation is pending.
        from brain.actions import route_intent
        resolved = _resolve_pending(req.prompt)
        if resolved is not None:
            chat_history.append({"role": "user", "content": req.prompt})
            chat_history.append({"role": "assistant", "content": resolved})
            print(f"[chat] {datetime.now().isoformat(timespec='seconds')} "
                  f"pending-resolved {req.prompt[:40]!r}")
            return {"response": resolved, "action": "pending_resolved"}
        intent = route_intent(req.prompt, use_llm=True)
        if intent and intent["action"] == "mail.read":
            # B1: IMAP + local briefing runs inline (no runner - may take >12s
            # and lives on vault creds); spoken like an action, history kept
            from brain.mail_check import read_mail
            res = read_mail()
            response = res.get("spoken") or "I could not check the mail, boss."
            chat_history.append({"role": "user", "content": req.prompt})
            chat_history.append({"role": "assistant", "content": response})
            if not gate:
                threading.Thread(target=_speak_async, args=(response,), daemon=True).start()
            print(f"[chat] {datetime.now().isoformat(timespec='seconds')} "
                  f"mail.read ok={res.get('ok')} counts={res.get('counts')} "
                  f"errors={len(res.get('errors') or [])}")
            return {"response": response, "action": "mail.read",
                    "counts": res.get("counts")}
        if intent and intent["action"] in ("notes.show", "notes.hide",
                                           "notes.add_task", "notes.important"):
            # B2/board: flag file (show/hide/important) or direct store write
            response = _handle_notes_intent(intent)
            chat_history.append({"role": "user", "content": req.prompt})
            chat_history.append({"role": "assistant", "content": response})
            if not gate:
                threading.Thread(target=_speak_async, args=(response,), daemon=True).start()
            print(f"[chat] {datetime.now().isoformat(timespec='seconds')} "
                  f"{intent['action']} src={intent.get('source')}")
            return {"response": response, "action": intent["action"]}
        if intent and intent["action"] in ("memory.remember", "memory.show",
                                           "memory.update"):
            # C1 Obsidian memory bridge (inline; update runs one local LLM pass)
            response = _handle_memory_intent(intent)
            chat_history.append({"role": "user", "content": req.prompt})
            chat_history.append({"role": "assistant", "content": response})
            if not gate:
                threading.Thread(target=_speak_async, args=(response,), daemon=True).start()
            print(f"[chat] {datetime.now().isoformat(timespec='seconds')} "
                  f"{intent['action']} src={intent.get('source')}")
            return {"response": response, "action": intent["action"]}
        if intent:
            response = _ask_or_run(intent)
            chat_history.append({"role": "user", "content": req.prompt})
            chat_history.append({"role": "assistant", "content": response})
            print(f"[chat] {datetime.now().isoformat(timespec='seconds')} "
                  f"action={intent['action']} src={intent.get('source')} {req.prompt[:50]!r}")
            return {"response": response, "action": intent["action"]}
        # B1 live info: current-fact questions fetch free DDG snippets injected
        # into the user prompt (system prefix untouched); sources appended to
        # the returned text but NOT to history and NOT spoken
        web_results = None
        try:
            from brain.web_search import is_live_query, search, format_context, sources_block
            if is_live_query(req.prompt):
                web_results = search(req.prompt)
        except Exception as e:
            print(f"[web] live search skipped: {e}")
            web_results = None
        web_ctx = format_context(web_results) if web_results else None
        response = answer_with_vault(req.prompt, history=history,
                                     summary=summary,
                                     on_text=None if gate else _on_sentence,
                                     voice=is_voice,
                                     extra_context=web_ctx)
        if response.startswith("[Error"):
            raise RuntimeError(response)
        chat_history.append({"role": "user", "content": req.prompt})
        chat_history.append({"role": "assistant", "content": response})
        if len(chat_history) > MAX_HISTORY:
            del chat_history[: len(chat_history) - MAX_HISTORY]
        out = response
        if web_results:
            out = response + sources_block(web_results)
        print(f"[chat] {datetime.now().isoformat(timespec='seconds')} {req.prompt[:60]!r} -> {len(response)} chars in {time.time() - t0:.1f}s{' (web)' if web_results else ''}")
        return {"response": out}
    except Exception as e:
        print(f"[chat] {datetime.now().isoformat(timespec='seconds')} {req.prompt[:60]!r} -> ERROR {e}")
        return {"response": f"[Error: {e}]"}
    finally:
        _set_orb_state("idle")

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

class ActionRequest(BaseModel):
    text: str

@app.post("/action")
def action_endpoint(req: ActionRequest):
    """Text -> intent router -> user-session execution (dashboard/tests).

    Destructive actions return needs_confirm=True and hold for a yes/no via
    /chat (POST {"prompt":"yes"}) within 60s.
    """
    from brain.actions import route_intent, requires_confirmation
    # answer a pending ask first (mirrors the /chat voice flow)
    resolved = _resolve_pending(req.text)
    if resolved is not None:
        return {"matched": True, "action": "pending_resolved", "response": resolved}
    intent = route_intent(req.text, use_llm=True)
    if not intent:
        return {"matched": False, "response": "No action matched."}
    if intent["action"] == "mail.read":
        from brain.mail_check import read_mail
        res = read_mail()
        return {"matched": True, "action": "mail.read",
                "counts": res.get("counts"), "ok": res.get("ok"),
                "response": res.get("spoken") or "I could not check the mail, boss."}
    if intent["action"] in ("notes.show", "notes.hide", "notes.add_task",
                            "notes.important"):
        spoken = _handle_notes_intent(intent)
        return {"matched": True, "action": intent["action"],
                "args": intent.get("args") or {},
                "source": intent.get("source"), "response": spoken}
    spoken = _ask_or_run(intent)
    return {"matched": True, "action": intent["action"], "args": intent["args"],
            "source": intent.get("source"),
            "needs_confirm": requires_confirmation(intent),
            "response": spoken}

@app.post("/chat/reset")
def chat_reset_endpoint():
    """Start a fresh conversation (history + rolling digest cleared)."""
    global chat_summary
    del chat_history[:]
    chat_summary = ""
    return {"status": "reset"}

@app.get("/chat/history")
def chat_history_endpoint():
    """Conversation so far (dashboard repopulates after a reload)."""
    return {"summary": chat_summary, "messages": chat_history}

class ScreenRequest(BaseModel):
    question: str = ""
    image: str = ""  # optional base64 screenshot from a user-session client

def _fresh_capture_via_task(wait: int = 12) -> str:
    """Gateway runs as SYSTEM (no desktop) - ask the user-session capture task."""
    import brain.vision as vision
    marker = time.time() - 2
    os.system("schtasks /run /tn DhoniCapture")
    deadline = time.time() + wait
    while time.time() < deadline:
        if os.path.exists(vision.SHOT_PATH) and os.path.getmtime(vision.SHOT_PATH) > marker:
            return vision.SHOT_PATH
        time.sleep(0.4)
    raise RuntimeError("capture task did not produce a fresh screenshot")

@app.post("/screen")
def screen_endpoint(req: ScreenRequest = None):
    """Look at the screen: caller-supplied image, local capture, or capture task."""
    from brain.vision import ask_vision
    question = (req.question if req else "") or None
    image_b64 = (req.image if req else "") or None
    threading.Thread(target=_warm_tts, daemon=True).start()
    try:
        if image_b64:
            _set_orb_state("thinking")
            result = ask_vision(question, image_b64=image_b64)
        else:
            _set_orb_state("capturing")   # visible indicator while the shot is taken
            try:
                from brain.vision import capture
                capture()
            except Exception:
                _fresh_capture_via_task()
            _set_orb_state("thinking")
            result = ask_vision(question, captured=True)
        print(f"[screen] {datetime.now().isoformat(timespec='seconds')} -> {result['seconds']}s")
        threading.Thread(target=_speak_async, args=(result["answer"],), daemon=True).start()
        return {"response": result["answer"], "shot": result["shot"], "seconds": result["seconds"]}
    except Exception as e:
        print(f"[screen] {datetime.now().isoformat(timespec='seconds')} ERROR {e}")
        return {"response": f"[Error: {e}]"}
    finally:
        _set_orb_state("idle")

@app.get("/skills")
def skills_endpoint():
    from skills.registry import registry_payload
    return registry_payload()

@app.post("/tasks/enqueue")
def enqueue_task_endpoint(req: TaskRequest):
    enqueue_task(req.type, req.payload)
    return {"status": "queued"}

@app.get("/tasks/process")
def process_tasks_endpoint():
    processed = process_tasks()
    return {"processed": processed}

def ollama_warmup(max_seconds=180):
    """Background: start Ollama if needed and flip ollama_ready when it answers.
    The gateway serves HTTP immediately - it never blocks /chat behind this."""
    global ollama_ready
    from scheduler.watchdog import ensure_ollama
    t0 = time.time()
    deadline = t0 + max_seconds
    attempt = 0
    delays = [0, 30, 60]
    while time.time() < deadline:
        if _url_up(OLLAMA_TAGS, timeout=2):
            ollama_ready = True
            print(f"[gateway] Ollama ready after {int(time.time() - t0)}s warm-up")
            threading.Thread(target=_preload_llm, daemon=True).start()
            return True
        if attempt < len(delays) and time.time() - t0 >= delays[attempt]:
            ensure_ollama()
            attempt += 1
        time.sleep(2)
    print(f"[gateway] WARNING: Ollama not answering after {max_seconds}s; chats will report warm-up")
    return False


def _preload_llm():
    """Warm Ollama with the REAL grounding prompt (the identical system prefix is
    what Ollama's prompt cache reuses - a bare 'hi' would not warm it) and load
    faster-whisper. Cold costs measured: model load up to 25.5s, first prompt-eval
    3.6-29s, whisper base.en load ~8.4s - all paid once at boot instead of on the
    user's first command."""
    try:
        from brain.rag_engine import answer_with_vault
        t0 = time.time()
        r = answer_with_vault("hello")
        print(f"[gateway] LLM preloaded in {time.time() - t0:.1f}s -> {r[:40]!r}")
        # second prefix: voice-mode system prompt (different prefix - cold eval of it
        # measured 18.9s under load; warm it here so no voice command ever pays it)
        t0 = time.time()
        r = answer_with_vault("hello", voice=True)
        print(f"[gateway] LLM voice prefix warmed in {time.time() - t0:.1f}s -> {r[:40]!r}")
    except Exception as e:
        print(f"[gateway] LLM preload failed: {e}")
    try:
        from brain import stt
        t0 = time.time()
        stt.warm()
        print(f"[gateway] STT preloaded in {time.time() - t0:.1f}s")
    except Exception as e:
        print(f"[gateway] STT preload failed: {e}")
    try:
        # under user load (Chrome etc at 80%+) Ollama generation starved at NORMAL
        # priority (4-6 tok/s). Boost BOTH the serve process AND its child
        # llama-server.exe (priority does not inherit across process creation) so
        # replies stay interactive; AboveNormal still yields to the foreground app.
        import subprocess
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-Process ollama, llama-server -ErrorAction SilentlyContinue | "
             "ForEach-Object { $_.PriorityClass = 'AboveNormal' }"],
            capture_output=True, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW)
        print("[gateway] ollama + llama-server priority set to AboveNormal")
    except Exception as e:
        print(f"[gateway] ollama priority step failed: {e}")


def wait_for_ollama(max_seconds=180):
    """Blocking variant (kept for scripts/tests)."""
    global ollama_ready
    ollama_ready = ollama_warmup(max_seconds)
    return ollama_ready


def _write_pidfile():
    try:
        with open(r"D:\dhoni-data\gateway.pid", "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass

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
    _write_pidfile()
    threading.Thread(target=ollama_warmup, daemon=True).start()
    threading.Thread(target=_orb_watch_loop, daemon=True).start()
    threading.Thread(target=_boot_ready_sequence, daemon=True).start()
    uvicorn.run(app, host="0.0.0.0", port=8000)
