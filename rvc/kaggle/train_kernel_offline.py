import glob
import os
import re
import shutil
import subprocess
import sys
import zipfile

def sh(cmd):
    print("+", cmd, flush=True)
    r = subprocess.run(cmd, shell=True)
    if r.returncode != 0:
        sys.exit("FAILED: " + cmd)

os.environ["RVC_CUDA_GRAPH"] = "0"
W = os.getcwd()

import torch
print("cuda:", torch.cuda.is_available(), flush=True)
assert torch.cuda.is_available(), "GPU not attached - Kaggle phone verification needed"

cands = []
for pat in ("/kaggle/input/*offline*", "/kaggle/input/datasets/*/*offline*",
            "/kaggle/input/datasets/*offline*", "/kaggle/input/*/*offline*"):
    cands += [d for d in glob.glob(pat) if os.path.isdir(d)]
assert cands, "offline bundle not mounted; input tree=" + repr(glob.glob("/kaggle/input/**", recursive=True)[:40])
IN = cands[0]

whl = os.path.join(IN, "wheels")
if not os.path.isdir(whl):
    os.makedirs("wheels", exist_ok=True)
    zipfile.ZipFile(os.path.join(IN, "wheels.zip")).extractall("wheels")
    whl = os.path.join(W, "wheels")
pkgs = ("praat-parselmouth faiss-cpu tensorboard tensorboard-data-server "
        "absl-py grpcio markdown markupsafe packaging protobuf setuptools "
        "werkzeug future typing-extensions ffmpeg-python "
        "av tqdm pyyaml torchaudio")
sh('pip install -q --no-index --no-deps --find-links "%s" %s' % (whl, pkgs))

def extract_into(name, dest):
    d = os.path.join(IN, name)
    if os.path.isdir(d):
        for item in os.listdir(d):
            s = os.path.join(d, item)
            t = os.path.join(dest, item)
            if os.path.isdir(s):
                shutil.copytree(s, t, dirs_exist_ok=True)
            else:
                os.makedirs(dest, exist_ok=True)
                shutil.copy2(s, t)
    else:
        zipfile.ZipFile(os.path.join(IN, name + ".zip")).extractall(dest)

extract_into("rvc_code", "rvc")
os.chdir(os.path.join(W, "rvc"))
extract_into("assets_pack", ".")
mute_src = None
for cand in ("mute/mute", "mute"):
    if os.path.isdir(os.path.join(cand, "0_gt_wavs")):
        mute_src = cand
        break
assert mute_src, "mute source not found; tree=" + repr(os.listdir("mute") if os.path.isdir("mute") else "no mute dir")
shutil.copytree(mute_src, "logs/mute", dirs_exist_ok=True)
assert os.path.exists("assets/hubert_base/pytorch_model.bin"), "hubert missing"
assert os.path.exists("assets/rmvpe/rmvpe.pt"), "rmvpe missing"
assert os.path.exists("assets/pretrained_v2/f0G48k.pth"), "pretrain missing"
assert os.path.exists("logs/mute/0_gt_wavs/mute48k.wav"), "mute missing"

ds_dirs = glob.glob("/kaggle/input/datasets/*/dhoni-rvc-dataset")
assert ds_dirs, "dhoni-rvc-dataset not mounted"
os.makedirs("dataset/dhoni", exist_ok=True)
for f in glob.glob(os.path.join(ds_dirs[0], "*.wav")):
    shutil.copy2(f, "dataset/dhoni/")
clips = [f for f in os.listdir("dataset/dhoni") if f.endswith(".wav")]
assert len(clips) == 23, "expected 23 clips, got %d" % len(clips)

os.makedirs("logs/dhoni", exist_ok=True)
sh('python -m train.preprocess "dataset/dhoni" 48000 4 "logs/dhoni" False 3.0')
sh('python -m train.dataset.extract_f0 cuda 1 0 0 "logs/dhoni" True')
sh('python -m train.dataset.extract_hubert_feature cuda 1 0 0 "logs/dhoni" v2 True')
import copy, json, random
from pathlib import Path
now_dir = os.getcwd()
exp_dir = os.path.join(now_dir, "logs", "dhoni")
gt_wavs_dir = os.path.join(exp_dir, "0_gt_wavs")
feature_dir = os.path.join(exp_dir, "3_feature768")
f0_dir = os.path.join(exp_dir, "2a_f0")
f0nsf_dir = os.path.join(exp_dir, "2b-f0nsf")
names = (
    {n.split(".")[0] for n in os.listdir(gt_wavs_dir)}
    & {n.split(".")[0] for n in os.listdir(feature_dir)}
    & {n.split(".")[0] for n in os.listdir(f0_dir)}
    & {n.split(".")[0] for n in os.listdir(f0nsf_dir)}
)
assert names, "no valid audio after preprocess/extract"
sr2, fea_dim, speaker_id = "48k", 768, 0
opt = []
for name in sorted(names):
    opt.append("%s|%s|%s|%s|%s" % (
        os.path.join(gt_wavs_dir, name + ".wav").replace("\\", "\\\\"),
        os.path.join(feature_dir, name + ".npy").replace("\\", "\\\\"),
        os.path.join(f0_dir, name + ".wav.npy").replace("\\", "\\\\"),
        os.path.join(f0nsf_dir, name + ".wav.npy").replace("\\", "\\\\"),
        speaker_id))
mute = os.path.join(now_dir, "logs", "mute")
for _ in range(2):
    opt.append("%s|%s|%s|%s|%s" % (
        os.path.join(mute, "0_gt_wavs", "mute%s.wav" % sr2).replace("\\", "\\\\"),
        os.path.join(mute, "3_feature%s" % fea_dim, "mute.npy").replace("\\", "\\\\"),
        os.path.join(mute, "2a_f0", "mute.wav.npy").replace("\\", "\\\\"),
        os.path.join(mute, "2b-f0nsf", "mute.wav.npy").replace("\\", "\\\\"),
        speaker_id))
random.shuffle(opt)
with open(os.path.join(exp_dir, "filelist.txt"), "w", encoding="utf8") as f:
    f.write("\n".join(opt))
config_data = copy.deepcopy(json.load(open(os.path.join(now_dir, "configs", "v2", "48k.json"), encoding="utf8")))
config_data.pop("speaker_info", None)
with open(os.path.join(exp_dir, "config.json"), "w", encoding="utf8") as f:
    json.dump(config_data, f, ensure_ascii=False, indent=4, sort_keys=True)
    f.write("\n")
print("filelist lines:", len(opt), flush=True)

sh("python -m train.train -e dhoni -sr 48k -f0 1 -bs 8 -g 0 -te 300 -se 50 "
   "-pg assets/pretrained_v2/f0G48k.pth -pd assets/pretrained_v2/f0D48k.pth "
   "-l 1 -c 1 -sw 1 -v v2")
sh('python -m train.train_index dhoni v2 "assets/indices" 4 auto')

gs = glob.glob("logs/dhoni/G_*.pth")
assert gs, "no checkpoints produced"
gs.sort(key=lambda p: int(re.search(r"G_(\d+)\.pth", os.path.basename(p)).group(1)))
latest = gs[-1]
idx = glob.glob("logs/dhoni/*.index")
assert idx, "no index produced"
with zipfile.ZipFile(os.path.join(W, "dhoni_rvc_model.zip"), "w", zipfile.ZIP_DEFLATED) as z:
    z.write(latest, os.path.basename(latest))
    z.write("logs/dhoni/config.json", "config.json")
    for i in idx:
        z.write(i, os.path.basename(i))
print("DONE packaged:", latest, idx, flush=True)
