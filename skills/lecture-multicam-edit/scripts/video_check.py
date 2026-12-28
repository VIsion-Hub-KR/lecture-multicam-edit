#!/usr/bin/env python3
"""내보낸 영상을 계획·원본과 대조한다.

look  <edit.json> <shots.json> <영상> [-o 판.jpg]   샷마다 한 장면: 빈 화면, 엉뚱한 화면. 번호 붙인 바둑판도 만든다
sync  <edit.json> <shots.json> <영상> [--n 6]       카메라·화면 녹화와 원본의 시간 차이
audio <정리한 소리.wav> <영상>                       소리 밀림
"""
import argparse, concurrent.futures as cf, json, subprocess as sp, sys
import numpy as np
from common import Edit, FPS, die, hms

W, H = 480, 270
CAM = dict(board="other")


def grab(f, t, n=1, rate=None, rgb=False):
    c = 3 if rgb else 1
    r = sp.run(["ffmpeg", "-v", "error", "-ss", f"{max(t, 0):.5f}", "-i", f, "-map", "0:v:0", "-frames:v", str(n), "-vf", (f"fps={rate}," if rate else "") + f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24" if rgb else "gray", "-"], capture_output=True).stdout
    x = np.frombuffer(r, np.uint8); k = W * H * c; return x[:len(x) // k * k].reshape(-1, H, W, *([3] if rgb else []))


def cc(a, b): a = a - a.mean(); b = b - b.mean(); return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-6))


def plan(e, f):
    d = json.load(open(f)); return [(e.out(a), e.out(b, True), a, b, t) for a, b, t in d["shots"]]


def look(e, S, V, out):
    from PIL import Image, ImageDraw
    n = int(sp.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=nb_frames", "-of", "csv=p=0", V], capture_output=True, text=True).stdout.strip(",\n") or 0); bad = [] if n == e.total else [f"프레임 수가 계획과 다름: {n} / {e.total}"]
    def one(s):
        i = (s[0] + s[1]) // 2; g = grab(V, (i + .5) / FPS, rgb=True)
        if not len(g): return s, i, None, None, None
        y = g[0].mean(2).astype(float); r = e.src("screen", e.ref(i)); c = None
        if r and s[4] != "screen": h = grab(r[0], r[1]); c = cc(y[:185], h[0][:185].astype(float)) if len(h) else None
        return s, i, g[0], y, c
    with cf.ThreadPoolExecutor(8) as ex: R = list(ex.map(one, S))
    C = 10; B = Image.new("RGB", (C * 192, -(-len(R) // C) * 108)); d = ImageDraw.Draw(B)
    for k, (s, i, g, y, c) in enumerate(R):
        at = hms(i / FPS)[:-3]
        if g is None: bad.append(f"{k + 1}번 {at} 읽지 못함"); continue
        if y.mean() < 6 or y.std() < 4: bad.append(f"{k + 1}번 {at} 어둡거나 빈 화면")
        if c is not None and c > .9: bad.append(f"{k + 1}번 {at} 계획은 {s[4]}인데 화면 녹화가 나옴")
        x, z = k % C * 192, k // C * 108; B.paste(Image.fromarray(g).resize((192, 108)), (x, z)); d.rectangle((x, z, x + 118, z + 12), fill="black"); d.text((x + 2, z + 1), f"{k + 1} {at} {s[4]}", fill="yellow")
    if out: B.save(out, quality=85); print("장면 판 →", out)
    print(f"샷 {len(R)}개, 문제 {len(bad)}"); [print("  ", b) for b in bad]; return bad


def view(e, t, q):
    """그 샷이 보여 주는 원본 영역(ffmpeg crop). 칠판 확대는 edit.json의 board_view [시작, 끝, 배율(4K 100%=1), x, y]"""
    if t != "board": return ""
    v = next((v for v in e.c.get("board_view", []) if v[0] <= q < v[1]), None)
    if not v: return None
    s, px, py = v[2:]; return f"crop={int(1920 / s)}:{int(1080 / s)}:{max(0, int(1920 - px * 1920 / s))}:{max(0, int(1080 - py * 1080 / s))},"


def sync(e, S, V, n):
    """움직임이 큰 자리에서 완성본 40프레임을 원본과 그림끼리 맞춘다."""
    J = []; bad = []; rows = 185                             # 얼굴 원과 자막이 있는 아래쪽은 뺀다
    for t in ("screen", "wide", "me", "other", "board"):
        L = [s for s in S if s[4] == t and s[1] - s[0] > 150]; J += [L[int((m + .5) * len(L) / n)] for m in range(min(n, len(L)))]
    nz = lambda z: (z - z.mean((1, 2), keepdims=True)) / (z.std((1, 2), keepdims=True) + 1e-3)
    def one(s):
        best = None
        for q in (.2, .5, .8):
            i = int(s[0] + (s[1] - s[0] - 60) * q) + 5; g = grab(V, (i + .5) / FPS, 40).astype(np.float32)[:, :rows]
            if len(g) == 40:
                m = float(np.abs(np.diff(nz(g), axis=0)).mean())
                if best is None or m > best[0]: best = (m, i, g)
        if best is None: return s, 0, None, "읽지 못함"
        m, i, g = best; r = e.src(CAM.get(s[4], s[4]), e.ref(i)); c = view(e, s[4], e.ref(i))
        if not r: return s, i, None, "원본 없음"
        if c is None: return s, i, None, "board_view가 없음"
        x = sp.run(["ffmpeg", "-v", "error", "-ss", f"{max(r[1] - .6, 0):.5f}", "-i", r[0], "-map", "0:v:0", "-t", "2.8", "-vf", f"{c}fps=60,scale={W}:{H},format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        h = np.frombuffer(x, np.uint8); h = h[:len(h) // (W * H) * W * H].reshape(-1, H, W)[:, :rows].astype(np.float32)
        if len(h) < 150: return s, i, None, "원본을 읽지 못함"
        C = np.einsum("ayx,byx->ab", nz(g)[:, ::2, ::2], nz(h)[:, ::2, ::2]) / g[0, ::2, ::2].size; L = np.arange(-.5, .5, 1 / 120); at = min(.6, r[1])
        z = np.array([C[np.arange(40), np.clip(np.round((np.arange(40) / FPS + at + l) * 60).astype(int), 0, len(h) - 1)].mean() for l in L])
        if z.max() < .7: return s, i, None, f"그림이 다름({z.max():.2f})"
        if z.max() - np.median(z) < .003: return s, i, None, "움직임이 적음"
        return s, i, round(float(np.median(L[z >= z.max() - 1e-4])) * 1000), f"닮음 {z.max():.2f}"
    with cf.ThreadPoolExecutor(5) as ex: R = list(ex.map(one, J))
    for s, i, ms, why in R:
        print(f"  {hms(i / FPS)[:-3]} {s[4]:6} " + (f"{ms:+d}ms " if ms is not None else "재지 못함: ") + why)
        if ms is not None and abs(ms) > 100: bad.append(s)
    k = sum(r[2] is not None for r in R); print(f"잰 샷 {k}/{len(R)}, 0.1초를 넘는 샷 {len(bad)}"); return bad or (not k)


def audio(wav, V):
    rd = lambda f, t: np.frombuffer(sp.run(["ffmpeg", "-v", "error", "-ss", f"{t:.4f}", "-t", "8", "-i", f, "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True).stdout, np.int16).astype(float); D = float(sp.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", wav], capture_output=True, text=True).stdout); L = []
    for t in np.linspace(min(30, D / 4), max(D - 20, D / 2), 12):
        a, y = rd(wav, t), rd(V, t); n = min(len(a), len(y))
        if n < 16000: die("소리를 읽지 못했습니다.")
        a, y = a[:n], y[:n]; f = np.fft.irfft(np.fft.rfft(y, 2 * n) * np.conj(np.fft.rfft(a, 2 * n))); k = int(f.argmax()); k = k - 2 * n if k > n else k; L.append(k / 16); print(f"  {hms(t)} 밀림 {k / 16:+.1f}ms 일치 {f.max() / np.sqrt((a * a).sum() * (y * y).sum() + 1e-6):.3f}")
    bad = max(map(abs, L)) > 40 or np.ptp(L) > 10; print("소리", "문제 있음" if bad else "정상"); return bad


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="c", required=True)
    for k in ("look", "sync"): a = s.add_parser(k); a.add_argument("cfg"); a.add_argument("shots"); a.add_argument("video"); a.add_argument("-o", "--out") if k == "look" else a.add_argument("--n", type=int, default=6)
    a = s.add_parser("audio"); a.add_argument("wav"); a.add_argument("video"); z = p.parse_args()
    if z.c == "audio": bad = audio(z.wav, z.video)
    else: e = Edit(z.cfg); S = plan(e, z.shots); bad = look(e, S, z.video, z.out) if z.c == "look" else sync(e, S, z.video, z.n)
    sys.exit(1 if bad else 0)
