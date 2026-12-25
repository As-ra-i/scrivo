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
<tr><td width="50%" valign="top"><b>Never pastes in the wrong place</b><br>If the field changed while you talked, Scrivo holds the text until you click where it belongs.</td><td width="50%" valign="top"><b>Learns your words</b><br>Fix the same word twice and Scrivo offers to add it to your frequent words. Nothing changes without your OK.</td></tr>
<tr><td width="50%" valign="top"><b>Respects your clipboard</b><br>Your clipboard comes back after pasting, unless you copied something new meanwhile.</td><td width="50%" valign="top"><b>Light when idle</b><br>The model (about 2.5 GB of memory) can unload after a few idle minutes and reloads as you speak.</td></tr>
</table>

## Install

1. Open `Scrivo.dmg` from [Releases](https://github.com/As-ra-i/scrivo/releases/latest), double-click **Scrivo**, and click **Install and Open**. It installs into Applications (replacing any older copy while keeping settings), opens right away, and ejects the disk.
2. Allow the microphone. Choose **Test Microphone → Start Test** and speak. This optional eight-second level check saves and sends no audio. Download the speech model once (about 2.3 GB).
3. Allow the shortcut and automatic insertion as described below.

**If you received a private beta on a disk image**, open the DMG, double-click **Scrivo Beta**, and click **Install and Open**. It replaces any running beta automatically and leaves the regular Scrivo app untouched.

### Shortcut and automatic insertion

Click **Open Settings** in Scrivo. The guide that opens beside System Settings matches your macOS version.

**macOS 26:** turn on **Scrivo** under **Accessibility**.

**macOS 27.0 to 27.2:** turn on **Scrivo** under **Device Control and Data Access**.

On either version, if Scrivo isn’t listed, click **+** and add `Scrivo.app`. That’s all; the steps below don’t apply.

**macOS 27.3 or later:**

1. Under **System & App Protection Override**, click **+** and pick **Scrivo** under **Recently Requested**. If it’s missing, use **Choose App…** in that menu to add `Scrivo.app`.
2. Click **Override System Protections**. Don’t click **Choose Apps**, even though it’s the highlighted button. The recording shortcut doesn’t work with it.
3. Read the five items and click **OK** on each one. Scroll down to see them all.
4. Click **Allow System & App Protection Override** at the bottom and enter your Mac password.

If testing the beta, look for **Scrivo Beta** at every step.

**Already clicked Choose Apps?** Select Scrivo in the list, click **−**, and add it again with the steps above. Scrivo notices this and shows the way back.

macOS shows these warnings because the access is broad: it covers all your data, apps and keystrokes. Scrivo uses it to hear your shortcut, put text where you’re typing and, if you turn them on and, if you leave it on, learn from your corrections. Audio and text stay on your Mac. Scrivo can’t dictate without this access.

### If there is no audio

Open **Test Microphone** from the menu bar, select an input explicitly, and start a test. After three seconds without signal, the recording overlay identifies the current microphone. If a connected headset is silent, choose **Switch to System Default** in the menu to use the Mac’s input on your next recording. If the meter moves but the shortcut fails, check **Settings → Model → Permissions** and look for a conflicting shortcut in another running copy. If there is no signal, use **System Settings → Sound → Input** to check the built-in microphone and input volume. Refresh after changing devices. The stable and beta apps have separate microphone permissions under **Privacy & Security → Microphone**.

**Requirements:** an Apple Silicon Mac (M1 or later) with macOS 26 or later, and 8 GB of unified memory or more. Scrivo uses about 4 GB while transcribing and about 2.3 GB of disk for the speech model.

Scrivo only goes online for that model download (Hugging Face) and for a daily update check on GitHub, which you can turn off in Settings → About.

## Shortcuts

| Action | Default |
|---|---|
| Record while held | hold `Right ⌥` |
| Hands-free recording | double-tap `Right ⌥`, press again to finish |
| Paste the last dictation again | tap `Right ⌥` |
| Cancel recording | `Esc` |

## Writing and personal vocabulary

Wording and punctuation come from the speech model alone, in every language. Spoken Korean numbers are also written as digits.

**Settings → Language → Frequent words** holds names and terms the recognizer should spell your way.

**Settings → Language → Replacements and snippets** keeps two kinds of entries. A replacement swaps a phrase inside a sentence. A snippet inserts its saved text, line breaks included, when you dictate the trigger by itself.

**Learn from corrections** is on by default. Scrivo checks only its most recent paste at the end of a supported field for up to 60 seconds. When two dictations are fixed to the same word, it asks whether to add that word to your frequent words. If the same mistake keeps happening after that, it offers a replacement. Secure fields are skipped, and pending counts are stored encrypted on this Mac.

Turn on **Adjust for each app** in **Settings → Writing** to omit the final period in chat or set rules for one app. Terminal and code editor apps skip number conversion, replacements and snippets by default.

<details>
<summary><b>What is different from vvrite</b></summary>

Scrivo is a fork of [vvrite](https://github.com/shaircast/vvrite) by shpark (MIT). On top of it:

- Fixes transcription on M5 Macs (vvrite's release shipped an `mlx.metallib` without the M5 kernels, failing with `Unable to load kernel`).
- Click to paste held text, clipboard protection, idle model unloading.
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
- Follow the [private beta packaging instructions](docs/beta-dmg.md) to prepare a DMG without changing the public update feed.

Stack: PyObjC (AppKit, Quartz), [Qwen3-ASR-1.7B-8bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit) on [mlx-audio](https://github.com/Blaizzy/mlx-audio), sounddevice and miniaudio, Sparkle 2, PyInstaller.

</details>

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 shpark (original vvrite) and As-ra-i.
The Qwen3-ASR-1.7B model is Apache 2.0. Sparkle has its own MIT-style license.
