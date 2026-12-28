---
name: lecture-multicam-edit
description: '강의·1:1 수업을 여러 카메라와 화면 녹화로 찍은 영상을 편집합니다. 화면 녹화가 움직이면 화면을, 판서하면 칠판 확대를, 화면이 멈추면 사람 샷을 보여 줍니다. 말하는 사람 얼굴은 작은 원으로 넣고, 핀 마이크 소리와 두 색 자막까지 한 번에 만듭니다. "강의 멀티캠 편집해", "수업 녹화 편집해", "화면 녹화랑 카메라 합쳐서 편집해", "강의 영상 카메라 3대 컷편집해"에 사용합니다. 혼자 화면을 시연하는 강의 제작은 ai-guide-video를 사용합니다.'
---
<callout icon="/icons/list_gray.svg">
**목차**

<table-of-contents color="gray" />
</callout>

<callout icon="📌" color="gray_bg">
**3줄 요약**
- 수업을 다시 듣는 것이 목적입니다. 움직이는 화면 녹화가 항상 1순위입니다.
- 판서는 칠판만 크게, 진하게 보여 줍니다. 멈춘 화면에는 사람 샷을 씁니다.
- 5분 시험본을 확인받은 뒤 전체를 만듭니다. 자막은 처음부터 함께 넣습니다.
</callout>

## 화면을 고르는 기준

사용자가 정한 순서다. 위쪽이 먼저다.

| 순서 | 상황 | 보여 줄 화면 |
|---|---|---|
| 1 | 화면 녹화가 움직임(마우스, 스크롤, 입력) | 화면 녹화 + 얼굴 원 |
| 2 | 칠판에 판서 중 | 칠판만 확대, 글씨를 진하게 |
| 3 | 화면을 짚는 말("여기", "이거 보시면") | 화면 녹화 + 얼굴 원 |
| 4 | 화면이 8초 넘게 멈춤 | 단독 샷과 풀샷 교차 |

- 판서 중에 마우스가 움직이면 그 순간만 화면으로 바꾼다. 멈추면 칠판으로 돌아간다.
- 녹음 시계, 음성 파형, 깜빡이는 아이콘은 움직임으로 세지 않는다. 이것 때문에 11분 판서를 가린 적이 있다.
- 사람 샷은 6~15초마다 바꾼다. 같은 샷을 잇지 않는다. 40초마다 화면을 5초 보여 준다.
- 얼굴 원은 화면 높이의 약 22%다. 왼쪽 아래에 둔다. 내용을 가리면 오른쪽, 양쪽 다 가리면 숨긴다.
- 얼굴 원은 말하는 사람으로 바꾼다. 최소 3초 유지한다. 짧은 맞장구에는 바꾸지 않는다.
- 소리는 핀 마이크만 쓴다. 풀샷에서도 카메라 마이크를 쓰지 않는다. 핀 마이크가 없는 구간은 먼저 알린다.

## 시작 전 준비

- `K`는 이 스킬 폴더, `W`는 작업 폴더다. 모든 명령은 `K/scripts`의 파일을 쓴다.
- 필요한 것: ffmpeg, `uv`, numpy·scipy·Pillow가 있는 `python3`, 프리미어와 MCP Bridge 패널, Paperlogy Regular 글꼴.
- 잡음 제거에는 DeepFilterNet 0.5.6의 `deep-filter` 실행 파일을 쓴다. 없으면 공식 GitHub 릴리스에서 받는다. `DEEP_FILTER`에 경로를 넣는다.
- 받아쓰기는 이 컴퓨터에서 모델을 돌린다. 유료 API를 쓰지 않는다.
- 설정 파일 형식은 `references/edit-json.md`를 읽는다.
- 프리미어를 만지기 전에 `references/premiere-pitfalls.md`를 읽는다.
- 자막 문구를 쓰기 전에 `references/caption-guide.md`를 읽는다.

## 1. 질문하고 기획한다

자료를 먼저 읽는다. 자료로 알 수 있는 것은 묻지 않는다. 결과를 바꾸는 것만 묻는다.

- 누가 보는 영상인가. 본인만 보면 개인정보 가림이 필요 없을 수 있다.
- 시작과 끝, 뺄 구간은 어디인가.
- 화면 녹화가 두 개면 어느 쪽이 중심인가.
- 프레임 속도, 잘린 자리, 시계 차이, 녹화가 없는 구간을 맹점으로 보고한다.

## 2. 배치를 읽고 싱크를 맞춘다

기준 시퀀스는 읽기만 한다. 파일 이름 조각으로 트랙을 나눈다.

```bash
python3 "$K/scripts/premiere.py" list
python3 "$K/scripts/premiere.py" read --sequence <ID> -o "$W/edit.json" --screen "<화면>" --wide "<풀샷>" --me "<나>" --other "<상대>"
python3 "$K/scripts/mp4_index.py" audio "<화면 녹화>" "$W/screen.aac"
python3 "$K/scripts/sync.py" timeline "$W/edit.json" "$W/ref.wav" --track me
python3 "$K/scripts/sync.py" measure "$W/ref.wav" "$W/screen.aac" --every 30 -o "$W/seg.json"
```

- `ref.wav`는 핀 마이크가 녹음된 카메라 트랙으로 만든다. 두 사람 목소리가 좌우로 나뉘었는지 듣는다.
- `seg.json`의 `start_in_timeline`이 바뀌는 곳은 녹화가 잘린 자리다. 구간마다 `tracks.screen`을 나눈다.
- 소리를 맞춰도 프레임이 다르면 뒤로 갈수록 틀어진다. 앞·중간·뒤를 모두 잰다.

## 3. 움직임과 판서를 찾고 계획을 만든다

```bash
python3 "$K/scripts/motion.py" "<화면 녹화>" -o "$W/motion.json"
python3 "$K/scripts/mp4_index.py" keys "<상대 카메라>" "$W/keys" --step 10
python3 "$K/scripts/plan.py" "$W/edit.json" -o "$W/shots.json"
```

- 판서 구간은 자동으로 찾지 않는다. `keys` 그림을 번호 붙인 바둑판 한 장으로 모아 보고 `board`에 적는다.
- 칠판 확대 위치는 `board_view`에 적는다. 칠판이 화면 높이에 꽉 차야 한다.
- `plan.py`가 `문제 0`일 때만 다음으로 간다. 3초 미만 샷이 나오면 이유를 확인한다.

## 4. 소리를 정리한다

```bash
python3 "$K/scripts/clean_audio.py" "$W/edit.json" "$W/clean.wav"
```

채널별로 잡음을 뺀다. 말하지 않는 쪽을 20dB 낮춘다. 전체를 -16 LUFS에 맞춘다.

## 5. 자막을 만든다

```bash
python3 "$K/scripts/captions.py" split "$W/clean.wav" "$W/cap"
uv run --no-project --python 3.12 --with mlx-whisper --with numpy --with scipy python "$K/scripts/captions.py" listen "$W/edit.json" "$W/cap" --prompt "<강의 용어>"
uv run --no-project --python 3.12 --with torch --with transformers --with numpy python "$K/scripts/captions.py" emit "$W/cap"
python3 "$K/scripts/captions.py" align "$W/cap" --frames <총프레임>
```

- `listen` 다음에 `inNN.txt`를 읽고 `outNN.txt`를 직접 쓴다. 문구 기준은 `references/caption-guide.md`다.
- 나는 파랑, 상대는 주황 상자다. 한 줄, 의미 단위, 최대 22자다.
- 뜻이 확실하지 않은 문구는 시각과 함께 사용자에게 알린다.

## 6. 5분 시험본을 만든다

- 화면, 판서, 단독 샷, 풀샷, 화자 전환, 잘린 자리가 모두 들어가게 고른다. `keep`에 그 구간만 넣는다.
- 새 빈 시퀀스 두 개에 만든다. 이름은 `[Sequence]`로 시작한다. 하나는 본편, 하나는 얼굴 원이다.
- 단계는 `bin → face-lay → face-cut → face-set → lay → nest → cut → set → audio` 순서다. 먼저 `--dry-run`으로 확인한다.

```bash
python3 "$K/scripts/premiere.py" build "$W/edit.json" "$W/shots.json" --step bin --main <ID> --face <ID> --park <다른 ID> --dry-run
python3 "$K/scripts/premiere.py" verify "$W/edit.json" "$W/shots.json" --main <ID>
python3 "$K/scripts/premiere.py" export --sequence <ID> --out "$W/video.mp4"
python3 "$K/scripts/captions.py" burn "$W/cap" "$W/video.mp4" "$W/captioned.mp4"
```

`build`는 프리미어 프로젝트를 바꾸고 저장한다. 사용자가 같은 프로젝트를 편집하는지 먼저 확인한다. 시험본을 보여 주고 확인을 받은 뒤 전체로 간다.

## 7. 전체를 만들고 검사한다

전체 `keep`으로 3~6단계를 다시 한다. 아래 네 검사는 서로 독립이다. 동시에 돌린다.

```bash
python3 "$K/scripts/video_check.py" look "$W/edit.json" "$W/shots.json" "$W/video.mp4" -o "$W/look.jpg"
python3 "$K/scripts/video_check.py" sync "$W/edit.json" "$W/shots.json" "$W/video.mp4"
python3 "$K/scripts/video_check.py" audio "$W/clean.wav" "$W/video.mp4"
python3 "$K/scripts/captions.py" check "$W/cap" "$W/video.mp4" "$W/captioned.mp4"
```

- 장면 판을 직접 본다. 판서 중에 멈춘 화면이 나오면 계획을 고친다.
- 일부만 고쳤으면 그 구간만 내보낸다. `join.py`로 끼운다. 자르는 자리는 키프레임이어야 한다.
- 다른 사람이 볼 영상이면 업로드 전에 개인정보를 점검한다. 화면 글자와 말한 내용을 모두 본다.

## 8. 결과를 보고한다

- 완성본, 자막판, SRT의 위치와 길이를 알린다. 예전 판은 지우지 않는다.
- 화면·칠판·사람 샷의 비율을 알린다.
- 확인이 필요한 자막 문구를 시각과 함께 적는다.
- 검사하지 않은 것을 적는다.

## 시험한 범위

- 2026-12-25에 172.6분 수업(카메라 3대, 화면 녹화)의 실제 자료로 시험했다. 측정값은 `references/edit-json.md`에 있다.
- `premiere.py build`는 모의 실행만 했다. 실제로 쓴 코드를 정리한 판이다. 처음 쓸 때는 짧은 시험 시퀀스에서 단계마다 확인한다.
- `premiere.py export`와 `save`도 이 판으로는 실행하지 않았다.

## 작업로그

<toggle>
**v1.0 · 2026.12.25.(금) · 처음 작성**

- 1:1 수업 편집에서 사용자가 정한 기준과 절차를 묶었습니다.
- 판서 가림, 마이크 선택, 자막 색 지적을 기준에 넣었습니다.
</toggle>
