"""B2 morning-digest runner for the DhoniDigest / DhoniCatchup scheduled tasks.

Silent by design (user decision 2026-10-19): writes
D:\\dhoni-data\\digests\\YYYY-MM-DD.md + updates the sticky notes; never
speaks. Idempotent via the .done marker. Catches up automatically at boot
when 09:30 passed while the PC was off/asleep.
"""
import os
import sys
import time

sys.path.append(r"D:\DHONI")
from brain.digest import run_digest  # noqa: E402

LOG_PATH = r"D:\dhoni-data\logs\digest.log"


def _log(msg):
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}\n")
    except Exception:
        pass


if __name__ == "__main__":
    t0 = time.time()
    try:
        r = run_digest()
        _log(f"digest ok={r.get('ok')} skipped={r.get('skipped')} "
             f"reason={r.get('reason', '-')} counts={r.get('counts', {})} "
             f"errors={len(r.get('errors') or [])} "
             f"({round(time.time() - t0, 1)}s)")
    except Exception as e:
        _log(f"digest FAILED: {e}")
    sys.exit(0)
