<p align="center">
  <img src="assets/icon.png" width="128" height="128" alt="Scrivo icon">
</p>

<h1 align="center">Scrivo</h1>

<p align="center">
  一款 macOS 菜单栏应用,把你的语音转成文字,并粘贴到你正在输入的位置。一切都在你的 Mac 上运行。
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-macOS_26+_(Apple_Silicon)-blue" alt="macOS 26+">
  <img src="https://img.shields.io/badge/model-Qwen3--ASR--1.7B--8bit-green" alt="Model">
  <img src="https://img.shields.io/badge/runtime-MLX-orange" alt="MLX">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.ko.md">한국어</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-Hant.md">繁體中文</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a>
</p>

---

Scrivo 是 shpark 的 [vvrite](https://github.com/shaircast/vvrite) 的分支,以 MIT 许可证发布。它保留了 vvrite 的核心(通过 MLX 在本地运行 Qwen3-ASR),并新增了以下功能:

- **修复 M5 Mac 上的问题。** vvrite 的发布版本换用了较旧的 `mlx.metallib`,其中没有 M5 神经加速器的内核,导致转写失败并报错 `Unable to load kernel`。Scrivo 随附了匹配的库。
- **点击粘贴。** 如果文本无法安全粘贴(焦点已移动、没有文本框),Scrivo 会先保留文本,等你在同一窗口中点击某个输入框时再插入。
- **更安全的撤销上一次听写。** 撤销快捷键只有在粘贴的文本仍紧挨在同一输入框的光标之前时才会删除它,否则不会删除任何内容。
- **剪贴板保持完整。** 粘贴后会恢复你的剪贴板,除非你在此期间复制了新的内容。
- **空闲时释放内存。** 模型(约占 2 GB 内存)可在空闲几分钟后卸载,并在你开始说话时重新加载。
- **重新设计的设置界面**,其中的"关于"面板会将已安装的版本与最新发布版本进行比较。
- **设置不会丢失。** 偏好设置会镜像保存到 `~/Library/Application Support/Scrivo/settings-backup.json`,偏好设置文件丢失时会自动恢复。

## 工作方式

1. 按下快捷键(默认为 `Option + Space`)。
2. 开始说话。屏幕上会出现一张小小的录音卡片。
3. 再次按下快捷键停止。
4. 语音在你的 Mac 上完成转写,并粘贴到当前的文本输入框中。

更喜欢按住按键说话?在设置中切换到 **按住说话**,说话时按住一个键即可,单个修饰键(例如右 `⌘`)也行。双击该键可免提持续录音,直到你再次按下。

## 隐私

音频和文本绝不会离开你的 Mac。Scrivo 只会在首次启动时从 Hugging Face 下载语音模型,以及向 GitHub 检查更新时联网(每天一次,可在设置 → 关于中关闭)。

## 系统要求

- 搭载 Apple 芯片、运行 macOS 26 或更高版本的 Mac
- 语音模型需要约 2.3 GB 的磁盘空间
- 麦克风权限,以及辅助功能权限(用于全局快捷键和粘贴)

## 安装

从 [Releases](https://github.com/As-ra-i/scrivo/releases) 下载最新的 `Scrivo.dmg`,将 Scrivo 拖到"应用程序"中。首次启动时,一个简短的设置向导会引导你完成权限、快捷键和模型下载。

### 从源码运行

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

### 构建应用

- `./scripts/build_local.sh --install` 会构建一个不含更新器的本地版本,并安装到 `/Applications`(之前的版本会保留为 `Scrivo-previous.app`)。它使用钥匙串中的第一个代码签名证书(或 `SIGN_IDENTITY`)签名,因此重新构建后 macOS 仍会保留已授予的权限。
- `./scripts/build.sh` 是发布构建:它会嵌入 Sparkle、签名、公证、装订,并创建 DMG。这需要 Developer ID Application 证书(`DEVELOPER_ID`)、`notarytool` 配置文件(`NOTARY_PROFILE`)和 Sparkle EdDSA 密钥(先运行 `./scripts/prepare_sparkle.sh`,再运行 `vendor/Sparkle/bin/generate_keys --account scrivo-as-ra-i`)。设置 `SPARKLE_GENERATE_APPCAST=1` 后,还会为 GitHub 发布版本生成 `appcast.xml`。

## 使用方法

| 操作 | 快捷键 |
|---|---|
| 开始 / 停止录音(开始与停止模式) | `Option + Space`(可配置) |
| 按住说话(按住说话 模式) | 按住 `Right ⌘`(可配置) |
| 免提持续录音(按住说话 模式) | 双击,再按一次结束 |
| 取消录音 | `Escape` |
| 撤销上一次听写(默认关闭) | `Option + Shift + Z`(可配置) |
| 设置 | 菜单栏图标 → 设置 |

## 语言

Scrivo 使用 [`mlx-community/Qwen3-ASR-1.7B-8bit`](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit),这是 [`Qwen/Qwen3-ASR-1.7B`](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) 的 MLX 转换版本。根据 Qwen 的模型卡,它可识别 30 种语言和 22 种中文方言,包括韩语、英语、日语、中文、粤语、法语、德语和西班牙语。识别语言默认自动判断。应用本身已翻译为 14 种语言。

## 技术栈

| 组件 | 技术 |
|---|---|
| 界面 | PyObjC (AppKit, Quartz) |
| 语音模型 | Qwen3-ASR-1.7B-8bit |
| 推理 | 在 Apple 芯片 GPU 上运行的 mlx-audio |
| 音频 | sounddevice, miniaudio |
| 更新 | Sparkle 2 |
| 打包 | PyInstaller |

## 许可证

MIT。参见 [LICENSE](LICENSE)。Copyright (c) 2026 shpark (original vvrite) and As-ra-i.

语音模型 Qwen3-ASR-1.7B 采用 Apache 2.0 许可证。Sparkle 采用其自有的类 MIT 许可证。
