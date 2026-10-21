"""B2 hourly-trickle runner for the DhoniTrickle scheduled task.

Silent: fetches the last day of mail per configured account, appends the new
non-promo items to the Personal/Professional notes (deduped). Never speaks.
"""
import os
import sys
import time

sys.path.append(r"D:\DHONI")
from brain.digest import run_trickle  # noqa: E402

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
        r = run_trickle()
        _log(f"trickle ok={r.get('ok')} added={r.get('added')} "
             f"errors={len(r.get('errors') or [])} "
             f"({round(time.time() - t0, 1)}s)")
    except Exception as e:
        _log(f"trickle FAILED: {e}")
    sys.exit(0)
