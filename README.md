# 강의 멀티캠 편집 (lecture-multicam-edit)

카메라 여러 대와 화면 녹화로 찍은 수업을 AI가 편집하는 스킬입니다. Claude Code와 Codex에서 씁니다.

![화면 녹화에 얼굴 원을 넣은 장면, 칠판만 확대한 장면, 두 사람이 함께 나온 풀샷](images/scenes.jpg)

## 어떤 화면을 보여 줄지 이렇게 고릅니다

| 순서 | 상황 | 보여 줄 화면 |
|---|---|---|
| 1 | 화면 녹화가 움직임 | 화면 녹화 + 말하는 사람 얼굴 원 |
| 2 | 칠판에 판서 중 | 칠판만 확대하고 글씨를 진하게 |
| 3 | 화면을 짚는 말("여기", "이거 보시면") | 화면 녹화 + 얼굴 원 |
| 4 | 화면이 8초 넘게 멈춤 | 단독 샷과 풀샷 교차 |

- 소리는 옷에 단 핀 마이크만 씁니다.
- 두 사람의 자막을 파랑과 주황으로 나눕니다.
- 5분 시험본을 먼저 보여 주고, 확인받은 뒤 전체를 만듭니다.

## 설치

Claude Code나 Codex에 아래 글을 붙여 넣으세요.

```text
https://github.com/VIsion-Hub-KR/lecture-multicam-edit 에 있는 스킬을 설치해 줘.
skills/lecture-multicam-edit 폴더를 통째로 넣어 줘. 같은 이름의 스킬이 있으면 덮어쓰기 전에 먼저 물어봐 줘.
설치가 끝나면 내 컴퓨터에 더 필요한 프로그램이 무엇인지 알려 줘.
```

새 대화를 열고 "강의 멀티캠 편집해"라고 하면 시작합니다.

Claude Code의 플러그인으로 넣으려면 입력창에 아래 한 줄을 씁니다.

```text
/plugin install lecture-multicam-edit --marketplace VIsion-Hub-KR/lecture-multicam-edit
```

## 준비물

| 항목 | 쓰는 곳 |
|---|---|
| Mac (Apple Silicon) | 받아쓰기 모델이 Apple Silicon에서만 돌아갑니다 |
| 프리미어 프로 | 컷 편집과 내보내기 |
| [Adobe Premiere Pro MCP](https://github.com/hetpatel-11/Adobe_Premiere_Pro_MCP) | AI와 프리미어 연결 |
| ffmpeg, Python 3, uv | 영상 분석과 자막 넣기 |
| [DeepFilterNet](https://github.com/Rikorose/DeepFilterNet) 0.5.6 | 잡음 제거 |
| Paperlogy Regular 글꼴 | 자막 |

두 사람의 핀 마이크 소리가 왼쪽과 오른쪽으로 나뉘어 녹음된 영상이 필요합니다.

## 읽으면서 배우기

규칙이 왜 있는지 궁금하면 AI에게 물어보세요.

```text
lecture-multicam-edit 스킬을 읽고, 규칙마다 왜 필요한지 설명해 줘.
스킬에 이유가 적혀 있으면 그대로 알려 주고, 네 추측이면 추측이라고 말해 줘.
```

이 스킬이 나온 [실제 대화](https://lecture-chat-page.vercel.app/261225-lesson-edit/)도 볼 수 있습니다.

## 내 영상에 맞게 바꾸기

```text
lecture-multicam-edit 스킬을 내 영상에 맞게 바꾸고 싶어. 내가 정해야 할 것을 하나씩 물어봐 줘.
```

## 아직 확인하지 못한 것

- 172.6분 수업 한 편으로 만들었습니다. 다른 카메라와 조명에서는 색과 확대 값을 다시 맞춰야 합니다.
- 프리미어에 컷을 넣는 단계(`premiere.py build`)는 이 판으로 모의 실행만 했습니다. 처음에는 프로젝트를 복사해 두고 짧은 영상으로 시험하세요.
- Windows에서는 확인하지 않았습니다.

## 라이선스

MIT 라이선스입니다. 자유롭게 쓰고 고치고 나눌 수 있습니다.
