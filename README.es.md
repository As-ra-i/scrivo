<div align="center">

<img src="assets/icon.png" width="112" height="112" alt="Scrivo icon">

# Scrivo

**Mantén una tecla, habla, suéltala. Tus palabras aparecen donde estabas escribiendo.**<br>
Dictado en el propio dispositivo para la barra de menús del Mac. Nada de lo que dices sale de tu Mac.

<a href="https://github.com/As-ra-i/scrivo/releases/latest"><img src="https://img.shields.io/badge/Download_for_macOS-0A84FF?style=for-the-badge&logo=apple&logoColor=white" alt="Descargar para macOS" height="36"></a>

<sub>macOS 26 o posterior · Apple Silicon (M1 o posterior) · 8 GB de memoria o más · gratis y de código abierto (MIT)</sub>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img src="docs/images/hero-light.png" alt="Ajustes de Scrivo: General y Acerca de" width="860">
</picture>

<br>

[English](README.md) · [한국어](README.ko.md) · [日本語](README.ja.md) · [简体中文](README.zh-Hans.md) · [繁體中文](README.zh-Hant.md) · [Français](README.fr.md) · [Deutsch](README.de.md)

</div>

## Cómo funciona

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/scene-dark.png">
  <img src="docs/images/scene-light.png" alt="Mantén Option derecha y habla: un subtítulo en vivo muestra tus palabras sobre una pequeña píldora de grabación. Suéltala: el texto se pega en el cursor." width="100%">
</picture>

Pulsa la tecla dos veces rápidamente para seguir grabando con las manos libres, y púlsala una vez más para terminar. ¿Prefieres un atajo que se pulsa para empezar, como `⌥ Space`? Cambia a **Iniciar y detener** en Ajustes.

## Por qué Scrivo

<table>
<tr><td width="50%" valign="top"><b>Privado por diseño</b><br>El reconocimiento de voz se ejecuta en tu Mac con MLX. El audio y el texto nunca salen de él.</td><td width="50%" valign="top"><b>Habla tu idioma</b><br>Qwen3-ASR reconoce 30 idiomas y 22 dialectos del chino, y los detecta automáticamente. La app está traducida a 14 idiomas.</td></tr>
<tr><td width="50%" valign="top"><b>Nunca pega en el lugar equivocado</b><br>Si el campo cambió mientras hablabas, Scrivo retiene el texto hasta que hagas clic donde corresponde.</td><td width="50%" valign="top"><b>Un deshacer seguro</b><br>Borra el último dictado solo mientras siga justo antes del cursor. De lo contrario, no toca nada.</td></tr>
<tr><td width="50%" valign="top"><b>Respeta tu portapapeles</b><br>Tu portapapeles se restaura después de pegar, salvo que hayas copiado algo nuevo mientras tanto.</td><td width="50%" valign="top"><b>Ligero en reposo</b><br>El modelo (unos 2,5 GB de memoria) puede descargarse tras unos minutos de inactividad y se vuelve a cargar cuando hablas.</td></tr>
</table>

## Instalación

1. Descarga `Scrivo.dmg` desde [Releases](https://github.com/As-ra-i/scrivo/releases/latest) y arrastra Scrivo a Aplicaciones.
2. Ábrelo. Una breve configuración pide permiso de micrófono y de Accesibilidad y descarga el modelo de voz (unos 2,3 GB, una sola vez).
3. Mantén ⌥ derecha y habla.

**Requisitos:** un Mac con Apple Silicon (M1 o posterior) y macOS 26 o posterior, con 8 GB de memoria unificada o más. Scrivo usa unos 4 GB mientras transcribe y unos 2,3 GB de disco para el modelo de voz.

Scrivo solo se conecta a internet para descargar ese modelo (Hugging Face) y para buscar actualizaciones una vez al día en GitHub, algo que puedes desactivar en Ajustes → Acerca de.

## Atajos

| Acción | Por defecto |
|---|---|
| Grabar mientras se mantiene pulsada | mantén `⌥ derecha` |
| Grabación con las manos libres | pulsa dos veces `⌥ derecha`, pulsa de nuevo para terminar |
| Volver a pegar el último dictado | pulsa una vez `⌥ derecha` |
| Cancelar la grabación | `Esc` |
| Borrar el último dictado (desactivado por defecto) | `⌥ ⇧ Z` |

Todos los atajos se pueden cambiar en Ajustes → General.

<details>
<summary><b>En qué se diferencia de vvrite</b></summary>

Scrivo es un fork de [vvrite](https://github.com/shaircast/vvrite), de shpark (MIT). Además:

- Corrige la transcripción en los Mac con M5 (la versión de vvrite incluía un `mlx.metallib` sin los kernels del M5 y fallaba con `Unable to load kernel`).
- Clic para pegar el texto retenido, deshacer más seguro, protección del portapapeles y descarga del modelo en reposo.
- Ajustes rediseñados con una comprobación de versión en Acerca de, y copia de seguridad de los ajustes en `~/Library/Application Support/Scrivo/settings-backup.json`.
- **Mantener** en ⌥ derecha por defecto.

</details>

<details>
<summary><b>Compilar desde el código fuente</b></summary>

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

- `./scripts/build_local.sh --install` compila una app local sin el actualizador y la instala en `/Applications`. Firma con el primer certificado de firma de código de tu llavero (o con `SIGN_IDENTITY`), de modo que los permisos se conservan entre compilaciones.
- `./scripts/build.sh` es la compilación de lanzamiento (Sparkle, firma, notarización, DMG). Requiere `DEVELOPER_ID`, un perfil de `notarytool` (`NOTARY_PROFILE`) y una clave EdDSA de Sparkle; con `SPARKLE_GENERATE_APPCAST=1` también genera `appcast.xml`.

Tecnologías: PyObjC (AppKit, Quartz), [Qwen3-ASR-1.7B-8bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit) sobre [mlx-audio](https://github.com/Blaizzy/mlx-audio), sounddevice y miniaudio, Sparkle 2, PyInstaller.

</details>

## Licencia

MIT. Consulta [LICENSE](LICENSE). Copyright (c) 2026 shpark (original vvrite) and As-ra-i.
El modelo Qwen3-ASR-1.7B tiene licencia Apache 2.0. Sparkle tiene su propia licencia de estilo MIT.
