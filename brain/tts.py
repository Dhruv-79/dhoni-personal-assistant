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
import sys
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
RVC_WEIGHTS_DIR = r"D:\dhoni-data\tts\rvc\weights"
RVC_REPO = r"D:\dhoni-data\tts\rvc\rvc"
VOICE = "af_heart"
DEFAULT_CFG = {"engine": "auto", "quiet_start": 0, "quiet_end": 7,
               "idle_unload_s": 86400, "enabled": True,
               "rvc_index_rate": 0.75, "rvc_pitch": 0, "rvc_f0_method": "pm",
               "rvc_backend": "onnx",
               "ready_on_start": True, "ready_phrase": "Ready boss, lets get going"}

_engine = None
_engine_kind = None
_engine_lock = threading.Lock()
_speak_lock = threading.Lock()
_unload_timer = None
_seq = itertools.count(1)
_rvc = None


class _OnnxNetG:
    """Drop-in for SynthesizerTrnMs256NSFsid.infer via ONNX Runtime (CPU)."""

    def __init__(self, path):
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = 8
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.sess = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])

    def infer(self, phone, lengths, coarse, continuous, speaker,
              skip_head=None, return_length=None, return_length2=None):
        import numpy as np
        import torch
        if skip_head is not None or return_length is not None:
            raise RuntimeError("onnx backend does not support skip_head path")
        out = self.sess.run(None, {
            "phone": np.ascontiguousarray(phone.detach().cpu().numpy()),
            "lengths": np.ascontiguousarray(lengths.detach().cpu().numpy()),
            "pitch": np.ascontiguousarray(coarse.detach().cpu().numpy()),
            "nsff0": np.ascontiguousarray(continuous.detach().cpu().numpy()),
            "sid": np.ascontiguousarray(speaker.detach().cpu().numpy()),
        })[0]
        return (torch.from_numpy(out),)


class _RvcEngine:
    """Voice conversion wrapper: Piper synth -> RVC conversion -> Dhoni voice."""

    def __init__(self, weights_dir, repo_dir):
        self.weights_dir = weights_dir
        self.repo_dir = repo_dir
        self.piper = None
        self.vc = None
        self.config = None
        self._load()

    def _load(self):
        import glob as _glob
        prev_cwd = os.getcwd()
        pths = _glob.glob(os.path.join(self.weights_dir, "*.pth"))
        prefer = [p for p in pths if "infer" in os.path.basename(p)]
        if prefer:
            pths = prefer
        else:
            pths = [p for p in pths if os.path.basename(p).startswith("G_")]
        if not pths:
            raise FileNotFoundError("no model .pth in " + self.weights_dir)
        pths.sort(key=lambda p: os.path.getmtime(p))
        self.pth = pths[-1]
        idxs = _glob.glob(os.path.join(self.weights_dir, "*.index"))
        idxs.sort(key=lambda p: 0 if os.path.basename(p).startswith("added_") else 1)
        self.index = idxs[0] if idxs else ""
        from piper import PiperVoice
        self.piper = PiperVoice.load(PIPER_ONNX)
        try:
            next(iter(self.piper.synthesize("hi")))
        except Exception:
            pass
        sys.path.insert(0, self.repo_dir)
        os.chdir(self.repo_dir)
        os.environ.setdefault("rmvpe_root", os.path.join(self.repo_dir, "assets", "rmvpe"))
        os.environ.setdefault("weight_root", self.weights_dir)
        try:
            import torch
            torch.set_num_threads(8)  # HT cores: big CPU inference win
        except Exception:
            pass
        import infer.audio as _ia

        def _sf_load_audio(file, sr=16000, force_mono=True):
            import soundfile as _sf
            import numpy as _np
            data, src_sr = _sf.read(file, dtype="float32")
            if data.ndim > 1 and force_mono:
                data = data.mean(axis=1)
            if src_sr != sr:
                import librosa
                data = librosa.resample(data, orig_sr=src_sr, target_sr=sr)
            return _np.ascontiguousarray(data, dtype=_np.float32)

        _ia.load_audio = _sf_load_audio  # ffmpeg not on SYSTEM PATH
        from configs.config import Config
        _orig = sys.argv[:]
        sys.argv = [sys.argv[0]]
        try:
            self.config = Config()
        finally:
            sys.argv = _orig
        from infer.vc.modules import VC
        self.vc = VC(self.config)
        self.vc.get_vc(os.path.basename(self.pth))
        # latency knobs: 0.1s pad instead of 0.5s (measured -30% convert time)
        try:
            tgt = int(getattr(self.vc, "tgt_sr", 48000))
            p = self.vc.pipeline
            p.t_pad = int(p.sr * 0.1)
            p.t_pad2 = p.t_pad * 2
            p.t_pad_tgt = int(tgt * 0.1)
        except Exception:
            pass
        # ONNX fp32 backend: 1.8x faster than torch on this CPU (verified SNR 9.6dB)
        cfg = load_cfg()
        onnx_path = os.path.join(os.path.dirname(self.weights_dir), "onnx", "net_g_v2_fp32.onnx")
        if cfg.get("rvc_backend", "onnx") == "onnx" and os.path.exists(onnx_path):
            try:
                self.vc.net_g = _OnnxNetG(onnx_path)
                _log("rvc net_g backend: onnx-fp32")
            except Exception as e:
                _log(f"rvc onnx backend failed, staying torch: {e}")
        os.chdir(prev_cwd)

    def convert(self, samples, sr):
        import numpy as np
        import soundfile as _sf
        import tempfile
        prev_cwd = os.getcwd()
        os.chdir(self.repo_dir)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            _sf.write(f.name, samples, sr, format="WAV", subtype="PCM_16")
            tmp_in = f.name
        tmp_out = tmp_in.replace(".wav", "_out.wav")
        try:
            cfg = load_cfg()
            status, result = self.vc.vc_single(
                0, tmp_in,
                int(cfg.get("rvc_pitch", 0)),
                cfg.get("rvc_f0_method", "rmvpe"),
                self.index,
                float(cfg.get("rvc_index_rate", 0.75)),
                0, 0.0, 0.33,
            )
            if result and result[0] is not None and result[1] is not None:
                out_sr, out_audio = result
                import numpy as _np
                out_audio = _np.asarray(out_audio)
                if out_audio.dtype != _np.float32:  # pipeline returns int16
                    out_audio = out_audio.astype(_np.float32) / 32768.0
                return out_audio, out_sr, True
            _log(f"rvc convert failed: {status}")
            return samples, sr, False
        finally:
            os.chdir(prev_cwd)
            for p in (tmp_in, tmp_out):
                try:
                    os.unlink(p)
                except OSError:
                    pass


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


def _rvc_available():
    return (os.path.exists(os.path.join(RVC_WEIGHTS_DIR, "dhoni_infer.pth"))
            and os.path.exists(os.path.join(RVC_WEIGHTS_DIR, "config.json")))


def _want_kind(cfg=None):
    kind = (cfg or load_cfg()).get("engine", "piper").lower()
    if kind == "auto":
        # auto voice mode: muscular (RVC) voice when the model exists, else Piper
        kind = "rvc" if _rvc_available() else "piper"
    return kind


def _load_engine_safe(kind):
    """Load engine; auto-fallback rvc -> piper when the RVC model can't load."""
    global _rvc
    try:
        return kind, _load_engine(kind)
    except Exception as e:
        if kind != "rvc":
            raise
        _log(f"rvc engine load failed ({e}); auto-fallback to piper")
        _rvc = None
        return "piper", _load_engine("piper")


def _load_engine(kind):
    global _rvc
    if kind == "rvc":
        from piper import PiperVoice
        eng = PiperVoice.load(PIPER_ONNX)
        try:
            next(iter(eng.synthesize("hi")))
        except Exception:
            pass
        _rvc = _RvcEngine(RVC_WEIGHTS_DIR, RVC_REPO)
        _log(f"rvc engine loaded: {os.path.basename(_rvc.pth)}")
        return eng
    if kind == "kokoro":
        from kokoro_onnx import Kokoro
        return Kokoro(KOKORO_ONNX, VOICES)
    from piper import PiperVoice
    eng = PiperVoice.load(PIPER_ONNX)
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
            kind, _engine = _load_engine_safe(kind)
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
    global _engine, _engine_kind, _rvc
    with _engine_lock:
        if _engine is not None:
            _engine = None
            _engine_kind = None
            _rvc = None
            gc.collect()
            _log("engine unloaded (idle)")


def split_sentences(text):
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text or "") if p.strip()]
    return parts or ([text.strip()] if text and text.strip() else [])


def synth(text):
    """text -> wav path (cache hit if spoken before). PCM_16 so winsound can play it."""
    global _engine, _engine_kind, _rvc
    import soundfile as sf
    cfg = load_cfg()
    kind = _want_kind(cfg)
    want = kind  # requested voice (cache/fallback decisions); kind may drop to piper
    voice_tag = VOICE if kind == "kokoro" else ("rvc" if kind == "rvc" else "lessac-medium")
    key = hashlib.sha1(f"{kind}|{voice_tag}|{text}".encode("utf-8")).hexdigest()
    path = os.path.join(CACHE_DIR, key + ".wav")
    if os.path.exists(path):
        return path
    os.makedirs(CACHE_DIR, exist_ok=True)
    with _engine_lock:
        if _engine is None or _engine_kind != kind:
            kind, _engine = _load_engine_safe(kind)
            _engine_kind = kind
        base_kind = "piper" if kind == "rvc" else kind
        if base_kind == "kokoro":
            samples, sr = _engine.create(text, voice=VOICE)
        else:
            chunks = list(_engine.synthesize(text))
            if not chunks:
                return ""
            sr = chunks[0].sample_rate
            import numpy as np
            samples = np.frombuffer(b"".join(c.audio_int16_bytes for c in chunks),
                                    dtype=np.int16)
        converted = True
        if want == "rvc":
            if _rvc is None:
                converted = False
            else:
                try:
                    import numpy as np
                    # trim head/tail silence (cuts RVC frames, same speech)
                    peak = float(np.abs(samples).max() or 1)
                    thr = 0.01 * peak
                    nz = np.nonzero(np.abs(samples) > thr)[0]
                    if len(nz):
                        samples = samples[max(0, nz[0] - 1000): min(len(samples), nz[-1] + 2000)]
                    samples_f = samples.astype(np.float32) / 32768.0
                    samples_f, sr, converted = _rvc.convert(samples_f, sr)
                    samples = (samples_f * 32767).astype(np.int16)
                except Exception as e:
                    _log(f"rvc convert failed; auto-fallback to piper audio: {e}")
                    converted = False
        _reset_unload_timer()
    if want == "rvc" and not converted:
        path = path.replace(".wav", ".fallback.wav")  # never cache piper audio as rvc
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
