<p align="center">
  <img src="assets/icon.png" width="128" height="128" alt="Scrivo icon">
</p>

<h1 align="center">Scrivo</h1>

<p align="center">
  Eine macOS-Menüleisten-App, die deine Stimme in Text umwandelt und ihn dort einfügt, wo du gerade tippst. Alles läuft auf deinem Mac.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-macOS_26+_(Apple_Silicon)-blue" alt="macOS 26+">
  <img src="https://img.shields.io/badge/model-Qwen3--ASR--1.7B--8bit-green" alt="Model">
  <img src="https://img.shields.io/badge/runtime-MLX-orange" alt="MLX">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.ko.md">한국어</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-Hans.md">简体中文</a> · <a href="README.zh-Hant.md">繁體中文</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a>
</p>

---

Scrivo ist ein Fork von [vvrite](https://github.com/shaircast/vvrite) von shpark und steht unter der MIT-Lizenz. Es behält den Kern von vvrite (Qwen3-ASR direkt auf dem Gerät über MLX) und ergänzt:

- **Korrektur für M5-Macs.** Der Release-Build von vvrite tauschte `mlx.metallib` gegen eine ältere Version ohne die Kernel des Neural Accelerators des M5 aus, sodass die Transkription mit `Unable to load kernel` fehlschlug. Scrivo liefert die passende Bibliothek mit.
- **Klicken zum Einfügen.** Lässt sich der Text nicht sicher einfügen (der Fokus hat sich verschoben, kein Textfeld), hält Scrivo ihn zurück und fügt ihn ein, sobald du in ein Feld im selben Fenster klickst.
- **Sichereres Rückgängigmachen des letzten Diktats.** Das Rückgängig-Kürzel entfernt den eingefügten Text nur, wenn er sich noch direkt vor dem Cursor im selben Feld befindet. Andernfalls wird nichts gelöscht.
- **Zwischenablage bleibt erhalten.** Deine Zwischenablage wird nach dem Einfügen wiederhergestellt, außer du hast in der Zwischenzeit etwas Neues kopiert.
- **Speicher im Leerlauf freigeben.** Das Modell (etwa 2 GB Arbeitsspeicher) kann nach einigen Minuten Leerlauf entladen werden und wird wieder geladen, sobald du zu sprechen beginnst.
- **Neu gestaltete Einstellungen** mit einem Bereich „Info“, der die installierte Version mit dem neuesten Release vergleicht.
- **Einstellungen, die erhalten bleiben.** Die Einstellungen werden nach `~/Library/Application Support/Scrivo/settings-backup.json` gespiegelt und wiederhergestellt, falls die Einstellungsdatei verloren geht.

## So funktioniert es

1. Drücke das Kürzel (Standard: `Option + Space`).
2. Sprich. Eine kleine Aufnahmekarte erscheint.
3. Drücke das Kürzel erneut, um zu stoppen.
4. Die Sprache wird auf deinem Mac transkribiert und in das aktive Textfeld eingefügt.

Lieber eine Taste gedrückt halten? Wechsle in den Einstellungen zu **Halten zum Sprechen** und halte beim Sprechen eine Taste gedrückt, auch eine einzelne Sondertaste wie die rechte `⌘`. Tippe sie doppelt an, um freihändig weiter aufzunehmen, bis du sie erneut drückst.

## Datenschutz

Audio und Text verlassen deinen Mac nie. Scrivo geht nur online, um beim ersten Start das Sprachmodell von Hugging Face herunterzuladen und um auf GitHub nach Updates zu suchen (einmal täglich, in den Einstellungen unter Info deaktivierbar).

## Voraussetzungen

- Apple-Silicon-Mac mit macOS 26 oder neuer
- Etwa 2,3 GB Speicherplatz für das Sprachmodell
- Mikrofonzugriff und Bedienungshilfen-Zugriff (für das globale Kürzel und das Einfügen)

## Installation

Lade die neueste `Scrivo.dmg` von [Releases](https://github.com/As-ra-i/scrivo/releases) herunter und ziehe Scrivo in den Ordner „Programme“. Beim ersten Start führt dich eine kurze Einrichtung durch Berechtigungen, Kürzel und Modell-Download.

### Aus dem Quellcode starten

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

### App bauen

- `./scripts/build_local.sh --install` baut eine lokale Kopie ohne Updater und installiert sie in `/Applications` (die vorherige Kopie bleibt als `Scrivo-previous.app` erhalten). Es signiert mit dem ersten Codesignatur-Zertifikat in deinem Schlüsselbund (oder mit `SIGN_IDENTITY`), sodass macOS erteilte Berechtigungen über Neubuilds hinweg behält.
- `./scripts/build.sh` ist der Release-Build: Er bettet Sparkle ein, signiert, notarisiert, heftet an und erstellt die DMG. Dafür sind ein Developer-ID-Application-Zertifikat (`DEVELOPER_ID`), ein `notarytool`-Profil (`NOTARY_PROFILE`) und ein Sparkle-EdDSA-Schlüssel nötig (`./scripts/prepare_sparkle.sh`, dann `vendor/Sparkle/bin/generate_keys --account scrivo-as-ra-i`). Mit `SPARKLE_GENERATE_APPCAST=1` schreibt er außerdem `appcast.xml` für das GitHub-Release.

## Bedienung

| Aktion | Kürzel |
|---|---|
| Aufnahme starten / stoppen (Modus Starten und Stoppen) | `Option + Space` (anpassbar) |
| Gedrückt halten zum Sprechen (Modus Halten zum Sprechen) | `Right ⌘` gedrückt halten (anpassbar) |
| Freihändig weiter aufnehmen (Modus Halten zum Sprechen) | doppelt antippen, zum Beenden erneut drücken |
| Aufnahme abbrechen | `Escape` |
| Letztes Diktat rückgängig machen (standardmäßig aus) | `Option + Shift + Z` (anpassbar) |
| Einstellungen | Menüleistensymbol → Einstellungen |

## Sprachen

Scrivo verwendet [`mlx-community/Qwen3-ASR-1.7B-8bit`](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit), eine MLX-Konvertierung von [`Qwen/Qwen3-ASR-1.7B`](https://huggingface.co/Qwen/Qwen3-ASR-1.7B). Laut der Qwen-Modellkarte erkennt es 30 Sprachen und 22 chinesische Dialekte, darunter Koreanisch, Englisch, Japanisch, Chinesisch, Kantonesisch, Französisch, Deutsch und Spanisch. Die Erkennungssprache wird standardmäßig automatisch bestimmt. Die App selbst ist in 14 Sprachen übersetzt.

## Technologie-Stack

| Komponente | Technologie |
|---|---|
| UI | PyObjC (AppKit, Quartz) |
| Sprachmodell | Qwen3-ASR-1.7B-8bit |
| Inferenz | mlx-audio auf der Apple-Silicon-GPU |
| Audio | sounddevice, miniaudio |
| Updates | Sparkle 2 |
| Paketierung | PyInstaller |

## Lizenz

MIT. Siehe [LICENSE](LICENSE). Copyright (c) 2026 shpark (original vvrite) and As-ra-i.

Das Sprachmodell Qwen3-ASR-1.7B steht unter der Apache-2.0-Lizenz. Sparkle steht unter einer eigenen Lizenz im MIT-Stil.
