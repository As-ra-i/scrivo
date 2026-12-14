<p align="center">
  <img src="assets/icon.png" width="128" height="128" alt="Scrivo 아이콘">
</p>

<h1 align="center">Scrivo</h1>

<p align="center">
  말하면 글로 바꿔 지금 입력 중인 곳에 붙여 넣는 macOS 메뉴 막대 앱입니다. 모든 처리는 Mac 안에서 이루어집니다.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-macOS_26+_(Apple_Silicon)-blue" alt="macOS 26+">
  <img src="https://img.shields.io/badge/model-Qwen3--ASR--1.7B--8bit-green" alt="Model">
  <img src="https://img.shields.io/badge/runtime-MLX-orange" alt="MLX">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-Hans.md">简体中文</a> · <a href="README.zh-Hant.md">繁體中文</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a>
</p>

---

Scrivo는 shpark의 [vvrite](https://github.com/shaircast/vvrite)를 바탕으로 만든 포크이며 MIT 라이선스를 따릅니다. vvrite의 핵심(MLX로 Mac에서 직접 돌리는 Qwen3-ASR)은 그대로 두고 다음을 더했습니다.

- **M5 Mac 오류 수정.** vvrite 배포본은 M5 뉴럴 가속기용 커널이 빠진 옛 `mlx.metallib`를 넣어 `Unable to load kernel` 오류로 받아쓰기가 실패했습니다. Scrivo는 맞는 라이브러리를 넣었습니다.
- **클릭해서 붙여넣기.** 안전하게 붙여 넣을 수 없을 때(포커스가 옮겨졌거나 입력칸이 없을 때) 글을 잠시 보관했다가, 같은 창의 입력칸을 클릭하면 넣습니다.
- **더 안전한 마지막 받아쓰기 지우기.** 붙여 넣은 글이 같은 입력칸의 커서 바로 앞에 그대로 있을 때만 지웁니다. 확인할 수 없으면 아무것도 지우지 않습니다.
- **클립보드 보존.** 붙여 넣은 뒤 원래 클립보드를 되돌립니다. 그사이 새로 복사한 것이 있으면 그대로 둡니다.
- **안 쓸 때 메모리 비우기.** 몇 분 동안 받아쓰기를 안 하면 모델(메모리 약 2GB)을 내려놓고, 다시 말하기 시작할 때 불러옵니다.
- **새 설정 화면.** 정보 탭에서 설치된 버전과 최신 버전을 나란히 비교합니다.
- **사라지지 않는 설정.** 설정을 `~/Library/Application Support/Scrivo/settings-backup.json`에도 저장해 두고, 설정 파일이 사라지면 여기서 되살립니다.

## 사용 방법

1. 단축키를 누릅니다(기본 `Option + Space`).
2. 말합니다. 작은 녹음 카드가 나타납니다.
3. 단축키를 다시 눌러 멈춥니다.
4. Mac 안에서 글로 바뀌어 지금 입력 중인 칸에 붙여 넣어집니다.

키를 누르고 있는 방식이 편하다면 설정에서 **누르고 말하기**로 바꾸고, 말하는 동안 키(오른쪽 `⌘` 같은 보조 키 하나도 됩니다)를 누르고 있으면 됩니다. 두 번 누르면 손을 떼도 계속 녹음하고, 한 번 더 누르면 끝납니다.

## 개인정보

목소리와 글은 Mac 밖으로 나가지 않습니다. Scrivo가 인터넷을 쓰는 경우는 처음 실행할 때 Hugging Face에서 음성 모델을 받을 때와, GitHub에서 업데이트를 확인할 때(하루 한 번, 설정 → 정보에서 끌 수 있음)뿐입니다.

## 요구 사항

- macOS 26 이상의 Apple Silicon Mac
- 음성 모델용 디스크 공간 약 2.3GB
- 마이크 권한, 손쉬운 사용 권한(전역 단축키와 붙여넣기에 필요)

## 설치

[Releases](https://github.com/As-ra-i/scrivo/releases)에서 최신 `Scrivo.dmg`를 받아 Scrivo를 응용 프로그램 폴더로 옮기세요. 처음 실행하면 권한, 단축키, 모델 받기를 차례로 안내합니다.

### 소스에서 실행

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

### 앱 빌드

- `./scripts/build_local.sh --install`은 업데이트 기능 없이 로컬용으로 빌드해 `/Applications`에 설치합니다(이전 앱은 `Scrivo-previous.app`으로 남깁니다). 키체인의 첫 번째 코드 서명 인증서(또는 `SIGN_IDENTITY`)로 서명하므로 다시 빌드해도 허용한 권한이 유지됩니다.
- `./scripts/build.sh`는 배포용 빌드입니다. Sparkle을 넣고 서명, 공증, 스테이플링을 거쳐 DMG를 만듭니다. Developer ID Application 인증서(`DEVELOPER_ID`), `notarytool` 프로필(`NOTARY_PROFILE`), Sparkle EdDSA 키(`./scripts/prepare_sparkle.sh` 실행 후 `vendor/Sparkle/bin/generate_keys --account scrivo-as-ra-i`)가 필요합니다. `SPARKLE_GENERATE_APPCAST=1`을 주면 GitHub 릴리스용 `appcast.xml`도 만듭니다.

## 단축키

| 동작 | 단축키 |
|---|---|
| 녹음 시작 / 멈춤(켜고 끄기 방식) | `Option + Space`(변경 가능) |
| 누르고 말하기(누르고 말하기 방식) | `오른쪽 ⌘` 누르고 있기(변경 가능) |
| 손 떼고 계속 녹음(누르고 말하기 방식) | 두 번 누르기, 한 번 더 누르면 끝 |
| 녹음 취소 | `Escape` |
| 마지막 받아쓰기 지우기(기본 꺼짐) | `Option + Shift + Z`(변경 가능) |
| 설정 | 메뉴 막대 아이콘 → 설정 |

## 언어

Scrivo는 [`Qwen/Qwen3-ASR-1.7B`](https://huggingface.co/Qwen/Qwen3-ASR-1.7B)를 MLX로 변환한 [`mlx-community/Qwen3-ASR-1.7B-8bit`](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit)를 씁니다. Qwen 모델 카드에 따르면 한국어, 영어, 일본어, 중국어, 광둥어, 프랑스어, 독일어, 스페인어를 비롯한 30개 언어와 22개 중국어 방언을 알아듣습니다. 인식 언어는 기본으로 자동 판별하며, 앱 화면은 14개 언어로 나옵니다.

## 기술 구성

| 구성 요소 | 기술 |
|---|---|
| 화면 | PyObjC (AppKit, Quartz) |
| 음성 모델 | Qwen3-ASR-1.7B-8bit |
| 추론 | Apple Silicon GPU의 mlx-audio |
| 오디오 | sounddevice, miniaudio |
| 업데이트 | Sparkle 2 |
| 패키징 | PyInstaller |

## 라이선스

MIT. [LICENSE](LICENSE)를 보세요. Copyright (c) 2026 shpark(원작 vvrite), As-ra-i.

음성 모델 Qwen3-ASR-1.7B는 Apache 2.0 라이선스를 따릅니다. Sparkle은 자체 MIT 계열 라이선스를 따릅니다.
