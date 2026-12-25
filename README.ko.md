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
<tr><td width="50%" valign="top"><b>엉뚱한 곳에 붙여 넣지 않습니다</b><br>말하는 사이 입력칸이 바뀌었으면 글을 보관해 두었다가, 넣을 칸을 클릭할 때 넣습니다.</td><td width="50%" valign="top"><b>내 말을 배웁니다</b><br>같은 단어를 두 번 고치면 자주 쓰는 단어로 등록할지 묻습니다. 허락하기 전에는 아무것도 바꾸지 않습니다.</td></tr>
<tr><td width="50%" valign="top"><b>클립보드를 지킵니다</b><br>붙여 넣은 뒤 원래 클립보드를 되돌립니다. 그사이 새로 복사한 것이 있으면 그대로 둡니다.</td><td width="50%" valign="top"><b>쉴 때는 가볍게</b><br>몇 분 동안 쓰지 않으면 모델(메모리 약 2.5GB)을 내려놓고, 다시 말할 때 불러옵니다.</td></tr>
</table>

## 설치

1. [Releases](https://github.com/As-ra-i/scrivo/releases/latest)에서 `Scrivo.dmg`를 열고 안의 **Scrivo**를 더블클릭한 뒤 **설치하고 열기**를 누릅니다. 응용 프로그램 폴더에 설치하고(기존 버전이 있으면 종료 후 교체, 설정 유지) 바로 실행한 뒤 설치 디스크를 자동으로 추출합니다.
2. 마이크를 허용한 뒤 **마이크 테스트 → 테스트 시작**을 누르고 한마디 해 보세요. 테스트는 최대 8초 동안 입력 크기만 확인합니다. 소리를 저장하거나 전송하지 않습니다.
3. 아래 안내에 따라 단축키와 자동 입력을 허용합니다. 음성 모델은 처음에 한 번 내려받습니다(약 2.3GB).

**비공개 베타를 DMG로 받았다면** DMG를 열어 안의 **Scrivo Beta**를 더블클릭하고 **설치하고 열기**를 누르세요. 쓰던 베타를 자동으로 종료해 교체하고 바로 열며, 정식 Scrivo는 그대로 유지됩니다.

### 단축키와 자동 입력

Scrivo의 **설정 열기**를 누르세요. 시스템 설정 옆에 뜨는 안내창이 쓰고 있는 macOS 버전에 맞춰 나옵니다.

**macOS 26:** **손쉬운 사용**에서 **Scrivo**를 켭니다.

**macOS 27.0부터 27.2까지:** **기기 제어 및 데이터 접근**에서 **Scrivo**를 켭니다.

두 버전 모두 목록에 없으면 **+**를 눌러 `Scrivo.app`을 추가합니다. 여기까지만 하면 되고 아래 단계는 필요 없습니다.

**macOS 27.3 이상:**

1. **시스템 및 앱 보호 기능 오버라이드**에서 **+**를 누르고 **최근 요청**의 **Scrivo**를 고릅니다. 목록에 없으면 같은 메뉴의 **앱 선택…**으로 `Scrivo.app`을 추가합니다.
2. **시스템 보호 기능 오버라이드**를 누릅니다. 파란색으로 강조된 **앱 선택**은 누르지 마세요. 그 상태에서는 녹음 단축키가 작동하지 않습니다.
3. 다섯 항목을 읽고 **확인**을 하나씩 모두 누릅니다. 아래로 내려야 끝까지 보입니다.
4. 맨 아래 **‘시스템 및 앱 보호 기능 오버라이드’ 허용**을 누르고 Mac 암호를 입력합니다.

Beta를 사용 중이면 각 단계에서 **Scrivo Beta**를 고릅니다.

**이미 앱 선택을 눌렀다면** 목록에서 Scrivo를 고르고 **−**를 눌러 지운 뒤 위 순서로 다시 추가하세요. Scrivo가 이 상태를 알아채고 고치는 방법을 보여 줍니다.

경고가 여러 번 나오는 이유는 이 권한이 모든 데이터와 앱, 키 입력에 닿을 만큼 넓기 때문입니다. Scrivo는 단축키를 듣고 글을 넣는 데 사용하며, 수정에서 배우기를 켜 두면 고친 표현을 배우는 데도 사용합니다. 소리와 글은 Mac 밖으로 나가지 않습니다. 이 권한이 없으면 받아쓰기를 할 수 없습니다.

### 마이크가 안 들릴 때

메뉴 막대에서 **마이크 테스트**를 열거나 **설정 → 소리**로 이동합니다. 입력 장치를 직접 고른 뒤 **테스트 시작**을 누릅니다.

* 막대가 움직이는데 단축키로 녹음이 시작되지 않으면 **설정 → 모델 → 권한**을 확인합니다. 정식 앱과 Beta가 같은 단축키를 쓰는지도 확인합니다.
* 입력이 없으면 **사운드 입력 설정 열기**에서 내장 마이크를 선택하고 입력 음량과 입력 레벨을 확인합니다. 마이크를 연결하거나 바꾼 뒤에는 목록을 새로 고칩니다.
* 연결만 해 둔 헤드셋이 선택되어 있을 수 있습니다. 3초 동안 신호가 없으면 녹음 표시 옆에서 입력 장치 이름을 확인하세요. 무음이거나 소리가 작아 인식에 실패했다면 메뉴 막대의 **시스템 기본값으로 전환**을 누르세요. 다음 녹음부터 Mac의 입력 설정을 따릅니다.
* 앱이 마이크를 열지 못하면 **시스템 설정 → 개인정보 보호 및 보안 → 마이크**에서 실행 중인 앱 이름을 확인합니다. 정식 앱과 Beta의 권한은 별개입니다.

**요구 사항:** macOS 26 이상의 Apple Silicon Mac(M1 이상), 통합 메모리 8GB 이상. 받아쓰는 동안 메모리를 약 4GB 쓰고, 음성 모델이 디스크 공간 약 2.3GB를 차지합니다.

Scrivo가 인터넷에 접속하는 것은 모델을 받을 때(Hugging Face)와 하루 한 번 GitHub에서 업데이트를 확인할 때뿐입니다. 업데이트 확인은 설정 → 정보에서 끌 수 있습니다.

## 단축키

| 동작 | 기본값 |
|---|---|
| 누르고 있는 동안 녹음 | `오른쪽 ⌥` 누르고 있기 |
| 손 떼고 녹음 | `오른쪽 ⌥` 두 번 누르기, 다시 누르면 끝 |
| 마지막 받아쓰기 다시 붙여 넣기 | `오른쪽 ⌥` 짧게 누르기 |
| 녹음 취소 | `Esc` |

## 받아쓰기 다듬기

말과 문장 부호는 어느 언어든 음성 모델이 적은 그대로 씁니다. 한국어로 말한 숫자는 아라비아 숫자로 바꿔 씁니다.

**설정 → 언어 → 자주 쓰는 단어**에는 원하는 철자로 받아쓰고 싶은 이름과 용어를 넣습니다.

**설정 → 언어 → 바꾸기와 단축 문구**에는 두 가지를 둡니다. 바꾸기는 문장 속의 표현을 다른 글로 바꿉니다. 단축 문구는 그 말만 단독으로 받아썼을 때 저장한 글을 줄바꿈까지 그대로 넣습니다.

**수정에서 배우기**는 기본으로 켜져 있습니다. 지원하는 입력칸 끝에 붙인 마지막 받아쓰기 범위만 최대 60초간 확인합니다. 두 번의 받아쓰기를 같은 단어로 고치면 자주 쓰는 단어로 등록할지 묻습니다. 그 뒤에도 같은 실수가 반복되면 바꾸기를 제안합니다. 비밀번호 칸은 보지 않고, 세고 있는 횟수는 이 Mac에 암호화해 둡니다.

**설정 → 쓰기**의 **앱에 맞춰 다듬기**를 켜면 메신저에서 마지막 마침표를 생략하거나 앱 하나만 다르게 정할 수 있습니다. 터미널과 코드 편집기에서는 기본적으로 숫자 변환, 바꾸기, 단축 문구를 적용하지 않습니다.

<details>
<summary><b>vvrite와 다른 점</b></summary>

Scrivo는 shpark의 [vvrite](https://github.com/shaircast/vvrite)(MIT)를 바탕으로 만든 포크입니다. 여기에 다음을 더했습니다.

- M5 Mac에서 받아쓰기가 안 되던 문제를 고쳤습니다(vvrite 배포본은 M5용 커널이 빠진 `mlx.metallib`를 넣어 `Unable to load kernel` 오류로 실패했습니다).
- 보관한 글을 클릭해서 붙여 넣기, 클립보드 보호, 쉴 때 모델 내려놓기.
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
- 비공개 베타는 [베타 DMG 준비 절차](docs/beta-dmg.md)를 따릅니다. 정식판 업데이트 목록은 바뀌지 않습니다.

구성: PyObjC (AppKit, Quartz), [mlx-audio](https://github.com/Blaizzy/mlx-audio)에서 돌리는 [Qwen3-ASR-1.7B-8bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit), sounddevice와 miniaudio, Sparkle 2, PyInstaller.

</details>

## 라이선스

MIT. [LICENSE](LICENSE)를 보세요. Copyright (c) 2026 shpark(원작 vvrite), As-ra-i.
음성 모델 Qwen3-ASR-1.7B는 Apache 2.0, Sparkle은 자체 MIT 계열 라이선스를 따릅니다.
