#!/usr/bin/env python3
"""두 사람 강의 자막. 나=파랑, 상대=주황 상자. 작업 폴더 W 안에서 이어서 실행한다.

split <소리.wav> W               조용한 곳에서 약 9분 30초씩 나눔 → blocks.json, bNN.wav
listen <edit.json> W             받아쓰기(mlx-whisper large-v3) → wNN.json, inNN.txt(시각·말한 사람)
  ↳ 사람 대신 AI가 inNN.txt를 읽고 references/caption-guide.md대로 outNN.txt를 쓴다.
emit W                           소리의 글자 확률(wav2vec2) → em.npy
align W --frames 총프레임          문구를 소리에 맞춤 → cap.json, cap.srt
burn W <영상> <출력> [--from f --to f] [--x264]   자막 상자를 입힘
check W <원본> <자막판> [--n 40] [--seams f ...]    그림 밀림·밝기·자막 누락 검사
"""
import argparse, glob, json, os, re, subprocess as sp, sys, wave
import numpy as np
from common import Edit, FPS, die

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.expanduser("~/Library/Fonts/Paperlogy-4Regular.ttf")
SZ, PX, H, RD, CY = 58, 20, 92, 14, 974                          # 1080p: 글자, 좌우 여백, 상자 높이, 둥글기, 가운데 y
COL = {"나": (18, 46, 140, 226), "상대": (190, 78, 8, 232)}
load = lambda f: json.load(open(f, encoding="utf-8"))
def save(f, x): json.dump(x, open(f, "w", encoding="utf-8"), ensure_ascii=False)
hm = lambda t: "%d:%02d:%04.1f" % (t // 3600, t % 3600 // 60, t % 60)


def pcm(f, ch=1):
    r = sp.run(["ffmpeg", "-v", "error", "-i", f, "-ac", str(ch), "-ar", "16000", "-f", "s16le", "-"], capture_output=True)
    if r.returncode: die("소리를 읽지 못했습니다: " + f)
    return np.frombuffer(r.stdout, np.int16)


def split(f, w):
    os.makedirs(w, exist_ok=True); x = pcm(f); D = len(x) / 16000; e = np.sqrt((x[:len(x) // 1600 * 1600].reshape(-1, 1600).astype(float) ** 2).mean(1)); s = np.convolve(e, np.ones(3) / 3, "same"); P = [0.]
    while D - P[-1] > 640: i = np.arange(int((P[-1] + 540) * 10), int((P[-1] + 600) * 10)); P.append(float(i[s[i].argmin()]) / 10 + .05)
    P.append(D); save(w + "/blocks.json", P)
    for k, (a, b) in enumerate(zip(P, P[1:])):
        with wave.open(f"{w}/b{k:02d}.wav", "wb") as o: o.setnchannels(1); o.setsampwidth(2); o.setframerate(16000); o.writeframes(x[int(a * 16000):int(b * 16000)].tobytes())
    print(f"{len(P) - 1}덩어리, {D:.1f}초")


def listen(cfg, w, prompt):
    import mlx_whisper
    from plan import Voice
    e = Edit(cfg); v = Voice(e); P = load(w + "/blocks.json"); N = {-1: "나", 1: "상대", 0: "?"}
    def who(a, b):
        i = [int(e.ref(min(int(t * FPS), e.total - 1)) * 10) for t in np.arange(a, max(b, a + .05), .1)]; s = v.who[[k for k in i if k < len(v.who)]].sum(); return int(np.sign(s))
    for k in range(len(P) - 1):
        o = f"{w}/w{k:02d}.json"
        if not os.path.exists(o): save(o, mlx_whisper.transcribe(f"{w}/b{k:02d}.wav", path_or_hf_repo="mlx-community/whisper-large-v3-mlx", language="ko", word_timestamps=True, condition_on_previous_text=False, initial_prompt=prompt or None))
        L = []
        for s in load(o)["segments"]:
            for q in s.get("words", []):
                a, b, t = q["start"] + P[k], q["end"] + P[k], q["word"]; g = who(a, b)
                if L and (g == L[-1][0] or g == 0) and a - L[-1][2] < .7 and len(L[-1][3]) < 60: L[-1][3] += t; L[-1][2] = b
                else: L.append([g, a, b, t.strip()])
        open(f"{w}/in{k:02d}.txt", "w").write("".join(f"[{hm(a)} {N[g]}] {t.strip()}\n" for g, a, b, t in L)); print(k, len(L), "줄", flush=True)


def emit(w):
    import torch
    from transformers import AutoModelForCTC
    from huggingface_hub import hf_hub_download
    M = "kresnik/wav2vec2-large-xlsr-korean"; dev = "mps" if torch.backends.mps.is_available() else "cpu"; m = AutoModelForCTC.from_pretrained(M).eval().to(dev); save(w + "/vocab.json", load(hf_hub_download(M, "vocab.json")))
    a = np.concatenate([pcm(f) for f in sorted(glob.glob(w + "/b??.wav"))]).astype(np.float32) / 32768; D = len(a) / 16000; o = np.zeros((int(D) * 50 + 100, len(m.lm_head.bias)), np.float16)
    for s in range(0, int(D) + 1, 20):
        b = max(0, s - 2); x = a[b * 16000:int(min(D, s + 22) * 16000)]
        if len(x) < 1600: break
        x = np.pad((x - x.mean()) / (x.std() + 1e-7), (0, 400))
        with torch.no_grad(): y = torch.log_softmax(m(torch.tensor(x)[None].to(dev)).logits[0].float(), -1).cpu().numpy()
        z = y[(s - b) * 50:(s - b) * 50 + 1000][:len(o) - s * 50]; o[s * 50:s * 50 + len(z)] = z
    np.save(w + "/em.npy", o); print("글자 확률", o.shape)


# ---- 숫자·영문을 소리대로 바꾸기
DN = "영일이삼사오육칠팔구"; NA = ["", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉"]; NT = ["", "열", "스물", "서른", "마흔", "쉰", "예순", "일흔", "여든", "아흔"]
def sino(n):
    n = int(n); s = ""; k = 0
    if n == 0: return "영"
    while n:
        p = n % 10000; n //= 10000; t = ""
        for d, x in ((1000, "천"), (100, "백"), (10, "십"), (1, "")):
            q = p // d; p %= d
            if q: t += ("" if q == 1 and d > 1 else DN[q]) + x
        if t: s = ("" if t == "일" and k == 1 else t) + ["", "만", "억", "조"][k] + s
        k += 1
    return s
def nat(n): n = int(n); return ("스무" if n == 20 else NT[n // 10] + NA[n % 10]) if 0 < n < 100 else sino(n)
def norm(t, di):
    for a in sorted(di, key=len, reverse=True): t = re.sub(r"(?<![A-Za-z])" + re.escape(a) + r"(?![A-Za-z])", di[a], t, flags=re.I)
    t = re.sub(r"(\d),(\d{3})", r"\1\2", t); t = re.sub(r"(\d+)(?=\s*(개|명|시간|시(?!즌)|번(?!째 회차)|가지|살|달|사람|군데|줄|단어))", lambda m: nat(m[1]), t); t = re.sub(r"\d+", lambda m: sino(m[0]), t)
    return [c for c in t if "가" <= c <= "힣"], re.findall(r"[A-Za-z]+", t)


def ctc(E, caps, V, di):
    """문구를 순서대로 소리에 맞춘다. 문구마다 (시작, 끝, 신뢰, 글자 시각)"""
    BL = V["[PAD]"]; ids, own, bad = [], [], []
    for i, t in enumerate(caps):
        g, r = norm(t, di); bad += r; ids += [V.get(c, V["[UNK]"]) for c in g]; own += [i] * len(g)
    if not ids or len(ids) * 2 > len(E): die("문구가 소리보다 깁니다. 덩어리 번호가 맞는지 확인하세요.")
    E = E.astype(np.float32); S = 2 * len(ids) + 1; lab = np.full(S, BL); lab[1::2] = ids; D = np.full(S, -1e9, np.float32); D[0] = E[0, BL]; D[1] = E[0, lab[1]]; bp = np.zeros((len(E), S), np.int8); skip = np.zeros(S, bool); skip[3::2] = lab[3::2] != lab[1:-2:2]
    for t in range(1, len(E)):
        b = np.empty_like(D); b[0] = -1e9; b[1:] = D[:-1]; c = np.full_like(D, -1e9); c[2:] = D[:-2]; c[~skip] = -1e9; k = np.zeros(S, np.int8); m = D.copy(); x = b > m; m[x] = b[x]; k[x] = 1; x = c > m; m[x] = c[x]; k[x] = 2; bp[t] = k; D = m + E[t, lab]
    s = S - 1 if D[-1] > D[-2] else S - 2; R = {}
    for t in range(len(E) - 1, -1, -1):
        if s % 2: q = R.setdefault(own[s // 2], {}).setdefault(s // 2, [t, t, -99.]); q[0] = t; q[2] = max(q[2], float(E[t, lab[s]]))
        if t: s -= int(bp[t, s])
    o = []
    for i in range(len(caps)):
        r = R.get(i); o.append(None if not r else (min(q[0] for q in r.values()) / 50, (max(q[1] for q in r.values()) + 1) / 50, float(np.mean([np.exp(q[2]) for q in r.values()])), [r[j][0] / 50 for j in sorted(r)]))
    return o, bad


def heard(w, b, t0, L):
    """받아쓰기에서 같은 글자를 찾아 문구마다 (시작, 끝). 소리 맞춤이 엉뚱한 자리에 붙었는지 볼 때 쓴다."""
    f = f"{w}/w{b:02d}.json"
    if not os.path.exists(f): return {}
    import difflib
    ch = [(c.lower(), t0 + q["start"] + (q["end"] - q["start"]) * j / max(1, len(q["word"].strip()))) for s in load(f)["segments"] for q in s.get("words", []) for j, c in enumerate(q["word"].strip()) if c.isalnum()]; X = [(c.lower(), i) for i, l in enumerate(L) for c in l[1] if c.isalnum()]; m = {}
    for p, q, n in difflib.SequenceMatcher(None, [x[0] for x in X], [c[0] for c in ch], autojunk=False).get_matching_blocks():
        for k in range(n if n >= 2 else 0): m.setdefault(X[p + k][1], []).append(ch[q + k][1])
    return {i: (min(v), max(v)) for i, v in m.items() if len(v) >= .5 * sum(map(str.isalnum, L[i][1]))}


def align(w, T):
    P = load(w + "/blocks.json"); V = load(w + "/vocab.json"); em = np.load(w + "/em.npy", mmap_mode="r"); di = load(HERE + "/pronounce.json")
    if os.path.exists(w + "/dict.json"): di.update(load(w + "/dict.json"))      # 이 영상만의 발음
    A, bad, fix = [], [], 0
    for b in range(len(P) - 1):
        f = f"{w}/out{b:02d}.txt"
        if not os.path.exists(f): die("자막 문구가 없습니다: " + f)
        L = [l.rstrip("\n").split("|", 1) for l in open(f, encoding="utf-8") if l.strip()]
        for n, l in enumerate(L):
            if len(l) != 2 or l[0] not in COL: die(f"{f} {n + 1}줄: '나|문구' 또는 '상대|문구'여야 합니다: {l}")
        t0 = int(P[b] * 50); r, u = ctc(np.array(em[t0:int(P[b + 1] * 50)]), [x[1] for x in L], V, di); bad += u; hd = heard(w, b, P[b], L)
        for i, ((g, t), x) in enumerate(zip(L, r)):
            y = hd.get(i)
            if y and (not x or abs(x[0] + t0 / 50 - y[0] - .2) > 1.5 and (x[2] < .5 or abs(x[1] + t0 / 50 - y[1]) > 2)): A.append([y[0] + .2, y[1] + .35, g, t, x[2] if x else 0]); fix += 1      # 받아쓰기 시각은 약 0.2초 빠르다
            elif x:
                s, e, c, k = x; s += t0 / 50; e += t0 / 50
                for j in (3, 2, 1):                             # 첫 1~3글자만 앞에 잘못 붙은 경우
                    if len(k) > 4 and j <= len(k) * .34 and k[j] - k[j - 1] > .9: s = t0 / 50 + k[j] - .15 * j; break
                A.append([s, e, g, t, c])
            else: A.append([None, None, g, t, 0])
    for i, a in enumerate(A):
        if a[0] is None: p = A[i - 1][1] if i else 0; n = next((x[0] for x in A[i + 1:] if x[0] is not None), p + 1); a[0] = p + .02; a[1] = max(p + .3, min(n, p + 1.5))
    x = np.concatenate([pcm(f) for f in sorted(glob.glob(w + "/b??.wav"))]).astype(np.float32); lv = 20 * np.log10(np.sqrt((x[:len(x) // 320 * 320].reshape(-1, 320) ** 2).mean(1)) / 32768 + 1e-6); on = lv > np.percentile(lv, 95) - 27; late = 0
    for i, a in enumerate(A):
        if i and a[0] < A[i - 1][0] + .25: a[0] = A[i - 1][0] + .25; a[1] = max(a[1], a[0] + .25)
        v = on[int(a[0] * 50):int(max(a[1], a[0] + .3) * 50)]; k = next((k for k in range(len(v) - 5) if v[k:k + 5].mean() >= .8), None)
        if k and k > 15 and a[1] - a[0] - k / 50 > .35: a[0] += k / 50 - .04; late += 1          # 말이 나오기 전에 뜨는 자막
    F = [[max(0, round((a[0] - .06) * FPS)), None, a[2], a[3]] for a in A]
    for i, f in enumerate(F):
        nx = F[i + 1][0] if i + 1 < len(F) else T; e = min(round((A[i][1] + .15) * FPS), f[0] + round(max(2.2, len(f[3]) * .28 + 1) * FPS)); e = max(e, f[0] + 18); f[1] = min(T, nx if nx - e < 15 else e)
    save(w + "/cap.json", F); tc = lambda f: (lambda m: f"{m // 3600000:02}:{m // 60000 % 60:02}:{m // 1000 % 60:02},{m % 1000:03}")(round(f / FPS * 1000))
    open(w + "/cap.srt", "w", encoding="utf-8").write("\n".join(f"{i + 1}\n{tc(f[0])} --> {tc(f[1])}\n{f[3]}\n" for i, f in enumerate(F)))
    n = [len(f[3]) for f in F]; print(f"자막 {len(F)}개, 글자 가운데값 {np.median(n):.0f} 최대 {max(n)}, 말 시작에 맞춤 {late}개, 받아쓰기 시각으로 바꿈 {fix}개, 겹침 {sum(a[1] > b[0] for a, b in zip(F, F[1:]))}")
    print("22자 초과", [f[3] for f in F if len(f[3]) > 22]); print("발음을 모르는 영문(dict.json에 추가)", sorted(set(bad))); print("소리와 잘 안 맞는 문구(확인)", [(hm(a[0]), a[3]) for a in A if a[4] < .05][:40])


def box(t, who):
    from PIL import Image, ImageDraw, ImageFont
    if not os.path.exists(FONT): die("Paperlogy Regular 글꼴이 없습니다: " + FONT)
    f = ImageFont.truetype(FONT, SZ * 2); k = -3; w = sum(f.getlength(c) for c in t) + k * (len(t) - 1); W = int(w / 2 + PX * 2 + 1) // 2 * 2; im = Image.new("RGBA", (W * 2, H * 2), (0, 0, 0, 0)); d = ImageDraw.Draw(im); d.rounded_rectangle((0, 0, W * 2 - 1, H * 2 - 1), RD * 2, fill=COL[who]); x = PX * 2; y = H - sum(f.getmetrics()) / 2
    for c in t: d.text((x, y), c, font=f, fill=(255, 255, 255, 255)); x += f.getlength(c) + k
    return im.resize((W, H), Image.LANCZOS)


def strip(t, who):
    from PIL import Image
    im = Image.new("RGBA", (1920, H), COL[who][:3] + (0,)); b = box(t, who)
    if b.width > 1880: die("자막이 화면보다 넓습니다: " + t)
    im.paste(b, ((1920 - b.width) // 4 * 2, 0)); z = np.asarray(im).astype(np.float32); A = z[..., 3] / 255; q = z[..., :3]; Y = q @ np.array([.2126, .7152, .0722], np.float32); s = lambda c: c.reshape(H // 2, 2, 960, 2).sum((1, 3)); d = lambda c: s(c * A) / np.maximum(s(A), 1e-3) * 224 / 255 + 128
    return b"".join(np.clip(np.round(k), 0, 255).astype(np.uint8).tobytes() for k in (16 + Y * 219 / 255, d((q[..., 2] - Y) / 1.8556), d((q[..., 0] - Y) / 1.5748), z[..., 3]))


def burn(w, src, out, a, b, x264):
    CP = load(w + "/cap.json"); b = b or int(sp.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=nb_frames", "-of", "csv=p=0", src], capture_output=True, text=True).stdout.strip(",\n")); Y = CY - H // 2; blank = bytes([16]) * (1920 * H) + bytes([128]) * (1920 * H // 2) + bytes(1920 * H)
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17"] if x264 else ["-c:v", "h264_videotoolbox", "-b:v", "20M", "-maxrate", "40M", "-bufsize", "40M"]
    aud = ["-map", "2:a:0", "-c:a", "copy"] if not a else ["-an"]; more = ["-i", src] if not a else []; tg = "range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
    c = ["ffmpeg", "-v", "error", "-y"] + (["-ss", f"{(a - .5) / FPS:.6f}"] if a else []) + ["-hwaccel", "videotoolbox", "-i", src, "-f", "rawvideo", "-pix_fmt", "yuva420p", "-s", f"1920x{H}", "-r", "30000/1001", "-i", "-", *more, "-filter_complex",
         f"[0:v]setpts=N*1001/30000/TB[v];[1:v]setpts=N*1001/30000/TB,setparams={tg}[s];[v][s]overlay=0:{Y}:format=yuv420:eof_action=pass[o]", "-map", "[o]", *aud, "-frames:v", str(b - a), *enc, "-profile:v", "high", "-g", "60", "-bf", "0", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-video_track_timescale", "30000", "-r", "30000/1001", "-movflags", "+faststart", out]
    p = sp.Popen(c, stdin=sp.PIPE); f = a
    try:
        for s, e, g, t in CP:
            if e <= a or s >= b: continue
            s, e = max(s, a), min(e, b); [p.stdin.write(blank) for _ in range(s - f)]; k = strip(t, g); [p.stdin.write(k) for _ in range(e - s)]; f = e
        for _ in range(b - f + 10): p.stdin.write(blank)
    except BrokenPipeError: pass
    try: p.stdin.close()
    except BrokenPipeError: pass
    if p.wait(): die("자막을 입히지 못했습니다.")
    print(f"{b - a}프레임 → {out}")


def check(w, src, out, n, seams, off):
    from concurrent.futures import ThreadPoolExecutor
    CP = load(w + "/cap.json"); cnt = lambda f: int(sp.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=nb_frames", "-of", "csv=p=0", f], capture_output=True, text=True).stdout.strip(",\n")); T = cnt(out)
    if not off and T != cnt(src): print("프레임 수가 다릅니다", cnt(src), T)
    J = sorted({*map(int, np.random.default_rng(7).integers(1, T - 3, n)), *[s - off + d for s in seams for d in (-1, 0, 1)], T - 2})
    def rd(f, a): return np.frombuffer(sp.run(["ffmpeg", "-v", "error", "-ss", f"{(a - .5) / FPS:.6f}", "-i", f, "-frames:v", "2", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"], capture_output=True).stdout, np.uint8).reshape(-1, 1620, 1920).astype(np.float32)
    def one(i):
        V, X = rd(src, i + off), rd(out, i)
        if not len(V) or not len(X): return i, "읽지 못함"
        same = float(np.abs(X[0, :900] - V[0, :900]).mean()); dc = float((X[0, :900] - V[0, :900]).mean()); nx = float(np.abs(X[0, :900] - V[-1, :900]).mean()); mv = float(np.abs(V[-1, :900] - V[0, :900]).mean()); d = float(np.abs(X[0, 928:1020] - V[0, 928:1020]).mean()); c = [f for f in CP if f[0] <= i + off < f[1]]; e = []
        if mv > 1 and nx < same: e.append("그림이 한 프레임 밀림")
        elif same > 1.5 or abs(dc) > .8: e.append(f"그림·밝기 다름 {same:.2f}/{dc:+.2f}")
        if bool(c) != (d > 3): e.append("자막이 없음" if c else "없어야 할 자막이 있음")
        if c:
            u, v = (float(np.median(X[0, 1080 + k * 270:1350 + k * 270].reshape(540, 960)[466:469, 450:510])) for k in (0, 1))
            if ("나" if u > v else "상대") != c[0][2]: e.append("상자 색 다름")
        return i, ", ".join(e)
    with ThreadPoolExecutor(6) as ex: R = [r for r in ex.map(one, J) if r[1]]
    print(f"표본 {len(J)}프레임, 문제 {len(R)}"); [print("  ", hm(i / FPS), i, m) for i, m in R]; sys.exit(1 if R else 0)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="c", required=True)
    a = s.add_parser("split"); a.add_argument("wav"); a.add_argument("w"); a = s.add_parser("listen"); a.add_argument("cfg"); a.add_argument("w"); a.add_argument("--prompt", default="", help="이 강의에 나오는 용어"); a = s.add_parser("emit"); a.add_argument("w")
    a = s.add_parser("align"); a.add_argument("w"); a.add_argument("--frames", type=int, required=True)
    a = s.add_parser("burn"); a.add_argument("w"); a.add_argument("src"); a.add_argument("out"); a.add_argument("--from", dest="a", type=int, default=0); a.add_argument("--to", dest="b", type=int, default=0); a.add_argument("--x264", action="store_true")
    a = s.add_parser("check"); a.add_argument("w"); a.add_argument("src"); a.add_argument("out"); a.add_argument("--n", type=int, default=40); a.add_argument("--seams", type=int, nargs="*", default=[]); a.add_argument("--offset", type=int, default=0, help="자막판이 원본의 몇 프레임부터인지")
    z = p.parse_args()
    if z.c == "split": split(z.wav, z.w)
    elif z.c == "listen": listen(z.cfg, z.w, z.prompt)
    elif z.c == "emit": emit(z.w)
    elif z.c == "align": align(z.w, z.frames)
    elif z.c == "burn": burn(z.w, z.src, z.out, z.a, z.b, z.x264)
    else: check(z.w, z.src, z.out, z.n, z.seams, z.offset)
