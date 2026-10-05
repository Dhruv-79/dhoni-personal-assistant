# DHONI — Local-Only Personal Assistant (JARVIS-style)

DHONI (**D**ynamic **H**uman-**O**riented **N**eural **I**ntelligence) is a private, 100% local, zero-cost personal assistant running on **EMPEROR-79** (Windows 11, i5-8365U, 8 GB RAM). No cloud APIs, no subscriptions, no telemetry — powered entirely by local Ollama (`qwen2.5:1.5b`) and SQLite.

> Status: **Fix 1 (LIVE) + Fix 2 (grounding) + visual polish + orb A–B + voice OUT (Kokoro TTS) + voice IN (whisper STT, "DHONI, you there" wake, mic button, boot = orb only) complete.** Next: Fix 3 (skills/actions), Fix 5 (HUD/SSE). Free-tier/local-only always — cloud needs Dhruv's explicit go-ahead.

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
| `http://localhost:8000/dashboard/` | Black/gold HUD chat UI (windowed 1240×760 at logon; orb watermark, SCREEN + NEW CHAT actions) |
| `http://localhost:8000/status` | JSON health: gateway, Ollama, scheduler, vault, heartbeat |
| `http://localhost:8000/skills` | Skill registry (id, triggers, handler, safety tier) |
| `http://localhost:8000/docs` | FastAPI interactive API docs |
| `POST /screen` | Screen vision: describe the current screen via `qwen2.5vl:3b` (client image or `DhoniCapture` task shot) |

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
| `DhoniGateway` | At startup | SYSTEM | Chat server; serves immediately, warms Ollama in a background thread |
| `DhoniWatchdog` | At startup (5-min loop) | SYSTEM | Checks gateway/Ollama/vault; auto-restarts failures; writes heartbeat |
| `DhoniDashboard` | On demand (orb click / voice / `dhoni.ps1 open`) | You | Opens dashboard full-screen in Chrome app mode (no logon auto-open since 2026-10-05) |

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
python -m pytest tests/ -q                            # 17 unit tests
python tests/selftest.py                              # 15-question acceptance (live gateway) — currently 15/15
python tests/selftest.py --direct --model qwen2.5:3b  # model benchmark mode
python brain\cli.py                                   # terminal chat
git push origin feature/dhoni-release                 # push work (PRs #1–#4 merged to master)
```

**Repo:** `github.com/Dhruv-79/dhoni-personal-assistant` (private) — default branch `master` (= main), work branch `feature/dhoni-release`.

### Restore on a fresh machine
```powershell
git clone https://github.com/Dhruv-79/dhoni-personal-assistant.git D:\DHONI
# Reinstall Ollama, pull the model, recreate D:\dhoni-data\vault + logs,
# set User env OLLAMA_MODELS=D:\ollama\models, then:
powershell -ExecutionPolicy Bypass -File D:\DHONI\setup.ps1 install   # (run as Admin)
```

---

## Known Quirks (fixed, documented for future reference)

- **`cmd /c` quote-stripping mangles task commands** → scheduled tasks run Python directly, logging is done inside the scripts.
- **`localhost` costs ~2 s on this machine (IPv6)** → all internal calls use `127.0.0.1` (`/status`: 6.2 s → 0.21 s).
- **SYSTEM's `LOCALAPPDATA` is `systemprofile`** → Ollama exe resolved from an explicit candidate list (`watchdog.find_ollama_exe`), never from SYSTEM's env.
- **Chrome served a stale dashboard (HTTP 304)** → dashboard responses now send `Cache-Control: no-store`; logon task URL carries `?v=3`.
- **Gateway no longer blocks on Ollama at boot** → it serves HTTP immediately and warms up in a background thread; `/chat` replies "warming up" until Ollama answers; a pidfile stops the watchdog double-starting it.
- **`OLLAMA_MODELS` must match where the model blobs actually live** → all data moved to `D:\ollama\models`; a reboot with a mismatched env once yielded `models:[]` and "model not found".
- ~~Small models (1.5B) can invent facts~~ → **fixed in Fix 2**: `identity.yaml` + live clock in every prompt, temperature 0.2, honest "I don't know" rules, deterministic vault citations, self-test enforcement.
- **Small models drop `[file]` citation tags ~50% of the time** → `answer_with_vault` appends the source file server-side (never trust formatting to a 1.5B).
- **FTS5 phrase-match never hit natural questions** → `search_vault` now strips stopwords and ORs key terms.
- **Prompts that mention "empty context" made 1.5B hallucinate an empty context** → vault rules live in the system prompt, trigger words avoided.

---

## Roadmap (per FINAL PROMPT)

1. ✅ **Fix 1 — LIVE**: boot tasks, watchdog, status command, Ollama wait
2. ✅ **Fix 2 — Grounding**: `identity.yaml`, skill registry (`/skills`), vault-citation answers, temperature 0.2, history 6 turns + rolling summary, model benchmark, **15/15 self-test passing**
   - Benchmark (same 15 questions, direct): **1.5B → 15/15 in 54.4s (3.6s avg)** · 3B → 15/15 in 120.9s (8.1s avg) → **1.5B stays default** (2.2× faster, 1.5 GB less RAM); 3B available via `DHONI_MODEL` env
3. ✅ **Visual pass (2026-10-03, PR #8)**: black/gold HUD dashboard, orb watermark, always-on-top orb widget (top-left, `orb.ico`), screen vision `POST /screen` (qwen2.5vl:3b), 5 boot tasks
4. ✅ **Orb A–B (2026-10-05, PRs #10–#11)**: vector crystal orb art (`orb.svg` + renders), PySide6 `gateway/orb_window.py` with heartbeat states (idle/thinking/speaking/alert/capturing), dashboard state centerpiece, pythonw auto-restart task + gateway relaunch watchdog (kill→back ~8–14s), quit-flag, screen clamp
5. ✅ **Voice out (2026-10-05, PR #11)**: **Kokoro-82M TTS** (`brain/tts.py`, benchmark-chosen: first sentence 2.88s < 3s rule; Piper kept on disk as fallback) → wav cache → `DhoniSpeak` player task in the user session; sentence-by-sentence speech on every /chat + /screen reply, idle model unload 60s, quiet hours 00:00–07:00, orb mute honored; **SCREEN audit passed** (capture on press only, 127.0.0.1 vision, `keep_alive: 0` proven, single overwritten screenshot)
6. ⬜ **Fix 3 — Act**: intent router, skills (reminders/memory/files/apps/system/munder), 3-tier safety, Approve/Deny, STOP, `actions.jsonl`
7. ✅ **Voice IN (2026-10-05, PR #12)**: **faster-whisper small/int8** (`brain/stt.py`, model in `D:\dhoni-data\stt\models`, idle-unload 120s) + `POST /listen` (browser mic `audio/webm` or hotword daemon `audio/wav`) + dashboard **MIC** push-to-talk (dictate → auto-send, spoken reply) + **`DhoniListen` hotword daemon**: vosk streaming wake phrase **"DHONI, you there"** (model in `D:\dhoni-data\stt\vosk`) → "Yes, sir." ack → conversation window (2s pause / 9s deadline) → whisper transcribes → wake stripped → `/chat` → spoken reply. Boot = orb only (no dashboard at logon). *E2E proven live: wake `'tony you there'` → chat → 3.61s spoken answer played.*
8. ⬜ **Fix 3 — Act**: intent router, skills (reminders/memory/files/apps/system/munder), 3-tier safety, Approve/Deny, STOP, `actions.jsonl`
9. ⬜ **Fix 5 — Feel alive**: SSE streaming, JARVIS HUD (orb/panels/HUD-Chat-Lite), proactive reminders + ntfy
10. ⬜ Later: phone app, mail/WhatsApp, laptop control, college portal, Money Print Turbo, hardening

**Free-tier rule (hard):** every component must run local/offline at zero cost (Ollama models, Kokoro/Piper ONNX, faster-whisper, on-device capture). If a needed feature has no free option — **ask Dhruv before using anything paid/cloud**.

**Part D — cloud assist (daily-work bridge): PARKED.** Do not build until Dhruv types the exact phrase **"enable cloud assist"**. (Supersedes the old Gemini-bridge plan; if ever enabled it stays opt-in, `gemini.enabled` default off, key never committed.)

---

## Next Session — Start Here

Updated 2026-10-05 (repo at PR #12). Voice IN is **done**; open items:

1. **Fix 3 — Act** (intent router + skills + 3-tier safety + Approve/Deny + `actions.jsonl`) per roadmap — the big remaining piece.
2. **Verify live voice-open**: say "DHONI, you there" … "open the chat" → dashboard must open (the intent path was tested via direct API only).
3. **Manual check:** orb 1 Hz heartbeat while the screen is locked (lock once, confirm `orb_hb.txt` keeps updating).
4. **Mic tuning if needed**: wake sensitivity (`WAKE_RE` in `listen_daemon.py`), silence thresholds, mic device order (currently 9 → 1 → default).
5. **Part D stays parked** until the exact phrase "enable cloud assist".
