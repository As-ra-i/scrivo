<p align="center">
  <img src="assets/icon.png" width="128" height="128" alt="Scrivo icon">
</p>

<h1 align="center">Scrivo</h1>

<p align="center">
  音声をテキストに変換し、入力中の場所に貼り付ける macOS メニューバーアプリです。すべての処理は Mac 上で行われます。
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-macOS_26+_(Apple_Silicon)-blue" alt="macOS 26+">
  <img src="https://img.shields.io/badge/model-Qwen3--ASR--1.7B--8bit-green" alt="Model">
  <img src="https://img.shields.io/badge/runtime-MLX-orange" alt="MLX">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.ko.md">한국어</a> · <a href="README.zh-Hans.md">简体中文</a> · <a href="README.zh-Hant.md">繁體中文</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a>
</p>

---

Scrivo は shpark 氏による [vvrite](https://github.com/shaircast/vvrite) のフォークで、MIT ライセンスで公開されています。vvrite の中核(MLX によるオンデバイスの Qwen3-ASR)を引き継ぎ、次の機能を追加しています。

- **M5 搭載 Mac への対応。** vvrite のリリースビルドは M5 のニューラルアクセラレータ用カーネルを含まない古い `mlx.metallib` に差し替えられていたため、文字起こしが `Unable to load kernel` で失敗していました。Scrivo は対応するライブラリを同梱しています。
- **クリックして貼り付け。** テキストを安全に貼り付けられない場合(フォーカスが移動した、テキストフィールドがないなど)、Scrivo はテキストを保持し、同じウィンドウ内のフィールドをクリックしたときに挿入します。
- **直前の音声入力をより安全に取り消し。** 取り消しショートカットは、貼り付けたテキストが同じフィールドのカーソル直前にまだある場合にのみ削除します。そうでなければ何も削除しません。
- **クリップボードを保持。** 貼り付け後にクリップボードを元に戻します。ただし、その間に新しく何かをコピーした場合は戻しません。
- **アイドル時にメモリを解放。** モデル(メモリ約 2 GB)は数分間使われないと解放でき、話し始めると再読み込みされます。
- **設定画面を刷新。** インストール済みのバージョンと最新リリースを比較する「情報」パネルを追加しました。
- **消えない設定。** 環境設定は `~/Library/Application Support/Scrivo/settings-backup.json` にミラーされ、環境設定ファイルが失われた場合に復元されます。

## 使い方

1. ショートカット(デフォルトは `Option + Space`)を押します。
2. 話します。小さな録音カードが表示されます。
3. もう一度ショートカットを押して停止します。
4. 音声は Mac 上で文字起こしされ、アクティブなテキストフィールドに貼り付けられます。

キーを押し続ける方式がお好みですか? 設定で **押して話す** に切り替え、話している間、右 `⌘` のような修飾キー単体でも押し続けてください。ダブルタップすると、もう一度押すまでハンズフリーで録音を続けます。

## プライバシー

音声とテキストが Mac の外に出ることはありません。Scrivo がオンラインになるのは、初回起動時に Hugging Face から音声モデルをダウンロードするときと、GitHub でアップデートを確認するとき(1 日 1 回、設定 → 情報でオフにできます)だけです。

## 動作環境

- macOS 26 以降を搭載した Apple Silicon の Mac
- 音声モデル用に約 2.3 GB のディスク空き容量
- マイクの権限、およびアクセシビリティの権限(グローバルショートカットと貼り付けに必要)

## インストール

最新の `Scrivo.dmg` を [Releases](https://github.com/As-ra-i/scrivo/releases) からダウンロードし、Scrivo をアプリケーションにドラッグしてください。初回起動時には、権限、ショートカット、モデルのダウンロードを案内する簡単なセットアップが表示されます。

### ソースから実行

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

### アプリのビルド

- `./scripts/build_local.sh --install` は、アップデータなしのローカル版をビルドして `/Applications` にインストールします(以前のコピーは `Scrivo-previous.app` として残ります)。キーチェーン内の最初のコード署名証明書(または `SIGN_IDENTITY`)で署名するため、再ビルドしても macOS は許可済みの権限を維持します。
- `./scripts/build.sh` はリリースビルドです。Sparkle を組み込み、署名、公証、ステープルを行い、DMG を作成します。Developer ID Application 証明書(`DEVELOPER_ID`)、`notarytool` プロファイル(`NOTARY_PROFILE`)、Sparkle の EdDSA キーが必要です(`./scripts/prepare_sparkle.sh` を実行してから `vendor/Sparkle/bin/generate_keys --account scrivo-as-ra-i`)。`SPARKLE_GENERATE_APPCAST=1` を指定すると、GitHub リリース用の `appcast.xml` も出力します。

## 操作

| 操作 | ショートカット |
|---|---|
| 録音の開始 / 停止(開始と停止モード) | `Option + Space`(変更可能) |
| 押している間だけ話す(押して話す モード) | `Right ⌘` を押し続ける(変更可能) |
| ハンズフリーで録音を続ける(押して話す モード) | ダブルタップし、もう一度押して終了 |
| 録音のキャンセル | `Escape` |
| 直前の音声入力を取り消し(デフォルトはオフ) | `Option + Shift + Z`(変更可能) |
| 設定 | メニューバーアイコン → 設定 |

## 対応言語

Scrivo は [`mlx-community/Qwen3-ASR-1.7B-8bit`](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit) を使用しています。これは [`Qwen/Qwen3-ASR-1.7B`](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) を MLX 向けに変換したものです。Qwen のモデルカードによると、韓国語、英語、日本語、中国語、広東語、フランス語、ドイツ語、スペイン語を含む 30 言語と 22 の中国語方言を認識できます。認識言語はデフォルトで自動判定されます。アプリ自体は 14 言語に翻訳されています。

## 技術スタック

| コンポーネント | 技術 |
|---|---|
| UI | PyObjC (AppKit, Quartz) |
| 音声モデル | Qwen3-ASR-1.7B-8bit |
| 推論 | Apple Silicon GPU 上の mlx-audio |
| オーディオ | sounddevice, miniaudio |
| アップデート | Sparkle 2 |
| パッケージング | PyInstaller |

## ライセンス

MIT。[LICENSE](LICENSE) を参照してください。Copyright (c) 2026 shpark (original vvrite) and As-ra-i.

音声モデル Qwen3-ASR-1.7B は Apache 2.0 でライセンスされています。Sparkle は独自の MIT 風ライセンスでライセンスされています。
