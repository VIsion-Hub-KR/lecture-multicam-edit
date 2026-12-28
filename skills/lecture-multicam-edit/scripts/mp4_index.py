#!/usr/bin/env python3
"""느린 NAS의 큰 MP4에서 필요한 조각만 읽는다(색인으로 위치를 찾는다).

audio <파일> <출력.aac> [--track N]        음성만. 전체 파일을 읽지 않는다(AAC-LC 전용)
keys  <파일> <출력 폴더> [--step 2]         키프레임만 960x540 JPG로. 이름 = 원본 시각(ms)
"""
import argparse, concurrent.futures as cf, os, struct, subprocess as sp, sys
import numpy as np
from common import die


def boxes(d, a, b):
    while a + 8 <= b:
        n, t = struct.unpack(">I4s", d[a:a + 8]); h = 8
        if n == 1: n = struct.unpack(">Q", d[a + 8:a + 16])[0]; h = 16
        if n == 0: n = b - a
        yield t.decode("latin1"), a + h, a + n
        a += n


def find(d, a, b, path):
    for t, x, y in boxes(d, a, b):
        if t == path[0]:
            return (x, y) if len(path) == 1 else find(d, x, y, path[1:])


class Mp4:
    def __init__(self, p):
        self.fd = os.open(p, os.O_RDONLY); size = os.path.getsize(p); pos = 0; d = None
        while pos < size:
            n, t = struct.unpack(">I4s", os.pread(self.fd, 8, pos))
            if n == 1: n = struct.unpack(">Q", os.pread(self.fd, 8, pos + 8))[0]
            if n == 0: n = size - pos
            if t == b"moov":
                d = b"".join(os.pread(self.fd, min(8 << 20, n - i), pos + i) for i in range(0, n, 8 << 20)); break
            pos += n
        if d is None: die("MP4 색인(moov)이 없습니다: " + p)
        self.d = d; self.tr = []
        for t, x, y in boxes(d, 8, len(d)):
            if t == "trak":
                a, _ = find(d, x, y, ["mdia", "hdlr"]); m, _ = find(d, x, y, ["mdia", "mdhd"])
                self.tr.append((d[a + 8:a + 12].decode(), struct.unpack(">I", d[m + (20 if d[m] else 12):][:4])[0], find(d, x, y, ["mdia", "minf", "stbl"])))

    def table(self, kind, n):
        """(시간 단위, 표본 크기, 위치, 시각, 키프레임, stsd 범위, 조각 경계, 조각 위치)"""
        T = [t for t in self.tr if t[0] == kind]
        if n >= len(T): die(f"{kind} 트랙 {n}번이 없습니다(모두 {len(T)}개)")
        _, ts, st = T[n]; d = self.d; I = lambda a: struct.unpack(">I", d[a:a + 4])[0]
        U = lambda a, c, ty=">u4": np.frombuffer(d, ty, c, a).astype(np.int64); F = lambda k: find(d, *st, [k])
        a = F("stsz")[0]; size = np.full(I(a + 8), I(a + 4), np.int64) if I(a + 4) else U(a + 12, I(a + 8))
        a = F("stts")[0]; e = U(a + 8, 2 * I(a + 4)).reshape(-1, 2); dts = np.r_[0, np.cumsum(np.repeat(e[:, 1], e[:, 0]))][:-1] / ts
        g = F("co64"); co = U(g[0] + 8, I(g[0] + 4), ">u8") if g else U(F("stco")[0] + 8, I(F("stco")[0] + 4))
        a = F("stsc")[0]; sc = U(a + 8, 3 * I(a + 4)).reshape(-1, 3); per = np.zeros(len(co), int)
        for i, (q, c, _) in enumerate(sc): per[q - 1:(sc[i + 1][0] - 1 if i + 1 < len(sc) else len(co))] = c
        first = np.r_[0, np.cumsum(per)]; cum = np.r_[0, np.cumsum(size)]; ch = np.repeat(np.arange(len(co)), per)[:len(size)]
        off = co[ch] + cum[:-1] - cum[first[ch]]; g = F("stss"); key = U(g[0] + 8, I(g[0] + 4)) - 1 if g else np.arange(len(size))
        return ts, size, off, dts, key, F("stsd"), first, co


def audio(p, o, n):
    m = Mp4(p); ts, size, off, dts, _, sd, first, co = m.table("soun", n)
    if m.d.find(b"mp4a", *sd) < 0: die("AAC가 아닙니다. ffmpeg로 음성을 뽑으세요.")
    e = m.d.find(b"mp4a", *sd); ch = struct.unpack(">H", m.d[e + 20:e + 22])[0]
    rate = {96000: 0, 88200: 1, 64000: 2, 48000: 3, 44100: 4, 32000: 5}.get(ts)
    if rate is None: die(f"지원하지 않는 샘플률입니다: {ts}")
    def chunk(i):
        a, b = first[i], min(first[i + 1], len(size)); x = os.pread(m.fd, int(size[a:b].sum()), int(co[i])); out = []; q = 0
        for k in range(a, b):
            z = int(size[k]); L = z + 7
            out.append(bytes([0xFF, 0xF1, (1 << 6) | (rate << 2) | (ch >> 2), ((ch & 3) << 6) | (L >> 11), (L >> 3) & 255, ((L & 7) << 5) | 0x1F, 0xFC]) + x[q:q + z]); q += z
        return b"".join(out)
    with cf.ThreadPoolExecutor(64) as ex, open(o, "wb") as f:
        for i in range(0, len(co), 2000):
            for x in ex.map(chunk, range(i, min(i + 2000, len(co)))): f.write(x)
    print(f"음성 {ch}채널 {ts}Hz {dts[-1]:.2f}초 → {o}")


def keys(p, out, step):
    m = Mp4(p); _, size, off, dts, key, sd, _, _ = m.table("vide", 0); want = []; last = -99
    for k in key:
        if dts[k] - last >= step - .05: want.append(int(k)); last = dts[k]
    d = m.d; SC = b"\0\0\0\1"; ps = b""; i = d.find(b"avcC", *sd); hevc = i < 0
    if hevc: i = d.find(b"hvcC", *sd)
    if i < 0: die("H.264와 HEVC만 읽습니다.")
    c = d[i + 4:i - 4 + struct.unpack(">I", d[i - 4:i])[0]]
    if hevc:
        q = 23
        for _ in range(c[22]):
            n = struct.unpack(">H", c[q + 1:q + 3])[0]; q += 3
            for _ in range(n): l = struct.unpack(">H", c[q:q + 2])[0]; ps += SC + c[q + 2:q + 2 + l]; q += 2 + l
    else:
        q = 6
        for r in range(2):
            n = c[5] & 31 if r == 0 else c[q]; q += r
            for _ in range(n): l = struct.unpack(">H", c[q:q + 2])[0]; ps += SC + c[q + 2:q + 2 + l]; q += 2 + l
    def rd(j):
        x = os.pread(m.fd, int(size[j]), int(off[j])); o = [ps]; q = 0
        while q + 4 <= len(x): l = struct.unpack(">I", x[q:q + 4])[0]; o += [SC, x[q + 4:q + 4 + l]]; q += 4 + l
        return b"".join(o)
    os.makedirs(out, exist_ok=True)
    f = sp.Popen(["nice", "ffmpeg", "-v", "error", "-y", "-f", "hevc" if hevc else "h264", "-i", "-", "-fps_mode", "passthrough", "-vf", "scale=960:540,format=yuvj420p", "-q:v", "4", out + "/t_%06d.jpg"], stdin=sp.PIPE)
    with cf.ThreadPoolExecutor(4) as ex:
        for i in range(0, len(want), 16):
            for x in ex.map(rd, want[i:i + 16]): f.stdin.write(x)
    f.stdin.close(); f.wait(); L = sorted(x for x in os.listdir(out) if x.startswith("t_"))
    if len(L) != len(want): die(f"키프레임 {len(want)}개 중 {len(L)}장만 나왔습니다.")
    for x, j in zip(L, want): os.rename(f"{out}/{x}", f"{out}/{round(dts[j] * 1000):08d}.jpg")
    print(f"키프레임 {len(want)}장, 간격 {np.median(np.diff(dts[key])):.2f}초 → {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="c", required=True)
    a = s.add_parser("audio"); a.add_argument("src"); a.add_argument("out"); a.add_argument("--track", type=int, default=0)
    k = s.add_parser("keys"); k.add_argument("src"); k.add_argument("out"); k.add_argument("--step", type=float, default=2)
    z = p.parse_args()
    audio(z.src, z.out, z.track) if z.c == "audio" else keys(z.src, z.out, z.step)
