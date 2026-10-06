"""Local TTS for DHONI - Piper (fast default) or Kokoro (quality option), offline/free.

Benchmark 2026-10-05 (D:\\dhoni-data\\logs\\tts_bench.json) + re-verify 2026-10-06:
  piper lessac-medium: load 3.24s, warm synth 0.32-1.01s/sentence (RTF ~0.2),
                       first audio 0.33s, RSS 147MB -> DEFAULT (reply latency budget)
  kokoro fp16: load 2.40s, synth RTF 0.90 (~5-6s per reply sentence), RSS 314MB
               -> set config/tts.json {"engine": "kokoro"} to switch back
Select engine in D:\\dhoni-data\\config\\tts.json ("engine": "piper"|"kokoro").
Nothing here touches the network. Pipeline:
  speak() -> synth to wav (cache) -> queue dir -> speak_player.py (user session) plays.
The gateway runs as SYSTEM (no audio device) - it only synthesizes and queues.
"""
import gc
import hashlib
import itertools
import json
import os
import re
import shutil
import threading
import time

MODELS = r"D:\dhoni-data\tts\models"
KOKORO_ONNX = os.path.join(MODELS, "kokoro-v1.0.fp16.onnx")
VOICES = os.path.join(MODELS, "voices-v1.0.bin")
PIPER_ONNX = os.path.join(MODELS, "en_US-lessac-medium.onnx")
CACHE_DIR = r"D:\dhoni-data\tts\cache"
QUEUE_DIR = r"D:\dhoni-data\tts\queue"
CFG_PATH = r"D:\dhoni-data\config\tts.json"
ORB_CFG_PATH = r"D:\dhoni-data\config\orb_window.json"
VOICE = "af_heart"  # kokoro voice; piper uses the model itself as the voice
DEFAULT_CFG = {"engine": "piper", "quiet_start": 0, "quiet_end": 7,
               "idle_unload_s": 600, "enabled": True}

_engine = None
_engine_kind = None
_engine_lock = threading.Lock()
_speak_lock = threading.Lock()
_unload_timer = None
_seq = itertools.count(1)


def _log(msg):
    print(f"[tts] {msg}")


def load_cfg():
    try:
        with open(CFG_PATH, "r", encoding="utf-8") as f:
            cfg = dict(DEFAULT_CFG)
            cfg.update(json.load(f))
            return cfg
    except Exception:
        return dict(DEFAULT_CFG)


def quiet_hours_now(cfg=None):
    """True inside the configured quiet window (default 00:00-07:00). start==end disables."""
    cfg = cfg or load_cfg()
    s, e = int(cfg.get("quiet_start", 0)), int(cfg.get("quiet_end", 7))
    if s == e:
        return False
    h = time.localtime().tm_hour
    return (s <= h < e) if s < e else (h >= s or h < e)


def muted():
    try:
        with open(ORB_CFG_PATH, "r", encoding="utf-8") as f:
            return bool(json.load(f).get("muted", False))
    except Exception:
        return False


def _want_kind(cfg=None):
    return (cfg or load_cfg()).get("engine", "piper").lower()


def _load_engine(kind):
    if kind == "kokoro":
        from kokoro_onnx import Kokoro
        return Kokoro(KOKORO_ONNX, VOICES)
    from piper import PiperVoice
    eng = PiperVoice.load(PIPER_ONNX)
    # first synthesize() warms espeak phonemization (~3s); do it now so the
    # user's first reply doesn't pay it (warm() runs overlapped at wake)
    try:
        next(iter(eng.synthesize("hi")))
    except Exception:
        pass
    return eng


def warm():
    """Pre-load the engine (call at request start so first speech is warm)."""
    global _engine, _engine_kind, _unload_timer
    kind = _want_kind()
    with _engine_lock:
        if _engine is not None and _engine_kind != kind:
            _engine = None  # engine switched in config - reload
            gc.collect()
        if _engine is None:
            t0 = time.time()
            _engine = _load_engine(kind)
            _engine_kind = kind
            _log(f"{kind} engine loaded in {time.time() - t0:.2f}s")
        _reset_unload_timer()


def _reset_unload_timer():
    global _unload_timer
    if _unload_timer:
        _unload_timer.cancel()
    idle = max(10, int(load_cfg().get("idle_unload_s", 60)))
    _unload_timer = threading.Timer(idle, _unload_engine)
    _unload_timer.daemon = True
    _unload_timer.start()


def _unload_engine():
    global _engine, _engine_kind
    with _engine_lock:
        if _engine is not None:
            _engine = None
            _engine_kind = None
            gc.collect()
            _log("engine unloaded (idle)")


def split_sentences(text):
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text or "") if p.strip()]
    return parts or ([text.strip()] if text and text.strip() else [])


def synth(text):
    """text -> wav path (cache hit if spoken before). PCM_16 so winsound can play it."""
    global _engine, _engine_kind
    import soundfile as sf
    cfg = load_cfg()
    kind = _want_kind(cfg)
    voice_tag = VOICE if kind == "kokoro" else "lessac-medium"
    key = hashlib.sha1(f"{kind}|{voice_tag}|{text}".encode("utf-8")).hexdigest()
    path = os.path.join(CACHE_DIR, key + ".wav")
    if os.path.exists(path):
        return path
    os.makedirs(CACHE_DIR, exist_ok=True)
    with _engine_lock:
        if _engine is None or _engine_kind != kind:
            _engine = _load_engine(kind)
            _engine_kind = kind
        if kind == "kokoro":
            samples, sr = _engine.create(text, voice=VOICE)
        else:
            chunks = list(_engine.synthesize(text))
            if not chunks:
                return ""
            sr = chunks[0].sample_rate
            import numpy as np
            samples = np.frombuffer(b"".join(c.audio_int16_bytes for c in chunks),
                                    dtype=np.int16)
        _reset_unload_timer()
    tmp = path + ".tmp"
    sf.write(tmp, samples, sr, format="WAV", subtype="PCM_16")
    os.replace(tmp, path)
    return path


def _enqueue(wav_path):
    os.makedirs(QUEUE_DIR, exist_ok=True)
    name = "q_%015d_%04d.wav" % (time.time_ns(), next(_seq))
    dest = os.path.join(QUEUE_DIR, name)
    shutil.copyfile(wav_path, dest)
    return dest


def speak(text):
    """Gate -> synth sentences -> queue for the player. Never raises.

    Returns {"queued": n, "skipped": bool, "reason": str, "seconds": float}.
    """
    t0 = time.time()
    try:
        cfg = load_cfg()
        if not cfg.get("enabled", True):
            return {"queued": 0, "skipped": True, "reason": "disabled"}
        if quiet_hours_now(cfg):
            return {"queued": 0, "skipped": True, "reason": "quiet_hours"}
        if muted():
            return {"queued": 0, "skipped": True, "reason": "muted"}
        sentences = split_sentences(text)
        if not sentences:
            return {"queued": 0, "skipped": True, "reason": "empty"}
        with _speak_lock:
            warm()
            queued = 0
            for s in sentences:
                wav = synth(s)
                if wav:
                    _enqueue(wav)
                    queued += 1
        _log(f"queued {queued} sentences in {time.time() - t0:.2f}s")
        return {"queued": queued, "skipped": False, "reason": "",
                "seconds": round(time.time() - t0, 2)}
    except Exception as e:
        _log(f"speak error: {e}")
        return {"queued": 0, "skipped": True, "reason": f"error: {e}"}
