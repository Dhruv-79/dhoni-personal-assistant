"""Screen vision: capture the desktop and ask a local vision model what it sees.

Uses qwen2.5vl:3b (downloaded to D:\\ollama\\models) - the only local vision-capable
model in this setup. First call after boot may take 10-20s while Ollama loads it.
"""
import base64
import io
import json
import os
import time
import urllib.request

from PIL import Image, ImageGrab

SHOT_PATH = r"D:\dhoni-data\logs\screen.png"
OLLAMA_CHAT = "http://127.0.0.1:11434/api/chat"
VISION_MODEL = os.environ.get("DHONI_VISION_MODEL", "qwen2.5vl:3b")

DEFAULT_QUESTION = (
    "You are DHONI, a local desktop assistant with the owner's permission to view "
    "their screen. Briefly describe what is currently visible and what the user "
    "appears to be doing (max 3 sentences). Mention the active app if identifiable."
)


def capture(path: str = SHOT_PATH) -> str:
    """Screenshot all monitors to path; returns the path."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = ImageGrab.grab(all_screens=True)
    img.save(path, "PNG")
    return path


def _downscale(img, max_dim: int = 1024) -> str:
    """Downscaled base64 PNG for the vision model.

    Full-res 1920x1080 prefill took ~7 min on this CPU; 1024px takes ~2 min.
    The full-resolution file stays on disk for the user.
    """
    import io

    img = img.convert("RGB")
    img.thumbnail((max_dim, max_dim))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _model_image(path: str, max_dim: int = 1024) -> str:
    return _downscale(Image.open(path), max_dim)


def ask_vision(question: str = None, timeout: int = 300, shot_path: str = SHOT_PATH,
               image_b64: str = None, captured: bool = False) -> dict:
    """Ask the vision model about a screenshot.

    image_b64 - screenshot provided by the caller (widget captures in-session)
    captured  - shot_path already holds a fresh capture (capture task ran)
    neither   - capture here (works only in an interactive session, not SYSTEM)
    Returns {"answer", "shot", "seconds"}.
    """
    question = (question or "").strip() or DEFAULT_QUESTION
    t0 = time.time()
    if image_b64:
        b64 = _downscale(Image.open(io.BytesIO(base64.b64decode(image_b64))))
        shot_desc = "(image from client)"
    else:
        if not captured:
            capture(shot_path)
        b64 = _model_image(shot_path)
        shot_desc = shot_path
    payload = {
        "model": VISION_MODEL,
        "messages": [{"role": "user", "content": question, "images": [b64]}],
        "stream": False,
        "keep_alive": 0,   # unload the 3.2GB vision model immediately after the answer
        "options": {"temperature": 0.2, "num_predict": 200},
    }
    req = urllib.request.Request(
        OLLAMA_CHAT,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    answer = (data.get("message") or {}).get("content", "").strip()
    if not answer:
        raise RuntimeError("vision model returned an empty answer")
    return {"answer": answer, "shot": shot_desc, "seconds": round(time.time() - t0, 1)}


if __name__ == "__main__":
    print(ask_vision())
