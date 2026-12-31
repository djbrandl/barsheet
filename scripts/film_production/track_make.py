"""A track of a clip: a video as long as the clip that keeps its motion and drops its looks. Run by the desk (desk/track_runs.py) with ComfyUI's own Python, which
has torch, OpenCV and ultralytics; nothing in ComfyUI's folder is written.

    <ComfyUI's python> track_make.py CLIP OUT --kind depth|skeleton|motion --home COMFYUI [--caption TOP BOTTOM]

depth: how near each spot is, one scale for a whole shot (Depth Anything V2 Large). skeleton: each person's limbs and joints (YOLO11 pose; no hands, no feet).
motion: spots that are followed, each with a tail of its last half second. It prints `progress 0.42` as it goes, and `NO: why` with exit 3 for what the director can mend."""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

AUX = "custom_nodes/comfyui_controlnet_aux"
DEPTH = f"{AUX}/ckpts/depth-anything/Depth-Anything-V2-Large/depth_anything_v2_vitl.pth"
POSE = "models/ultralytics/pose/yolo11m-pose.pt"
BONES = [(5, 7), (7, 9), (6, 8), (8, 10), (5, 6), (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (0, 5), (0, 6), (0, 1), (0, 2), (1, 3), (2, 4)]
SURE = 0.4  # a joint found with less is not drawn
TAIL = 12  # pictures
NEW_SHOT = 0.7  # how far the colours of two pictures differ where a new shot begins


class No(Exception):
    """Why there is no track, in words for the director."""


def told(done: float) -> None:
    print(f"progress {done:.3f}", flush=True)


def pictures(clip: Path, folder: Path) -> tuple[np.ndarray, float]:
    """(every picture of the clip, on disk: a long one does not fit in memory; its pictures a second)."""
    cap = cv2.VideoCapture(str(clip))
    w, h, fps, raw, n = int(cap.get(3)), int(cap.get(4)), cap.get(5), folder / "pictures", 0
    with open(raw, "wb") as f:
        while (got := cap.read())[0]:
            f.write(got[1].tobytes())
            n += 1
    cap.release()
    if not n:
        raise No("The clip does not open.")
    return np.memmap(raw, np.uint8, "r", shape=(n, h, w, 3)), fps


def shots(v) -> list[int]:
    """Where each shot begins, and the end: the tracks start afresh there."""
    was, out = None, [0]
    for i, x in enumerate(v):
        now = cv2.calcHist([cv2.cvtColor(cv2.resize(x, (160, 90)), cv2.COLOR_BGR2HSV)], [0, 1, 2], None, [8, 8, 8], [0, 180, 0, 256, 0, 256]).flatten()
        now /= now.sum()
        if was is not None and np.abs(now - was).sum() > NEW_SHOT:
            out.append(i)
        was = now
    return [*out, len(v)]


def hue(at: float, value: int = 255) -> tuple:
    return tuple(int(c) for c in cv2.cvtColor(np.uint8([[[int(at * 179), 255, value]]]), cv2.COLOR_HSV2BGR)[0, 0])


def depth(v, at, home, caption, folder):
    import torch
    sys.path.insert(0, str(home / AUX / "src"))
    from custom_controlnet_aux.depth_anything_v2.dpt import DepthAnythingV2
    if not torch.cuda.is_available():
        raise No("A depth track needs the graphics card, and ComfyUI's Python does not find it.")
    net = DepthAnythingV2(encoder="vitl", features=256, out_channels=[256, 512, 1024, 1024])
    net.load_state_dict(torch.load(home / DEPTH, map_location="cpu", weights_only=True))
    net = net.cuda().eval()
    near = np.memmap(folder / "near", np.float16, "w+", shape=v.shape[:3])
    with torch.no_grad():
        for i, x in enumerate(v):
            one = net.infer_image(np.array(x), 518, 1.0)
            if caption:  # its letters go to the far background
                a, b = (int(y * len(one)) for y in caption)
                far, close = np.percentile(one, (1, 99))
                rows = one[a:b]
                rows[rows < far + 0.2 * (close - far)] = far
            near[i] = one
            told(0.95 * (i + 1) / len(v))
    for a, b in zip(at, at[1:]):  # one scale for a whole shot, so that near and far do not flicker
        lo, hi = np.percentile(near[a:b, ::4, ::4].astype(np.float32), (0.5, 99.5))
        for x in near[a:b]:
            yield cv2.cvtColor((np.clip((x.astype(np.float32) - lo) / max(hi - lo, 1e-6), 0, 1) * 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


def skeleton(v, at, home, caption, folder):
    from ultralytics import YOLO
    net, seen = YOLO(str(home / POSE)), 0
    for i, x in enumerate(v):
        got = net.predict(np.array(x), verbose=False, conf=0.35, imgsz=960)[0]
        pic, thick = np.zeros_like(x), max(3, x.shape[0] // 140)
        people = got.keypoints.data.cpu().numpy() if got.keypoints is not None and len(got.boxes) else []
        seen += bool(len(people))
        for k in people:
            k[(k[:, :2] < 1).all(1), 2] = 0  # a joint in the corner was not found
            for n, (p, q) in enumerate(BONES):
                if k[p, 2] > SURE and k[q, 2] > SURE:
                    cv2.line(pic, tuple(map(int, k[p, :2])), tuple(map(int, k[q, :2])), hue(n / len(BONES)), thick, cv2.LINE_AA)
            for p in k[k[:, 2] > SURE]:
                cv2.circle(pic, (int(p[0]), int(p[1])), thick, (255, 255, 255), -1, cv2.LINE_AA)
        told((i + 1) / len(v))
        yield pic
    if seen < len(v) / 2:
        raise No(f"A person is found in only {seen} of its {len(v)} pictures, so a skeleton would say too little. Use its depth.")


def motion(v, at, home, caption, folder):
    H, W = v.shape[1:3]
    gap, done = max(H // 24, 4), 0
    flow = dict(winSize=(21, 21), maxLevel=4)
    for a, b in zip(at, at[1:]):
        spots, was = [], None
        for x in v[a:b]:
            now = cv2.cvtColor(np.array(x), cv2.COLOR_BGR2GRAY)
            if spots:
                p0 = np.float32([t[-1] for t in spots]).reshape(-1, 1, 2)
                p1, ok, _ = cv2.calcOpticalFlowPyrLK(was, now, p0, None, **flow)
                back, ok2, _ = cv2.calcOpticalFlowPyrLK(now, was, p1, None, **flow)
                sure = (np.abs(back - p0).reshape(-1, 2).max(1) < 1.5) & (ok.ravel() == 1) & (ok2.ravel() == 1)
                spots = [[*t, tuple(q)][-TAIL:] for t, q, o in zip(spots, p1.reshape(-1, 2), sure) if o and 0 <= q[0] < W and 0 <= q[1] < H]
            free = np.full_like(now, 255)
            if caption:
                free[int(caption[0] * H):int(caption[1] * H)] = 0
            for t in spots:
                cv2.circle(free, tuple(map(int, t[-1])), gap, 0, -1)
            new = cv2.goodFeaturesToTrack(now, 500, 0.005, gap, mask=free)
            spots += [[tuple(q)] for q in (new.reshape(-1, 2) if new is not None else [])]
            pic = np.zeros_like(x)
            for t in spots:
                c = hue(t[0][0] / W)
                for k in range(1, len(t)):
                    cv2.line(pic, tuple(map(int, t[k - 1])), tuple(map(int, t[k])), tuple(z * k // len(t) for z in c), 2, cv2.LINE_AA)
                cv2.circle(pic, tuple(map(int, t[-1])), 3, c, -1, cv2.LINE_AA)
            was, done = now, done + 1
            told(done / len(v))
            yield pic


KINDS = {"depth": depth, "skeleton": skeleton, "motion": motion}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("clip", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--kind", choices=KINDS, required=True)
    ap.add_argument("--home", type=Path, required=True, help="ComfyUI's folder")
    ap.add_argument("--caption", type=float, nargs=2, metavar=("TOP", "BOTTOM"), help="a burned-in caption, as parts of the height")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory(dir=a.out.parent, ignore_cleanup_errors=True) as tmp:  # the desk's own folder: it goes with that when this is stopped
        v, fps = pictures(a.clip, Path(tmp))
        h, w = v.shape[1:3]
        to = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "-", "-c:v", "libx264", "-crf", "14",
                               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(a.out)], stdin=subprocess.PIPE)
        try:
            for x in KINDS[a.kind](v, shots(v), a.home, a.caption, Path(tmp)):
                to.stdin.write(np.ascontiguousarray(x).tobytes())
        finally:
            to.stdin.close()
            to.wait()
            del v
    if to.returncode:
        sys.exit("ffmpeg could not write the track")


if __name__ == "__main__":
    try:
        main()
    except No as exc:
        print(f"NO: {exc}", flush=True)
        sys.exit(3)
    except Exception as exc:  # torch's own is only known once it is imported
        if "out of memory" not in str(exc).lower():
            raise
        print("NO: The graphics card has no room for it now. Wait until ComfyUI has ended its render, then try again.", flush=True)
        sys.exit(3)
