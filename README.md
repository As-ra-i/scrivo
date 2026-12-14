<div align="center">

<img src="assets/icon.png" width="112" height="112" alt="Scrivo icon">

# Scrivo

**Hold a key, talk, let go. Your words appear where you were typing.**<br>
On-device dictation for the Mac menu bar. Nothing you say leaves your Mac.

<a href="https://github.com/As-ra-i/scrivo/releases/latest"><img src="https://img.shields.io/badge/Download_for_macOS-0A84FF?style=for-the-badge&logo=apple&logoColor=white" alt="Download for macOS" height="36"></a>

<sub>macOS 26 or later · Apple Silicon (M1 or later) · 8 GB memory or more · free and open source (MIT)</sub>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img src="docs/images/hero-light.png" alt="Scrivo settings: General and About" width="860">
</picture>

<br>

[한국어](README.ko.md) · [日本語](README.ja.md) · [简体中文](README.zh-Hans.md) · [繁體中文](README.zh-Hant.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md)

</div>

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/scene-dark.png">
  <img src="docs/images/scene-light.png" alt="Hold Right Option and talk: a live caption shows your words above a small recording pill. Let go: the text is pasted at the cursor." width="100%">
</picture>

Double-tap the key to keep recording hands-free, and press it once more to finish. Prefer a press-to-start shortcut such as `⌥ Space`? Switch to **Start and Stop** in Settings.

## Why Scrivo

<table>
<tr><td width="50%" valign="top"><b>Private by design</b><br>Speech recognition runs on your Mac with MLX. Audio and text never leave it.</td><td width="50%" valign="top"><b>Speaks your language</b><br>Qwen3-ASR recognizes 30 languages and 22 Chinese dialects, detected automatically. The app is translated into 14 languages.</td></tr>
<tr><td width="50%" valign="top"><b>Never pastes in the wrong place</b><br>If the field changed while you talked, Scrivo holds the text until you click where it belongs.</td><td width="50%" valign="top"><b>Undo that is safe</b><br>Delete the last dictation only while it is still right before your cursor. Otherwise nothing is touched.</td></tr>
<tr><td width="50%" valign="top"><b>Respects your clipboard</b><br>Your clipboard comes back after pasting, unless you copied something new meanwhile.</td><td width="50%" valign="top"><b>Light when idle</b><br>The model (about 2.5 GB of memory) can unload after a few idle minutes and reloads as you speak.</td></tr>
</table>

## Install

1. Download `Scrivo.dmg` from [Releases](https://github.com/As-ra-i/scrivo/releases/latest) and drag Scrivo to Applications.
2. Open it. A short setup asks for microphone and Accessibility permission and downloads the speech model (about 2.3 GB, once).
3. Hold Right ⌥ and talk.

**Requirements:** an Apple Silicon Mac (M1 or later) with macOS 26 or later, and 8 GB of unified memory or more. Scrivo uses about 4 GB while transcribing and about 2.3 GB of disk for the speech model.

Scrivo only goes online for that model download (Hugging Face) and for a daily update check on GitHub, which you can turn off in Settings → About.

## Shortcuts

| Action | Default |
|---|---|
| Record while held | hold `Right ⌥` |
| Hands-free recording | double-tap `Right ⌥`, press again to finish |
| Paste the last dictation again | tap `Right ⌥` |
| Cancel recording | `Esc` |
| Delete the last dictation (off by default) | `⌥ ⇧ Z` |

All shortcuts can be changed in Settings → General.

<details>
<summary><b>What is different from vvrite</b></summary>

Scrivo is a fork of [vvrite](https://github.com/shaircast/vvrite) by shpark (MIT). On top of it:

- Fixes transcription on M5 Macs (vvrite's release shipped an `mlx.metallib` without the M5 kernels, failing with `Unable to load kernel`).
- Click to paste held text, safer undo, clipboard protection, idle model unloading.
- Redesigned settings with a version check in About, and settings backed up to `~/Library/Application Support/Scrivo/settings-backup.json`.
- Hold to Talk on Right ⌥ by default.

</details>

<details>
<summary><b>Build from source</b></summary>

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

- `./scripts/build_local.sh --install` builds a local app without the updater and installs it to `/Applications`. It signs with the first code-signing certificate in your keychain (or `SIGN_IDENTITY`), so permissions survive rebuilds.
- `./scripts/build.sh` is the release build (Sparkle, signing, notarization, DMG). It needs `DEVELOPER_ID`, a `notarytool` profile (`NOTARY_PROFILE`) and a Sparkle EdDSA key; `SPARKLE_GENERATE_APPCAST=1` also writes `appcast.xml`.

Stack: PyObjC (AppKit, Quartz), [Qwen3-ASR-1.7B-8bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit) on [mlx-audio](https://github.com/Blaizzy/mlx-audio), sounddevice and miniaudio, Sparkle 2, PyInstaller.

</details>

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 shpark (original vvrite) and As-ra-i.
The Qwen3-ASR-1.7B model is Apache 2.0. Sparkle has its own MIT-style license.
