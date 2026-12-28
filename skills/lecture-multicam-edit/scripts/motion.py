#!/usr/bin/env python3
"""화면 녹화가 움직이는 순간을 찾는다. 녹음 시계·음성 파형처럼 되풀이해 바뀌는 칸은 뺀다.

motion.py <화면녹화> -o motion.json [--start 0 --dur 초] [--jobs 4] [--ignore x0,y0,x1,y1 ...]
좌표는 960x540 기준. 결과: moves=[시작, 끝, 최대 변화 화소, 표본 수](화면 녹화 시각),
corner=[시각, 왼쪽 아래 가림%, 오른쪽 아래 가림%](얼굴 원 자리에 글자·그림이 있는 정도).
"""
import argparse, concurrent.futures as cf, json, subprocess as sp
from collections import Counter
import numpy as np
from common import die

W, H, C, HZ = 960, 540, 20, 5
yy, xx = np.mgrid[0:H, 0:W]
RING = [(xx - cx) ** 2 + (yy - 460.5) ** 2 <= 61 ** 2 for cx in (79.5, 880.5)]


def part(a):
    f, t0, dur, ign = a
    p = sp.Popen(["nice", "ffmpeg", "-v", "error", "-threads", "3", "-ss", f"{t0:.3f}", "-t", f"{dur + .4:.3f}", "-i", f, "-map", "0:v:0", "-an", "-vf", f"fps={HZ},scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "-"], stdout=sp.PIPE, bufsize=W * H * 4)
    o, corner, prev, i = [], [], None, 0
    while True:
        b = p.stdout.read(W * H)
        if len(b) < W * H: break
        v = np.frombuffer(b, np.uint8).reshape(H, W)
        if prev is not None:
            d = np.maximum(v, prev) - np.minimum(v, prev) > 20
            for x0, y0, x1, y1 in ign: d[y0:y1, x0:x1] = 0
            g = np.add.reduceat(np.add.reduceat(d.astype(np.int32), np.arange(0, H, C), 0), np.arange(0, W, C), 1); y, x = np.nonzero(g)
            o.append((t0 + i / HZ, {(int(a), int(b)): int(g[a, b]) for a, b in list(zip(y, x))[:60]}, int(g.sum()), len(y)))
        if i % (HZ * 2) == 0:
            z = v.astype(np.int16); e = np.zeros((H, W), bool); e[:, :-1] |= np.abs(np.diff(z, axis=1)) > 18; e[:-1] |= np.abs(np.diff(z, axis=0)) > 18
            corner.append([round(t0 + i / HZ, 2), *[round(float(e[r].mean() * 100), 1) for r in RING]])
        prev = v; i += 1
    p.wait(); return o, corner


def runs(S, repeat=28, th=12, gap=1.0):
    """앞뒤 20초(표본 100개씩) 동안 28번 넘게 바뀐 칸은 시계·파형으로 보고 뺀다."""
    n = len(S); N = HZ * 20; small = [k <= 14 for *_, k in S]; cnt = Counter(); M = np.zeros(n); anim = 0
    for i in range(min(N, n)):
        if small[i]: cnt.update(S[i][1].keys())
    for i in range(n):
        if i:
            if i + N - 1 < n and small[i + N - 1]: cnt.update(S[i + N - 1][1].keys())
            if i - N - 1 >= 0 and small[i - N - 1]: cnt.subtract(S[i - N - 1][1].keys())
        rep = {k for k in S[i][1] if cnt[k] >= repeat}; anim += bool(rep)
        M[i] = S[i][2] if S[i][3] >= 40 else sum(c for k, c in S[i][1].items() if k not in rep)
    o = []
    for i in np.where(M >= th)[0]:
        t = S[i][0]
        if o and t - o[-1][1] <= gap: o[-1][1] = t; o[-1][2].append(i)
        else: o.append([t, t, [i]])
    R = []
    for a, b, I in o:
        if len(I) <= 2 and min(S[i][3] for i in I) >= 20 and max(M[i] for i in I) < 700: continue     # 키프레임 압축 깜빡임
        R.append([round(a - 1 / HZ, 2), round(b, 2), int(max(M[i] for i in I)), len(I)])
    # 같은 자리에서만 되풀이되는 작은 변화(10초마다 바뀌는 시계 숫자, 깜빡이는 아이콘)
    T = np.array([x[0] for x in S]); U = []
    for a, b, *_ in R:
        i, j = np.searchsorted(T, a + .1), np.searchsorted(T, b + .1); U.append(set().union(*[S[k][1].keys() for k in range(i, max(j, i + 1)) if k < n]))
    where = {}
    for (a, *_), u in zip(R, U):
        if len(u) <= 12:
            for k in u: where.setdefault(k, set()).add(int(a // 60))
    habit = {k for k, m in where.items() if len(m) >= 5}
    return [r for r, u in zip(R, U) if not u or not u <= habit], anim, habit


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("src"); p.add_argument("-o", "--out", required=True); p.add_argument("--start", type=float, default=0); p.add_argument("--dur", type=float); p.add_argument("--jobs", type=int, default=4); p.add_argument("--ignore", nargs="*", default=[])
    z = p.parse_args(); D = z.dur
    if not D:
        r = sp.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", z.src], capture_output=True, text=True)
        if r.returncode: die("파일을 읽지 못했습니다: " + r.stderr[-200:])
        D = float(r.stdout) - z.start
    ign = [tuple(int(v) for v in s.split(",")) for s in z.ignore]; n = max(1, round(D / 600)); S, K = [], []
    with cf.ThreadPoolExecutor(z.jobs) as ex:
        for o, c in ex.map(part, [(z.src, z.start + D * i / n, D / n, ign) for i in range(n)]):
            S += [x for x in o if not S or x[0] > S[-1][0] + .05]; K += [x for x in c if not K or x[0] > K[-1][0] + .5]
    if not S: die("읽은 화면이 없습니다.")
    R, an, hb = runs(S); hb = sorted((x * C, y * C) for y, x in hb)
    json.dump(dict(src=z.src, start=z.start, dur=round(D, 2), moves=R, corner=K, ignored_cells=hb), open(z.out, "w"))
    print(f"표본 {len(S)}개({S[0][0]:.1f}~{S[-1][0]:.1f}초), 움직임 {len(R)}덩어리 {sum(b - a for a, b, *_ in R):.0f}초, 시계·파형 칸이 있던 표본 {an}개")
    if hb: print("늘 깜빡여서 뺀 칸(960x540, 20px 칸의 왼쪽 위). 화면에서 시계·아이콘 자리가 맞는지 확인:", hb)
