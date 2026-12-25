<div align="center">

<img src="assets/icon.png" width="112" height="112" alt="Scrivo icon">

# Scrivo

**Maintenez une touche, parlez, relâchez. Vos mots apparaissent là où vous écriviez.**<br>
Dictée sur l'appareil pour la barre des menus du Mac. Rien de ce que vous dites ne quitte votre Mac.

<a href="https://github.com/As-ra-i/scrivo/releases/latest"><img src="https://img.shields.io/badge/Download_for_macOS-0A84FF?style=for-the-badge&logo=apple&logoColor=white" alt="Télécharger pour macOS" height="36"></a>

<sub>macOS 26 ou version ultérieure · Apple Silicon (M1 ou ultérieur) · 8 Go de mémoire ou plus · gratuit et open source (MIT)</sub>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img src="docs/images/hero-light.png" alt="Réglages de Scrivo : Général et À propos" width="860">
</picture>

<br>

[English](README.md) · [한국어](README.ko.md) · [日本語](README.ja.md) · [简体中文](README.zh-Hans.md) · [繁體中文](README.zh-Hant.md) · [Español](README.es.md) · [Deutsch](README.de.md)

</div>

## Fonctionnement

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/scene-dark.png">
  <img src="docs/images/scene-light.png" alt="Maintenez Option droite et parlez : un sous-titre en direct affiche vos mots au-dessus d'une petite pastille d'enregistrement. Relâchez : le texte est collé au niveau du curseur." width="100%">
</picture>

Appuyez deux fois rapidement sur la touche pour continuer l'enregistrement mains libres, puis une fois de plus pour terminer. Vous préférez un raccourci qui démarre d'une pression, comme `⌥ Space` ? Passez à **Démarrer/arrêter** dans les Réglages.

## Pourquoi Scrivo

<table>
<tr><td width="50%" valign="top"><b>Confidentiel par conception</b><br>La reconnaissance vocale s'exécute sur votre Mac avec MLX. L'audio et le texte ne le quittent jamais.</td><td width="50%" valign="top"><b>Parle votre langue</b><br>Qwen3-ASR reconnaît 30 langues et 22 dialectes chinois, détectés automatiquement. L'app est traduite en 14 langues.</td></tr>
<tr><td width="50%" valign="top"><b>Ne colle jamais au mauvais endroit</b><br>Si le champ a changé pendant que vous parliez, Scrivo garde le texte jusqu'à ce que vous cliquiez là où il doit aller.</td><td width="50%" valign="top"><b>Apprend vos mots</b><br>Corrigez deux fois le même mot et Scrivo propose de l’ajouter à vos mots fréquents. Rien ne change sans votre accord.</td></tr>
<tr><td width="50%" valign="top"><b>Respecte votre presse-papiers</b><br>Votre presse-papiers est restauré après le collage, sauf si vous avez copié autre chose entre-temps.</td><td width="50%" valign="top"><b>Léger au repos</b><br>Le modèle (environ 2,5 Go de mémoire) peut être déchargé après quelques minutes d'inactivité et se recharge dès que vous parlez.</td></tr>
</table>

## Installation

1. Téléchargez `Scrivo.dmg` depuis [Releases](https://github.com/As-ra-i/scrivo/releases/latest), ouvrez-le, double-cliquez sur **Scrivo** puis cliquez sur **Installer et ouvrir**.
2. Autorisez le micro, testez le niveau sonore et téléchargez le modèle une fois (environ 2,3 Go).
3. Pour le raccourci et le collage automatique, suivez ces étapes. Sous macOS 26, activez Scrivo dans **Accessibilité** ; sous macOS 27.0 à 27.2, dans **Contrôle de l’appareil et accès aux données**. Rien d’autre n’est nécessaire. Sous macOS 27.3 ou version ultérieure, ouvrez **Ignorer les protections du système et des apps → + → Demande récente → Scrivo**. Si l’app manque, cliquez sur **Choisir une app…**. Ajoutez `Scrivo.app` dans le sélecteur. Cliquez ensuite sur **Ignorer les protections système**, et non sur **Choisir des apps**, car le raccourci ne fonctionne pas avec cette option. Cliquez sur **OK** pour chacun des cinq points, puis en bas sur **Permettre d’ignorer les protections du système et des apps**, et saisissez le mot de passe du Mac. Le lien Finder dans Scrivo affiche l’app en cours d’utilisation. Maintenez ⌥ droite et parlez.

Si vous avez déjà cliqué sur **Choisir des apps**, retirez Scrivo de la liste avec **−** et ajoutez-le à nouveau. Cet accès est étendu. Sans lui, la dictée ne fonctionne pas. En cas de silence, utilisez **Tester le micro** et vérifiez **Réglages Système → Son → Entrée**.

**Configuration requise :** un Mac Apple Silicon (M1 ou ultérieur) avec macOS 26 ou version ultérieure, et 8 Go de mémoire unifiée ou plus. Scrivo utilise environ 4 Go pendant la transcription et environ 2,3 Go d'espace disque pour le modèle vocal.

Scrivo ne se connecte à internet que pour télécharger ce modèle (Hugging Face) et pour rechercher une mise à jour une fois par jour sur GitHub, ce que vous pouvez désactiver dans Réglages → À propos.

## Raccourcis

| Action | Par défaut |
|---|---|
| Enregistrer tant que la touche est maintenue | maintenir `⌥ droite` |
| Enregistrement mains libres | appuyer deux fois sur `⌥ droite`, appuyer de nouveau pour terminer |
| Recoller la dernière dictée | appuyer une fois sur `⌥ droite` |
| Annuler l'enregistrement | `Esc` |

Les raccourcis d’enregistrement et de suppression se modifient dans Réglages → Général.

<details>
<summary><b>Différences avec vvrite</b></summary>

Scrivo est un fork de [vvrite](https://github.com/shaircast/vvrite) de shpark (MIT). En plus :

- Corrige la transcription sur les Mac M5 (la version publiée de vvrite fournissait un `mlx.metallib` sans les noyaux du M5 et échouait avec `Unable to load kernel`).
- Cliquer pour coller le texte conservé, protection du presse-papiers, déchargement du modèle au repos.
- Réglages repensés avec une vérification de version dans À propos, et sauvegarde des réglages dans `~/Library/Application Support/Scrivo/settings-backup.json`.
- **Maintenir** sur ⌥ droite par défaut.

</details>

<details>
<summary><b>Compiler depuis les sources</b></summary>

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

- `./scripts/build_local.sh --install` compile une app locale sans le système de mise à jour et l'installe dans `/Applications`. Elle est signée avec le premier certificat de signature de code de votre trousseau (ou `SIGN_IDENTITY`), si bien que les autorisations survivent aux recompilations.
- `./scripts/build.sh` est la compilation de publication (Sparkle, signature, notarisation, DMG). Elle nécessite `DEVELOPER_ID`, un profil `notarytool` (`NOTARY_PROFILE`) et une clé EdDSA Sparkle ; avec `SPARKLE_GENERATE_APPCAST=1`, elle écrit aussi `appcast.xml`.

Pile technique : PyObjC (AppKit, Quartz), [Qwen3-ASR-1.7B-8bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit) sur [mlx-audio](https://github.com/Blaizzy/mlx-audio), sounddevice et miniaudio, Sparkle 2, PyInstaller.

</details>

## Licence

MIT. Voir [LICENSE](LICENSE). Copyright (c) 2026 shpark (original vvrite) and As-ra-i.
Le modèle Qwen3-ASR-1.7B est sous licence Apache 2.0. Sparkle est distribué sous sa propre licence de type MIT.
