<div align="center">

<img src="assets/icon.png" width="112" height="112" alt="Scrivo icon">

# Scrivo

**Taste halten, sprechen, loslassen. Deine Worte erscheinen dort, wo du getippt hast.**<br>
Diktat direkt auf dem Gerät für die Menüleiste des Mac. Nichts, was du sagst, verlässt deinen Mac.

<a href="https://github.com/As-ra-i/scrivo/releases/latest"><img src="https://img.shields.io/badge/Download_for_macOS-0A84FF?style=for-the-badge&logo=apple&logoColor=white" alt="Für macOS laden" height="36"></a>

<sub>macOS 26 oder neuer · Apple Silicon (M1 oder neuer) · mindestens 8 GB Arbeitsspeicher · kostenlos und quelloffen (MIT)</sub>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img src="docs/images/hero-light.png" alt="Scrivo-Einstellungen: Allgemein und Info" width="860">
</picture>

<br>

[English](README.md) · [한국어](README.ko.md) · [日本語](README.ja.md) · [简体中文](README.zh-Hans.md) · [繁體中文](README.zh-Hant.md) · [Español](README.es.md) · [Français](README.fr.md)

</div>

## So funktioniert es

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/scene-dark.png">
  <img src="docs/images/scene-light.png" alt="Halte die rechte Option-Taste und sprich: Eine Live-Untertitelzeile zeigt deine Worte über einer kleinen Aufnahmekapsel. Loslassen: Der Text wird am Cursor eingefügt." width="100%">
</picture>

Tippe die Taste doppelt an, um freihändig weiter aufzunehmen, und drücke sie noch einmal, um zu beenden. Lieber ein Kürzel, das mit einem Tastendruck startet, etwa `⌥ Space`? Wechsle in den Einstellungen zu **Starten und Stoppen**.

## Warum Scrivo

<table>
<tr><td width="50%" valign="top"><b>Privat von Grund auf</b><br>Die Spracherkennung läuft mit MLX auf deinem Mac. Audio und Text verlassen ihn nie.</td><td width="50%" valign="top"><b>Spricht deine Sprache</b><br>Qwen3-ASR erkennt 30 Sprachen und 22 chinesische Dialekte, automatisch erkannt. Die App ist in 14 Sprachen übersetzt.</td></tr>
<tr><td width="50%" valign="top"><b>Fügt nie an der falschen Stelle ein</b><br>Hat sich das Feld geändert, während du gesprochen hast, hält Scrivo den Text zurück, bis du dorthin klickst, wo er hingehört.</td><td width="50%" valign="top"><b>Lernt deine Wörter</b><br>Korrigierst du dasselbe Wort zweimal, schlägt Scrivo vor, es zu den häufigen Wörtern hinzuzufügen. Ohne dein OK ändert sich nichts.</td></tr>
<tr><td width="50%" valign="top"><b>Respektiert deine Zwischenablage</b><br>Deine Zwischenablage wird nach dem Einfügen wiederhergestellt, außer du hast in der Zwischenzeit etwas Neues kopiert.</td><td width="50%" valign="top"><b>Leicht im Leerlauf</b><br>Das Modell (etwa 2,5 GB Arbeitsspeicher) kann nach einigen Minuten Leerlauf entladen werden und lädt neu, sobald du sprichst.</td></tr>
</table>

## Installation

1. Lade `Scrivo.dmg` von [Releases](https://github.com/As-ra-i/scrivo/releases/latest) herunter, öffne es, doppelklicke auf **Scrivo** und klicke auf **Installieren und öffnen**.
2. Erlaube den Mikrofonzugriff, teste den Eingangspegel und lade das Sprachmodell einmal herunter (ca. 2,3 GB).
3. Erlaube Tastenkürzel und direkte Eingabe. Unter macOS 26 schalte Scrivo unter **Bedienungshilfen** ein, unter macOS 27.0 bis 27.2 unter **Gerätesteuerung und Datenzugriff**. Mehr ist dort nicht nötig. Ab macOS 27.3 öffne **Umgehen von Schutzfunktionen für System und Apps → + → Zuletzt angefordert → Scrivo**. Fehlt der Eintrag, nutze **App auswählen …**. Füge im Dateifenster `Scrivo.app` hinzu. Klicke danach auf **Schutzfunktionen des Systems umgehen**, nicht auf **Apps**, denn damit funktioniert das Tastenkürzel nicht. Bestätige alle fünf Punkte mit **OK**, klicke unten auf **Umgehen der Schutzfunktionen für System und Apps erlauben** und gib dein Mac-Passwort ein. Über den Finder-Link in Scrivo findest du die laufende App. Halte die rechte ⌥-Taste gedrückt und sprich.

Hast du schon **Apps** gewählt, entferne Scrivo mit **−** aus der Liste und füge es neu hinzu. Der Zugriff ist weitreichend. Ohne ihn funktioniert das Diktat nicht. Bei Stille prüfe das Mikrofon über **Mikro testen** und in den Systemeinstellungen unter **Ton → Eingabe**.

**Voraussetzungen:** ein Apple-Silicon-Mac (M1 oder neuer) mit macOS 26 oder neuer und mindestens 8 GB gemeinsamem Arbeitsspeicher. Scrivo braucht beim Transkribieren etwa 4 GB und etwa 2,3 GB Speicherplatz für das Sprachmodell.

Scrivo geht nur online, um dieses Modell herunterzuladen (Hugging Face) und einmal täglich auf GitHub nach Updates zu suchen. Das lässt sich in den Einstellungen unter Info ausschalten.

## Kürzel

| Aktion | Standard |
|---|---|
| Aufnehmen, solange die Taste gehalten wird | `rechte ⌥` gedrückt halten |
| Freihändig aufnehmen | `rechte ⌥` doppelt antippen, zum Beenden erneut drücken |
| Letztes Diktat erneut einfügen | `rechte ⌥` antippen |
| Aufnahme abbrechen | `Esc` |

Kürzel für Aufnahme und Löschen lassen sich unter Einstellungen → Allgemein ändern.

<details>
<summary><b>Was sich gegenüber vvrite unterscheidet</b></summary>

Scrivo ist ein Fork von [vvrite](https://github.com/shaircast/vvrite) von shpark (MIT). Zusätzlich:

- Behebt die Transkription auf M5-Macs (der Release von vvrite enthielt eine `mlx.metallib` ohne die M5-Kernel und scheiterte mit `Unable to load kernel`).
- Klicken zum Einfügen des zurückgehaltenen Textes, Schutz der Zwischenablage, Entladen des Modells im Leerlauf.
- Neu gestaltete Einstellungen mit einer Versionsprüfung unter Info und einer Sicherung der Einstellungen in `~/Library/Application Support/Scrivo/settings-backup.json`.
- **Halten zum Sprechen** auf rechte ⌥ als Standard.

</details>

<details>
<summary><b>Aus dem Quellcode bauen</b></summary>

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

- `./scripts/build_local.sh --install` baut eine lokale App ohne Updater und installiert sie in `/Applications`. Es signiert mit dem ersten Codesignatur-Zertifikat in deinem Schlüsselbund (oder mit `SIGN_IDENTITY`), sodass Berechtigungen Neubuilds überstehen.
- `./scripts/build.sh` ist der Release-Build (Sparkle, Signatur, Notarisierung, DMG). Er braucht `DEVELOPER_ID`, ein `notarytool`-Profil (`NOTARY_PROFILE`) und einen Sparkle-EdDSA-Schlüssel; mit `SPARKLE_GENERATE_APPCAST=1` schreibt er außerdem `appcast.xml`.

Technologie-Stack: PyObjC (AppKit, Quartz), [Qwen3-ASR-1.7B-8bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit) auf [mlx-audio](https://github.com/Blaizzy/mlx-audio), sounddevice und miniaudio, Sparkle 2, PyInstaller.

</details>

## Lizenz

MIT, siehe [LICENSE](LICENSE). Copyright (c) 2026 shpark (original vvrite) and As-ra-i.
Das Modell Qwen3-ASR-1.7B steht unter Apache 2.0. Sparkle steht unter einer eigenen Lizenz im MIT-Stil.
