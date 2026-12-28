#!/usr/bin/env python3
"""프리미어에 컷 계획을 얹는다(MCP Bridge 패널). 기준 시퀀스는 읽기만 한다.

list                                    시퀀스 ID와 이름
read  --sequence ID [-o edit.json --screen .. --wide .. --me .. --other ..]
                                        트랙별 클립 배치를 읽는다. 파일 이름 조각을 주면 edit.json의 tracks를 만든다
build <edit.json> <shots.json> --step S --main ID --face ID [--dry-run]
      단계: bin → face-lay → face-cut → face-set → lay → nest → cut → set → audio   (단계마다 저장한다)
verify <edit.json> <shots.json> --main ID     시퀀스를 다시 읽어 계획과 프레임 단위로 비교
export --sequence ID --out 파일 [--preset .epr]
save

build 대상은 이름이 "[Sequence]"로 시작하는 새 빈 시퀀스 두 개다. 화면: V1 화면 녹화, V2 풀샷, V3 상대, V4 나, V5 얼굴 원.
"""
import argparse, glob, json, os, re, subprocess as sp, sys, time, uuid
import numpy as np
from common import Edit, FPS, die, fr

BR = os.environ.get("PREMIERE_BRIDGE_DIR", "/tmp/premiere-mcp-bridge"); TICK = 254016000000; VT = dict(screen=0, wide=1, other=2, me=3); CAM = dict(board="other")


def send(js, wait=60):
    """패널에 명령을 보내고 답을 읽는다."""
    try: age = time.time() - json.load(open(BR + "/bridge-heartbeat.json"))["t"] / 1000
    except (OSError, ValueError, KeyError): die("프리미어 연결 패널이 보이지 않습니다. 프리미어와 MCP Bridge 패널을 여세요.")
    if age > 60: die(f"연결 패널이 {age:.0f}초째 답이 없습니다. 프리미어가 멈췄는지 확인하세요. 강제 종료는 사용자에게 먼저 묻습니다.")
    i = uuid.uuid4().hex[:12]; c, r = f"{BR}/command-{i}.json", f"{BR}/response-{i}.json"
    with open(c + ".tmp", "w") as f: json.dump(dict(id=i, script="(function(){" + js + "})();", timeoutMs=wait * 1000), f)
    os.rename(c + ".tmp", c); end = time.time() + wait + 5
    while time.time() < end:
        if os.path.exists(r):
            time.sleep(.15)
            try: v = json.load(open(r))
            except ValueError: continue
            os.remove(r)
            for _ in range(4):
                if isinstance(v, dict) and "result" in v: v = v["result"]
                elif isinstance(v, str):
                    try: v = json.loads(v)
                    except ValueError: break
                else: break
            if isinstance(v, dict) and (v.get("err") or v.get("error")): die("프리미어: " + str(v.get("err") or v.get("error")))
            return v
        time.sleep(.1)
    if os.path.exists(c): os.remove(c)
    die("시간 안에 답이 없습니다. 같은 명령을 바로 다시 보내지 말고 프리미어 상태부터 보세요.")


SEQ = 'var p=app.project,s=null,i,j;for(i=0;i<p.sequences.numSequences;i++)if(p.sequences[i].sequenceID==%s)s=p.sequences[i];if(!s)return JSON.stringify({err:"시퀀스를 찾지 못했습니다"});'
COMP = 'function comp(c,re){for(var i=0;i<c.components.numItems;i++)if(re.test(c.components[i].matchName))return c.components[i];return null;}'


def read(seq):
    """[트랙, 시작, 끝, 원본 시작, 켜짐, 이름, 원본 경로, 배율, 위치]"""
    o = []; i = 0; t = 0
    while True:
        x = send(SEQ % json.dumps(seq) + COMP + '''var L=[],T=%d,I=%d,tr=s.videoTracks[T];if(!tr)return JSON.stringify({end:1});for(i=I;i<tr.clips.numItems&&i<I+250;i++){var c=tr.clips[i],M=comp(c,/ADBE Motion/),u="";try{u=c.projectItem.getMediaPath();}catch(e){}
L.push([T,c.start.seconds,c.end.seconds,c.inPoint.seconds,c.disabled?0:1,c.name,u,M?M.properties[1].getValue():0,M&&!M.properties[0].isTimeVarying()?M.properties[0].getValue():null]);}return JSON.stringify({L:L,n:tr.clips.numItems,tracks:s.videoTracks.numTracks,name:s.name});''' % (t, i), 120)
        if x.get("end"): return o
        o += x["L"]; i += 250
        if i >= x["n"]:
            t += 1; i = 0
            if t >= x["tracks"]: return o


LIB = '''var o={},st="시작";try{app.enableQE();var p=app.project,D=%s,i,j,s=null,FR=1001/30000;for(i=0;i<p.sequences.numSequences;i++)if(p.sequences[i].sequenceID==D.sid)s=p.sequences[i];
if(!s||s.name.indexOf("[Sequence]")!=0)return JSON.stringify({err:"대상 시퀀스가 아닙니다"});if(p.activeSequence.sequenceID!=D.sid)p.openSequence(D.sid);var q=qe.project.getActiveSequence();if(q.guid!=D.sid)return JSON.stringify({err:"시퀀스를 열지 못했습니다"});
var IT={},PI={};(function(){var S=[p.rootItem];while(S.length){var f=S.pop();if(!f.children)continue;for(var j=0;j<f.children.numItems;j++){var x=f.children[j];if(x.type==2)S.push(x);else{IT[x.nodeId]=x;try{var u=x.getMediaPath();if(u&&!PI[u])PI[u]=x;}catch(e){}}}}})();
''' + COMP + '''
function at(tr,f){for(var i=tr.clips.numItems-1;i>=0;i--)if(Math.abs(tr.clips[i].start.seconds-f*FR)<.02)return tr.clips[i];return null;}
function qat(ti,f){var t=q.getVideoTrackAt(ti);for(var i=0;i<t.numItems;i++){var k=t.getItemAt(i);if(String(k.type)!="Empty"&&Math.abs(k.start.secs-f*FR)<.02)return k;}return null;}
function fx(ti,f,n){qat(ti,f).addVideoEffect(qe.project.getVideoEffectByName(n));return at(s.videoTracks[ti],f);}
function place(d){var it=IT[d.node],tr=s.videoTracks[d.tr],o0=it.getOutPoint().seconds,i0=it.getInPoint().seconds,len=(d.f1-d.f0)*FR;try{it.setInPoint(d.a,4);it.setOutPoint(d.a+len+.2,4);tr.overwriteClip(it,d.f0*FR+.001);}finally{it.setInPoint(i0,4);it.setOutPoint(o0,4);}
var c=at(tr,d.f0);if(!c)throw new Error("놓인 클립 없음 "+d.f0);var e=new Time();e.ticks=String(d.f1*8475667200);c.end=e;return c;}
%s
}catch(e2){o.err=st+": "+e2.toString()+" line "+e2.line;}return JSON.stringify(o);'''


def js(sid, body, wait=110, **d): return send(LIB % (json.dumps(dict(d, sid=sid), ensure_ascii=False), body), wait)


def tc(f):
    d, m = divmod(f, 17982); x = f + 18 * d + (2 * ((m - 2) // 1798) if m > 1 else 0); return "%02d;%02d;%02d;%02d" % (x // 108000 % 24, x // 1800 % 60, x // 30 % 60, x % 30)


# ---- 계획 → 놓을 조각과 규칙
def pieces(e, tracks):
    """카메라·화면을 구간째 놓는 조각. 샷은 나중에 켜고 끈다."""
    o = []; dl = e.c.get("delay", {})                          # 트랙별 미세 보정(초). sync 검사 결과로 채운다
    for t in tracks:
        for a, b, f in e.base:
            for r in e.tracks[t]:
                x, y = max(a, r["t0"]), min(b, r["t1"])
                if y - x > .05: o.append(dict(tr=VT[t], file=r["file"], a=max(0, x - r["t0"] + r["src"] + dl.get(t, 0)), f0=f + fr(x - a), f1=f + fr(y - a), s=100 if t == "screen" else e.c.get("cam_scale", 50), t=t))
    return o


def rules(e, shots, t):
    """그 트랙에서 켜 둘 구간과 배율·위치"""
    o = []
    for a, b, k in shots:
        if CAM.get(k, k) != t: continue
        d = dict(f0=e.out(a), f1=e.out(b, True), s=100 if t == "screen" else e.c.get("cam_scale", 50), pos=[.5, .5])
        if k == "board":
            v = next((v for v in e.c.get("board_view", []) if v[0] <= a + .1 and b - .1 <= v[1]), None)
            if not v: die(f"칠판 확대 위치(board_view)가 없습니다: {a}~{b}")
            d.update(s=v[2] * 100, pos=v[3:5], board=1)
        o.append(d)
    return o


def faces(e, C, who):
    """얼굴 원 시퀀스: 얼굴이 원(가로 .5, 세로 .46)에 오도록. face_view [who, 시작, 끝, 얼굴 x, 얼굴 y, 얼굴 폭](원본 비율)"""
    o = []
    for a, b, w, side in C:
        if w != who: continue
        v = next((v for v in e.c.get("face_view", []) if v[0] == w and v[1] <= (a + b) / 2 < v[2]), None)
        if not v: die(f"얼굴 위치(face_view)가 없습니다: {w} {a}~{b}")
        s = max(390 / (v[5] * 3840), .52); W, H = 3840 * s / 1920, 2160 * s / 1080; x, y = .5 - (v[3] - .5) * W, .46 - (v[4] - .5) * H
        o.append(dict(f0=e.out(a), f1=e.out(b, True), s=round(s * 100, 1), pos=[round(min(max(x, .785 - W / 2), .215 + W / 2), 4), round(min(max(y, 1.002 - H / 2), H / 2 - .002), 4)]))
    return o


LAY = 'o.n=0;for(var n=0;n<D.ops.length;n++){var d=D.ops[n];st="놓기 "+d.f0;var c=place(d);if(d.lum){c=fx(d.tr,d.f0,"Lumetri 색상");var L=comp(c,/Lumetri/);for(var y in d.lum)L.properties[Number(y)].setValue(d.lum[y],true);}comp(c,/ADBE Motion/).properties[1].setValue(d.s,true);o.n++;}for(i=0;i<s.audioTracks.numTracks;i++)for(j=s.audioTracks[i].clips.numItems-1;j>=0;j--)s.audioTracks[i].clips[j].remove(false,false);'
PARK = 'if(D.park)p.openSequence(D.park);'                      # 화면에는 다른 시퀀스를 열어 두어 다시 그리지 않게 한다
CUT = PARK + 'var tr=q.getVideoTrackAt(D.tr),t0=new Date().getTime();o.n=0;for(i=0;i<D.t.length;i++){tr.razor(D.t[i]);o.n++;if(new Date().getTime()-t0>60000)break;}'
SET = PARK + '''var tr=s.videoTracks[D.tr],R=D.r,k=0,t0=new Date().getTime(),N=tr.clips.numItems,eq=function(a,b){return Math.abs(a-b)<.0002;};o.next=N;o.total=N;o.w=0;o.miss=0;
var QM={};if(D.level){var qt=q.getVideoTrackAt(D.tr);for(j=0;j<qt.numItems;j++){var z=qt.getItemAt(j);if(String(z.type)!="Empty")QM[Math.round(z.start.secs/FR)]=z;}}
for(i=D.i;i<N;i++){if(new Date().getTime()-t0>50000){o.next=i;break;}var c=tr.clips[i],f=Math.round(c.start.seconds/FR),g=Math.round(c.end.seconds/FR),h=null;while(k<R.length&&R[k].f1<=f)k++;if(k<R.length){if(R[k].f0<=f&&g<=R[k].f1)h=R[k];else if(R[k].f0<g&&R[k].f1>f)o.miss++;}
if(!h){if(!c.disabled){c.disabled=true;o.w++;}continue;}if(c.disabled){c.disabled=false;o.w++;}var P=comp(c,/ADBE Motion/).properties;if(!eq(P[1].getValue(),h.s)){P[1].setValue(h.s,false);o.w++;}var v=P[0].getValue();if(!eq(v[0],h.pos[0])||!eq(v[1],h.pos[1])){P[0].setValue(h.pos,false);o.w++;}
if(h.board&&D.level){var L=comp(c,/ADBE Levels/);if(!L){QM[f].addVideoEffect(qe.project.getVideoEffectByName("레벨"));c=tr.clips[i];L=comp(c,/ADBE Levels/);}L.properties[0].setValue(D.level.black,false);L.properties[1].setValue(D.level.white,false);L.properties[4].setValue(D.level.gamma,false);var U=comp(c,/Lumetri/);if(U)for(var y in D.level.lumetri)U.properties[Number(y)].setValue(D.level.lumetri[y],false);o.w++;}}'''


def build(e, S, C, step, main, face, park, dry):
    F, lum = step.startswith("face"), e.c.get("color", {}); sid = face if F else main; save = lambda: dry or send('app.project.save();return "1";', 120)
    vo = os.path.join(e.dir, "video_only.json"); node = json.load(open(vo)) if os.path.exists(vo) else {}
    def run(body, wait=110, **d): return print("  (시험) ", body[:60].replace("\n", " "), str(d)[:160]) if dry else js(sid, body, wait, **d)
    if step == "bin":                                          # 소리를 뺀 클립. 소리까지 놓으면 프리미어가 교착에 빠진 적이 있다
        files = sorted({r["file"] for t in VT for r in e.tracks.get(t, [])}); r = run('var b=null;for(i=0;i<p.rootItem.children.numItems;i++)if(p.rootItem.children[i].name==D.bin)b=p.rootItem.children[i];if(!b)b=p.rootItem.createBin(D.bin);o.m={};for(var n=0;n<D.files.length;n++){var u=D.files[n],it=PI[u];if(!it)throw new Error("프로젝트에 없는 파일 "+u);var x=it.createSubClip("영상만_"+it.name,"0",String(it.getOutPoint().ticks),0,1,0);x.moveBin(b);if(Math.abs(x.getOutPoint().seconds-it.getOutPoint().seconds)>.05)throw new Error("길이 다름 "+u);o.m[u]=x.nodeId;}', files=files, bin=e.c.get("bin", "멀티캠_영상만"))
        if r: json.dump(r["m"], open(vo, "w"), ensure_ascii=False); print("영상만 클립", len(r["m"]))
    elif step in ("lay", "face-lay"):
        P = pieces(e, ("other", "me") if F else ("screen", "wide", "other", "me")); [p.update(node=node.get(p["file"], "?"), lum=lum.get(p["t"]), tr={2: 0, 3: 1}[p["tr"]] if F else p["tr"]) for p in P]
        if not dry and any(p["node"] == "?" for p in P): die("먼저 --step bin을 실행하세요.")
        if not dry and any(c[0] <= (1 if F else 3) for c in read(sid)): die("대상 시퀀스가 비어 있지 않습니다. 새 빈 시퀀스를 쓰세요.")
        for i in range(0, len(P), 2): run(LAY, 200, ops=[{k: v for k, v in p.items() if k not in ("file", "t")} for p in P[i:i + 2]]); print("놓기", min(i + 2, len(P)), "/", len(P), flush=True)
    elif step in ("cut", "set", "face-cut", "face-set"):
        G = [(0, faces(e, C, "other")), (1, faces(e, C, "me"))] if F else [(VT[t], rules(e, S, t)) for t in ("wide", "other", "me")] + [(4, ring(e, C))]
        for tr, R in G:
            if step.endswith("cut"):
                L = [f for f in sorted({x for r in R for x in (r["f0"], r["f1"])}) if 0 < f < e.total]; i = 0
                while i < len(L):
                    x = run(CUT, 150, tr=tr, t=[tc(f) for f in L[i:i + 120]], park=park); i += x["n"] if x else 120; print("트랙", tr + 1, "자르기", min(i, len(L)), "/", len(L), flush=True)
            else:
                i = 0
                while True:
                    x = run(SET, 150, tr=tr, r=R, i=i, park=park, level=e.c.get("board_level") if tr == 2 and not F else None)
                    if not x: break
                    i = x["next"]; print("트랙", tr + 1, "설정", i, "/", x["total"], "바꾼 값", x["w"], "어긋남", x["miss"], flush=True)
                    if x["miss"]: die("자른 자리와 계획이 다릅니다. cut 단계를 다시 확인하세요.")
                    if i >= x["total"]: break
    elif step == "nest":
        run('while(q.numVideoTracks<5)q.addTracks(1,q.numVideoTracks,0);var fs=null;for(i=0;i<p.sequences.numSequences;i++)if(p.sequences[i].sequenceID==D.face)fs=p.sequences[i];IT["F"]=fs.projectItem;place({tr:4,node:"F",a:0,f0:0,f1:D.T});fx(4,0,"둥근 자르기");var c=fx(4,0,"그림자 효과"),R=comp(c,/Impact_Crop/);R.properties[1].setValue(21.875,true);R.properties[2].setValue(21.875,true);R.properties[7].setValue(100,true);comp(c,/ADBE Motion/).properties[1].setValue(22,true);for(i=0;i<s.audioTracks.numTracks;i++)for(j=s.audioTracks[i].clips.numItems-1;j>=0;j--)s.audioTracks[i].clips[j].remove(false,false);', face=face, T=e.total)
    elif step == "audio":
        run('p.importFiles([D.f],true,p.rootItem,false);var it=null,S=[p.rootItem];while(S.length){var f=S.pop();if(!f.children)continue;for(j=0;j<f.children.numItems;j++){var x=f.children[j];if(x.type==2)S.push(x);else if(x.getMediaPath&&x.getMediaPath()==D.f)it=x;}}if(!it)throw new Error("소리를 가져오지 못했습니다");s.audioTracks[0].overwriteClip(it,0);o.end=s.audioTracks[0].clips[0].end.seconds;', f=e.file("clean_audio"))
    else: die("모르는 단계입니다: " + step)
    save(); print(step, "끝")


def ring(e, C):
    """본편에서 얼굴 원을 켜 둘 구간. 왼쪽/오른쪽 아래"""
    o = []
    for a, b, w, side in C:
        f0, f1, pos = e.out(a), e.out(b, True), [159 / 1920, 921 / 1080] if side == "L" else [1761 / 1920, 921 / 1080]
        if o and o[-1]["f1"] == f0 and o[-1]["pos"] == pos: o[-1]["f1"] = f1
        else: o.append(dict(f0=f0, f1=f1, s=22, pos=pos))
    return o


def verify(e, S, main):
    L = read(main); T = e.total; on = np.zeros((4, T), bool); src = []; F = lambda t: int(round(t * FPS)); P = pieces(e, VT)
    for tr, a, b, i, en, *_ in L:
        if tr < 4 and en: on[tr, F(a):F(b)] = 1
        if tr < 4: src += [abs(i - (p["a"] + (F(a) - p["f0"]) / FPS)) for p in P if p["tr"] == tr and p["f0"] <= F(a) < p["f1"]][:1]
    want = np.full(T, -1); [want.__setitem__(slice(e.out(a), e.out(b, True)), VT[CAM.get(t, t)]) for a, b, t in S]
    got = np.select([on[3], on[2], on[1], on[0]], [3, 2, 1, 0], -1); d = np.where(got != want)[0]; o = int((on[1:].sum(0) > 1).sum())
    print(f"클립 {len(L)}개, 빈 프레임 {int((got < 0).sum())}, 계획과 다른 프레임 {len(d)} {d[:10].tolist()}, 사람 샷 겹침 {o}, 원본 위치 차이 최대 {max(src or [0]):.3f}초"); return bool(len(d) or o or max(src or [0]) > .1)


def export(seq, out, preset):
    if os.path.exists(out): die("이미 있는 파일입니다: " + out)
    preset = preset or (sorted(glob.glob("/Applications/Adobe Premiere Pro */Adobe Premiere Pro *.app/Contents/MediaIO/systempresets/4E49434B_48323634/01 - Match Source - High bitrate.epr")) or [None])[-1]
    if not preset: die("H.264 프리셋(.epr)을 찾지 못했습니다. --preset으로 지정하세요.")
    d = lambda f: (lambda r: float(r) if r else 0)(sp.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f], capture_output=True, text=True).stdout.strip())
    n = float(send(SEQ % json.dumps(seq) + 'return JSON.stringify({n:Number(s.end)/%d});' % TICK)["n"]); i = uuid.uuid4().hex[:12]
    json.dump(dict(id=i, script="(function(){" + SEQ % json.dumps(seq) + "return String(s.exportAsMediaDirect(%s,%s,0));})();" % (json.dumps(out), json.dumps(preset)), timeoutMs=43200000), open(f"{BR}/command-{i}.json", "w")); t = time.time(); last = 0
    while time.time() - t < n * 4 + 600:                       # 패널 답은 믿지 않고 파일 길이로 끝을 판단한다
        time.sleep(10)
        if os.path.exists(out) and abs(d(out) - n) < .2: print(f"{n:.1f}초 영상, {time.time() - t:.0f}초 걸림 → {out}"); return
        if time.time() - last > 300: last = time.time(); print("내보내는 중", f"{(last - t) / 60:.0f}분", flush=True)
    die("내보내기가 끝나지 않았습니다. 프리미어 화면을 확인하세요.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="c", required=True); s.add_parser("list"); s.add_parser("save")
    a = s.add_parser("read"); a.add_argument("--sequence", required=True); a.add_argument("-o", "--out"); [a.add_argument("--" + k) for k in VT]
    a = s.add_parser("build"); a.add_argument("cfg"); a.add_argument("shots"); a.add_argument("--step", required=True); a.add_argument("--main", required=True); a.add_argument("--face", required=True); a.add_argument("--park", help="작업 중 화면에 열어 둘 다른 시퀀스 ID"); a.add_argument("--dry-run", action="store_true")
    a = s.add_parser("verify"); a.add_argument("cfg"); a.add_argument("shots"); a.add_argument("--main", required=True); a = s.add_parser("export"); a.add_argument("--sequence", required=True); a.add_argument("--out", required=True); a.add_argument("--preset"); z = p.parse_args()
    if z.c == "list": [print(x[0], "%8.1f초" % (x[2] / TICK), x[1]) for x in send('var p=app.project,o=[];for(var i=0;i<p.sequences.numSequences;i++){var s=p.sequences[i];o.push([s.sequenceID,s.name,Number(s.end)]);}return JSON.stringify(o);')]
    elif z.c == "save": print(send('app.project.save();return "저장";', 120))
    elif z.c == "export": export(z.sequence, z.out, z.preset)
    elif z.c == "read":
        L = read(z.sequence); T = {k: [] for k in VT}
        for tr, a, b, i, en, n, u, *_ in L:
            k = [k for k in VT if getattr(z, k) and getattr(z, k) in n]
            if len(k) > 1: die(f"이름 조각이 겹칩니다: {n} → {k}")
            if k: T[k[0]].append(dict(file=u, t0=round(a, 4), t1=round(b, 4), src=round(i, 4)))
        [print(f"V{c[0] + 1} {c[1]:9.2f}~{c[2]:9.2f} 원본 {c[3]:8.2f} {'켬' if c[4] else '끔'} {c[5]}") for c in L[:60]]; print("클립", len(L), {k: len(v) for k, v in T.items()})
        if z.out:
            if os.path.exists(z.out): die("이미 있는 파일입니다: " + z.out)
            json.dump(dict(keep=[], tracks=T, audio="ref.wav", audio_from=0, me_channel="L", motion="motion.json", clean_audio="clean.wav", no_screen=[], no_wide=[], board=[], board_view=[], face_view=[]), open(z.out, "w"), ensure_ascii=False, indent=1); print("→", z.out)
    else:
        e = Edit(z.cfg); d = json.load(open(z.shots))
        if z.c == "verify": sys.exit(1 if verify(e, d["shots"], z.main) else 0)
        build(e, d["shots"], d["circles"], z.step, z.main, z.face, z.park, z.dry_run)
