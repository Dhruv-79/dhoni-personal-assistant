"""Step 3: export Dhoni-only utterances from original m4a, merging adjacent
(turn-gap <= 2.0s) into contiguous answer clips -> dataset_raw/*.wav"""
import csv, os, subprocess, collections

FFMPEG = r"C:\Users\dell\Desktop\Business\Tools\ffmpeg-8.1.2-essentials_build\bin\ffmpeg.exe"
WORK = r"D:\dhoni-data\tts\rvc\work"
RAW = r"D:\dhoni-data\tts\rvc\raw"
OUT = r"D:\dhoni-data\tts\rvc\dataset_raw"
MIN_CLIP = 1.5
GAP_MERGE = 2.0

rows = [r for r in csv.DictReader(open(os.path.join(WORK, "segments.csv"), encoding="utf-8"))
        if r["is_dhoni"] == "True"]
by_vid = collections.defaultdict(list)
for r in rows:
    by_vid[r["vid"]].append(r)

m4a = {f.split(" - ")[0]: os.path.join(RAW, f) for f in os.listdir(RAW) if f.endswith(".m4a")}

clips = []
for vid, uts in by_vid.items():
    uts.sort(key=lambda r: float(r["start"]))
    cur = None
    for r in uts:
        s, e = float(r["start"]), float(r["end"])
        if cur and s - cur[1] <= GAP_MERGE:
            cur[1] = e
        else:
            if cur:
                clips.append((vid, cur[0], cur[1]))
            cur = [s, e]
    if cur:
        clips.append((vid, cur[0], cur[1]))
clips = [c for c in clips if c[2] - c[1] >= MIN_CLIP]

n = 0
for vid, s, e in clips:
    out = os.path.join(OUT, f"{vid}_{s:06.1f}_{e:06.1f}.wav")
    subprocess.run([FFMPEG, "-y", "-ss", str(s), "-to", str(e), "-i", m4a[vid],
                    "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", out],
                   capture_output=True, check=True)
    n += 1

total = sum(e - s for _, s, e in clips)
lens = [e - s for _, s, e in clips]
print(f"{n} clips exported, {total/60:.1f} min total")
print(f"clip length: min {min(lens):.1f}s / median {sorted(lens)[len(lens)//2]:.1f}s / max {max(lens):.1f}s")
per = collections.Counter(v for v, _, _ in clips)
for v, c in per.items():
    mins = sum(e - s for vv, s, e in clips if vv == v) / 60
    print(f"  {v}: {c} clips, {mins:.1f} min")
