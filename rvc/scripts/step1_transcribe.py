"""Step 1: m4a -> 16k wav + faster-whisper utterances (pause-split, word timestamps)."""
import sys, os, json, subprocess, time

FFMPEG = r"C:\Users\dell\Desktop\Business\Tools\ffmpeg-8.1.2-essentials_build\bin\ffmpeg.exe"
WORK = r"D:\dhoni-data\tts\rvc\work"

def main(src):
    vid = os.path.basename(src).split(" - ")[0]
    wav = os.path.join(WORK, vid + ".16k.wav")
    js = os.path.join(WORK, vid + ".segs.json")
    if not os.path.exists(wav):
        subprocess.run([FFMPEG, "-y", "-i", src, "-ac", "1", "-ar", "16000", wav],
                       capture_output=True, check=True)
    t0 = time.time()
    from faster_whisper import WhisperModel
    m = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=3,
                     download_root=r"D:\dhoni-data\stt\models")
    segs, info = m.transcribe(wav, language="en", vad_filter=True, beam_size=1,
                              temperature=0.0, word_timestamps=True,
                              condition_on_previous_text=False)
    # accumulate words -> utterances: break at pause > 0.8s or length > 15s
    uts, cur, cur_t0, last_end = [], [], None, None
    def flush():
        nonlocal cur, cur_t0
        if cur:
            text = " ".join(w[0] for w in cur).strip()
            if text:
                uts.append({"start": round(cur_t0, 2), "end": round(last_end, 2),
                            "text": text})
        cur, cur_t0 = [], None
    for s in segs:
        for w in (s.words or []):
            if not w.word.strip():
                continue
            if cur and (w.start - last_end > 0.8 or (w.end - cur_t0) > 15.0):
                flush()
            if cur_t0 is None:
                cur_t0 = w.start
            cur.append((w.word.strip(), w.start, w.end))
            last_end = w.end
    flush()
    json.dump({"src": os.path.basename(src), "audio": wav, "utterances": uts},
              open(js, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[{vid}] {len(uts)} utterances in {time.time()-t0:.0f}s "
          f"(total speech ~{sum(u['end']-u['start'] for u in uts)/60:.1f} min)")

if __name__ == "__main__":
    main(sys.argv[1])
