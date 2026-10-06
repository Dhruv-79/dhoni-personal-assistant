"""Local STT for DHONI - faster-whisper (offline, zero-cost).

Benchmark 2026-10-05: model in D:\\dhoni-data\\stt\\models (HuggingFace, MIT, one-time
download - nothing touches the network after). Compared on 3 known-text Kokoro clips:
  base.en: load ~1s (cached), transcribe 1.7-1.8s per clip, 3/3 perfect -> CHOSEN
  small:   load ~6s,    transcribe 4.4-4.8s per clip, 3/3 perfect (2.6x slower, no gain)
Config D:\\dhoni-data\\config\\stt.json may override model_size (e.g. "small").
The gateway runs as SYSTEM (no mic) - it only does CPU inference on bytes
handed to it by user-session clients (dashboard button, DhoniListen daemon).
"""
import gc
import io
import json
import os
import threading
import time

DOWNLOAD_ROOT = r"D:\dhoni-data\stt\models"
CFG_PATH = r"D:\dhoni-data\config\stt.json"
DEFAULT_CFG = {"model_size": "base.en", "idle_unload_s": 120, "language": "en", "cpu_threads": 4}

_model = None
_model_lock = threading.Lock()
_unload_timer = None


def _log(msg):
    print(f"[stt] {msg}")


def load_cfg():
    try:
        with open(CFG_PATH, "r", encoding="utf-8") as f:
            cfg = dict(DEFAULT_CFG)
            cfg.update(json.load(f))
            return cfg
    except Exception:
        return dict(DEFAULT_CFG)


def _load_model():
    from faster_whisper import WhisperModel
    cfg = load_cfg()
    return WhisperModel(cfg.get("model_size", "base.en"), device="cpu", compute_type="int8",
                        cpu_threads=int(cfg.get("cpu_threads", 4)),
                        download_root=DOWNLOAD_ROOT)


def warm():
    """Pre-load the model (call at request start so first speech is warm)."""
    global _model, _unload_timer
    with _model_lock:
        if _model is None:
            t0 = time.time()
            _model = _load_model()
            _log(f"model loaded in {time.time() - t0:.2f}s")
        _reset_unload_timer()


def _reset_unload_timer():
    global _unload_timer
    if _unload_timer:
        _unload_timer.cancel()
    idle = max(10, int(load_cfg().get("idle_unload_s", 120)))
    _unload_timer = threading.Timer(idle, _unload_model)
    _unload_timer.daemon = True
    _unload_timer.start()


def _unload_model():
    global _model
    with _model_lock:
        if _model is not None:
            _model = None
            gc.collect()
            _log("model unloaded (idle)")


def transcribe(audio_bytes):
    """audio bytes -> {"text": str, "seconds": float, "language": str}. Raises on decode failure."""
    global _model
    t0 = time.time()
    if not audio_bytes:
        return {"text": "", "seconds": 0.0, "language": ""}
    cfg = load_cfg()
    with _model_lock:
        if _model is None:
            t1 = time.time()
            _model = _load_model()
            _log(f"model loaded in {time.time() - t1:.2f}s")
        _reset_unload_timer()
        segments, info = _model.transcribe(
            io.BytesIO(audio_bytes),
            language=cfg.get("language") or None,
            vad_filter=True,
            beam_size=1,
            temperature=0.0,
            condition_on_previous_text=False,
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        _reset_unload_timer()
    _log(f"transcribed in {time.time() - t0:.2f}s -> {text[:60]!r}")
    return {"text": text, "seconds": round(time.time() - t0, 2),
            "language": getattr(info, "language", "") or ""}
