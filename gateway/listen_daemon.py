"""Hotword listener in the USER session (DhoniListen task, pythonw, no console).

Always-on wake phrase "DHONI, you there" via vosk streaming (free, local, model in
D:\\dhoni-data\\stt\\vosk). On wake: acknowledges "Yes, sir." (unless you continued
speaking the command in one breath), keeps recording until a 2s pause or 9s deadline,
POSTs the audio to the gateway /listen (faster-whisper transcribes on CPU there),
strips the wake phrase from the transcript, and routes the command to /chat so the
reply is spoken. Orb states: listening -> thinking (gateway owns the rest).
"""
import io
import json
import os
import re
import sys
import threading
import time
import urllib.request
import wave

GATEWAY = "http://127.0.0.1:8000"
STATE_PATH = r"D:\dhoni-data\logs\orb_state.json"
LOG_PATH = r"D:\dhoni-data\logs\listen.log"
LOCK_PATH = r"D:\dhoni-data\logs\listen.lock"
VOSK_MODEL = r"D:\dhoni-data\stt\vosk\vosk-model-small-en-us-0.15"

# "DHONI, you there" and common ASR manglings (doni/donny/johnny/tony + you there,
# plus whisper's habitual "don't need you there" rendering of the wake phrase)
WAKE_RE = re.compile(
    r"\b(dhon[iy]|donn?[iy]|doney|donny|dhonnie|johnn?y|tony|don'?t\s+need|dont\s+need)\b"
    r"[^a-z0-9]{0,6}\b(are you there|you there|u there)\b", re.IGNORECASE)
ACK_TEXT = "Yes, sir."
STRIP_EXTRA = re.compile(r"\b(yes,?\s*sir|yes boss|okay dhoni)\b", re.IGNORECASE)

WAKE_COOLDOWN_S = 3.0
RECORD_DEADLINE_S = 9.0    # total conversation window after the wake
MIN_REC_S = 0.8
SILENCE_ACK_S = 1.15       # first pause: decide whether to ack
SILENCE_END_S = 2.0        # conversation over after this pause
SILENCE_RMS = 400
SR = 16000
BLOCK = 1600

WAKE_ONLY_ACK = "yes, sir"  # spoken ack also stripped from the transcript
def _init_log():
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)

    class Tee:
        def __init__(self, orig, out):
            self.orig, self.out = orig, out
        def write(self, s):
            for w in (self.out, self.orig):
                try:
                    w.write(s)
                except Exception:
                    pass
        def flush(self):
            for w in (self.out, self.orig):
                try:
                    w.flush()
                except Exception:
                    pass
        def isatty(self):
            return False

    f = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    sys.stdout = Tee(sys.__stdout__, f)
    sys.stderr = Tee(sys.__stderr__, f)


def _pid_alive(pid):
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if h:
            ctypes.windll.kernel32.CloseHandle(h)
            return True
        return False
    except Exception:
        return False


def _take_lock():
    try:
        fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        try:
            with open(LOCK_PATH, "r", encoding="utf-8") as f:
                old_pid = f.read().strip()
            stale = (not old_pid.isdigit() or not _pid_alive(int(old_pid))) or \
                    (time.time() - os.path.getmtime(LOCK_PATH) > 180)
            if stale:
                os.remove(LOCK_PATH)
                return _take_lock()
        except Exception:
            pass
        return False


def _set_state(state, level=0.0):
    tmp = STATE_PATH + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"state": state, "level": round(float(level), 3), "ts": time.time()}, f)
        os.replace(tmp, STATE_PATH)
    except Exception:
        pass


def _post(path, data=None, headers=None, timeout=60):
    req = urllib.request.Request(GATEWAY + path, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def _wav_bytes(samples):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


def _rms(samples):
    if len(samples) == 0:
        return 0
    import numpy as np
    return float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))


def strip_wake(text):
    """Wake phrase + spoken ack removed -> what the user actually asked."""
    t = text or ""
    out = WAKE_RE.sub(" ", t)
    if out != t:  # wake phrase present -> also drop fillers/ack around it
        out = STRIP_EXTRA.sub(" ", out)
        out = re.sub(WAKE_ONLY_ACK, " ", out, flags=re.IGNORECASE)
        out = re.sub(r"^\s*(hey|hi|hello|ok|okay|yo)[,\s]+", "", out, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", out).strip(" ,.?!")



def _open_mic(sd, callback):
    # explicit REAL capture devices first: this machine's PortAudio default input (5)
    # is not a microphone - it produced hum, not speech. 9 = DirectSound Realtek array,
    # 1 = MME Realtek array, None = system default last resort.
    errors = []
    for dev in (9, 1, None):
        try:
            s = sd.InputStream(samplerate=SR, channels=1, blocksize=BLOCK,
                               dtype="int16", callback=callback, device=dev)
            s.start()
            name = "system default" if dev is None else sd.query_devices(dev)["name"]
            print(f"[listen] mic device={dev} ({name})")
            return s
        except Exception as e:
            errors.append(f"{dev}: {str(e)[:60]}")
    raise RuntimeError("; ".join(errors))



def main():
    _init_log()
    if not _take_lock():
        print("[listen] another listener running - exiting")
        return
    import numpy as np
    import sounddevice as sd
    from vosk import Model, KaldiRecognizer, SetLogLevel
    SetLogLevel(-1)

    model = Model(VOSK_MODEL)
    rec_wake = KaldiRecognizer(model, SR)
    print(f"[listen] listener started pid={os.getpid()} wake='DHONI, you there'")

    mic = {"data": [], "lock": threading.Lock(), "rec": None, "rec_t0": 0.0}

    def on_audio(indata, frames, timeinfo, status):
        flat = indata.copy().reshape(-1)
        with mic["lock"]:
            mic["data"].append(flat)
            if mic["rec"] is not None:
                mic["rec"].append(flat)

    stream = None
    while stream is None:
        try:
            stream = _open_mic(sd, on_audio)
        except Exception as e:
            print(f"[listen] mic unavailable: {e} - retrying in 30s")
            time.sleep(30)

    last_wake = 0.0
    tick = 0
    talk_evt = threading.Event()
    threading.Thread(target=_hotkey_thread, args=(talk_evt,), daemon=True).start()
    try:
        while True:
            time.sleep(0.1)
            with mic["lock"]:
                if not mic["data"]:
                    continue
                chunk = np.concatenate(mic["data"])
                mic["data"].clear()

            tick += 1
            if tick % 40 == 5:  # ~every 4s: prove the loop sees the mic
                print(f"[listen] diag tick={tick} chunk={len(chunk)} rms={_rms(chunk):.0f}")

            # --- sleeping: vosk streaming wake phrase (or the Ctrl+Alt+T switch) ---
            heard = ""
            if rec_wake.AcceptWaveform(chunk.tobytes()):
                try:
                    heard = json.loads(rec_wake.Result()).get("text", "")
                except Exception:
                    heard = ""
                partial = ""
            else:
                try:
                    partial = json.loads(rec_wake.PartialResult()).get("partial", "")
                except Exception:
                    partial = ""
            probe = heard or partial
            rms_now = _rms(chunk)
            now = time.time()
            if probe and now - getattr(main, "_last_heard_log", 0) > 1.5:
                main._last_heard_log = now
                print(f"[listen] heard: {probe!r}")
            if rms_now > 1800 and now - getattr(main, "_last_loud_log", 0) > 3:
                main._last_loud_log = now
                print(f"[listen] LOUD chunk rms={rms_now:.0f} (speech reaching mic?)")

            kind, probe_text = None, ""
            if probe and WAKE_RE.search(probe) and now - last_wake >= WAKE_COOLDOWN_S:
                kind, probe_text = "wake", probe
            elif talk_evt.is_set():
                talk_evt.clear()
                if now - last_wake >= 1.0:
                    kind, probe_text = "manual", ""
            if kind is None:
                continue
            talk_evt.clear()

            # --- conversation window (wake phrase OR hotkey; same recording flow) ---
            last_wake = time.time()
            now = last_wake
            if kind == "wake":
                print(f"[listen] wake: {probe_text!r}")
            else:
                print("[listen] hotkey talk (Ctrl+Alt+T) - no catchphrase needed")
            threading.Thread(
                target=lambda: _post("/listen", data=b"", headers={"X-Warm": "1"}),
                daemon=True).start()
            _set_state("listening")
            with mic["lock"]:
                mic["rec"] = [chunk]
                mic["rec_t0"] = now
            rec_wake.Reset()

            deadline = now + RECORD_DEADLINE_S
            acked = False
            heard_text = probe
            quiet_t = 0.0
            last_t = time.time()
            while True:
                time.sleep(0.1)
                with mic["lock"]:
                    # on_audio already appends every block to rec - do NOT append here again
                    # (that duplicated all samples: 9s wall -> 18s of audio)
                    new = np.concatenate(mic["data"]) if mic["data"] else np.zeros(0, dtype=np.int16)
                    mic["data"].clear()
                    rec = np.concatenate(mic["rec"]) if mic["rec"] else np.zeros(0, dtype=np.int16)
                now_t = time.time()
                dt = now_t - last_t
                last_t = now_t
                # feed wake-vosk with NEW samples only (exactly once each)
                if not acked and len(new):
                    if rec_wake.AcceptWaveform(new.tobytes()):
                        try:
                            t = json.loads(rec_wake.Result()).get("text", "")
                            if t:
                                heard_text = t
                        except Exception:
                            pass
                    else:
                        try:
                            p = json.loads(rec_wake.PartialResult()).get("partial", "")
                            if p:
                                heard_text = p
                        except Exception:
                            pass
                elapsed = now_t - mic["rec_t0"]
                is_quiet = (_rms(rec[-(SR // 2):]) if len(rec) else 0) < SILENCE_RMS
                quiet_t = (quiet_t + dt) if is_quiet else 0.0
                command_said = bool(strip_wake(heard_text))

                # first natural pause: wake-only -> say "Yes, sir." and keep listening
                if kind == "wake" and not acked and not command_said and \
                        elapsed >= SILENCE_ACK_S and quiet_t >= SILENCE_ACK_S:
                    print("[listen] wake-only pause -> ack")
                    threading.Thread(target=_ack, daemon=True).start()
                    acked = True

                if elapsed < MIN_REC_S:
                    continue
                if now_t >= deadline:
                    break
                if command_said and quiet_t >= 1.2:
                    break            # command captured in (or right after) the wake utterance
                if acked and quiet_t >= 3.0:
                    break            # acknowledged, then user went quiet -> done
                if not acked and not command_said and quiet_t >= 2.5:
                    break            # stray trigger, nothing said
            with mic["lock"]:
                audio = np.concatenate(mic["rec"]) if mic["rec"] else np.zeros(0, dtype=np.int16)
                mic["rec"] = None
            if len(audio) < SR // 4:
                print("[listen] no usable audio - back to sleep")
                _set_state("idle")
                continue

            print(f"[listen] recorded {len(audio)/SR:.1f}s - transcribing")
            _set_state("thinking")
            try:
                r = _post("/listen", data=_wav_bytes(audio),
                          headers={"Content-Type": "audio/wav",
                                   "X-Source": "hotword" if kind == "wake" else "manual"},
                          timeout=90)
            except Exception as e:
                print(f"[listen] /listen failed: {e}")
                _set_state("idle")
                continue
            text = (r.get("text") or "").strip()
            action = r.get("action")
            if action == "open_dashboard":
                print(f"[listen] action=open_dashboard from {text!r} (gateway opens + speaks)")
                continue
            command = strip_wake(text)
            if not command:
                print("[listen] nothing to act on - conversation over")
                _set_state("idle")
                continue
            print(f"[listen] -> /chat {command[:70]!r}")
            try:
                _post("/chat", data=json.dumps({"prompt": command}).encode("utf-8"),
                      headers={"Content-Type": "application/json", "X-Source": "voice"},
                      timeout=180)
            except Exception as e:
                print(f"[listen] /chat failed: {e}")
                _set_state("idle")
    except KeyboardInterrupt:
        pass
    finally:
        try:
            stream.stop()
        except Exception:
            pass
        try:
            os.remove(LOCK_PATH)
        except Exception:
            pass
        print("[listen] listener stopped")


def _ack():
    try:
        from brain import tts
        r = tts.speak(ACK_TEXT)
        print(f"[listen] ack spoken: {r}")
    except Exception as e:
        print(f"[listen] ack failed: {e}")


HOTKEY_ID = 0xD10


def _hotkey_thread(evt):
    """Ctrl+Alt+T -> evt: talk WITHOUT the wake phrase (Windows RegisterHotKey, no deps)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    MOD_CONTROL, MOD_ALT, MOD_NOREPEAT = 0x0002, 0x0001, 0x4000
    if not user32.RegisterHotKey(None, HOTKEY_ID,
                                 MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("T")):
        print("[listen] hotkey Ctrl+Alt+T FAILED to register (taken by another app?)")
        return
    print("[listen] hotkey armed: Ctrl+Alt+T = talk without the wake phrase")
    msg = wintypes.MSG()
    try:
        while True:
            r = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r in (0, -1):
                break
            if msg.message == 0x0312 and msg.wParam == HOTKEY_ID:  # WM_HOTKEY
                evt.set()
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    finally:
        user32.UnregisterHotKey(None, HOTKEY_ID)


if __name__ == "__main__":
    main()
