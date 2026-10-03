"""Screenshot writer for the DhoniCapture scheduled task.

The gateway runs as SYSTEM (session 0) where ImageGrab fails, so it triggers
this script instead - the task runs in the logged-on user's session and writes
a fresh shot to D:\\dhoni-data\\logs\\screen.png.
"""
import os
import sys

sys.path.append(r"D:\DHONI")
from brain.vision import capture  # noqa: E402

if __name__ == "__main__":
    print(capture())
