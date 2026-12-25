"""PyInstaller spec for Scrivo macOS app."""
import os
import plistlib
import sys
from pathlib import Path

ROOT_DIR = os.path.abspath(os.getcwd())
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from PyInstaller.utils.hooks import collect_submodules
import mlx
import soundfile
from scrivo import BETA_BUILD, BETA_BUNDLE_IDENTIFIER, BETA_NAME, STABLE_BUNDLE_IDENTIFIER, __version__
from scrivo.locales import SUPPORTED_LANGUAGES, set_locale, t

beta = os.environ.get("SCRIVO_BETA", "0") == "1"
app_name = BETA_NAME if beta else "Scrivo"
app_identifier = BETA_BUNDLE_IDENTIFIER if beta else STABLE_BUNDLE_IDENTIFIER

block_cipher = None

SPARKLE_APPCAST_URL = os.environ.get(
    "SPARKLE_APPCAST_URL",
    "https://github.com/As-ra-i/scrivo/releases/latest/download/appcast.xml",
)
SPARKLE_PUBLIC_ED_KEY = os.environ.get("SPARKLE_PUBLIC_ED_KEY", "").strip()

info_plist = {
    "CFBundleName": app_name,
    "CFBundleDisplayName": app_name,
    "CFBundleShortVersionString": __version__,  # sourced from scrivo/__init__.__version__
    "CFBundleVersion": BETA_BUILD if beta else "13",
    "LSUIElement": True,
    # The bundled MLX libraries are built for macOS 26 (minos 26.0).
    "LSMinimumSystemVersion": "26.0",
    "NSMicrophoneUsageDescription": (
        f"{app_name} transcribes your voice on this Mac. The microphone test only checks the sound level."
    ),
    "NSHighResolutionCapable": True,
    "NSSupportsAutomaticTermination": False,
    "NSSupportsSuddenTermination": False,
}

# Sparkle keys only make sense when the framework is embedded (scripts/build.sh).
# Local builds (scripts/build_local.sh) set SPARKLE_ENABLED=0 and get no updater.
if not beta and os.environ.get("SPARKLE_ENABLED", "1") != "0":
    info_plist.update({
        "SUFeedURL": SPARKLE_APPCAST_URL,
        "SUEnableAutomaticChecks": True,
        "SUScheduledCheckInterval": 86400,
    })
    if SPARKLE_PUBLIC_ED_KEY:
        info_plist["SUPublicEDKey"] = SPARKLE_PUBLIC_ED_KEY

# macOS reads its microphone prompt from the localized bundle, independently
# of the app's own language picker. Generate both channels from the same text.
privacy_strings = []
for code, _ in SUPPORTED_LANGUAGES:
    set_locale(code)
    translation = t("onboarding.permissions.mic_usage").replace("Scrivo", app_name)
    folder = Path(workpath, "privacy", code + ".lproj")
    folder.mkdir(parents=True, exist_ok=True)
    resource = folder / "InfoPlist.strings"
    resource.write_bytes(plistlib.dumps(
        {"NSMicrophoneUsageDescription": translation}, fmt=plistlib.FMT_BINARY))
    privacy_strings.append((str(resource), folder.name))
set_locale("en")

soundfile_data_dir = Path(soundfile.__file__).resolve().parent / "_soundfile_data"
mlx_package_dir = Path(next(iter(mlx.__path__))).resolve()
mlx_lib_dir = mlx_package_dir / "lib"

# PyObjC bridge modules need all submodules collected
pyobjc_hiddenimports = (
    collect_submodules("objc")
    + collect_submodules("AppKit")
    + collect_submodules("Foundation")
    + collect_submodules("Quartz")
    + collect_submodules("ApplicationServices")
    + collect_submodules("AVFoundation")
    + collect_submodules("CoreAudio")
    + collect_submodules("ServiceManagement")
    + collect_submodules("Security")
)

a = Analysis(
    ["scrivo/main.py"],
    pathex=[],
    binaries=[],
    datas=[
        *privacy_strings,
        # soundfile needs libsndfile
        (str(soundfile_data_dir), "_soundfile_data"),
        # MLX Metal shaders and native libs
        (str(mlx_lib_dir), os.path.join("mlx", "lib")),
    ],
    hiddenimports=pyobjc_hiddenimports + [
        # Locale modules (dynamically imported by scrivo.locales)
        *collect_submodules("scrivo.locales"),
        # MLX (namespace package — must be explicit)
        "mlx",
        "mlx._reprlib_fix",
        "mlx.core",
        "mlx.nn",
        "mlx.optimizers",
        "mlx.utils",
        # MLX ecosystem
        "mlx_lm",
        "mlx_audio",
        "mlx_audio.stt",
        "mlx_audio.stt.models.qwen3_asr",
        # WAV decode + 16k mono resample backend, lazy-imported by mlx_audio
        # at transcribe time (replaces the bundled ffmpeg normalization step)
        "mlx_audio.audio_io",
        "miniaudio",
        # Transformers
        "transformers",
        "transformers.models.qwen2.tokenization_qwen2",
        "transformers.models.whisper.feature_extraction_whisper",
        "tokenizers",
        # Audio
        "sounddevice",
        "soundfile",
        # Other
        "huggingface_hub",
        "safetensors",
        "numpy",
    ],
    hookspath=[os.path.join(ROOT_DIR, "pyinstaller_hooks")],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "pytest",
        # Heavy packages not needed (we use mlx, not torch)
        "torch",
        "torchaudio",
        "torchvision",
        "accelerate",
        "bitsandbytes",
        "datasets",
        "fastapi",
        "librosa",
        "llvmlite",
        "mistral_common",
        "mlx_audio.lid",
        "mlx_audio.server",
        "mlx_audio.sts",
        "mlx_audio.tts",
        "mlx_audio.vad",
        "mlx_audio.stt.models.glmasr",
        "mlx_audio.stt.models.lasr_ctc",
        "mlx_audio.stt.models.parakeet",
        "mlx_audio.stt.models.vibevoice_asr",
        "mlx_audio.stt.models.voxtral",
        "mlx_audio.stt.models.voxtral_realtime",
        "mlx_audio.stt.models.wav2vec",
        "mlx_audio.stt.models.whisper",
        "numba",
        "openai",
        "pyloudnorm",
        "sentencepiece",
        "sklearn",
        "scipy",
        "soxr",
        "tiktoken",
        "timm",
        "uvicorn",
        "pyarrow",
        "cv2",
        "opencv-python",
        "onnxruntime",
        "PIL",
        "matplotlib",
        "pandas",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=app_name,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    target_arch="arm64",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=app_name,
)

app = BUNDLE(
    coll,
    name=app_name + ".app",
    icon="assets/scrivo.icns",
    bundle_identifier=app_identifier,
    info_plist=info_plist,
)
