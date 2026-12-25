<div align="center">

<img src="assets/icon.png" width="112" height="112" alt="Scrivo icon">

# Scrivo

**キーを押して話し、離す。話した言葉が入力中の場所に表示されます。**<br>
Mac のメニューバーで動くオンデバイス音声入力。話した内容が Mac の外に出ることはありません。

<a href="https://github.com/As-ra-i/scrivo/releases/latest"><img src="https://img.shields.io/badge/Download_for_macOS-0A84FF?style=for-the-badge&logo=apple&logoColor=white" alt="macOS 版をダウンロード" height="36"></a>

<sub>macOS 26 以降 · Apple Silicon (M1 以降) · メモリ 8 GB 以上 · 無料のオープンソース (MIT)</sub>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img src="docs/images/hero-light.png" alt="Scrivo の設定： 一般と情報" width="860">
</picture>

<br>

[English](README.md) · [한국어](README.ko.md) · [简体中文](README.zh-Hans.md) · [繁體中文](README.zh-Hant.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md)

</div>

## 使い方

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/scene-dark.png">
  <img src="docs/images/scene-light.png" alt="右 Option キーを押して話すと、小さな録音ピルの上にライブ字幕で言葉が表示されます。離すと、テキストがカーソル位置に貼り付けられます。" width="100%">
</picture>

キーをダブルタップすると、ハンズフリーで録音を続けられ、もう一度押すと終了します。`⌥ Space` のように押して開始するショートカットがお好みですか？ 設定で **開始と停止** に切り替えてください。

## Scrivo の特長

<table>
<tr><td width="50%" valign="top"><b>設計からプライベート</b><br>音声認識は MLX を使って Mac 上で実行されます。音声もテキストも Mac の外に出ません。</td><td width="50%" valign="top"><b>あなたの言語を話す</b><br>Qwen3-ASR は 30 言語と 22 の中国語方言を自動検出して認識します。アプリは 14 言語に翻訳されています。</td></tr>
<tr><td width="50%" valign="top"><b>違う場所には貼り付けない</b><br>話している間にフィールドが変わった場合、Scrivo は貼り付け先をクリックするまでテキストを保持します。</td><td width="50%" valign="top"><b>あなたの言葉を覚える</b><br>同じ単語を二度直すと、よく使う単語への登録を提案します。承認するまで何も変わりません。</td></tr>
<tr><td width="50%" valign="top"><b>クリップボードを尊重</b><br>貼り付け後にクリップボードを元に戻します。その間に新しくコピーした場合は戻しません。</td><td width="50%" valign="top"><b>アイドル時は軽量</b><br>モデル(メモリ約 2.5 GB)は数分間使われないと解放でき、話し始めると再読み込みされます。</td></tr>
</table>

## インストール

1. [Releases](https://github.com/As-ra-i/scrivo/releases/latest) から `Scrivo.dmg` をダウンロードして開き、**Scrivo** をダブルクリックして **インストールして開く** をクリックします。
2. マイクを許可し、入力レベルをテストして音声モデルをダウンロードします（約 2.3 GB、初回のみ）。
3. ショートカットと自動入力を許可します。macOS 26 では「アクセシビリティ」、macOS 27.0 から 27.2 では「デバイス制御とデータアクセス」で Scrivo をオンにするだけです。macOS 27.3 以降では、**システムとアプリの保護の上書き → + → 最近の要求 → Scrivo** の順に選択します。見つからない場合は「アプリを選択…」をクリックします。ファイル選択画面では `Scrivo.app` を追加します。次に「システム保護を上書き」をクリックします。「アプリを選択」ではショートカットが使えないため、選ばないでください。5つの項目でそれぞれ「OK」を押し、一番下の「システムとアプリの保護の上書きを許可」をクリックしてMacのパスワードを入力します。実行中のアプリは Scrivo の Finder リンクから確認できます。 右 ⌥ を押し続けて話します。

すでに「アプリを選択」を押した場合は、一覧から Scrivo を「−」で削除し、もう一度追加してください。このアクセス権は広範囲に及びます。許可しないと音声入力は使えません。音が入らないときは「マイクテスト」と「システム設定 → サウンド → 入力」で確認してください。

**動作環境：** macOS 26 以降を搭載した Apple Silicon (M1 以降) の Mac、ユニファイドメモリ 8 GB 以上。Scrivo は文字起こし中に約 4 GB を使用し、音声モデル用にディスクを約 2.3 GB 使用します。

Scrivo がオンラインになるのは、そのモデルのダウンロード (Hugging Face) と、GitHub での 1 日 1 回のアップデート確認のときだけです。アップデート確認は 設定 → 情報 でオフにできます。

## ショートカット

| 操作 | デフォルト |
|---|---|
| 押している間録音 | `右 ⌥` を押し続ける |
| ハンズフリー録音 | `右 ⌥` をダブルタップし、もう一度押して終了 |
| 直前の音声入力をもう一度貼り付け | `右 ⌥` をタップ |
| 録音のキャンセル | `Esc` |

録音と削除のショートカットは「設定 → 一般」で変更できます。

<details>
<summary><b>vvrite との違い</b></summary>

Scrivo は shpark 氏による [vvrite](https://github.com/shaircast/vvrite) (MIT) のフォークです。次の点を追加・変更しています。

- M5 搭載 Mac での文字起こしを修正しました(vvrite のリリースは M5 用カーネルを含まない `mlx.metallib` を同梱しており、`Unable to load kernel` で失敗していました)。
- クリックして貼り付け(保持したテキスト)、クリップボード保護、アイドル時のモデル解放。
- 設定画面を刷新し、情報にバージョン確認を追加。設定は `~/Library/Application Support/Scrivo/settings-backup.json` にバックアップされます。
- デフォルトで 右 ⌥ による **押して話す**。

</details>

<details>
<summary><b>ソースからビルド</b></summary>

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

- `./scripts/build_local.sh --install` は、アップデータなしのローカル版をビルドして `/Applications` にインストールします。キーチェーン内の最初のコード署名証明書(または `SIGN_IDENTITY`)で署名するため、再ビルドしても権限が維持されます。
- `./scripts/build.sh` はリリースビルド(Sparkle、署名、公証、DMG)です。`DEVELOPER_ID`、`notarytool` プロファイル (`NOTARY_PROFILE`)、Sparkle の EdDSA キーが必要です。`SPARKLE_GENERATE_APPCAST=1` を指定すると `appcast.xml` も出力します。

スタック： PyObjC (AppKit, Quartz)、[mlx-audio](https://github.com/Blaizzy/mlx-audio) 上の [Qwen3-ASR-1.7B-8bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit)、sounddevice と miniaudio、Sparkle 2、PyInstaller。

</details>

## ライセンス

MIT。[LICENSE](LICENSE) を参照してください。Copyright (c) 2026 shpark (original vvrite) and As-ra-i.
Qwen3-ASR-1.7B モデルは Apache 2.0 でライセンスされています。Sparkle は独自の MIT 風ライセンスでライセンスされています。
