<div align="center">

<img src="assets/icon.png" width="112" height="112" alt="Scrivo icon">

# Scrivo

**按住按鍵，說話，放開。你說的話會出現在你正在輸入的位置。**<br>
Mac 選單列上的本機聽寫工具。你說的內容不會離開你的 Mac。

<a href="https://github.com/As-ra-i/scrivo/releases/latest"><img src="https://img.shields.io/badge/Download_for_macOS-0A84FF?style=for-the-badge&logo=apple&logoColor=white" alt="下載 macOS 版" height="36"></a>

<sub>macOS 26 或更新版本 · Apple 晶片 (M1 或更新) · 8 GB 或以上記憶體 · 免費開源 (MIT)</sub>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img src="docs/images/hero-light.png" alt="Scrivo 設定：一般和關於" width="860">
</picture>

<br>

[English](README.md) · [한국어](README.ko.md) · [日本語](README.ja.md) · [简体中文](README.zh-Hans.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md)

</div>

## 運作方式

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/scene-dark.png">
  <img src="docs/images/scene-light.png" alt="按住右 Option 鍵並說話：小小的錄音膠囊上方會以即時字幕顯示你的話。放開：文字會貼到游標處。" width="100%">
</picture>

連按兩下該鍵可免持續錄音，再按一次即可結束。比較喜歡按一下開始的快速鍵，例如 `⌥ Space`？在設定中切換到 **開始與停止**。

## 為什麼選擇 Scrivo

<table>
<tr><td width="50%" valign="top"><b>天生注重隱私</b><br>語音辨識透過 MLX 在你的 Mac 上執行。音訊和文字都不會離開它。</td><td width="50%" valign="top"><b>說你的語言</b><br>Qwen3-ASR 可自動偵測並辨識 30 種語言和 22 種中文方言。應用程式已翻譯為 14 種語言。</td></tr>
<tr><td width="50%" valign="top"><b>絕不貼到錯誤的位置</b><br>如果你說話期間欄位發生了變化，Scrivo 會先保留文字，等你點擊目標位置後再插入。</td><td width="50%" valign="top"><b>記住你的用詞</b><br>同一個詞改過兩次後，Scrivo 會詢問是否加入常用詞。未經同意不會做任何更動。</td></tr>
<tr><td width="50%" valign="top"><b>尊重你的剪貼簿</b><br>貼上後會還原你的剪貼簿，除非你在這段期間拷貝了新的內容。</td><td width="50%" valign="top"><b>閒置時很輕量</b><br>模型（約佔 2.5 GB 記憶體）可在閒置幾分鐘後卸載，並在你說話時重新載入。</td></tr>
</table>

## 安裝

1. 從 [Releases](https://github.com/As-ra-i/scrivo/releases/latest) 下載並打開 `Scrivo.dmg`，按兩下 **Scrivo**，然後按 **安裝並打開**。
2. 允許使用麥克風，測試輸入音量，首次下載語音模型（約 2.3 GB）。
3. 允許使用快速鍵與自動輸入。在 macOS 26 中，只需在「輔助使用」中打開 Scrivo；在 macOS 27.0 至 27.2 中，只需在「裝置控制與資料取用」中打開。macOS 27.3 或以上版本中，選擇「覆蓋系統與App防護 → + → 最近要求 → Scrivo」。若找不到，請按「選擇 App⋯」。在檔案視窗中加入 `Scrivo.app`。接著按「覆蓋系統防護」，不要按「選擇App」，否則快速鍵無法使用。逐一按下五個項目的「好」，再按最下方的「允許覆蓋系統與App防護」並輸入 Mac 密碼。可透過 Scrivo 中的 Finder 連結找到執行中的 App。 按住 右 ⌥ 並說話。

如果已經按了「選擇App」，請用「−」將 Scrivo 從列表中移除，再重新加入。此權限範圍很廣。不允許則無法聽寫。沒有聲音時請使用「測試麥克風」，並檢查「系統設定 → 聲音 → 輸入」。

**系統需求：** 搭載 Apple 晶片 (M1 或更新)、執行 macOS 26 或更新版本的 Mac，以及 8 GB 或以上統一記憶體。轉寫時 Scrivo 約使用 4 GB 記憶體，語音模型約佔用 2.3 GB 磁碟空間。

Scrivo 只會在下載該模型 (Hugging Face) 和每天一次向 GitHub 檢查更新時連線，檢查更新可在 設定 → 關於 中關閉。

## 快速鍵

| 動作 | 預設 |
|---|---|
| 按住時錄音 | 按住 `右 ⌥` |
| 免持錄音 | 連按兩下 `右 ⌥`，再按一次結束 |
| 再次貼上上一次聽寫 | 輕點 `右 ⌥` |
| 取消錄音 | `Esc` |

可在「設定 → 一般」更改錄音和刪除的快速鍵。

<details>
<summary><b>與 vvrite 的不同之處</b></summary>

Scrivo 是 shpark 的 [vvrite](https://github.com/shaircast/vvrite) (MIT) 的分支。在此基礎上：

- 修正了 M5 Mac 上的轉寫（vvrite 的發行版本附帶的 `mlx.metallib` 缺少 M5 核心，導致 `Unable to load kernel` 錯誤）。
- 點擊貼上被保留的文字、剪貼簿保護、閒置時卸載模型。
- 重新設計的設定畫面，在「關於」中加入版本檢查，並把設定備份到 `~/Library/Application Support/Scrivo/settings-backup.json`。
- 預設使用 右 ⌥ 的 **按住說話**。

</details>

<details>
<summary><b>從原始碼建置</b></summary>

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

- `./scripts/build_local.sh --install` 會建置一個不含更新程式的本機應用程式並安裝到 `/Applications`。它使用鑰匙圈中的第一個程式碼簽署憑證（或 `SIGN_IDENTITY`）簽署，因此重新建置後權限仍會保留。
- `./scripts/build.sh` 是發行建置（Sparkle、簽署、公證、DMG）。它需要 `DEVELOPER_ID`、`notarytool` 設定檔 (`NOTARY_PROFILE`) 和 Sparkle EdDSA 金鑰；設定 `SPARKLE_GENERATE_APPCAST=1` 後還會產生 `appcast.xml`。

技術堆疊: PyObjC (AppKit, Quartz)、建立在 [mlx-audio](https://github.com/Blaizzy/mlx-audio) 上的 [Qwen3-ASR-1.7B-8bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit)、sounddevice 和 miniaudio、Sparkle 2、PyInstaller。

</details>

## 授權條款

MIT。參見 [LICENSE](LICENSE)。Copyright (c) 2026 shpark (original vvrite) and As-ra-i.
Qwen3-ASR-1.7B 模型採用 Apache 2.0 授權。Sparkle 採用其自有的類 MIT 授權。
