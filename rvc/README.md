# MS Dhoni voice (RVC v2)

Private voice-clone overlay for DHONI's TTS output. 100% free tier, local-only data.

## Flow

1. **Dataset** — user-supplied interview videos → `scripts/step1_transcribe.py` (faster-whisper) → `scripts/step2_cluster.py` (SpeechBrain ECAPA + KMeans, keeps the Dhoni cluster, cuts interviewers) → `scripts/step3_export.py` → ~23 clean clips / ~28 min → zip.
2. **Train on Kaggle free T4** (new accounts need one-time phone verification for GPU; GPU kernels that use internet get cancelled on unverified accounts, so the kernel is fully offline):
   - dataset upload: zip from step 1 (`dhoni_dataset.zip`)
   - offline bundle: `kaggle/pack_offline.py` packs repo code + hubert/rmvpe/pretrained/mute assets + py3.13 Linux wheels → uploaded as a Kaggle dataset
   - `kaggle/train_kernel_offline.py` — preprocess → rmvpe f0 → HuBERT → filelist (`scripts/make_filelist.py`) → 300 epochs bs8 v2/48k → faiss index → `dhoni_rvc_model.zip`
   - `kaggle/upload_push.ps1` (init/upload/push), `kaggle/poller.ps1` (status poll + auto-download)
3. **Output** — `dhoni_rvc_model.zip` (latest `G_*.pth` + `config.json` + `*.index`) lands in `D:\dhoni-data\tts\rvc\weights\`.
4. **Alternate path** — `notebook/dhoni_rvc_colab.ipynb` (Colab T4, needs a Google login).

## Constraints (measured)

- Local CPU training: ~21 s/iter → 300 epochs ≈ 20 days — not viable on EMPEROR-79.
- Kaggle free tier: 30 GPU-hours/week; this job ≈ 1–3 h.
- Model is for private local use in DHONI only — never publish or use to impersonate.
- Voice-path integration (engine toggle: fast Piper default / Dhoni mask on command) lands at test time.

5. **Inference latency (CPU)** - `scripts/export_onnx.py` converts the infer checkpoint to `D:\dhoni-data\tts\rvc\onnx\net_g_v2_fp32.onnx` (dynamic T, opset 18; ONNX-vs-torch SNR 9.6 dB >= 9.4 dB natural seed-jitter baseline; ORT fp32 ~1.8x torch on EMPEROR-79; int8 quantization rejected - slower and lower SNR on this CPU). Two source patches are required in the runtime clone (`D:\dhoni-data\tts\rvc\rvc`) for export: `infer/module/attentions.py` relative-position helpers rewritten with `torch.cat` + computed zeros instead of `F.pad`/`int(length)` (broke dynamic shapes), and `infer/module/models.py` `_f02sine` arange gets `dtype=f0.dtype` (ONNX Mul is type-strict). With threads=8, 0.1s pipeline pad and silence trim: reply latency 16-18 s -> ~7 s per sentence (`brain/tts.py` selects backend via `rvc_backend` in config).
