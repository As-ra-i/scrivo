<p align="center">
  <img src="assets/icon.png" width="128" height="128" alt="Scrivo icon">
</p>

<h1 align="center">Scrivo</h1>

<p align="center">
  Una app de la barra de menús de macOS que convierte tu voz en texto y lo pega donde estás escribiendo. Todo se ejecuta en tu Mac.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-macOS_26+_(Apple_Silicon)-blue" alt="macOS 26+">
  <img src="https://img.shields.io/badge/model-Qwen3--ASR--1.7B--8bit-green" alt="Model">
  <img src="https://img.shields.io/badge/runtime-MLX-orange" alt="MLX">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.ko.md">한국어</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-Hans.md">简体中文</a> · <a href="README.zh-Hant.md">繁體中文</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a>
</p>

---

Scrivo es un fork de [vvrite](https://github.com/shaircast/vvrite), de shpark, publicado bajo la licencia MIT. Conserva el núcleo de vvrite (Qwen3-ASR en el dispositivo mediante MLX) y añade lo siguiente:

- **Corrección para los Mac con M5.** La versión de vvrite sustituía `mlx.metallib` por una versión anterior sin los kernels del acelerador neuronal del M5, por lo que la transcripción fallaba con `Unable to load kernel`. Scrivo incluye la biblioteca correcta.
- **Clic para pegar.** Si el texto no se puede pegar de forma segura (el foco se movió, no hay campo de texto), Scrivo lo retiene y lo inserta cuando haces clic en un campo de la misma ventana.
- **Deshacer más seguro el último dictado.** El atajo de deshacer elimina el texto pegado solo si sigue justo antes del cursor en el mismo campo. De lo contrario, no se borra nada.
- **Portapapeles intacto.** Tu portapapeles se restaura después de pegar, salvo que hayas copiado algo nuevo mientras tanto.
- **Memoria libre en reposo.** El modelo (unos 2 GB de memoria) puede descargarse tras unos minutos de inactividad y se vuelve a cargar cuando empiezas a hablar.
- **Ajustes rediseñados**, con un panel Acerca de que compara la versión instalada con la última versión publicada.
- **Ajustes que no se pierden.** Las preferencias se duplican en `~/Library/Application Support/Scrivo/settings-backup.json` y se restauran si se pierde el archivo de preferencias.

## Cómo funciona

1. Pulsa el atajo (por defecto `Option + Space`).
2. Habla. Aparece una pequeña tarjeta de grabación.
3. Pulsa el atajo de nuevo para detener la grabación.
4. La voz se transcribe en tu Mac y se pega en el campo de texto activo.

¿Prefieres mantener una tecla pulsada? Cambia a **Mantener** en Ajustes y mantén pulsada una tecla, incluso una sola tecla modificadora como `⌘` derecha, mientras hablas. Púlsala dos veces rápidamente para seguir grabando con las manos libres hasta que la pulses de nuevo.

## Privacidad

El audio y el texto nunca salen de tu Mac. Scrivo solo se conecta a internet para descargar el modelo de voz desde Hugging Face en el primer arranque y para buscar actualizaciones en GitHub (una vez al día, se puede desactivar en Ajustes → Acerca de).

## Requisitos

- Mac con Apple Silicon y macOS 26 o posterior
- Unos 2,3 GB de espacio en disco para el modelo de voz
- Permiso de micrófono y permiso de Accesibilidad (para el atajo global y para pegar)

## Instalación

Descarga el último `Scrivo.dmg` desde [Releases](https://github.com/As-ra-i/scrivo/releases) y arrastra Scrivo a Aplicaciones. En el primer arranque, una breve configuración te guía por los permisos, el atajo y la descarga del modelo.

### Ejecutar desde el código fuente

```bash
git clone https://github.com/As-ra-i/scrivo.git
cd scrivo
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scrivo
```

### Compilar la app

- `./scripts/build_local.sh --install` compila una copia local sin el actualizador y la instala en `/Applications` (la copia anterior se conserva como `Scrivo-previous.app`). Firma con el primer certificado de firma de código de tu llavero (o con `SIGN_IDENTITY`), de modo que macOS mantiene los permisos concedidos entre compilaciones.
- `./scripts/build.sh` es la compilación de lanzamiento: incrusta Sparkle, firma, notariza, grapa y crea el DMG. Requiere un certificado Developer ID Application (`DEVELOPER_ID`), un perfil de `notarytool` (`NOTARY_PROFILE`) y una clave EdDSA de Sparkle (`./scripts/prepare_sparkle.sh`, y después `vendor/Sparkle/bin/generate_keys --account scrivo-as-ra-i`). Con `SPARKLE_GENERATE_APPCAST=1` también genera `appcast.xml` para la versión de GitHub.

## Uso

| Acción | Atajo |
|---|---|
| Iniciar / detener la grabación (modo Iniciar y detener) | `Option + Space` (configurable) |
| Mantener para hablar (modo Mantener) | mantén `Right ⌘` (configurable) |
| Seguir grabando con las manos libres (modo Mantener) | pulsa dos veces, pulsa de nuevo para terminar |
| Cancelar la grabación | `Escape` |
| Deshacer el último dictado (desactivado por defecto) | `Option + Shift + Z` (configurable) |
| Ajustes | icono de la barra de menús → Ajustes |

## Idiomas

Scrivo usa [`mlx-community/Qwen3-ASR-1.7B-8bit`](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit), una conversión a MLX de [`Qwen/Qwen3-ASR-1.7B`](https://huggingface.co/Qwen/Qwen3-ASR-1.7B). Según la ficha del modelo de Qwen, reconoce 30 idiomas y 22 dialectos del chino, entre ellos coreano, inglés, japonés, chino, cantonés, francés, alemán y español. El idioma de reconocimiento es automático por defecto. La propia app está traducida a 14 idiomas.

## Tecnologías

| Componente | Tecnología |
|---|---|
| Interfaz | PyObjC (AppKit, Quartz) |
| Modelo de voz | Qwen3-ASR-1.7B-8bit |
| Inferencia | mlx-audio en la GPU de Apple Silicon |
| Audio | sounddevice, miniaudio |
| Actualizaciones | Sparkle 2 |
| Empaquetado | PyInstaller |

## Licencia

MIT. Consulta [LICENSE](LICENSE). Copyright (c) 2026 shpark (original vvrite) and As-ra-i.

El modelo de voz Qwen3-ASR-1.7B tiene licencia Apache 2.0. Sparkle tiene su propia licencia de estilo MIT.
