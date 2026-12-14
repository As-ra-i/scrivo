<p align="center">
  <img src="assets/icon.png" width="128" height="128" alt="Scrivo icon">
</p>

<h1 align="center">Scrivo</h1>

<p align="center">
  Une app de la barre des menus macOS qui transforme votre voix en texte et le colle là où vous écrivez. Tout fonctionne sur votre Mac.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-macOS_26+_(Apple_Silicon)-blue" alt="macOS 26+">
  <img src="https://img.shields.io/badge/model-Qwen3--ASR--1.7B--8bit-green" alt="Model">
  <img src="https://img.shields.io/badge/runtime-MLX-orange" alt="MLX">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.ko.md">한국어</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-Hans.md">简体中文</a> · <a href="README.zh-Hant.md">繁體中文</a> · <a href="README.es.md">Español</a> · <a href="README.de.md">Deutsch</a>
</p>

---

Scrivo est un fork de [vvrite](https://github.com/shaircast/vvrite) de shpark, publié sous licence MIT. Il conserve le cœur de vvrite (Qwen3-ASR exécuté sur l'appareil via MLX) et ajoute :

- **Correctif pour les Mac M5.** La version publiée de vvrite remplaçait `mlx.metallib` par une version plus ancienne, sans les noyaux de l'accélérateur neuronal du M5, ce qui faisait échouer la transcription avec `Unable to load kernel`. Scrivo fournit la bibliothèque correspondante.
- **Cliquer pour coller.** Si le texte ne peut pas être collé en toute sécurité (le focus a changé, aucun champ de texte), Scrivo le conserve et l'insère lorsque vous cliquez dans un champ de la même fenêtre.
- **Annulation plus sûre de la dernière dictée.** Le raccourci d'annulation supprime le texte collé uniquement s'il se trouve toujours juste avant le curseur dans le même champ. Sinon, rien n'est supprimé.
- **Presse-papiers préservé.** Votre presse-papiers est restauré après le collage, sauf si vous avez copié autre chose entre-temps.
- **Mémoire libérée au repos.** Le modèle (environ 2 Go de mémoire) peut être déchargé après quelques minutes d'inactivité et il est rechargé dès que vous commencez à parler.
- **Réglages repensés**, avec un panneau À propos qui compare la version installée à la dernière version publiée.
- **Des réglages qui durent.** Les préférences sont dupliquées dans `~/Library/Application Support/Scrivo/settings-backup.json` et restaurées si le fichier de préférences est perdu.

## Fonctionnement

1. Appuyez sur le raccourci (par défaut `Option + Space`).
2. Parlez. Une petite carte d'enregistrement apparaît.
3. Appuyez de nouveau sur le raccourci pour arrêter.
4. La parole est transcrite sur votre Mac et collée dans le champ de texte actif.

Vous préférez maintenir une touche ? Passez à **Maintenir** dans les Réglages et maintenez une touche, même une simple touche de modification comme `⌘` droite, pendant que vous parlez. Appuyez deux fois rapidement dessus pour continuer l'enregistrement mains libres jusqu'à ce que vous appuyiez de nouveau.

## Confidentialité

L'audio et le texte ne quittent jamais votre Mac. Scrivo ne se connecte à internet que pour télécharger le modèle vocal depuis Hugging Face au premier lancement et pour rechercher des mises à jour sur GitHub (une fois par jour, désactivable dans Réglages → À propos).

## Configuration requise

- Mac Apple Silicon avec macOS 26 ou version ultérieure
- Environ 2,3 Go d'espace disque pour le modèle vocal
- Autorisation du microphone et autorisation d'Accessibilité (pour le raccourci global et le collage)

## Installation

Téléchargez le dernier `Scrivo.dmg` depuis [Releases](https://github.com/As-ra-i/scrivo/releases) et faites glisser Scrivo dans Applications. Au premier lancement, une courte configuration vous guide pour les autorisations, le raccourci et le téléchargement du modèle.

### Exécuter depuis les sources

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

### Compiler l'app

- `./scripts/build_local.sh --install` compile une copie locale sans le système de mise à jour et l'installe dans `/Applications` (la copie précédente est conservée sous le nom `Scrivo-previous.app`). Elle est signée avec le premier certificat de signature de code de votre trousseau (ou `SIGN_IDENTITY`), si bien que macOS conserve les autorisations accordées d'une compilation à l'autre.
- `./scripts/build.sh` est la compilation de publication : elle intègre Sparkle, signe, notarise, agrafe et crée le DMG. Elle nécessite un certificat Developer ID Application (`DEVELOPER_ID`), un profil `notarytool` (`NOTARY_PROFILE`) et une clé EdDSA Sparkle (`./scripts/prepare_sparkle.sh`, puis `vendor/Sparkle/bin/generate_keys --account scrivo-as-ra-i`). Avec `SPARKLE_GENERATE_APPCAST=1`, elle écrit aussi `appcast.xml` pour la version GitHub.

## Utilisation

| Action | Raccourci |
|---|---|
| Démarrer / arrêter l'enregistrement (mode Démarrer/arrêter) | `Option + Space` (configurable) |
| Maintenir pour parler (mode Maintenir) | maintenir `Right ⌘` (configurable) |
| Continuer l'enregistrement mains libres (mode Maintenir) | appuyer deux fois, appuyer de nouveau pour terminer |
| Annuler l'enregistrement | `Escape` |
| Annuler la dernière dictée (désactivé par défaut) | `Option + Shift + Z` (configurable) |
| Réglages | icône de la barre des menus → Réglages |

## Langues

Scrivo utilise [`mlx-community/Qwen3-ASR-1.7B-8bit`](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit), une conversion MLX de [`Qwen/Qwen3-ASR-1.7B`](https://huggingface.co/Qwen/Qwen3-ASR-1.7B). D'après la fiche du modèle Qwen, il reconnaît 30 langues et 22 dialectes chinois, dont le coréen, l'anglais, le japonais, le chinois, le cantonais, le français, l'allemand et l'espagnol. La langue de reconnaissance est automatique par défaut. L'app elle-même est traduite en 14 langues.

## Pile technique

| Composant | Technologie |
|---|---|
| Interface | PyObjC (AppKit, Quartz) |
| Modèle vocal | Qwen3-ASR-1.7B-8bit |
| Inférence | mlx-audio sur le GPU Apple Silicon |
| Audio | sounddevice, miniaudio |
| Mises à jour | Sparkle 2 |
| Packaging | PyInstaller |

## Licence

MIT. Voir [LICENSE](LICENSE). Copyright (c) 2026 shpark (original vvrite) and As-ra-i.

Le modèle vocal Qwen3-ASR-1.7B est sous licence Apache 2.0. Sparkle est distribué sous sa propre licence de type MIT.
