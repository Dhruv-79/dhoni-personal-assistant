"""Local TTS for DHONI - Kokoro-82M (ONNX, offline, zero-cost).

Benchmark 2026-10-05 (D:\\dhoni-data\\logs\\tts_bench.json):
  kokoro fp16: load 2.40s, first sentence 2.88s (<3s user rule), RTF 0.90, RSS 314MB -> CHOSEN
  piper lessac: load 3.24s, first 0.33s, RTF 0.10, RSS 147MB -> kept on disk as fallback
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
PIPER_ONNX = os.path.join(MODELS, "en_US-lessac-medium.onnx")  # fallback, unused in pipeline
CACHE_DIR = r"D:\dhoni-data\tts\cache"
QUEUE_DIR = r"D:\dhoni-data\tts\queue"
CFG_PATH = r"D:\dhoni-data\config\tts.json"
ORB_CFG_PATH = r"D:\dhoni-data\config\orb_window.json"
VOICE = "af_heart"
DEFAULT_CFG = {"quiet_start": 0, "quiet_end": 7, "idle_unload_s": 60, "enabled": True}

_engine = None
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


def _load_engine():
    from kokoro_onnx import Kokoro
    return Kokoro(KOKORO_ONNX, VOICES)


def warm():
    """Pre-load the model (call at request start so first speech is warm, <3s)."""
    global _engine, _unload_timer
    with _engine_lock:
        if _engine is None:
            t0 = time.time()
            _engine = _load_engine()
            _log(f"engine loaded in {time.time() - t0:.2f}s")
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
    global _engine
    with _engine_lock:
        if _engine is not None:
            _engine = None
            gc.collect()
            _log("engine unloaded (idle)")


def split_sentences(text):
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text or "") if p.strip()]
    return parts or ([text.strip()] if text and text.strip() else [])


def synth(text):
    """text -> wav path (cache hit if spoken before). PCM_16 so winsound can play it."""
    global _engine
    import soundfile as sf
    key = hashlib.sha1(f"kokoro|{VOICE}|{text}".encode("utf-8")).hexdigest()
    path = os.path.join(CACHE_DIR, key + ".wav")
    if os.path.exists(path):
        return path
    os.makedirs(CACHE_DIR, exist_ok=True)
    with _engine_lock:
        if _engine is None:
            _engine = _load_engine()
        samples, sr = _engine.create(text, voice=VOICE)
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
                _enqueue(wav)
                queued += 1
        _log(f"queued {queued} sentences in {time.time() - t0:.2f}s")
        return {"queued": queued, "skipped": False, "reason": "",
                "seconds": round(time.time() - t0, 2)}
    except Exception as e:
        _log(f"speak error: {e}")
        return {"queued": 0, "skipped": True, "reason": f"error: {e}"}
