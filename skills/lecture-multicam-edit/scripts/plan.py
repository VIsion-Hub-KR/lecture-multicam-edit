#!/usr/bin/env python3
"""강의 멀티캠 컷 계획. plan.py <edit.json> [-o shots.json]

우선순위: ① 화면 녹화가 움직이면 screen ② 판서 중이면 board(칠판 확대) ③ 화면을 짚는 말이면 screen
④ 8초 넘게 멈추면 사람 샷(other/me/wide). 결과 시각은 기준 시퀀스 초.
"""
import argparse, json, os, re, subprocess as sp
from collections import Counter
import numpy as np
from common import Edit, die, hms

LEAD, SETTLE, STILL, MIN = .3, 2., 8., 3.      # 움직임 앞 여유, 멈춘 뒤 대기, 정지 판정, 가장 짧은 샷
POINT = re.compile(r"(^|\s)(여기|요기|저기|이쪽|저쪽|여긴|요거|요런|보시면|보이시|보이죠|보세요|이 부분|이 화면|화면|클릭|눌러|누르|빨간|파란|노란|초록|주황|맨 위|맨 아래|위에|아래|밑에|왼쪽|오른쪽|스크롤|캡처)")


class Voice:
    """핀 마이크 좌우 크기(0.1초). who: -1 나, 1 상대, 0 모름"""

    def __init__(self, e):
        f = e.file("audio"); r = sp.run(["ffmpeg", "-v", "error", "-i", f, "-ac", "2", "-ar", "8000", "-f", "s16le", "-"], capture_output=True)
        if r.returncode: die("기준 소리를 읽지 못했습니다: " + f)
        x = np.frombuffer(r.stdout, np.int16).reshape(-1, 2).astype(np.float32); n = len(x) // 800
        E = 20 * np.log10(np.sqrt((x[:n * 800].reshape(n, 800, 2) ** 2).mean(1)) / 32768 + 1e-6)
        if e.c.get("me_channel", "L") == "R": E = E[:, ::-1]
        self.level = E.max(1); d = E[:, 0] - E[:, 1]
        self.who = np.where(self.level < -45, 0, np.where(d > 3, -1, np.where(d < -3, 1, 0)))
        self.who[:int(e.c.get("audio_from", 0) * 10)] = 0          # 좌우가 나뉘지 않은 앞부분
        for a, b, w in e.c.get("speaker", []): self.who[int(a * 10):int(b * 10)] = -1 if w == "me" else 1

    def snap(self, t, r, lo, hi):
        """t 근처에서 가장 조용한 자리"""
        i = np.arange(int((t - r) * 10), int((t + r) * 10) + 1); m = (i + .5) / 10; i = i[(i >= 0) & (i < len(self.level)) & (m >= lo) & (m <= hi)]
        return t if not len(i) else round((i[(self.level[i] + np.abs((i + .5) / 10 - t) * 8).argmin()] + .5) / 10, 2)

    def share(self, a, b):
        """상대가 말한 비율"""
        s = self.who[int(a * 10):int(b * 10)]; r, l = (s == 1).sum(), (s == -1).sum(); return r / (r + l) if r + l > 4 else .5

    def turns(self, a, b, hold=3.):
        """말하는 사람이 바뀌는 자리. 짧은 맞장구에는 바꾸지 않는다."""
        i0, i1 = int(a * 10), int(b * 10); w = self.who; cur = 1 if w[i0:min(i0 + 40, i1)].sum() >= 0 else -1; o = [[a, cur]]
        for i in range(i0, i1):
            if w[i] == -cur and i / 10 - o[-1][0] >= hold and b - i / 10 >= hold:
                x = w[i:min(i + 30, i1)]
                if (x == -cur).sum() >= 15 and (x == -cur).sum() >= 2 * (x == cur).sum(): cur = -cur; o.append([i / 10, cur])
        return [(t, o[k + 1][0] if k + 1 < len(o) else b, c) for k, (t, c) in enumerate(o)]


def merge(R, gap=0.):
    o = []
    for a, b in sorted(R):
        if o and a - o[-1][1] <= gap: o[-1][1] = max(o[-1][1], b)
        else: o.append([a, b])
    return o


def minus(a, b, R):
    o, c = [], a
    for x, y in merge(R):
        if y <= c or x >= b: continue
        if x > c: o.append((c, x))
        c = max(c, y)
    if c < b: o.append((c, b))
    return o


def moves(e):
    """화면 녹화 시각의 움직임을 기준 시각으로"""
    M = json.load(open(e.file("motion")))["moves"]; o = []
    for r in e.tracks["screen"]:
        for a, b, *_ in M:
            x, y = max(a, r["src"]), min(b, r["src"] + r["t1"] - r["t0"])
            if y >= x: o.append((r["t0"] + x - r["src"], r["t0"] + y - r["src"]))
    return sorted(o)


def hidden(e):
    """화면 녹화를 쓸 수 없는 곳: 지정한 곳 + 녹화가 없는 곳"""
    S = [(r["t0"], r["t1"]) for r in e.tracks["screen"]]; return merge(e.ranges("no_screen") + [g for a, b in e.keep for g in minus(a, b, merge(S, .05)) if g[1] - g[0] > .02])


CAM = dict(board="other")


def tidy(e, v, R, mo):
    """카메라 파일이 바뀌는 빈틈은 다른 사람 샷으로 덮고, 3초 안 되는 자투리는 옆 샷에 붙인다."""
    o = []
    for a, b, t in R:
        c = CAM.get(t, t); gap = [g for g in minus(a, b, [(r["t0"], r["t1"]) for r in e.tracks[c]]) if g[1] - g[0] > .005]
        if t == "screen" or not gap or sum(q - p for p, q in gap) > 1: o.append([a, b, t]); continue
        p, q = gap[0][0], gap[-1][1]; x = v.snap(p - 2, .8, a, p); y = v.snap(q + 2, .8, q, b); u = next((u for u in ("me", "wide", "other") if u != c and e.covers(u, x, y, .005)), None)
        if not u: o.append([a, b, t]); continue
        x = a if x - a < MIN else x; y = b if b - y < MIN else y
        o += [r for r in ([a, x, t], [x, y, u], [y, b, t]) if r[1] - r[0] > .02]
    i = 0
    while i < len(o):
        a, b, t = o[i]
        if b - a < MIN and not (t == "screen" and any(x < b and y > a for x, y in mo)):
            for j in (i - 1, i + 1):
                if 0 <= j < len(o) and abs((o[j][1] - a) if j < i else (o[j][0] - b)) < .02:
                    x, y, u = min(a, o[j][0]), max(b, o[j][1]), o[j][2]
                    if e.covers(CAM.get(u, u), x, y, .005) and not (u == "screen" and any(p < b and q > a for p, q in hidden(e))): o[j] = [x, y, u]; o.pop(i); i = max(i - 2, 0); break
            else: i += 1
            continue
        i += 1
    m = []
    for r in o:
        if m and m[-1][2] == r[2] and abs(m[-1][1] - r[0]) < .02: m[-1][1] = r[1]
        else: m.append(r)
    return m


def person(e, v, a, b, prev):
    """멈춘 화면 대신 보여 줄 사람 샷. 6~15초마다 바꾸고 같은 샷을 잇지 않는다."""
    n = max(1, round((b - a) / 9)); ed = [a]
    for k in range(1, n):
        t = v.snap(a + (b - a) * k / n, 1.5, ed[-1] + 4.5, b - 4.5)
        if t - ed[-1] >= 4.5 and b - t >= 4.5: ed.append(t)
    ed.append(b); o = []
    for x, y in zip(ed, ed[1:]):
        s = v.share(x, y); one = "other" if s >= .5 else "me"; order = [one, "wide", "me" if one == "other" else "other"] if s > .7 or s < .3 else ["wide", one, "me" if one == "other" else "other"]
        ok = [t for t in order if e.covers(t, x, y) and not (t == "wide" and any(x < q and y > p for p, q in e.ranges("no_wide")))]
        if not ok: die(f"{hms(x)}~{hms(y)}에 쓸 카메라가 없습니다. tracks나 keep을 확인하세요.")
        last = o[-1][2] if o else prev; t = next((t for t in ok if t != last), ok[0])
        if o and o[-1][2] == t: o[-1][1] = y
        else: o.append([x, y, t])
    return o


def build(e, v):
    raw = moves(e); mo = merge([(a - LEAD, max(b + SETTLE, a - LEAD + MIN)) for a, b in raw], 4.5); no = hidden(e); bd = merge(e.ranges("board")); T = []
    w = e.c.get("words")
    if w: T = [(x["start"] - .3, x["end"] + .5) for x in json.load(open(e.file("words"))) if POINT.search(x["text"])]
    R = []
    def add(a, b, t):
        if b - a < .02: return
        if R and R[-1][2] == t and abs(R[-1][1] - a) < .02: R[-1][1] = b
        else: R.append([round(a, 3), round(b, 3), t])
    for ka, kb in e.keep:
        scr = [r for r in ((max(a, ka), min(b, kb)) for a, b in minus(ka, kb, no)) if r[1] > r[0]]; parts = [(a, b, 1) for a, b in scr] + [(max(a, ka), min(b, kb), 0) for a, b in merge(no) if min(b, kb) > max(a, ka)]
        for a, b, has in sorted(parts):
            seg = []                                            # (시작, 끝, 종류) 종류: move/board/still
            for x, y in minus(a, b, mo) if has else [(a, b)]:
                z = merge([(max(p, x), min(q, y)) for p, q in bd if min(q, y) - max(p, x) >= 4], 5)
                seg += [(p, q, "board") for p, q in z] + [(p, q, "still") for p, q in minus(x, y, z)]
            c = a; full = []
            for x, y, k in sorted(seg):
                if x > c: full.append((c, x, "move"))
                full.append((x, y, k)); c = y
            if c < b: full.append((c, b, "move"))
            for x, y, k in full:
                if k != "still": add(x, y, "screen" if k == "move" else "board"); continue
                if not has:
                    for r in person(e, v, x, y, R[-1][2] if R else None): add(*r)
                    continue
                if y - x < STILL: add(x, y, "screen" if not R or R[-1][2] in ("screen",) or y - x >= MIN else R[-1][2]); continue
                p = x + (SETTLE if R and R[-1][2] == "screen" and x - R[-1][1] < .02 and not mo else 0); B = []
                for g, h in minus(p, y, T):                     # 화면을 짚는 말은 화면으로
                    while h - g > 46: q = v.snap(g + 40, 2, g + 30, h - 5); B.append((g, q)); g = v.snap(q + 5, .6, q + 4, h)      # 40초마다 화면 5초
                    if h - g >= 5: B.append((g, h))
                c = x
                for g, h in B:
                    if g - c < MIN: g = c if not (R and R[-1][2] == "screen") else g
                    if y - h < MIN: h = y
                    add(c, g, "screen")
                    for r in person(e, v, g, h, R[-1][2] if R else None): add(*r)
                    c = h
                add(c, y, "screen")
    return tidy(e, v, R, mo), mo, raw


def circles(e, v, R):
    """화면 샷 위 얼굴 원: 말하는 사람, 3초 이상 유지. 내용을 가리면 오른쪽, 양쪽 다 가리면 숨김"""
    K = np.array(json.load(open(e.file("motion")))["corner"]); o = []
    for a, b, t in R:
        if t != "screen" or b - a < 2.5: continue
        s = [e.src("screen", x) for x in np.arange(a + .1, b, 1)]; s = [x[1] for x in s if x]; side = "L"
        if s:
            k = K[(K[:, 0] >= min(s) - 1) & (K[:, 0] <= max(s) + 1)]
            if len(k): l, r = np.median(k[:, 1]), np.median(k[:, 2]); side = "L" if l <= 3 else "R" if r <= 3 else None
        for x, y, w in v.turns(a, b):
            who = "other" if w > 0 else "me"; alt = "me" if who == "other" else "other"; who = who if e.covers(who, x, y) else alt
            if e.covers(who, x, y) and side: o.append([round(x, 3), round(y, 3), who, side])
    return o


def check(e, R, mo, raw):
    """계획이 규칙을 지키는지. 문제 목록을 돌려준다."""
    bad = []; bd = merge(e.ranges("board")); hid = hidden(e)
    for a, b in e.keep:
        s = [r for r in R if r[0] >= a - .02 and r[1] <= b + .02]
        if not s or abs(s[0][0] - a) > .05 or abs(s[-1][1] - b) > .05: bad.append(("구간 끝이 비었음", hms(a), hms(b)))
        for p, q in zip(s, s[1:]):
            if abs(p[1] - q[0]) > .02: bad.append(("샷 사이가 비거나 겹침", hms(p[1]), hms(q[0])))
    for a, b, t in R:
        if not e.covers(CAM.get(t, t), a, b): bad.append(("원본이 없는 샷", hms(a), hms(b), t))
        if t != "screen":
            for x, y in raw:
                if min(b, y) - max(a, x) > .15 and sum(q - p for p, q in minus(max(a, x), min(b, y), hid)) > .15: bad.append(("움직이는 화면을 가림", hms(max(a, x)), t))
        else:
            for x, y in hid:
                if min(b, y) - max(a, x) > .1: bad.append(("보이면 안 되는 화면이 나옴", hms(max(a, x))))
            for x, y in bd:
                for p, q in minus(max(a, x), min(b, y), mo) if min(b, y) > max(a, x) else []:
                    if q - p > 5: bad.append(("판서를 멈춘 화면으로 가림", hms(p), f"{q - p:.0f}초"))
    return bad


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument("cfg"); p.add_argument("-o", "--out"); z = p.parse_args()
    e = Edit(z.cfg); v = Voice(e); R, mo, raw = build(e, v); C = circles(e, v, R); bad = check(e, R, mo, raw); T = sum(b - a for a, b, _ in R); c, n = Counter(), Counter()
    for a, b, t in R: c[t] += b - a; n[t] += 1
    out = z.out or os.path.join(e.dir, "shots.json"); json.dump(dict(shots=R, circles=C, frames=e.total), open(out, "w"), ensure_ascii=False)
    print(f"전체 {T / 60:.1f}분, 샷 {len(R)}개, 얼굴 원 {len(C)}개 →", out); [print(f"  {k}: {x / T * 100:.0f}% {n[k]}개") for k, x in c.most_common()]
    s = [(hms(a), round(b - a, 1), t) for a, b, t in R if b - a < MIN]; print("3초 미만 샷", len(s), s[:10]); print("문제", len(bad)); [print("  ", *b) for b in bad[:40]]
    raise SystemExit(1 if bad else 0)
