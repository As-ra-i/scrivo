<div align="center">

<img src="assets/icon.png" width="112" height="112" alt="Scrivo icon">

# Scrivo

**按住按键，说话，松开。你说的话会出现在你正在输入的位置。**<br>
Mac 菜单栏上的本地听写工具。你说的内容不会离开你的 Mac。

<a href="https://github.com/As-ra-i/scrivo/releases/latest"><img src="https://img.shields.io/badge/Download_for_macOS-0A84FF?style=for-the-badge&logo=apple&logoColor=white" alt="下载 macOS 版" height="36"></a>

<sub>macOS 26 或更高版本 · Apple 芯片 (M1 或更新) · 8 GB 或以上内存 · 免费开源 (MIT)</sub>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img src="docs/images/hero-light.png" alt="Scrivo 设置：通用和关于" width="860">
</picture>

<br>

[English](README.md) · [한국어](README.ko.md) · [日本語](README.ja.md) · [繁體中文](README.zh-Hant.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md)

</div>

## 工作方式

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/scene-dark.png">
  <img src="docs/images/scene-light.png" alt="按住右 Option 键并说话：小小的录音胶囊上方会以实时字幕显示你的话。松开：文字会粘贴到光标处。" width="100%">
</picture>

双击该键可免提持续录音，再按一次即可结束。更喜欢按一下开始的快捷键，例如 `⌥ Space`？在设置中切换到 **开始与停止**。

## 为什么选择 Scrivo

<table>
<tr><td width="50%" valign="top"><b>天生注重隐私</b><br>语音识别通过 MLX 在你的 Mac 上运行。音频和文字都不会离开它。</td><td width="50%" valign="top"><b>说你的语言</b><br>Qwen3-ASR 可自动检测并识别 30 种语言和 22 种中文方言。应用已翻译为 14 种语言。</td></tr>
<tr><td width="50%" valign="top"><b>绝不粘贴到错误的位置</b><br>如果你说话期间输入框发生了变化，Scrivo 会先保留文字，等你点击目标位置后再插入。</td><td width="50%" valign="top"><b>记住你的用词</b><br>同一个词改过两次后，Scrivo 会询问是否加入常用词。未经同意不会做任何改动。</td></tr>
<tr><td width="50%" valign="top"><b>尊重你的剪贴板</b><br>粘贴后会恢复你的剪贴板，除非你在此期间复制了新的内容。</td><td width="50%" valign="top"><b>空闲时很轻量</b><br>模型(约占 2.5 GB 内存)可在空闲几分钟后卸载，并在你说话时重新加载。</td></tr>
</table>

## 安装

1. 从 [Releases](https://github.com/As-ra-i/scrivo/releases/latest) 下载并打开 `Scrivo.dmg`，双击 **Scrivo**，然后点按 **安装并打开**。
2. 允许使用麦克风，测试输入电平，首次下载语音模型（约 2.3 GB）。
3. 允许使用快捷键和自动输入。在 macOS 26 中，只需在「辅助功能」中打开 Scrivo；在 macOS 27.0 至 27.2 中，只需在「设备控制与数据访问」中打开。macOS 27.3 或更高版本中，选择「系统与App保护覆盖 → + → 最近请求 → Scrivo」。若找不到，请点按「选取App…」。在文件窗口中添加 `Scrivo.app`。然后点按「覆盖系统保护」，不要点按「选取App」，否则快捷键无法使用。逐一点按五个项目的「好」，再点按底部的「允许系统与App保护覆盖」并输入 Mac 密码。可以通过 Scrivo 中的访达链接找到正在运行的 App。 按住 右 ⌥ 并说话。

如果已经点按「选取App」，请用「−」将 Scrivo 从列表中移除，再重新添加。此权限范围很广。不允许则无法听写。没有声音时请用“测试麦克风”，并检查“系统设置 → 声音 → 输入”。

**系统要求：** 搭载 Apple 芯片 (M1 或更新)、运行 macOS 26 或更高版本的 Macï¼以及 8 GB 或以上统一内存。转写时 Scrivo 约占用 4 GB 内存，语音模型约占用 2.3 GB 磁盘空间。

Scrivo 只会在下载该模型 (Hugging Face) 和每天一次向 GitHub 检查更新时联网，检查更新可在 设置 → 关于 中关闭。

## 快捷键

| 操作 | 默认 |
|---|---|
| 按住时录音 | 按住 `右 ⌥` |
| 免提录音 | 双击 `右 ⌥`ï¼再按一次结束 |
| 再次粘贴上一次听写 | 轻点 `右 ⌥` |
| 取消录音 | `Esc` |

在“设置 → 通用”中可更改录音和删除快捷键。

<details>
<summary><b>与 vvrite 的不同之处</b></summary>

Scrivo 是 shpark 的 [vvrite](https://github.com/shaircast/vvrite) (MIT) 的分支。在此基础上：

- 修复了 M5 Mac 上的转写(vvrite 的发布版本附带的 `mlx.metallib` 缺少 M5 内核，导致 `Unable to load kernel` 错误)。
- 点击粘贴被保留的文字、剪贴板保护、空闲时卸载模型。
- 重新设计的设置界面，在“关于”中加入版本检查，并把设置备份到 `~/Library/Application Support/Scrivo/settings-backup.json`。
- 默认使用 右 ⌥ 的 **按住说话**。

</details>

<details>
<summary><b>从源码构建</b></summary>

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

- `./scripts/build_local.sh --install` 会构建一个不含更新器的本地应用并安装到 `/Applications`。它使用钥匙串中的第一个代码签名证书(或 `SIGN_IDENTITY`)签名，因此重新构建后权限仍会保留。
- `./scripts/build.sh` 是发布构建(Sparkle、签名、公证、DMG)。它需要 `DEVELOPER_ID`、`notarytool` 配置文件 (`NOTARY_PROFILE`) 和 Sparkle EdDSA 密钥;设置 `SPARKLE_GENERATE_APPCAST=1` 后还会生成 `appcast.xml`。

技术栈： PyObjC (AppKit, Quartz)、基于 [mlx-audio](https://github.com/Blaizzy/mlx-audio) 的 [Qwen3-ASR-1.7B-8bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit)、sounddevice 和 miniaudio、Sparkle 2、PyInstaller。

</details>

## 许可证

MIT。参见 [LICENSE](LICENSE)。Copyright (c) 2026 shpark (original vvrite) and As-ra-i.
Qwen3-ASR-1.7B 模型采用 Apache 2.0 许可证。Sparkle 采用其自有的类 MIT 许可证。
