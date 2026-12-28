#!/usr/bin/env python3
"""소리로 싱크를 잰다. 잘린 자리(계단)와 시계 차이(기울기)를 구분한다.

timeline <edit.json> <출력.wav> --track me [--stream 0] [--audio-dir 폴더]
    기준 시퀀스 시각 0초부터 이어 붙인 소리를 만든다(좌우 채널 유지).
measure <기준.wav> <화면녹화 소리> [--every 60] [--window 40] [-o segments.json]
    기준 안에서 화면 녹화가 놓일 자리를 창마다 재고, 같은 값이 이어지는 구간으로 묶는다.
"""
import argparse, json, os, subprocess as sp, sys
import numpy as np
from common import Edit, die

R = 200                                        # 초당 봉투선 표본


def pcm(f, sr, ch, extra=()):
    r = sp.run(["ffmpeg", "-v", "error", *extra, "-i", f, "-ac", str(ch), "-ar", str(sr), "-f", "s16le", "-"], capture_output=True)
    if r.returncode or not r.stdout: die(f"소리를 읽지 못했습니다: {f}\n{r.stderr.decode()[-300:]}")
    return np.frombuffer(r.stdout, np.int16).reshape(-1, ch)


def timeline(cfg, out, track, stream, adir):
    e = Edit(cfg); SR = 48000; end = max(r["t1"] for r in e.tracks[track]); x = np.zeros((int(end * SR) + SR, 2), np.int16); cache = {}
    for r in e.tracks[track]:
        f = r["file"]
        if adir:                                # mp4_index.py audio로 미리 뽑은 파일
            f = os.path.join(adir, os.path.splitext(os.path.basename(f))[0] + ".aac")
        if f not in cache:
            cache.clear()
            cache[f] = pcm(f, SR, 2) if adir else np.frombuffer(sp.run(["ffmpeg", "-v", "error", "-i", f, "-map", f"0:a:{stream}", "-ac", "2", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True).stdout, np.int16).reshape(-1, 2)
            if not len(cache[f]): die("소리가 비어 있습니다: " + f)
        i, o, n = round(r["src"] * SR), round(r["t0"] * SR), round((r["t1"] - r["t0"]) * SR); y = cache[f][i:i + n]; x[o:o + len(y)] = y
    p = sp.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "-", "-rf64", "auto", out], input=x.tobytes())
    if p.returncode: die("저장 실패")
    print(f"기준 소리 {len(x) / SR:.1f}초 → {out}")


def env(f):
    """말소리 세기의 빠른 변화. 마이크마다 다른 음색과 음량의 영향을 줄인다."""
    x = np.abs(pcm(f, 16000, 1)[:, 0].astype(np.float32)); n = 16000 // R; e = np.log(x[:len(x) // n * n].reshape(-1, n).max(1) + 20)
    def g(v, s): k = np.exp(-.5 * (np.arange(-int(4 * s), int(4 * s) + 1) / s) ** 2); return np.convolve(v, k / k.sum(), "same")
    e = g(e, 1.5); return e - g(e, 60)


def ncc(a, b):
    n = 1 << int(np.ceil(np.log2(len(a) + len(b)))); b = b - b.mean(); m = len(b)
    c = np.fft.irfft(np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n)), n)[:len(a) - m + 1]
    s, q = np.r_[0, np.cumsum(a)], np.r_[0, np.cumsum(a * a)]; k = np.arange(len(c)); v = q[k + m] - q[k] - (s[k + m] - s[k]) ** 2 / m
    return c / np.sqrt(np.maximum(v, m * .01) * (b * b).sum())


def peak(z):
    k = int(z.argmax()); d = 0
    if 0 < k < len(z) - 1:
        q = z[k - 1] - 2 * z[k] + z[k + 1]; d = (z[k - 1] - z[k + 1]) / (2 * q) if q else 0
    return k + d, float(z[k])


def measure(ref, scr, every, win, out):
    A, B = env(ref), env(scr); W = int(win * R); P = []
    for t in np.arange(every / 2, len(B) / R - win, every):
        i = int(t * R); b = B[i:i + W]
        if b.std() < .05: continue
        k, c = peak(ncc(A, b)); P.append([t + win / 2, k / R - t, c])
    P = np.array(P)
    if not len(P): die("화면 녹화에 소리가 거의 없습니다.")
    good = P[P[:, 2] > .4]
    if len(good) < 3: die("맞는 자리를 찾지 못했습니다. 기준 소리와 화면 녹화가 같은 때의 것인지 확인하세요.")
    med = np.median(good[:, 1]); good = good[np.abs(good[:, 1] - med) < 60]      # 엉뚱한 자리에 붙은 창 제외
    S = []
    for t, o, c in good:
        if S and abs(o - np.median([x[1] for x in S[-1][-5:]])) < .04: S[-1].append((t, o, c))
        else: S.append([(t, o, c)])
    J = []
    for s in S:
        if len(s) < 2: continue
        x, y = np.array([v[0] for v in s]), np.array([v[1] for v in s]); k = np.polyfit(x, y, 1)[0] * 1e6 if len(s) > 4 else None
        J.append(dict(screen_from=round(float(x[0]), 1), screen_to=round(float(x[-1]), 1), start_in_timeline=round(float(np.median(y)), 3), spread_ms=round(float(np.ptp(y)) * 1000), drift_ppm=None if k is None else round(float(k), 1), windows=len(s)))
    print(f"잰 창 {len(P)}개, 믿을 수 있는 창 {len(good)}개")
    for a, b in zip([None] + J, J):
        if a: print(f"  ↓ 화면 {a['screen_to']}~{b['screen_from']}초 사이에서 {(b['start_in_timeline'] - a['start_in_timeline']) * 1000:+.0f}ms 바뀜: 이 사이에 잘린 자리가 있음")
        print("  ", b, "← 폭이 큽니다. --every 20으로 다시 재세요" if b["spread_ms"] > 45 else "")
    if out: json.dump(J, open(out, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="c", required=True)
    a = s.add_parser("timeline"); a.add_argument("cfg"); a.add_argument("out"); a.add_argument("--track", default="me"); a.add_argument("--stream", type=int, default=0); a.add_argument("--audio-dir")
    a = s.add_parser("measure"); a.add_argument("ref"); a.add_argument("scr"); a.add_argument("--every", type=float, default=60); a.add_argument("--window", type=float, default=40); a.add_argument("-o", "--out")
    z = p.parse_args()
    timeline(z.cfg, z.out, z.track, z.stream, z.audio_dir) if z.c == "timeline" else measure(z.ref, z.scr, z.every, z.window, z.out)
