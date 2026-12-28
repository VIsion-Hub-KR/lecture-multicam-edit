#!/usr/bin/env python3
"""핀 마이크 두 개를 정리해 출력 시간축 소리 하나로 만든다. clean_audio.py <edit.json> <출력.wav>

채널별 잡음 제거 → 말하지 않는 쪽 -20dB → 느린 음량 맞춤(±6dB) → 압축 → -16 LUFS.
edit.json의 audio는 좌우에 두 사람 마이크가 나뉜 기준 소리다. audio_from 전은 좌우를 합쳐 처리한다.
잡음 제거는 deep-filter(DeepFilterNet 0.5.6 실행 파일)를 쓴다. PATH나 DEEP_FILTER로 지정한다.
"""
import argparse, os, shutil, subprocess as sp, tempfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from common import Edit, FPS, die, fr

SR = 48000
DF = os.environ.get("DEEP_FILTER") or shutil.which("deep-filter")


def ff(args, data=None):
    r = sp.run(["ffmpeg", "-hide_banner", *args], input=data, capture_output=True)
    if r.returncode: die("ffmpeg: " + r.stderr.decode()[-300:])
    return r


def db(x, h=480):
    q = len(x) // h; return 20 * np.log10(np.sqrt((x[:q * h].reshape(q, h) ** 2).mean(1)) + 1e-6)


def denoise(x, att):
    """12dB 키운 뒤 잡음을 뺀다. att = 최대로 줄일 dB(크면 말이 깎인다)"""
    with tempfile.TemporaryDirectory() as d:
        ff(["-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", "highpass=f=75,volume=12dB,alimiter=limit=0.95:level=false:latency=true", "-c:a", "pcm_s16le", d + "/a.wav"], x.astype(np.float32).tobytes())
        r = sp.run(["nice", DF, "-D", "-a", str(att), "-o", d + "/o", d + "/a.wav"], capture_output=True)
        if r.returncode: die("deep-filter: " + r.stderr.decode()[-300:])
        y = np.frombuffer(ff(["-v", "error", "-i", d + "/o/a.wav", "-f", "f32le", "-"]).stdout, np.float32)
    o = np.zeros(len(x), np.float32); m = min(len(o), len(y)); o[:m] = y[:m]; return o


def part(e, a, b, split):
    """기준 시각 a~b. 앞뒤 2초를 더 읽어 이음매 소음을 막는다."""
    p = max(a - 2, 0); r = ff(["-v", "error", "-ss", f"{p:.5f}", "-t", f"{b - p + 2:.5f}", "-i", e.file("audio"), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]); x = np.frombuffer(r.stdout, np.float32).reshape(-1, 2)
    if not split: y = denoise(x.mean(1), 24)
    else:
        l, r = denoise(x[:, 0], 18), denoise(x[:, 1], 18); D = np.convolve(db(x[:, 0]) - db(x[:, 1]), np.ones(12) / 12, "same"); k = np.hanning(15); k /= k.sum(); t = (np.arange(len(D)) + .5) * 480; i = np.arange(len(x))
        g = lambda c: 10 ** (np.interp(i, t, np.convolve(np.where(c, -20., 0), k, "same")) / 20)
        y = l * g(D < -3) + r * g(D > 3)
    n = round((b - a) * SR); s = round((a - p) * SR); o = np.zeros(n, np.float32); y = y[s:s + n]; o[:len(y)] = y; return o


def main(cfg, out):
    if not DF: die("deep-filter가 없습니다. DeepFilterNet 0.5.6 릴리스의 aarch64-apple-darwin 실행 파일을 받아 DEEP_FILTER로 지정하세요.")
    e = Edit(cfg); c0 = e.c.get("audio_from", 0); J = []
    for a, b, _ in e.base:
        cuts = sorted({a, b, *([c0] if a < c0 < b else []), *np.arange(a + 600, b - 30, 600)}); J.append(list(zip(cuts, cuts[1:])))
    with ThreadPoolExecutor(3) as ex: P = [[ex.submit(part, e, x, y, x >= c0 - 1e-6) for x, y in j] for j in J]
    X = np.zeros(round(e.total / FPS * SR), np.float32); F = round(.012 * SR)
    for (a, b, f), ps in zip(e.base, P):
        y = np.concatenate([p.result() for p in ps]); n0, n1 = round(f / FPS * SR), round((f + fr(b - a)) / FPS * SR); y = np.pad(y, (0, max(0, n1 - n0 - len(y))))[:n1 - n0].copy(); y[:F] *= np.linspace(0, 1, F); y[-F:] *= np.linspace(1, 0, F); X[n0:n1] = y
    h = round(.4 * SR); E = db(X, h); q = len(E); v = np.where(E > np.percentile(E, 40), E, np.nan); L = np.array([np.nanmedian(v[max(0, i - 50):i + 51]) if np.isfinite(v[max(0, i - 50):i + 51]).sum() > 8 else np.nan for i in range(q)]); ok = np.isfinite(L)
    if ok.any() and q > 60:
        g = np.clip(np.nanmedian(v) - np.interp(np.arange(q), np.arange(q)[ok], L[ok]), -6, 6); k = np.hanning(41); k /= k.sum(); g = np.convolve(np.pad(g, 20, "edge"), k, "valid"); print("음량 보정 %.1f~%.1fdB" % (g.min(), g.max()))
        for i in range(0, len(X), h * 500): t = np.arange(i, min(i + h * 500, len(X))); X[t] *= (10 ** (np.interp(t / h - .5, np.arange(q), g) / 20)).astype(np.float32)
    raw = X.tobytes(); I = ["-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-"]; af = "acompressor=threshold=-22dB:ratio=2:attack=10:release=200"
    lufs = lambda s: float(s[s.rindex("I:") + 2:].split()[0]); g = -16 - lufs(ff(I + ["-af", af + ",ebur128=framelog=quiet", "-f", "null", "-"], raw).stderr.decode())
    for _ in range(3):
        ff(I + ["-v", "error", "-af", af + f",volume={g}dB,alimiter=limit=0.84:level=false:latency=true", "-ac", "2", "-c:a", "pcm_s24le", "-rf64", "auto", out], raw); l = lufs(ff(["-i", out, "-af", "ebur128=framelog=quiet", "-f", "null", "-"]).stderr.decode())
        if abs(l + 16) < .4: break
        g += -16 - l
    print(f"{len(X) / SR:.2f}초, {l:.1f} LUFS → {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument("cfg"); p.add_argument("out"); z = p.parse_args(); main(z.cfg, z.out)
