#!/usr/bin/env bash
# Local, unsigned-by-Apple build for personal use.
#
# Differences from scripts/build.sh:
#   * no Sparkle, no notarization, no Developer ID;
#   * signs with a local certificate (Apple Development is enough) so that the
#     designated requirement is certificate-anchored and TCC grants
#     (Accessibility, Microphone) survive rebuilds;
#   * keeps the metallib that matches the installed mlx-metal wheel (see the
#     MLX_COMPAT_METALLIB note in build.sh for why the swap breaks M5 Macs).
#
# Usage:
#   PYTHON=/path/to/py311/bin/python ./scripts/build_local.sh [--install]
#   SIGN_IDENTITY="Apple Development: you@example.com (TEAMID)"  # optional
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

# Prefer the project venv (uv venv -p 3.11 .venv && uv pip install -r requirements.txt).
if [[ -z "${PYTHON:-}" && -x "$ROOT_DIR/.venv/bin/python" ]]; then
    PYTHON="$ROOT_DIR/.venv/bin/python"
fi
PYTHON="${PYTHON:-python}"
BUNDLE="dist/Scrivo.app"
ENTITLEMENTS="entitlements.plist"
INSTALL_DIR="${INSTALL_DIR:-/Applications}"

if [[ -z "${SIGN_IDENTITY:-}" ]]; then
    SIGN_IDENTITY="$(security find-identity -p codesigning -v \
        | grep -oE '"(Apple Development|Developer ID Application)[^"]*"' | head -1 | tr -d '"')"
fi
if [[ -z "$SIGN_IDENTITY" ]]; then
    echo "No code-signing identity found in the keychain. Set SIGN_IDENTITY." >&2
    exit 1
fi

echo "▸ Python: $($PYTHON --version 2>&1) ($PYTHON)"
"$PYTHON" - <<'PY'
import sys
if sys.version_info[:2] != (3, 11):
    raise SystemExit(f"Builds require Python 3.11; got {sys.version.split()[0]}")
import mlx.core, mlx_audio, PyInstaller  # noqa: F401
PY

echo "▸ Building with PyInstaller (Sparkle disabled)..."
rm -rf build "$BUNDLE"
SPARKLE_ENABLED=0 "$PYTHON" -m PyInstaller scrivo.spec --noconfirm
echo "  ✓ Build complete"

echo "▸ Signing with: $SIGN_IDENTITY"
find "$BUNDLE" -type f \( -name "*.so" -o -name "*.dylib" \) -print0 | while IFS= read -r -d '' lib; do
    codesign --force --options runtime --entitlements "$ENTITLEMENTS" --sign "$SIGN_IDENTITY" "$lib"
done
codesign --force --options runtime --entitlements "$ENTITLEMENTS" --sign "$SIGN_IDENTITY" \
    "$BUNDLE/Contents/MacOS/Scrivo"
codesign --force --options runtime --entitlements "$ENTITLEMENTS" --sign "$SIGN_IDENTITY" "$BUNDLE"
codesign --verify --deep --strict "$BUNDLE"
echo "  ✓ Signed and verified"

if [[ "${1:-}" == "--install" ]]; then
    TARGET="$INSTALL_DIR/Scrivo.app"
    if pgrep -x Scrivo >/dev/null; then
        echo "▸ Quitting running Scrivo..."
        pkill -x Scrivo || true
        sleep 1
    fi
    if [[ -d "$TARGET" ]]; then
        BACKUP="${TARGET%.app}-previous.app"
        rm -rf "$BACKUP"
        mv "$TARGET" "$BACKUP"
        echo "  previous app kept at $BACKUP"
    fi
    ditto "$BUNDLE" "$TARGET"
    xattr -dr com.apple.quarantine "$TARGET" 2>/dev/null || true
    echo "  ✓ Installed to $TARGET"
    open -a "$TARGET"
fi

echo "✓ Done: $BUNDLE"
