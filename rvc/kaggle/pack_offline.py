import os
import zipfile

R = r"D:\dhoni-data\tts\rvc\rvc"
OUT = r"D:\dhoni-data\tts\rvc\kaggle\offline"
os.makedirs(OUT, exist_ok=True)

# 1. rvc_code.zip - training-relevant source only
code_dirs = ["train", "infer", "configs", "i18n", "tools"]
skip_dir_names = {"__pycache__", "pymss", "pymss_core", "pymss_weights", ".git"}
with zipfile.ZipFile(os.path.join(OUT, "rvc_code.zip"), "w", zipfile.ZIP_DEFLATED) as z:
    for d in code_dirs:
        root = os.path.join(R, d)
        for dp, dns, fns in os.walk(root):
            dns[:] = [x for x in dns if x not in skip_dir_names]
            for fn in fns:
                fp = os.path.join(dp, fn)
                arc = os.path.relpath(fp, R)
                z.write(fp, arc)
    for fn in ["webui.py"]:
        fp = os.path.join(R, fn)
        if os.path.exists(fp):
            z.write(fp, fn)

# 2. assets_pack.zip - entries prefixed assets/ + mute.zip at root
files = [
    (os.path.join(R, "assets", "hubert_base", "pytorch_model.bin"), "assets/hubert_base/pytorch_model.bin"),
    (os.path.join(R, "assets", "hubert_base", "config.json"), "assets/hubert_base/config.json"),
    (os.path.join(R, "assets", "hubert_base", "preprocessor_config.json"), "assets/hubert_base/preprocessor_config.json"),
    (os.path.join(R, "assets", "rmvpe", "rmvpe.pt"), "assets/rmvpe/rmvpe.pt"),
    (os.path.join(R, "assets", "pretrained_v2", "f0G48k.pth"), "assets/pretrained_v2/f0G48k.pth"),
    (os.path.join(R, "assets", "pretrained_v2", "f0D48k.pth"), "assets/pretrained_v2/f0D48k.pth"),
    (os.path.join(R, "mute.zip"), "mute.zip"),
]
with zipfile.ZipFile(os.path.join(OUT, "assets_pack.zip"), "w", zipfile.ZIP_STORED) as z:
    for src, arc in files:
        assert os.path.exists(src), src
        z.write(src, arc)

# 3. metadata
import json
json.dump(
    {"title": "DHONI RVC offline bundle", "id": "dhruvshah79/dhoni-rvc-offline",
     "licenses": [{"name": "other"}]},
    open(os.path.join(OUT, "dataset-metadata.json"), "w", encoding="utf-8"), indent=2,
)

for f in sorted(os.listdir(OUT)):
    p = os.path.join(OUT, f)
    print(f, round(os.path.getsize(p) / 1024 / 1024, 1), "MB")
