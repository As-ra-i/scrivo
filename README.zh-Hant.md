<p align="center">
  <img src="assets/icon.png" width="128" height="128" alt="Scrivo icon">
</p>

<h1 align="center">Scrivo</h1>

<p align="center">
  一款 macOS 選單列應用程式,把你的語音轉成文字,並貼到你正在輸入的位置。一切都在你的 Mac 上執行。
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-macOS_26+_(Apple_Silicon)-blue" alt="macOS 26+">
  <img src="https://img.shields.io/badge/model-Qwen3--ASR--1.7B--8bit-green" alt="Model">
  <img src="https://img.shields.io/badge/runtime-MLX-orange" alt="MLX">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.ko.md">한국어</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-Hans.md">简体中文</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a>
</p>

---

Scrivo 是 shpark 的 [vvrite](https://github.com/shaircast/vvrite) 的分支,以 MIT 授權條款發布。它保留了 vvrite 的核心(透過 MLX 在本機執行 Qwen3-ASR),並新增了以下功能:

- **修正 M5 Mac 上的問題。** vvrite 的發行版本換用了較舊的 `mlx.metallib`,其中沒有 M5 神經網路加速器的核心,導致轉寫失敗並出現 `Unable to load kernel`。Scrivo 隨附了相符的函式庫。
- **點擊貼上。** 如果文字無法安全貼上(焦點已移動、沒有文字欄位),Scrivo 會先保留文字,等你在同一視窗中點擊某個欄位時再插入。
- **更安全的復原上一次聽寫。** 復原快速鍵只有在貼上的文字仍緊鄰在同一欄位的游標之前時才會刪除它,否則不會刪除任何內容。
- **剪貼簿保持完整。** 貼上後會還原你的剪貼簿,除非你在這段期間拷貝了新的內容。
- **閒置時釋放記憶體。** 模型(約佔 2 GB 記憶體)可在閒置幾分鐘後卸載,並在你開始說話時重新載入。
- **重新設計的設定畫面**,其中的「關於」面板會將已安裝的版本與最新發行版本進行比較。
- **設定不會遺失。** 偏好設定會鏡像儲存到 `~/Library/Application Support/Scrivo/settings-backup.json`,偏好設定檔遺失時會自動還原。

## 運作方式

1. 按下快速鍵(預設為 `Option + Space`)。
2. 開始說話。畫面上會出現一張小小的錄音卡片。
3. 再按一次快速鍵停止。
4. 語音在你的 Mac 上完成轉寫,並貼到目前的文字欄位中。

比較喜歡按住按鍵說話?在設定中切換到 **按住說話**,說話時按住一個鍵即可,單一輔助鍵(例如右 `⌘`)也行。連按兩下該鍵可免持續錄音,直到你再按一次。

## 隱私

音訊和文字絕不會離開你的 Mac。Scrivo 只會在首次啟動時從 Hugging Face 下載語音模型,以及向 GitHub 檢查更新時連線(每天一次,可在設定 → 關於中關閉)。

## 系統需求

- 搭載 Apple 晶片、執行 macOS 26 或更新版本的 Mac
- 語音模型需要約 2.3 GB 的磁碟空間
- 麥克風權限,以及輔助使用權限(用於全域快速鍵和貼上)

## 安裝

從 [Releases](https://github.com/As-ra-i/scrivo/releases) 下載最新的 `Scrivo.dmg`,將 Scrivo 拖到「應用程式」中。首次啟動時,一個簡短的設定精靈會引導你完成權限、快速鍵和模型下載。

### 從原始碼執行

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

### 建置應用程式

- `./scripts/build_local.sh --install` 會建置一個不含更新程式的本機版本,並安裝到 `/Applications`(先前的版本會保留為 `Scrivo-previous.app`)。它使用鑰匙圈中的第一個程式碼簽署憑證(或 `SIGN_IDENTITY`)簽署,因此重新建置後 macOS 仍會保留已授予的權限。
- `./scripts/build.sh` 是發行建置:它會嵌入 Sparkle、簽署、公證、裝訂,並建立 DMG。這需要 Developer ID Application 憑證(`DEVELOPER_ID`)、`notarytool` 設定檔(`NOTARY_PROFILE`)和 Sparkle EdDSA 金鑰(先執行 `./scripts/prepare_sparkle.sh`,再執行 `vendor/Sparkle/bin/generate_keys --account scrivo-as-ra-i`)。設定 `SPARKLE_GENERATE_APPCAST=1` 後,還會為 GitHub 發行版本產生 `appcast.xml`。

## 使用方式

| 動作 | 快速鍵 |
|---|---|
| 開始 / 停止錄音(開始與停止模式) | `Option + Space`(可設定) |
| 按住說話(按住說話 模式) | 按住 `Right ⌘`(可設定) |
| 免持續錄音(按住說話 模式) | 連按兩下,再按一次結束 |
| 取消錄音 | `Escape` |
| 復原上一次聽寫(預設關閉) | `Option + Shift + Z`(可設定) |
| 設定 | 選單列圖示 → 設定 |

## 語言

Scrivo 使用 [`mlx-community/Qwen3-ASR-1.7B-8bit`](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit),這是 [`Qwen/Qwen3-ASR-1.7B`](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) 的 MLX 轉換版本。根據 Qwen 的模型卡,它可辨識 30 種語言和 22 種中文方言,包括韓語、英語、日語、中文、粵語、法語、德語和西班牙語。辨識語言預設自動判斷。應用程式本身已翻譯為 14 種語言。

## 技術堆疊

| 元件 | 技術 |
|---|---|
| 介面 | PyObjC (AppKit, Quartz) |
| 語音模型 | Qwen3-ASR-1.7B-8bit |
| 推論 | 在 Apple 晶片 GPU 上執行的 mlx-audio |
| 音訊 | sounddevice, miniaudio |
| 更新 | Sparkle 2 |
| 封裝 | PyInstaller |

## 授權條款

MIT。參見 [LICENSE](LICENSE)。Copyright (c) 2026 shpark (original vvrite) and As-ra-i.

語音模型 Qwen3-ASR-1.7B 採用 Apache 2.0 授權。Sparkle 採用其自有的類 MIT 授權。
