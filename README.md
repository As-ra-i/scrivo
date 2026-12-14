<p align="center">
  <img src="assets/icon.png" width="128" height="128" alt="Scrivo icon">
</p>

<h1 align="center">Scrivo</h1>

<p align="center">
  A macOS menu bar app that turns your voice into text and pastes it where you are typing. Everything runs on your Mac.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-macOS_26+_(Apple_Silicon)-blue" alt="macOS 26+">
  <img src="https://img.shields.io/badge/model-Qwen3--ASR--1.7B--8bit-green" alt="Model">
  <img src="https://img.shields.io/badge/runtime-MLX-orange" alt="MLX">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT">
</p>

<p align="center">
  <a href="README.ko.md">한국어</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-Hans.md">简体中文</a> · <a href="README.zh-Hant.md">繁體中文</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a>
</p>

---

Scrivo is a fork of [vvrite](https://github.com/shaircast/vvrite) by shpark, released under the MIT License. It keeps vvrite's core (on-device Qwen3-ASR through MLX) and adds:

- **Fix for M5 Macs.** vvrite's release build swapped in an older `mlx.metallib` without the M5 neural accelerator kernels, so transcription failed with `Unable to load kernel`. Scrivo ships the matching library.
- **Click to paste.** If the text cannot be pasted safely (focus moved, no text field), Scrivo holds it and inserts it when you click a field in the same window.
- **Safer undo of the last dictation.** The undo shortcut removes the pasted text only if it is still right before the cursor in the same field. Otherwise nothing is deleted.
- **Clipboard kept intact.** Your clipboard is restored after pasting, unless you copied something new in the meantime.
- **Free memory when idle.** The model (about 2 GB of memory) can be unloaded after a few idle minutes and is reloaded as you start speaking.
- **Redesigned settings** with an About pane that compares the installed version with the latest release.
- **Settings that survive.** Preferences are mirrored to `~/Library/Application Support/Scrivo/settings-backup.json` and restored if the preferences file is lost.

## How it works

1. Press the shortcut (default `Option + Space`).
2. Speak. A small recording card appears.
3. Press the shortcut again to stop.
4. The speech is transcribed on your Mac and pasted into the active text field.

Prefer holding a key? Switch to **Hold to Talk** in Settings and hold a key, even a single modifier such as Right `⌘`, while you speak. Double-tap it to keep recording hands-free until you press it again.

## Privacy

Audio and text never leave your Mac. Scrivo only goes online to download the speech model from Hugging Face on first launch and to check GitHub for updates (once a day, can be turned off in Settings → About).

## Requirements

- Apple Silicon Mac with macOS 26 or later
- About 2.3 GB of disk space for the speech model
- Microphone permission, and Accessibility permission (for the global shortcut and pasting)

## Installation

Download the latest `Scrivo.dmg` from [Releases](https://github.com/As-ra-i/scrivo/releases) and drag Scrivo to Applications. On first launch, a short setup guides you through permissions, the shortcut, and the model download.

### Run from source

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

### Build the app

- `./scripts/build_local.sh --install` builds a local copy without the updater and installs it to `/Applications` (the previous copy is kept as `Scrivo-previous.app`). It signs with the first code-signing certificate in your keychain (or `SIGN_IDENTITY`), so macOS keeps granted permissions across rebuilds.
- `./scripts/build.sh` is the release build: it embeds Sparkle, signs, notarizes, staples, and creates the DMG. It needs a Developer ID Application certificate (`DEVELOPER_ID`), a `notarytool` profile (`NOTARY_PROFILE`), and a Sparkle EdDSA key (`./scripts/prepare_sparkle.sh`, then `vendor/Sparkle/bin/generate_keys --account scrivo-as-ra-i`). With `SPARKLE_GENERATE_APPCAST=1` it also writes `appcast.xml` for the GitHub release.

## Usage

| Action | Shortcut |
|---|---|
| Start / stop recording (Start and Stop mode) | `Option + Space` (configurable) |
| Hold to talk (Hold to Talk mode) | hold `Right ⌘` (configurable) |
| Keep recording hands-free (Hold to Talk mode) | double-tap, press again to finish |
| Cancel recording | `Escape` |
| Undo the last dictation (off by default) | `Option + Shift + Z` (configurable) |
| Settings | menu bar icon → Settings |

## Languages

Scrivo uses [`mlx-community/Qwen3-ASR-1.7B-8bit`](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit), an MLX conversion of [`Qwen/Qwen3-ASR-1.7B`](https://huggingface.co/Qwen/Qwen3-ASR-1.7B). According to the Qwen model card it recognizes 30 languages and 22 Chinese dialects, including Korean, English, Japanese, Chinese, Cantonese, French, German, and Spanish. Recognition language is automatic by default. The app itself is translated into 14 languages.

## Tech stack

| Component | Technology |
|---|---|
| UI | PyObjC (AppKit, Quartz) |
| Speech model | Qwen3-ASR-1.7B-8bit |
| Inference | mlx-audio on the Apple Silicon GPU |
| Audio | sounddevice, miniaudio |
| Updates | Sparkle 2 |
| Packaging | PyInstaller |

## License

MIT. See [LICENSE](LICENSE). Copyright (c) 2026 shpark (original vvrite) and As-ra-i.

The speech model Qwen3-ASR-1.7B is licensed under Apache 2.0. Sparkle is licensed under its own MIT-style license.
