<div align="center">

<img src="assets/icon.png" width="112" height="112" alt="Scrivo 아이콘">

# Scrivo

**키를 누르고 말한 뒤 떼면, 입력하던 자리에 글이 들어갑니다.**<br>
Mac 메뉴 막대에서 쓰는 받아쓰기 앱입니다. 말한 내용은 Mac 밖으로 나가지 않습니다.

<a href="https://github.com/As-ra-i/scrivo/releases/latest"><img src="https://img.shields.io/badge/Download_for_macOS-0A84FF?style=for-the-badge&logo=apple&logoColor=white" alt="macOS용 다운로드" height="36"></a>

<sub>macOS 26 이상 · Apple Silicon (M1 이상) · 메모리 8GB 이상 · 무료 오픈 소스 (MIT)</sub>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img src="docs/images/hero-light.png" alt="Scrivo 설정 화면: 일반 탭과 정보 탭" width="860">
</picture>

<br>

[English](README.md) · [日本語](README.ja.md) · [简体中文](README.zh-Hans.md) · [繁體中文](README.zh-Hant.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md)

</div>

## 사용 방법

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/scene-dark.png">
  <img src="docs/images/scene-light.png" alt="오른쪽 Option 키를 누르고 말하면 작은 녹음 표시 위에 말한 내용이 실시간 자막으로 나옵니다. 키를 떼면 커서 자리에 글이 들어갑니다." width="100%">
</picture>

키를 두 번 빠르게 누르면 손을 떼도 녹음이 이어지고, 한 번 더 누르면 끝납니다. `⌥ Space`처럼 눌러서 시작하는 단축키가 편하면 설정에서 **켜고 끄기**로 바꾸세요.

## 왜 Scrivo인가

<table>
<tr><td width="50%" valign="top"><b>처음부터 개인정보 보호</b><br>음성 인식이 MLX로 Mac 안에서 돌아갑니다. 소리도 글도 밖으로 나가지 않습니다.</td><td width="50%" valign="top"><b>여러 언어를 알아듣습니다</b><br>Qwen3-ASR이 30개 언어와 22개 중국어 방언을 자동으로 알아봅니다. 앱 화면은 14개 언어로 번역되어 있습니다.</td></tr>
<tr><td width="50%" valign="top"><b>엉뚱한 곳에 붙여 넣지 않습니다</b><br>말하는 사이 입력칸이 바뀌었으면 글을 보관해 두었다가, 넣을 칸을 클릭할 때 넣습니다.</td><td width="50%" valign="top"><b>안전한 되돌리기</b><br>마지막 받아쓰기가 커서 바로 앞에 그대로 있을 때만 지웁니다. 아니면 아무것도 건드리지 않습니다.</td></tr>
<tr><td width="50%" valign="top"><b>클립보드를 지킵니다</b><br>붙여 넣은 뒤 원래 클립보드를 되돌립니다. 그사이 새로 복사한 것이 있으면 그대로 둡니다.</td><td width="50%" valign="top"><b>쉴 때는 가볍게</b><br>몇 분 동안 쓰지 않으면 모델(메모리 약 2.5GB)을 내려놓고, 다시 말할 때 불러옵니다.</td></tr>
</table>

## 설치

1. [Releases](https://github.com/As-ra-i/scrivo/releases/latest)에서 `Scrivo.dmg`를 받아 Scrivo를 응용 프로그램 폴더로 끌어 놓습니다.
2. 앱을 엽니다. 짧은 설정 과정에서 마이크와 손쉬운 사용 권한을 묻고, 음성 모델(약 2.3GB, 처음 한 번)을 받습니다.
3. 오른쪽 ⌥를 누른 채 말합니다.

**요구 사항:** macOS 26 이상의 Apple Silicon Mac(M1 이상), 통합 메모리 8GB 이상. 받아쓰는 동안 메모리를 약 4GB 쓰고, 음성 모델이 디스크 공간 약 2.3GB를 차지합니다.

Scrivo가 인터넷에 접속하는 것은 모델을 받을 때(Hugging Face)와 하루 한 번 GitHub에서 업데이트를 확인할 때뿐입니다. 업데이트 확인은 설정 → 정보에서 끌 수 있습니다.

## 단축키

| 동작 | 기본값 |
|---|---|
| 누르고 있는 동안 녹음 | `오른쪽 ⌥` 누르고 있기 |
| 손 떼고 녹음 | `오른쪽 ⌥` 두 번 누르기, 다시 누르면 끝 |
| 마지막 받아쓰기 다시 붙여 넣기 | `오른쪽 ⌥` 짧게 누르기 |
| 녹음 취소 | `Esc` |
| 마지막 받아쓰기 지우기 (기본 꺼짐) | `⌥ ⇧ Z` |

모든 단축키는 설정 → 일반에서 바꿀 수 있습니다.

<details>
<summary><b>vvrite와 다른 점</b></summary>

Scrivo는 shpark의 [vvrite](https://github.com/shaircast/vvrite)(MIT)를 바탕으로 만든 포크입니다. 여기에 다음을 더했습니다.

- M5 Mac에서 받아쓰기가 안 되던 문제를 고쳤습니다(vvrite 배포본은 M5용 커널이 빠진 `mlx.metallib`를 넣어 `Unable to load kernel` 오류로 실패했습니다).
- 보관한 글을 클릭해서 붙여 넣기, 더 안전한 되돌리기, 클립보드 보호, 쉴 때 모델 내려놓기.
- 새로 만든 설정 화면(정보 탭에서 버전 확인), 설정을 `~/Library/Application Support/Scrivo/settings-backup.json`에도 백업.
- 기본 녹음 방식은 오른쪽 ⌥로 누르고 말하기.

</details>

<details>
<summary><b>소스에서 빌드</b></summary>

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

- `./scripts/build_local.sh --install`은 업데이트 기능 없이 로컬용 앱을 빌드해 `/Applications`에 설치합니다. 키체인의 첫 번째 코드 서명 인증서(또는 `SIGN_IDENTITY`)로 서명하므로 다시 빌드해도 허용한 권한이 유지됩니다.
- `./scripts/build.sh`는 배포용 빌드입니다(Sparkle, 서명, 공증, DMG). `DEVELOPER_ID`, `notarytool` 프로필(`NOTARY_PROFILE`), Sparkle EdDSA 키가 필요하고, `SPARKLE_GENERATE_APPCAST=1`을 주면 `appcast.xml`도 만듭니다.

구성: PyObjC (AppKit, Quartz), [mlx-audio](https://github.com/Blaizzy/mlx-audio)에서 돌리는 [Qwen3-ASR-1.7B-8bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit), sounddevice와 miniaudio, Sparkle 2, PyInstaller.

</details>

## 라이선스

MIT. [LICENSE](LICENSE)를 보세요. Copyright (c) 2026 shpark(원작 vvrite), As-ra-i.
음성 모델 Qwen3-ASR-1.7B는 Apache 2.0, Sparkle은 자체 MIT 계열 라이선스를 따릅니다.
