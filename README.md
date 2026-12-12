# DHONI — Local-Only Personal Assistant (JARVIS-style)

DHONI (**D**ynamic **H**uman-**O**riented **N**eural **I**ntelligence) is a private, 100% local, zero-cost personal assistant running on **EMPEROR-79** (Windows 11, i5-8365U, 8 GB RAM). No cloud APIs, no subscriptions, no telemetry — powered entirely by local Ollama (`qwen2.5:1.5b`) and SQLite.

> Status: **Fix 1 (LIVE) + Fix 2 (grounding) + visual polish + orb A–B + voice OUT (TTS) + voice IN (whisper STT, Ctrl+Alt+T talk switch + mic button, reply-speed pass + muscular AI-trained voice (RVC clone, ONNX-fast, auto mode with Piper fallback) + boot-ready (gateway pre-warms voice at startup and speaks "Ready boss, lets get going") + orb idle-static + mic stream watchdog complete + Fix 3 A1/A2 actions (open sites/apps, folder + file ops behind a spoken confirm) + **B1 live info (free cited web search — weather/news live-tested 2026-10-19 — plus read-only inbox check, Gmail vault creds pending user setup)** + **B2 digest + sticky notes (PR #29 merged 2026-10-21 — silent 9:30 digest, hourly trickle, Ctrl+Alt+N / voice toggle)** + **editable/resizable sticky notes + Ollama `serve` CLI watchdog fix (PR #30 merged 2026-10-23)** + **unified sticky board (2026-12-10 — Tasks pane + Personal/Professional, chat→tasks, promote-to-work, 48h mail expiry)**.** **MAHI wake word OFF 2026-12-10** (flag file; Ctrl+Alt+T + MIC + typed chat still work — DhoniListen runs hotkey-only)**. Next: Fix 5 (HUD/SSE). Free-tier/local-only always — cloud needs Dhruv's explicit go-ahead.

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
| ~~Wake word "MAHI"~~ | **CLOSED 2026-12-10** — wake word disabled via `D:\dhoni-data\config\wake_disabled` (delete that file + restart `DhoniListen` to re-enable). **Talking still works:** Ctrl+Alt+T + dashboard MIC + typed chat |
| **Hotkey** | Press **Ctrl+Alt+T** anywhere → speak immediately, no catchphrase. Press **Ctrl+Alt+N** anywhere → show/hide the sticky board (Tasks + Personal/Professional) |
| **MIC button** | Dashboard → MIC → speak → STOP (push-to-talk; auto-sends, reply is spoken) |
| **Orb click** | Click the orb → opens the chat |

- The orb is **static when idle** and only visibly heartbeats while DHONI is working (listening/thinking/speaking).
- Spoken replies arrive in **~7 s** with the muscular AI-trained voice (Piper fallback is faster if enabled).
- **Quiet hours 00:00–07:00** mute all spoken replies (voice still transcribes); the orb mute button mutes too.
- Voice replies are kept to **one short sentence (≤15 words)** for speed; typed chats get full-length answers.
- Default voice = **muscular AI-trained voice** (deep RVC clone, ~7 s/sentence on CPU via ONNX; plain Piper is used automatically as fallback if the voice model is unavailable). Manual overrides: say **"DHONI voice"** or **"normal voice"**, or set `"engine": "auto" | "rvc" | "piper"` in `D:\dhoni-data\config\tts.json`.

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
| `DhoniOrb` | At logon | You | PySide6 orb widget (always-on-top; **static when idle**, visible heartbeat while listening/thinking/speaking/alert/capturing) |
| `DhoniSpeak` | At logon | You | Plays spoken replies in the user session (winsound; quiet/mute gates) |
| `DhoniListen` | At logon | You | Talk daemon: **Ctrl+Alt+T** hotkey → transcribe → chat → speak; mic stream watchdog. **MAHI wake word OFF** since 2026-12-10 (flag file `D:\dhoni-data\config\wake_disabled`; delete + restart to re-enable). Dashboard MIC + typed chat unaffected |
| `DhoniDashboard` | On demand (orb click / voice / `dhoni.ps1 open`) | You | Opens dashboard full-screen in Chrome app mode (no logon auto-open since 2026-10-05) |
| `DhoniSticky` | At logon | You | **Unified sticky board** (hidden by default; **Ctrl+Alt+N** or voice "open work" / "show my tasks" toggles it; typeable + resizable) |
| `DhoniDigest` | Daily 09:30 (+ boot catch-up via `DhoniCatchup`) | SYSTEM | Silent morning digest → `D:\dhoni-data\digests\` + notes (idempotent `.done` marker) |
| `DhoniTrickle` | Hourly (00:05 + every hour) | SYSTEM | New non-promo mail → notes, deduped, silent |

Logs: `D:\dhoni-data\logs\` — `gateway.log`, `watchdog.log`, `heartbeat.log`, `listen.log`, `speak.log`, `sticky.log`, `digest.log`, `ollama_serve.log`.

### Directories
| Path | Contents |
|---|---|
| `D:\DHONI` | Source code (this repo) |
| `D:\dhoni-data\vault` | Your markdown notes (drop `.md` files here — they are searchable in chat) |
| `D:\dhoni-data\logs` | Service logs + heartbeat |
| `D:\ollama\models` | Ollama models (`OLLAMA_MODELS` set for SYSTEM tasks) |

---

## Muscular AI-trained voice (RVC)

DHONI's default speaking voice is a **muscular AI-trained voice** — an RVC v2 clone trained on cleaned interview audio (training tooling lives in `rvc/`): Kaggle free-T4 offline kernel (~1-3 h, free tier) -> `dhoni_infer.pth` in `D:\dhoni-data\tts\rvc\weights\`. Local CPU training is not viable (~21 s/iter). Live path: Piper synth -> RVC convert through ONNX Runtime (~7 s/sentence on EMPEROR-79; export + patches documented in `rvc/README.md`), with automatic fallback to plain Piper if the model fails to load or convert. At boot the gateway pre-warms the engine and announces **"Ready boss, lets get going"** when the voice is live. Manual toggle: say **"DHONI voice"** / **"normal voice"**.

## Live web search + inbox check (B1, 2026-10-19)

**Live search — works now, free, no API keys.** Questions that need current facts ("weather in Delhi right now", "latest news headlines", scores/prices) are detected by `is_live_query` (`brain/web_search.py`) and served from keyless sources before the local model writes the answer:

| Kind | Source | Notes |
|---|---|---|
| Weather | **Open-Meteo** (geocoding + forecast JSON) | live-tested: real temperature/wind/clear-sky with `[1]` cite |
| News / scores | **Google News RSS** | top headlines fed as snippets |
| Other live facts | **Bing HTML** (best-effort) | most HTML engines bot-block this machine: DDG html/lite + API → 202 anomaly pages, Brave 429, Ecosia 403, Startpage unparseable |

Snippets are injected into the **user** prompt (the cached system prefix stays untouched), the model cites them as `[1]`, and the reply gets a `Sources:` block (dashboard text only — never spoken, never stored in history). Clock, identity and static-knowledge questions **never touch the network** — gate is `is_live_query`.

**Inbox check — code ready, needs your Gmail app passwords (one-time).** "Check my mail" / "read my inbox" → `brain/mail_check.py` pulls recent mail over IMAP (read-only), filters promos and list-unsubscribes, and the local model writes a short briefing. Credentials live encrypted in `D:\dhoni-data\vault` (Fernet) — never in the repo, logs, or chat. One-time setup **from your own terminal** (each account needs 2-Step Verification + a Google App Password, and IMAP enabled under Gmail Settings → Forwarding and POP/IMAP):

```powershell
cd D:\DHONI
python brain\vault_manager.py mail_personal_user         <you@gmail.com>
python brain\vault_manager.py mail_personal_app_password <16-char app password>
python brain\vault_manager.py mail_work_user             <you@work.com>
python brain\vault_manager.py mail_work_app_password     <16-char app password>
```

Until the keys exist DHONI honestly answers that the inbox is not configured (live-verified). `open gmail` still just opens the browser — only `check/read my mail` goes through IMAP.

## Daily digest + sticky notes (B2, 2026-10-21)

**Silent by design (user decision):** the morning digest never speaks — it writes files and updates the notes; your morning stays quiet.

| Piece | What it does |
|---|---|
| **9:30 AM digest** (`DhoniDigest` task → `gateway/run_digest.py` → `brain/digest.py`) | Pulls both accounts (last 2 days), filters promos, writes `D:\dhoni-data\digests\YYYY-MM-DD.md` (briefing + per-account lists), pins **Important today** at the top of each note, appends all new mail to the notes. Idempotent (`.done` marker) |
| **Boot catch-up** (`DhoniCatchup` task) | If the PC was off/asleep at 9:30, the next boot runs the missed digest (also auto-catches-up via `StartWhenAvailable` on wake) |
| **Hourly trickle** (`DhoniTrickle` task) | New non-promo mail from the last 24h appended to the notes, deduped, silent |
| **Sticky board** (`DhoniSticky` task → `gateway/sticky_window.py`) | **One always-on-top black/gold window** with three panes: **TASKS TO BE DONE** on top (editable, autosaves to `D:\dhoni-data\notes\tasks.md`), **Personal** \| **Professional** mail notes below. **Hidden by default** — **Ctrl+Alt+N** or voice/text **"open work" / "show my tasks" / "show me notes"** toggles it. **Type into any pane** (auto-saves after 1s; focus-guarded), **drag by the title bar**, **resize from the corner grip**; size + position remembered under the `board` key in `D:\dhoni-data\config\sticky.json`. **Double-click a mail line** (or say **"this is important"**) to promote it into Tasks. **Untreated `## New mail` lines older than 48h are purged** on open and every refresh |

**Chat → Tasks (2026-12-10):** say/type **"remind me to call mom"**, **"add task buy milk"**, **"todo: file taxes"**, or **"don't forget to water plants"** → the task lands in `tasks.md` (spoken ack: "Task added, boss."; duplicates answered "already on the list"). **"this is important" / "move it to work"** promotes the current mail line (last-focused pane) into Tasks.

Mapping is **by account** (user decision): personal → `D:\dhoni-data\notes\personal.md`, work → `D:\dhoni-data\notes\professional.md` (plain markdown — open them any time). Config knob: `D:\dhoni-data\config\digest.json` (`digest_hour`/`digest_minute`, default 9:30). Log: `D:\dhoni-data\logs\digest.log`. All of it stays silent + free-tier; it starts working the moment the B1 vault keys exist.

**One-time setup:** run `install_tasks.ps1` **elevated** once (right-click → Run with PowerShell, accept the UAC prompt) to register the four scheduled tasks (`DhoniSticky`, `DhoniDigest`, `DhoniCatchup`, `DhoniTrickle`) and start the sticky notes; verify with `schtasks /query | findstr Dhoni`. Logs land in `D:\dhoni-data\logs\` (`sticky.log`, `digest.log`). **Done on EMPEROR-79 (2026-10-23): all 12 `Dhoni*` tasks registered and verified running/ready.**

## Ollama reliability (2026-10-23)

The Ollama **Windows GUI app** (Wails) broke after the 0.40.7→0.40.9 auto-update (`Failed to start: Unable to init instance: Unspecified error`) — Ollama went dead, MAHI replies stalled to 29.9s/timeouts, and Windows popped recurring `cmd.exe`/`taskkill.exe` **0xc0000142** dialogs during the app's restart churn (confirmed: `sfc /scannow` reported **no integrity violations** — the popups were Ollama's broken restart path, not system-file corruption).

**Fix (shipped in PR #30):** DHONI never depends on the GUI app. `scheduler/watchdog.py` launches **`ollama.exe serve`** (plain CLI, no mutex/UI) directly; the startup shortcut (`Startup\Ollama.lnk`) was retargeted the same way; `OLLAMA_MODELS` is set as a user env var (`setx OLLAMA_MODELS D:\ollama\models`). Live result: models up, **~0.9s warm roundtrip** (was dead / 30s).

## Development

```powershell
cd D:\DHONI
python -m pytest tests/ -q                            # 116 unit tests (board + B1+B2)
python tests/selftest.py                              # 15-question acceptance (live gateway) — currently 15/15
python tests/selftest.py --direct --model qwen2.5:3b  # model benchmark mode
python brain\cli.py                                   # terminal chat
git checkout -b feature/<name>                        # branch per feature, push + open a PR
```

**Repo:** `github.com/Dhruv-79/dhoni-personal-assistant` (private) — default branch `main`; feature branches are merged via PR and deleted (PRs #1–#30 merged so far; board work landed directly on `main` @ `37465fd`).

### Restore on a fresh machine
```powershell
git clone https://github.com/Dhruv-79/dhoni-personal-assistant.git D:\DHONI
# Reinstall Ollama, pull the model, recreate D:\dhoni-data\vault + logs,
# set User env OLLAMA_MODELS=D:\ollama\models, then:
powershell -ExecutionPolicy Bypass -File D:\DHONI\setup.ps1 install   # (run as Admin)
```

---

## Known Quirks (fixed, documented for future reference)

- **Ollama Windows GUI app can brick after auto-update** ("Unable to init instance") → always run `ollama.exe serve` CLI (watchdog + Startup lnk already do); GUI app is optional.
- **PowerShell 5.1 has no `New-ScheduledTaskRepetition` and no settable `trigger.Repetition`** → use `New-ScheduledTaskTrigger -Once -At "HH:mm" -RepetitionInterval (New-TimeSpan -Hours 1)` for hourly tasks.
- **PySide6 has no `EventFilter` class** → event filters subclass `QObject` and compare `QEvent.Type.*` (importable from `PySide6.QtCore`).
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
7. ✅ **Talk switch + reply speed (2026-10-06, PRs #13–#14)**: **Ctrl+Alt+T** global hotkey starts a conversation without the wake phrase (Windows `RegisterHotKey`, no deps; `X-Source: manual` voice intents). **Voice reply latency 18–20 s → ~5–7 s** (`X-Source: voice`): faster-whisper **base.en** (2.6× faster, same accuracy on 3/3 bench clips), streaming LLM → per-sentence speech queue (sentence 1 speaks while the rest generates), `keep_alive 4h` + boot preload of LLM (both prompt prefixes) + whisper, Ollama/llama-server **AboveNormal** priority, voice-mode system brevity rule (≤15 words), voice history cut to last 2 turns. *Also fixed: conversation-loop double audio-append (9 s window → 18 s clip).*
8. ✅ **Muscular voice + boot-ready (2026-10-14, PRs #15–#19)**: **muscular AI-trained voice** (RVC v2 clone trained free on Kaggle T4, tooling in `rvc/`, model in `D:\dhoni-data\tts\rvc\weights\`) as the default speaking voice via ONNX Runtime (~7 s/sentence on CPU; export + required RVC patches in `rvc/README.md`); `engine: "auto"` picks it automatically with Piper fallback (load or convert failure never yields silence); **boot-ready sequence** — gateway (SYSTEM, boot trigger) pre-warms the voice at startup and speaks **"Ready boss, lets get going"** when live (`ready_on_start`/`ready_phrase` in `config/tts.json`); engine stays resident (idle-unload 24 h); hard rule — DHONI never uses the user's name ("boss" or neutral). Voice verdict: **final**.
9. ☑ **Orb idle + MAHI wake (2026-10-16, PRs #20–#23; wake OFF 2026-12-10, hotkey kept)**: orb **static when idle** (visible heartbeat only while listening/thinking/speaking — user spec); single wake word **"MAHI"** (user spec; all other phrases retired): **Hindi vosk model** (`vosk-model-small-hi-0.22`) + English model with fusion matching (EN "my/mahi" + HI fragment within 6 s) + direct manglings ("mahi", "my he"); ack **"Yes boss! Let's get to work."** spoken via gateway **`POST /speak`** (warm engine). **PR #23 (2026-10-16)**: ack now fires **immediately on wake** (the pause-gate could be skipped by a partial-ASR false command); ack echo stripped unconditionally from transcripts; **mic stream watchdog** (sounddevice can die silently -> no chunks -> BOTH wake and hotkey go deaf; auto-reopen after 5 s) = root cause of all earlier intermittency. *Live-proven by user: wake -> ack -> task -> spoken answer.* **2026-12-10: user closed the MAHI wake word only** — `DhoniListen` now runs **hotkey-only** (flag `D:\dhoni-data\config\wake_disabled`); Ctrl+Alt+T + dashboard MIC remain the talk paths.
10. ☑ **Fix 3 — Act (A1 LIVE 2026-10-18, PR #24)**: intent router (`brain/actions.py` — regex fast-path + local-LLM fallback), allowlisted executor (`brain/tool_executor.execute_action`, no shell injection), user-session runner via new `DhoniAction` schtask (SYSTEM gateway -> visible UI), `actions.jsonl` audit. Skills live: **browser.open** (Google/YouTube/Gmail via Chrome profile), **app.open** (allowlist), **files.create_folder** (Desktop). **A2 LIVE 2026-10-18 (PR #25)**: rename/move/copy/delete under Desktop/Documents/Downloads (bare-name resolution, no overwrite, path-escape guard), delete = recoverable DHONI trash (`D:\dhoni-data\trash`) behind a spoken yes/no ask (60s TTL, "no"/"stop" cancels). Remaining: mail/reminder skills
11. ☑ **Part B1 — live info (2026-10-19, PR #28)**: **free live web search** (`brain/web_search.py` — keyless sources: Open-Meteo weather (geocode + current conditions), Google News RSS headlines/scores, Bing HTML best-effort fallback; `is_live_query` gating keeps clock/identity/static-knowledge questions on the local path; snippets injected into the local model's prompt with `[1]` cites + a `Sources:` block, spoken reply untouched) + **on-demand inbox check** (`brain/mail_check.py` — read-only IMAP over SSL, promo/list-unsubscribe filter, promo-suppressed local LLM briefing, `check my mail` routed in `/chat` before the LLM; creds in the Fernet vault, honest "not configured" answer until the user stores the Gmail app passwords)
12. ☑ **Part B2 — digest + sticky notes (2026-10-21, PR #29)**: **silent 9:30 AM digest** (`brain/digest.py` — pulls both Gmail accounts, filters promos, writes `D:\dhoni-data\digests\YYYY-MM-DD.md`, pins **Important today** on each note; idempotent via `.done` marker; **never speaks** by user decision) + **boot catch-up** (`DhoniCatchup` runs a missed digest at next boot) + **hourly trickle** (`DhoniTrickle` — new non-promo mail appended to notes, deduped) + **sticky notes** (`gateway/sticky_window.py` — two PySide6 always-on-top black/gold windows fed by account: personal Gmail → **Personal**, work Gmail → **Professional**; **hidden by default**, toggled by **Ctrl+Alt+N** (RegisterHotKey, same pattern as the talk switch) or voice/text **"show me notes" / "hide notes"** (gateway writes `sticky_cmd.flag`, daemon polls 2s); drag to move, 30s mtime refresh, positions in `sticky.json`). Scheduled via `install_tasks.ps1` (DhoniSticky / DhoniDigest / DhoniCatchup / DhoniTrickle). Real mail flows in once the B1 vault keys exist.
12b. ☑ **B2 polish — editable notes + Ollama CLI (2026-10-23, PR #30)**: sticky notes are now **typeable** (QTextEdit, 1s-debounced autosave to the account `.md`, focus-guarded against refresh clobbering), **draggable by the title bar**, and **resizable** (QSizeGrip, min 220×160, default 320×260, size remembered in `sticky.json`); `scheduler/watchdog.py` and the logon `Ollama.lnk` now launch **`ollama.exe serve`** directly (no GUI app dependency) after the 0.40.9 auto-update bricked the Wails app; `install_tasks.ps1` DhoniTrickle trigger fixed to `-Once -RepetitionInterval` (PS 5.1-safe). All 12 `Dhoni*` schtasks registered on EMPEROR-79 (2026-10-23).
12c. ☑ **Unified sticky board (2026-12-10, `main` @ `37465fd`)**: single three-pane board — **Tasks** (editable, `tasks.md`) on top, **Personal \| Professional** mail below; **double-click** or voice **"this is important"** promotes a mail line to Tasks; chat phrases **"remind me to …" / "add task …" / "todo: …"** write Tasks; **48h purge** of untreated `## New mail`; board geometry under `board` in `sticky.json`. Intent router: `notes.add_task` / `notes.important` / show-phrases for "open work" + "show my tasks" (before file ops). Gates: **pytest 116 + selftest 15/15**. **MAHI wake closed same day** (`DhoniListen` stopped by user order).
12d. ☑ **Obsidian memory bridge (2026-12-12, `main` @ `48e7575`)**: shared vault `D:\Obsidian\DhoniVault` with **raw/** (append-only facts), **wiki/** (`Profile.md` distilled by local LLM), **output/** (reserved). Chat phrases: **"remember that …"** → `raw/facts.md`; **"what do you know about me"** → wiki summary; **"update your profile"** → one LLM pass rebuilds `wiki/Profile.md`. `brain/profile_memory.py` injects the wiki into the chat **system prompt** (`answer_with_vault`) so every reply knows Dhruv's context. Open the folder in Obsidian as a vault to browse/edit. Gates: **pytest 127 + selftest 15/15** (needs gateway restart to go live).
13. ⬜ **Fix 5 — Feel alive**: SSE streaming, JARVIS HUD (orb/panels/HUD-Chat-Lite), proactive reminders + ntfy
14. ⬜ Later: phone app, mail/WhatsApp, laptop control, college portal, Money Print Turbo, hardening

**Free-tier rule (hard):** every component must run local/offline at zero cost (Ollama models, Kokoro/Piper ONNX, faster-whisper, on-device capture). If a needed feature has no free option — **ask Dhruv before using anything paid/cloud**.

**Part D — cloud assist (daily-work bridge): PARKED.** Do not build until Dhruv types the exact phrase **"enable cloud assist"**. (Supersedes the old Gemini-bridge plan; if ever enabled it stays opt-in, `gemini.enabled` default off, key never committed.)

---

## Next Session — Start Here

Updated 2026-12-12 (repo at `main` @ `48e7575`). **User priorities (in order):**

1. ~~**P1 — Connect mail**~~ ✅ done 2026-12-12 (both accounts live; simple reply names Personal/Professional).
2. **P2 — Morning notes:** Dhruv reports ~9:30+ tomorrow (2026-12-13) whether he **saw the board/notes**. If not: check sticky logon, digest files, gateway up.
3. **P3 — Responsiveness:** user said reply latency is **"not up to the mark"** — measure/fix first if he reiterates (Ollama warm path, TTS queue).
4. **Obsidian bridge live-test:** after gateway restart, try "remember that …" / "what do you know about me" / "update your profile"; open `D:\Obsidian\DhoniVault` in Obsidian.

Standing: MAHI wake **OFF** (flag `wake_disabled`); **Ctrl+Alt+T + MIC + typed chat** are the talk paths; board on Ctrl+Alt+N / "show my tasks". Part D parked until "enable cloud assist".
