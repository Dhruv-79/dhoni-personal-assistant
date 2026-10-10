"""Step 2: ECAPA embeddings per utterance -> global speaker clusters -> Dhoni cut.

Outputs: work/segments.csv (all utterances w/ cluster+text), work/report.md
(samples per cluster so Dhruv can confirm which cluster = Dhoni)."""
import sys, os, json, csv, glob, time
import numpy as np

WORK = r"D:\dhoni-data\tts\rvc\work"
RAW = r"D:\dhoni-data\tts\rvc\raw"
OUT = r"D:\dhoni-data\tts\rvc\dataset_raw"

def load_audio_16k(path):
    import wave
    with wave.open(path) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return a.astype(np.float32) / 32768.0

def main():
    t0 = time.time()
    from speechbrain.inference.speaker import EncoderClassifier
    from speechbrain.utils.fetching import LocalStrategy
    enc = EncoderClassifier.from_hparams(
        source="speechbrain/spkrec-ecapa-voxceleb",
        savedir=os.path.join(WORK, "ecapa"),
        local_strategy=LocalStrategy.COPY)
    all_ut = []
    for jsf in sorted(glob.glob(os.path.join(WORK, "*.segs.json"))):
        d = json.load(open(jsf, encoding="utf-8"))
        audio = load_audio_16k(d["audio"])
        for u in d["utterances"]:
            a = audio[int(u["start"] * 16000):int(u["end"] * 16000)]
            if len(a) < 16000 * 0.6:
                continue
            all_ut.append({**u, "vid": os.path.basename(jsf).split(".")[0],
                           "wav": d["audio"], "audio": a})
    print(f"{len(all_ut)} utterances embedded-ready, {time.time()-t0:.0f}s")

    import torch
    embs = []
    for i, u in enumerate(all_ut):
        with torch.no_grad():
            w = torch.from_numpy(u["audio"]).unsqueeze(0)
            e = enc.encode_batch(w).squeeze().numpy()
        embs.append(e / (np.linalg.norm(e) + 1e-9))
        if i % 100 == 0:
            print(f"  embed {i}/{len(all_ut)}")
    X = np.stack(embs)

    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score
    best = (None, -1, None)
    for k in range(2, 6):
        lab = KMeans(n_clusters=k, n_init=10, random_state=0).fit_predict(X)
        sc = silhouette_score(X, lab, sample_size=min(4000, len(X)), random_state=0)
        print(f"  k={k} silhouette {sc:.3f}")
        if sc > best[1]:
            best = (lab, sc, k)
    lab, sc, k = best
    print(f"chosen k={k} (silhouette {sc:.3f})")

    # biggest total-duration cluster = likely Dhoni (guest dominates interviews)
    durs = {}
    for u, c in zip(all_ut, lab):
        durs[c] = durs.get(c, 0) + (u["end"] - u["start"])
    dhoni = max(durs, key=durs.get)
    print("cluster durations (min):",
          {c: round(d / 60, 1) for c, d in sorted(durs.items())}, "-> Dhoni candidate:", dhoni)

    # label every utterance with time-coded text, split Dhoni vs rest
    rows = []
    for u, c in zip(all_ut, lab):
        rows.append({"vid": u["vid"], "start": u["start"], "end": u["end"],
                     "cluster": int(c), "is_dhoni": bool(c == dhoni),
                     "text": u["text"]})
    with open(os.path.join(WORK, "segments.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # report: samples per cluster for confirmation
    rep = [f"# Speaker clusters (k={k}, silhouette {sc:.3f})\n",
           f"Biggest cluster by duration = **candidate Dhoni** "
           f"({durs[dhoni]/60:.1f} min of {sum(durs.values())/60:.1f} min total)\n"]
    for c in sorted(durs, key=lambda x: -durs[x]):
        samples = [r for r in rows if r["cluster"] == c]
        rep.append(f"\n## Cluster {c} — {durs[c]/60:.1f} min, {len(samples)} utts "
                   f"{'**DHONI CANDIDATE**' if c == dhoni else ''}\n")
        for r in samples[:12]:
            rep.append(f"- [{r['vid']} {r['start']:.0f}s] {r['text'][:110]}")
    open(os.path.join(WORK, "report.md"), "w", encoding="utf-8").write("\n".join(rep))
    print(f"done in {time.time()-t0:.0f}s -> segments.csv + report.md")

if __name__ == "__main__":
    main()
