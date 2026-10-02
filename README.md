# DHONI — Local-Only Personal Assistant (JARVIS-style)

DHONI (**D**ynamic **H**uman-**O**riented **N**eural **I**ntelligence) is a private, 100% local, zero-cost personal assistant running on **EMPEROR-79** (Windows 11, i5-8365U, 8 GB RAM). No cloud APIs, no subscriptions, no telemetry — powered entirely by local Ollama (`qwen2.5:1.5b`) and SQLite.

> Status: **Fix 1 (LIVE) complete.** Fixes 2–5 (grounding, skills/actions, voice, HUD) in progress.

---

## Quick Start (after restart you should not need any of this)

DHONI starts itself at boot. The dashboard should open automatically at logon.

```powershell
# Check everything
powershell -ExecutionPolicy Bypass -File D:\DHONI\dhoni.ps1 status

# Manual install / start / stop of the boot tasks (run PowerShell as Admin for install)
powershell -ExecutionPolicy Bypass -File D:\DHONI\setup.ps1 install
powershell -ExecutionPolicy Bypass -File D:\DHONI\setup.ps1 start
powershell -ExecutionPolicy Bypass -File D:\DHONI\setup.ps1 stop
powershell -ExecutionPolicy Bypass -File D:\DHONI\setup.ps1 uninstall
```

| URL | What it is |
|---|---|
| `http://localhost:8000/dashboard/` | Web chat UI (opens full-screen at logon) |
| `http://localhost:8000/status` | JSON health: gateway, Ollama, scheduler, vault, heartbeat |
| `http://localhost:8000/docs` | FastAPI interactive API docs |

---

## How It Works

```
Browser dashboard → FastAPI gateway (:8000) → RAG engine
                        │                       │
                        │                       ├─ SQLite FTS5 search of D:\dhoni-data\vault (local .md notes)
                        │                       └─ Ollama chat API (127.0.0.1:11434, qwen2.5:1.5b)
                        └─ /status, /memory/*, /tool/run, /tasks/*
```

### Boot & self-healing (Task Scheduler, free, no extra software)
| Task | Trigger | Runs as | Purpose |
|---|---|---|---|
| `DhoniGateway` | At startup | SYSTEM | Chat server; **blocks until Ollama answers** before serving |
| `DhoniWatchdog` | At startup (5-min loop) | SYSTEM | Checks gateway/Ollama/vault; auto-restarts failures; writes heartbeat |
| `DhoniDashboard` | At logon | You | Opens dashboard full-screen in Chrome app mode |

Logs: `D:\dhoni-data\logs\` — `gateway.log`, `watchdog.log`, `heartbeat.log`.

### Directories
| Path | Contents |
|---|---|
| `D:\DHONI` | Source code (this repo) |
| `D:\dhoni-data\vault` | Your markdown notes (drop `.md` files here — they are searchable in chat) |
| `D:\dhoni-data\logs` | Service logs + heartbeat |
| `D:\ollama\models` | Ollama models (`OLLAMA_MODELS` set for SYSTEM tasks) |

---

## Development

```powershell
cd D:\DHONI
python -m unittest discover -s tests -p "test_*.py"   # 16 tests
python brain\cli.py                                    # terminal chat
git push origin feature/dhoni-release                  # push work (PR #1)
```

**Repo:** `github.com/Dhruv-79/dhoni-personal-assistant` (private) — default branch `master`, work branch `feature/dhoni-release`.

---

## Known Quirks (fixed, documented for future reference)

- **`cmd /c` quote-stripping mangles task commands** → scheduled tasks run Python directly, logging is done inside the scripts.
- **`localhost` costs ~2 s on this machine (IPv6)** → all internal calls use `127.0.0.1` (`/status`: 6.2 s → 0.21 s).
- **SYSTEM's `LOCALAPPDATA` is `systemprofile`** → Ollama exe resolved from an explicit candidate list (`watchdog.find_ollama_exe`), never from SYSTEM's env.
- **Chrome served a stale dashboard (HTTP 304)** → dashboard responses now send `Cache-Control: no-store`; logon task URL carries `?v=3`.
- **Gateway no longer blocks on Ollama at boot** → it serves HTTP immediately and warms up in a background thread; `/chat` replies "warming up" until Ollama answers; a pidfile stops the watchdog double-starting it.
- **`OLLAMA_MODELS` must match where the model blobs actually live** → all data moved to `D:\ollama\models`; a reboot with a mismatched env once yielded `models:[]` and "model not found".
- Small models (1.5B) can invent facts → Fix 2 adds `identity.yaml` grounding, a skill registry, and "I don't know" behavior (in progress).

---

## Roadmap (per FINAL PROMPT)

1. ✅ **Fix 1 — LIVE**: boot tasks, watchdog, status command, Ollama wait
2. 🔜 **Fix 2 — Grounding**: `identity.yaml`, skill registry, vault-citation answers, temperature 0.2, history 6 + summary, model benchmark (1.5B vs 3B), 15-question self-test
3. ⬜ **Fix 3 — Act**: intent router, skills (reminders/memory/files/apps/system/munder), 3-tier safety, Approve/Deny, STOP, `actions.jsonl`
4. ⬜ **Fix 4 — Voice**: Piper TTS out, faster-whisper in, mic button + hotkey, quiet hours, spoken greeting
5. ⬜ **Fix 5 — Feel alive**: SSE streaming, JARVIS HUD (orb/panels/HUD-Chat-Lite), proactive reminders + ntfy
6. ⬜ Later: phone app, mail/WhatsApp, laptop control, college portal, Money Print Turbo, hardening
