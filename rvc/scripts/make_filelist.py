import copy
import json
import os
import random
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
# collision check: truncated keys must be unique per dir
for d in (gt_wavs_dir, feature_dir, f0_dir, f0nsf_dir):
    keys = [n.split(".")[0] for n in os.listdir(d)]
    assert len(keys) == len(set(keys)), "truncated-name collision in " + d

sr2 = "48k"
fea_dim = 768
speaker_id = 0
opt = []
missing = 0
for name in sorted(names):
    line = "%s|%s|%s|%s|%s" % (
        os.path.join(gt_wavs_dir, name + ".wav").replace("\\", "\\\\"),
        os.path.join(feature_dir, name + ".npy").replace("\\", "\\\\"),
        os.path.join(f0_dir, name + ".wav.npy").replace("\\", "\\\\"),
        os.path.join(f0nsf_dir, name + ".wav.npy").replace("\\", "\\\\"),
        speaker_id,
    )
    for p in line.split("|")[:4]:
        if not Path(p.replace("\\\\", "\\")).exists():
            missing += 1
    opt.append(line)
assert missing == 0, "missing files: %d" % missing

mute = os.path.join(now_dir, "logs", "mute")
for _ in range(2):
    opt.append(
        "%s|%s|%s|%s|%s"
        % (
            os.path.join(mute, "0_gt_wavs", "mute%s.wav" % sr2).replace("\\", "\\\\"),
            os.path.join(mute, "3_feature%s" % fea_dim, "mute.npy").replace("\\", "\\\\"),
            os.path.join(mute, "2a_f0", "mute.wav.npy").replace("\\", "\\\\"),
            os.path.join(mute, "2b-f0nsf", "mute.wav.npy").replace("\\", "\\\\"),
            speaker_id,
        )
    )
random.shuffle(opt)
with open(os.path.join(exp_dir, "filelist.txt"), "w", encoding="utf8") as f:
    f.write("\n".join(opt))

config_path = os.path.join(now_dir, "configs", "v2", "48k.json")
config_data = copy.deepcopy(json.load(open(config_path, encoding="utf8")))
config_data.pop("speaker_info", None)
with open(os.path.join(exp_dir, "config.json"), "w", encoding="utf8") as f:
    json.dump(config_data, f, ensure_ascii=False, indent=4, sort_keys=True)
    f.write("\n")

print("filelist lines:", len(opt), "(segments:", len(names), "+ 2 mute)")
print("config keys:", sorted(config_data.keys()))
