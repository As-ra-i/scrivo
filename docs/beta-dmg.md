# Private beta disk images

Starting with Beta 4, give testers a single `Scrivo-Beta-N.dmg`. Existing ZIP installations can stay in place until the next update. The stable release still uses `scripts/build.sh`, its own bundle identifier and the public Sparkle feed.

## Prepare the image

Set the next numeric `BETA_BUILD` in `scrivo/__init__.py` for a new build. From the repository root, use the project's Python 3.11 environment and the same shell for the following steps.

```bash
N="$(.venv/bin/python -c 'from scrivo import BETA_BUILD; print(BETA_BUILD)')"
IMAGE="build/beta-${N}/Scrivo-Beta-${N}.dmg"
SCRIVO_BETA=1 SPARKLE_ENABLED=0 .venv/bin/python -m PyInstaller \
    --distpath "dist/beta-${N}" --workpath "build/beta-${N}" scrivo.spec
```

Sign the nested code and then `dist/beta-N/Scrivo Beta.app` with the release team's Developer ID Application identity, hardened runtime and timestamp. Once the signed app is ready, prepare the disk image.

```bash
uv run --python .venv/bin/python scripts/package_beta.py stage
```

The packaging tool checks the beta identity, version and absence of Sparkle. It stages only the signed app and Finder settings so testers install by double-clicking. It mounts the resulting disk read-only, checks the layout and compares the enclosed signature to the source app. The Finder dependencies run in a separate uv environment.

## Sign and notarize

Use the approved release identity and keychain profile for this build. Keep credentials out of the repository. [Sign and notarize the outer disk image](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution). There is no ZIP to give testers.

```bash
codesign --timestamp --sign "${DEVELOPER_ID:?}" --identifier io.github.as-ra-i.scrivo.beta.dmg "$IMAGE"
xcrun notarytool submit "$IMAGE" --keychain-profile "${NOTARY_PROFILE:?}" --wait
```

Once Apple reports `Accepted`, staple the ticket and run the final checks.

```bash
xcrun stapler staple "$IMAGE"
uv run --python .venv/bin/python scripts/package_beta.py finish
```

The last command checks both signatures, the signing team, the stapled ticket, Gatekeeper and the mounted contents. It creates `dist/Scrivo-Beta-N.dmg` only after verification. It never replaces an existing image, publishes a release, sends a file or generates an appcast.

## Check the installation

Open the finished disk image in Finder. Confirm that only Scrivo Beta is centered in the window (no Applications shortcut). Double-click Scrivo Beta, click **Install and Open**, and confirm it replaces any running beta, launches the installed copy, and ejects the disk. The original Scrivo can stay installed. For a shortcut test, quit any other app using the same shortcut.
