import sys, time, os, glob, numpy as np, torch
sys.path.insert(0, r"D:\DHONI")
for f in glob.glob(r"D:\dhoni-data\tts\cache\*"):
    try: os.remove(f)
    except: pass
from brain import tts

OUT_DIR = r"D:\dhoni-data\tts\rvc\onnx"
os.makedirs(OUT_DIR, exist_ok=True)
FP32 = os.path.join(OUT_DIR, "net_g_v2_fp32.onnx")
INT8 = os.path.join(OUT_DIR, "net_g_v2_int8.onnx")

# 1) load engine (warm)
t = time.time(); tts.synth("Loading the voice conversion engine anew for this export run tonight."); print("warm: %.1fs" % (time.time()-t))
eng = tts._rvc
net_g = eng.vc.net_g
net_g.eval().float()

# 2) capture real net_g inputs (calibration) via 3 different sentences
cap = []
orig_infer = net_g.infer
def cap_infer(*a, **k):
    cap.append([x.detach().clone() if torch.is_tensor(x) else x for x in a])
    return orig_infer(*a, **k)
net_g.infer = cap_infer
texts = [
    "Capturing real feature tensors for tonight's first calibration sample batch.",
    "A second distinct sentence provides another pitch distribution for calibration.",
    "Finally a third fresh example completes the representative calibration set now.",
]
for tx in texts:
    tts.synth(tx)
del net_g.infer  # restore class method before export
print("captured %d batches, T=%s" % (len(cap), [int(c[1][0]) for c in cap]))

# 3) export fp32
class NetGWrapper(torch.nn.Module):
    def __init__(self, m): super().__init__(); self.m = m
    def forward(self, phone, lengths, pitch, nsff0, sid):
        return self.m.infer(phone, lengths, pitch, nsff0, sid)[0]

eg = cap[0]
ex = tuple(x for x in eg[:5])
wrap = NetGWrapper(net_g).eval()
with torch.no_grad():
    Tp = torch.export.Dim("Tp", min=8)
    Tf = torch.export.Dim("Tf", min=8)
    Tf2 = torch.export.Dim("Tf2", min=8)
    torch.onnx.export(
        wrap, ex, FP32,
        input_names=["phone", "lengths", "pitch", "nsff0", "sid"],
        output_names=["audio"],
        dynamic_shapes={"phone": {1: Tp}, "lengths": {}, "pitch": {1: Tf}, "nsff0": {1: Tf2}, "sid": {}},
        opset_version=18, do_constant_folding=True, dynamo=True,
    )
print("exported fp32: %.1f MB" % (os.path.getsize(FP32)/1e6))

# 4) verify + bench fp32 ORT vs torch
import onnxruntime as ort
so = ort.SessionOptions(); so.intra_op_num_threads = 8; so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
sess = ort.InferenceSession(FP32, so, providers=["CPUExecutionProvider"])

def feeds(b):
    return {"phone": b[0].numpy(), "lengths": b[1].numpy(), "pitch": b[2].numpy(),
            "nsff0": b[3].numpy(), "sid": b[4].numpy()}

with torch.no_grad():
    t0 = time.perf_counter(); torch_out = net_g.infer(*eg[:5])[0]; t_torch = time.perf_counter()-t0
t0 = time.perf_counter(); onnx_out = sess.run(None, feeds(eg))[0]; t_onnx = time.perf_counter()-t0
d = np.abs(torch_out.numpy() - onnx_out)
snr = 10*np.log10((torch_out.numpy()**2).mean() / max((d**2).mean(), 1e-20))
print("fp32: torch %.2fs | ort %.2fs | maxdiff %.5f snr %.1fdB" % (t_torch, t_onnx, d.max(), snr))

# 5) int8 quantization moved to lean_quant.py (separate low-memory process)
print("SKIP int8 here")
