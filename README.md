# DHONI — Local-Only Personal Assistant (JARVIS-style)

DHONI (**D**ynamic **H**uman-**O**riented **N**eural **I**ntelligence) is a private, 100% local, zero-cost personal assistant running on **EMPEROR-79** (Windows 11, i5-8365U, 8 GB RAM). No cloud APIs, no subscriptions, no telemetry — powered entirely by local Ollama (`qwen2.5:1.5b`) and SQLite.

> Status: **Fix 1 (LIVE) + Fix 2 (grounding) + visual polish + orb A–B + voice OUT (TTS) + voice IN (whisper STT, "DHONI, you there" wake + Ctrl+Alt+T talk switch, mic button, boot = orb only) + reply-speed pass (voice replies ~5–7 s) complete.** Next: Fix 3 (skills/actions), Fix 5 (HUD/SSE). Free-tier/local-only always — cloud needs Dhruv's explicit go-ahead.

---

## Quick Start (after restart you should not need any of this)

DHONI starts itself at boot: the **orb widget opens at logon**; the dashboard opens **on demand** (click the orb, say "DHONI, you there … open the chat", or run `dhoni.ps1 open`).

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

### Ways to talk to DHONI (voice)

| Way | How it works |
|---|---|
| **Wake phrase** | Say **"DHONI, you there"** → wait for **"Yes, sir."** → speak your command (e.g. "what time is it") |
| **Hotkey** | Press **Ctrl+Alt+T** anywhere → speak immediately, no catchphrase |
| **MIC button** | Dashboard → MIC → speak → STOP (push-to-talk; auto-sends, reply is spoken) |
| **Orb click** | Click the orb → opens the chat |

- Spoken replies arrive in **~5–7 s** from the end of your sentence (measured soak: STT 1.2–2.1 s + reply 2.2–3.8 s + pause/player ~1.5 s).
- **Quiet hours 00:00–07:00** mute all spoken replies (voice still transcribes); the orb mute button mutes too.
- Voice replies are kept to **one short sentence (≤15 words)** for speed; typed chats get full-length answers.
- TTS engine = **Piper lessac-medium** (speed). Switch back anytime: `D:\dhoni-data\config\tts.json` → `"engine": "kokoro"`.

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
| `DhoniGateway` | At startup | SYSTEM | Chat server; serves immediately, warms Ollama/STT/TTS in background threads |
| `DhoniWatchdog` | At startup (5-min loop) | SYSTEM | Checks gateway/Ollama/vault/orb; auto-restarts failures; writes heartbeat |
| `DhoniOrb` | At logon | You | PySide6 orb widget (always-on-top, state heartbeat: idle/thinking/speaking/…) |
| `DhoniSpeak` | At logon | You | Plays spoken replies in the user session (winsound; quiet/mute gates) |
| `DhoniListen` | At logon | You | Wake phrase "DHONI, you there" + **Ctrl+Alt+T** hotkey → transcribe → chat → speak |
| `DhoniDashboard` | On demand (orb click / voice / `dhoni.ps1 open`) | You | Opens dashboard full-screen in Chrome app mode (no logon auto-open since 2026-10-05) |

Logs: `D:\dhoni-data\logs\` — `gateway.log`, `watchdog.log`, `heartbeat.log`, `listen.log`, `speak.log`.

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
git push origin feature/dhoni-release                 # push work (PRs #1–#14 merged to main)
```

**Repo:** `github.com/Dhruv-79/dhoni-personal-assistant` (private) — default branch `main`, work branch `feature/dhoni-release` (kept in sync with main after each merge).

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
5. ✅ **Voice out (2026-10-05, PR #11)**: **Kokoro-82M TTS** (`brain/tts.py`, benchmark-chosen: first sentence 2.88s < 3s rule; Piper kept on disk as fallback) → wav cache → `DhoniSpeak` player task in the user session; sentence-by-sentence speech on every /chat + /screen reply, idle model unload, quiet hours 00:00–07:00, orb mute honored; **SCREEN audit passed** (capture on press only, 127.0.0.1 vision, `keep_alive: 0` proven, single overwritten screenshot)
6. ✅ **Voice IN (2026-10-05, PR #12)**: **faster-whisper** (`brain/stt.py`, model in `D:\dhoni-data\stt\models`; default later switched to **base.en** for speed — see item 8) + `POST /listen` (browser mic `audio/webm` or hotword daemon `audio/wav`) + dashboard **MIC** push-to-talk (dictate → auto-send, spoken reply) + **`DhoniListen` hotword daemon**: vosk streaming wake phrase **"DHONI, you there"** (model in `D:\dhoni-data\stt\vosk`) → "Yes, sir." ack → conversation window (2s pause / 9s deadline) → whisper transcribes → wake stripped → `/chat` → spoken reply. Boot = orb only (no dashboard at logon). *E2E proven live: wake `'tony you there'` → chat → 3.61s spoken answer played.*
7. ✅ **Talk switch + reply speed (2026-10-06, PRs #13–#14)**: **Ctrl+Alt+T** global hotkey starts a conversation without the wake phrase (Windows `RegisterHotKey`, no deps; `X-Source: manual` voice intents). **Voice reply latency 18–20 s → ~5–7 s** (`X-Source: voice`): faster-whisper **base.en** (2.6× faster, same accuracy on 3/3 bench clips), **Piper lessac-medium default TTS** (RTF ~0.2 ≈ 0.3–1 s/sentence vs Kokoro's 5–6 s — `config/tts.json {"engine": "kokoro"}` reverts), streaming LLM → per-sentence speech queue (sentence 1 speaks while the rest generates), `keep_alive 4h` + boot preload of LLM (both prompt prefixes) + whisper + Piper, Ollama/llama-server **AboveNormal** priority, voice-mode system brevity rule (≤15 words), voice history cut to last 2 turns. Measured soak: chat→first-wav **2.2–3.8 s median**, STT 1.2–2 s. *Also fixed: conversation-loop double audio-append (9 s window → 18 s clip).*
8. ⬜ **Fix 3 — Act**: intent router, skills (reminders/memory/files/apps/system/munder), 3-tier safety, Approve/Deny, STOP, `actions.jsonl`
9. ⬜ **Fix 5 — Feel alive**: SSE streaming, JARVIS HUD (orb/panels/HUD-Chat-Lite), proactive reminders + ntfy
10. ⬜ Later: phone app, mail/WhatsApp, laptop control, college portal, Money Print Turbo, hardening

**Free-tier rule (hard):** every component must run local/offline at zero cost (Ollama models, Kokoro/Piper ONNX, faster-whisper, on-device capture). If a needed feature has no free option — **ask Dhruv before using anything paid/cloud**.

**Part D — cloud assist (daily-work bridge): PARKED.** Do not build until Dhruv types the exact phrase **"enable cloud assist"**. (Supersedes the old Gemini-bridge plan; if ever enabled it stays opt-in, `gemini.enabled` default off, key never committed.)

---

## Next Session — Start Here

Updated 2026-10-06 (repo at PR #14). Speed pass is **done**; open items:

1. **Fix 3 — Act** (intent router + skills + 3-tier safety + Approve/Deny + `actions.jsonl`) per roadmap — the big remaining piece.
2. **Live-test reply speed**: say "DHONI, you there" (or Ctrl+Alt+T) → short question → must hear the reply in ~5–7 s. If slow, check `logs/gateway.log` `[rag] prompt_eval/gen` lines + whether Chrome load is at 80%+.
3. **Voice change (user-requested, next session)**: Piper lessac-medium is now the *speed* default — pick a voice: another Piper voice, back to Kokoro (`config/tts.json {"engine": "kokoro"}`), or a new Kokoro voice.
4. **Verify live voice-open**: say "DHONI, you there" … "open the chat" → dashboard must open (intent path API-tested only).
5. **Manual check:** orb 1 Hz heartbeat while the screen is locked (lock once, confirm `orb_hb.txt` keeps updating).
6. **Mic tuning if needed**: wake sensitivity (`WAKE_RE` in `listen_daemon.py`), silence thresholds, mic device order (currently 9 → 1 → default).
7. **Part D stays parked** until the exact phrase "enable cloud assist".
