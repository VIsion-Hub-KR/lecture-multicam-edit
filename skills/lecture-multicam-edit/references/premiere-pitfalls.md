<callout icon="/icons/list_gray.svg">
**목차**

<table-of-contents color="gray" />
</callout>

<callout icon="📌" color="gray_bg">
**3줄 요약**
- 기준 시퀀스는 고치지 않습니다. 새 빈 시퀀스에 만듭니다.
- 영상만 있는 클립을 놓습니다. 소리까지 놓으면 프리미어가 멈춘 적이 있습니다.
- 단계마다 저장하고 다시 읽어 확인합니다.
</callout>

## 작업 전에 확인할 것

- 사용자는 같은 프로젝트의 다른 시퀀스를 편집할 수 있다. 시작 전에 알리고 겹치지 않게 한다.
- 시퀀스는 이름이 아니라 ID로 지정한다. `build`는 이름이 `[Sequence]`로 시작하지 않으면 멈춘다.
- 원본과 예전 판, 서브클립 빈은 지우지 않는다.
- 연결 폴더는 `/tmp/premiere-mcp-bridge`다. 패널 신호가 60초 넘게 끊기면 명령을 보내지 않는다.

## 놓기

- 새로 놓은 4K 클립은 비율이 100%다. 1080p 시퀀스에서는 50%로 맞춘다.
- 카메라 클립을 소리와 함께 놓으면 파형·대본 갱신이 겹친다. 프리미어가 멈춰 되살아나지 않은 적이 있다. `bin` 단계에서 영상만 있는 서브클립을 만들어 쓴다.
- 카메라 파일이 바뀌는 자리에는 1~2프레임 빈틈이 생긴다. `verify`의 `빈 프레임`이 0인지 본다.
- 23.976fps 원본의 소리를 쓰면 5프레임 배수에서 자른다. 그렇지 않으면 1프레임씩 밀린다. 이 스킬은 소리를 따로 만들어 이 문제를 피한다.

## 속도

- 자르는 동안 화면에는 다른 시퀀스를 열어 둔다. `--park`에 그 ID를 넣는다.
- 미디어 분석이 NAS를 읽으면 자르기가 한 번에 1초씩 걸린다. 조립 중에만 끈다. 끝나거나 실패하면 반드시 원래 값으로 되돌린다. 먼저 현재 값을 읽어 적어 둔다.

```bash
cd "$K/scripts"
python3 -c 'import premiere as p;print(p.send("return String(app.properties.getProperty(\"BE.Prefs.MediaIntelligence.AnalyzeImportedMediaForMISO\"));"))'
python3 -c 'import premiere as p;print(p.send("var P=app.properties,K=\"BE.Prefs.MediaIntelligence.AnalyzeImportedMediaForMISO\";P.setProperty(K,false,1,false);return String(P.getProperty(K));"))'
```

되돌릴 때는 두 번째 명령의 `false,1,false`를 `true,1,false`로 바꾼다. 원래 값이 `true`일 때만 바꾼다.

## 멈췄을 때

- 답이 없으면 같은 명령을 다시 보내지 않는다. 먼저 `verify`나 `read`로 어디까지 됐는지 확인한다.
- 강제 종료는 사용자 승인을 받는다. 저장하지 않은 사용자 작업이 사라질 수 있다.
- `lay` 단계는 빈 시퀀스에서만 시작한다. 중간에 멈추면 새 빈 시퀀스에서 다시 한다.
- `cut`과 `set`은 다시 실행해도 같은 결과가 되게 만들었다. 실제 프로젝트에서는 아직 확인하지 않았다.

## 내보내기와 자막

- 완료는 패널의 답이 아니라 파일 길이로 판단한다.
- 자막을 입힐 때 색 범위 표시가 빠지면 밝기가 달라진다. `captions.py burn`은 bt709 표시를 붙인다.
- 나눠 만든 조각은 다시 압축하지 않고 잇는다. 이음매의 앞뒤 프레임을 검사한다.

## 작업로그

<toggle>
**v1.0 · 2026.12.25.(금) · 처음 작성**

- 172.6분 시퀀스를 조립하며 만난 문제와 예방법을 정리했습니다.
</toggle>
