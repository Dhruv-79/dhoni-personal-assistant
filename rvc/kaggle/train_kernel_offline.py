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

inp = [d for d in glob.glob("/kaggle/input/*") if "offline" in d.lower()]
assert inp, "offline bundle not mounted"
IN = inp[0]

whl = os.path.join(IN, "wheels")
if not os.path.isdir(whl):
    os.makedirs("wheels", exist_ok=True)
    zipfile.ZipFile(os.path.join(IN, "wheels.zip")).extractall("wheels")
    whl = os.path.join(W, "wheels")
pkgs = ("praat-parselmouth faiss-cpu tensorboard tensorboard-data-server "
        "absl-py grpcio markdown markupsafe packaging protobuf setuptools "
        "werkzeug future typing-extensions ffmpeg-python")
sh('pip install -q --no-index --no-deps --find-links "%s" %s' % (whl, pkgs))

def find(name):
    p = os.path.join(IN, name)
    if os.path.exists(p):
        return p
    g = glob.glob(os.path.join(IN, "**", name), recursive=True)
    assert g, name + " not found in bundle"
    return g[0]

zipfile.ZipFile(find("rvc_code.zip")).extractall("rvc")
os.chdir(os.path.join(W, "rvc"))
zipfile.ZipFile(find("assets_pack.zip")).extractall(".")
zipfile.ZipFile("mute.zip").extractall("logs")
assert os.path.exists("assets/hubert_base/pytorch_model.bin"), "hubert missing"
assert os.path.exists("assets/rmvpe/rmvpe.pt"), "rmvpe missing"
assert os.path.exists("assets/pretrained_v2/f0G48k.pth"), "pretrain missing"
assert os.path.exists("logs/mute/0_gt_wavs/mute48k.wav"), "mute missing"

zs = sorted(glob.glob("/kaggle/input/*/dhoni_dataset.zip"))
assert zs, "dhoni_dataset.zip not mounted"
os.makedirs("dataset/dhoni", exist_ok=True)
zipfile.ZipFile(zs[0]).extractall("dataset/dhoni")
clips = [f for f in os.listdir("dataset/dhoni") if f.endswith(".wav")]
assert len(clips) == 23, "expected 23 clips, got %d" % len(clips)

os.makedirs("logs/dhoni", exist_ok=True)
sh('python -m train.preprocess "dataset/dhoni" 48000 4 "logs/dhoni" False 3.0')
sh('python -m train.dataset.extract_f0 cuda 1 0 0 "logs/dhoni" True')
sh('python -m train.dataset.extract_hubert_feature cuda 1 0 0 "logs/dhoni" v2 True')
shutil.copy(os.path.join(W, "make_filelist.py"), "make_filelist.py")
sh("python make_filelist.py")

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
