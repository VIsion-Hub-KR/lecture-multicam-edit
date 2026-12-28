"""설정(edit.json)과 시간 환산. 시각은 모두 '기준 시퀀스 초', 출력은 29.97fps 프레임."""
import json, os, sys

FPS = 30000 / 1001


def die(msg):
    print("중단: " + msg, file=sys.stderr)
    sys.exit(1)


def fr(sec):
    return int(round(sec * FPS))


def hms(sec):
    return "%d:%02d:%05.2f" % (sec // 3600, sec % 3600 // 60, sec % 60)


class Edit:
    """트랙 이름: screen(화면 녹화), wide(풀샷), me(나 단독), other(상대 단독)"""

    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.dir = os.path.dirname(self.path)
        self.c = json.load(open(path, encoding="utf-8"))
        self.keep = [tuple(k) for k in self.c["keep"]]
        self.tracks = {k: sorted(v, key=lambda r: r["t0"]) for k, v in self.c["tracks"].items()}
        for a, b in self.keep:
            if b <= a:
                die(f"keep 구간이 뒤집혔습니다: {a}~{b}")
        for (a, b), (c, d) in zip(self.keep, self.keep[1:]):
            if c < b:
                die(f"keep 구간이 겹칩니다: {b} > {c}")
        self.base, f = [], 0
        for a, b in self.keep:
            self.base.append((a, b, f))
            f += fr(b - a)
        self.total = f

    def file(self, name):
        p = os.path.expanduser(self.c[name])
        return p if os.path.isabs(p) else os.path.join(self.dir, p)

    def ranges(self, name):
        return [tuple(r) for r in self.c.get(name, [])]

    def out(self, t, end=False):
        """기준 시각 → 출력 프레임. end=True면 구간 끝으로 읽는다."""
        for a, b, f in self.base:
            if (a - .02 <= t < b - .001) or (end and a < t <= b + .02):      # 반 프레임 반올림까지 허용
                return f + max(0, min(fr(t - a), fr(b - a)))
        die(f"남기지 않는 시각입니다: {t}")

    def ref(self, frame):
        """출력 프레임 → 기준 시각"""
        for a, b, f in self.base:
            if f <= frame < f + fr(b - a):
                return a + (frame - f) / FPS
        die(f"출력 범위 밖 프레임입니다: {frame}")

    def src(self, track, t):
        """그 시각의 원본 (파일, 원본 초). 없으면 None"""
        for r in self.tracks.get(track, []):
            if r["t0"] <= t < r["t1"]:
                return r["file"], t - r["t0"] + r["src"]

    def covers(self, track, a, b, tol=.05):
        x = a
        for r in self.tracks.get(track, []):
            if r["t0"] <= x + tol and r["t1"] > x:
                x = r["t1"]
            if x >= b - tol:
                return True
        return False


def overlap(a, b, R):
    return sum(max(0, min(b, y) - max(a, x)) for x, y in R)
