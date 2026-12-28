#!/usr/bin/env python3
"""고친 구간만 다시 내보내 원래 영상에 끼운다. 다시 압축하지 않는다. 소리는 원래 영상 것을 쓴다.

join.py <원래.mp4> <새 구간.mp4> --at 시작프레임 -o <출력.mp4>
원래 영상의 자르는 자리는 키프레임이어야 한다(아니면 알려 준다).
"""
import argparse, os, subprocess as sp, sys
import numpy as np
from common import FPS, die


def run(c):
    r = sp.run(c, capture_output=True, text=True)
    if r.returncode: die(r.stderr[-400:])
    return r.stdout


def frames(f): return int(run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=nb_frames", "-of", "csv=p=0", f]).strip(",\n"))


def iskey(f, k):
    x = run(["ffprobe", "-v", "error", "-select_streams", "v", "-read_intervals", f"{max(k / FPS - 3, 0):.3f}%{k / FPS + 3:.3f}", "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", f]).split()
    K = [round(float(l.split(",")[0]) * FPS) for l in x if "K" in l.split(",")[1]]; return k in K, K


def join(src, new, at, out):
    T, n = frames(src), frames(new)
    if at + n > T: die(f"새 구간이 원래 영상보다 깁니다: {at}+{n} > {T}")
    P = [(src, 0, at)] * (at > 0) + [(new, 0, n)] + [(src, at + n, T - at - n)] * (at + n < T)
    for f, a, _ in P:
        if a:
            ok, K = iskey(f, a)
            if not ok: die(f"{a}프레임은 키프레임이 아닙니다. 가까운 키프레임에 맞춰 새 구간을 다시 내보내세요: {K}")
    tmp = []; txt = out + ".txt"
    with open(txt, "w") as w:
        for i, (f, a, k) in enumerate(P):
            o = f"{os.path.abspath(out)}.p{i}.mp4"; tmp.append(o)
            run(["ffmpeg", "-v", "error", "-y"] + (["-ss", f"{(a + .2) / FPS:.6f}"] if a else []) + ["-i", f, "-map", "0:v:0", "-c", "copy", "-frames:v", str(k), "-bsf:v", "setts=pts=PTS-STARTPTS:dts=DTS-STARTPTS", "-avoid_negative_ts", "disabled", "-video_track_timescale", "30000", o]); w.write(f"file '{o}'\nduration {k / FPS:.9f}\n")
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", txt, "-i", src, "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-video_track_timescale", "30000", "-movflags", "+faststart", out]); [os.remove(x) for x in tmp + [txt]]
    p = np.sort([int(v.strip(",")) for v in run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=pts", "-of", "csv=p=0", out]).split()]); d = set(np.diff(p).tolist())
    if len(p) != T or d != {1001}: die(f"이은 결과가 고르지 않습니다: {len(p)}/{T}프레임, 간격 {sorted(d)[:5]}")
    print(f"{T}프레임, 간격 일정 → {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument("src"); p.add_argument("new"); p.add_argument("--at", type=int, required=True); p.add_argument("-o", "--out", required=True); z = p.parse_args()
    if os.path.exists(z.out): die("이미 있는 파일입니다: " + z.out)
    join(z.src, z.new, z.at, z.out)
