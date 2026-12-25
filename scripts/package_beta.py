# /// script
# requires-python = ">=3.11"
# dependencies = ["ds-store==1.3.4", "mac-alias==2.2.4"]
# ///
"""Package a signed private beta. No account access, uploads, or update feed.

Run with 'uv run scripts/package_beta.py stage' before signing and notarizing
the disk image. Use 'finish' after stapling. See docs/beta-dmg.md.
"""

import argparse
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scrivo import BETA_BUILD, BETA_BUNDLE_IDENTIFIER, BETA_NAME, __version__

APP = BETA_NAME + ".app"
ICON = (230, 108)
POSITIONS = {APP: ICON}
BOUNDS = "{{200, 120}, {460, 380}}"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def run(*args):
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        # A codesign diagnostic may contain the developer's identity.
        raise ValueError(f"{args[0]} {args[1]} failed (exit {result.returncode})")
    return result.stderr


def signed_by(path):
    run("codesign", "--verify", "--deep", "--strict", path)
    info = run("codesign", "--display", "--verbose=4", path)
    team = re.search(r"^TeamIdentifier=([A-Z0-9]+)$", info, re.M)
    digest = re.search(r"^CDHash=([a-f0-9]+)$", info, re.M)
    check(team and digest and "Authority=Developer ID Application:" in info,
          f"Expected a Developer ID Application signature on {path.name}")
    return team[1], digest[1]


def check_app(app):
    check(app.is_dir() and not app.is_symlink() and app.name == APP, f"Expected {APP}")
    with (app / "Contents/Info.plist").open("rb") as f:
        info = plistlib.load(f)
    expected = {
        "CFBundleIdentifier": BETA_BUNDLE_IDENTIFIER,
        "CFBundleName": BETA_NAME,
        "CFBundleDisplayName": BETA_NAME,
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": BETA_BUILD,
    }
    for key, value in expected.items():
        check(info.get(key) == value, f"Unexpected {key} for this beta")
    check(not any(k in info for k in ("SUFeedURL", "SUPublicEDKey", "SUEnableAutomaticChecks"))
          and not (app / "Contents/Frameworks/Sparkle.framework").exists(),
          "Private betas must not include the public updater")
    return signed_by(app)


def make_background(folder):
    """Create a sharp 2x Retina light background image telling users to double-click."""
    bg = folder / ".background" / "install.png"
    bg.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "import AppKit; w, h, s = 460, 380, 2; "
        "rep = AppKit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_("
        "None, w*s, h*s, 8, 4, True, False, AppKit.NSCalibratedRGBColorSpace, 0, 0); "
        "rep.setSize_((w, h)); "
        "ctx = AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep); "
        "AppKit.NSGraphicsContext.saveGraphicsState(); AppKit.NSGraphicsContext.setCurrentContext_(ctx); "
        "AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.98, 0.98, 0.99, 1.0).setFill(); "
        "AppKit.NSBezierPath.fillRect_(((0, 0), (w, h))); "
        "st = AppKit.NSMutableParagraphStyle.alloc().init(); st.setAlignment_(AppKit.NSTextAlignmentCenter); "
        "AppKit.NSString.stringWithString_('더블클릭해서 설치하세요').drawInRect_withAttributes_("
        "((20, 126), (w - 40, 28)), {AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_weight_(15, AppKit.NSFontWeightMedium), "
        "AppKit.NSForegroundColorAttributeName: AppKit.NSColor.colorWithCalibratedWhite_alpha_(0.18, 1.0), "
        "AppKit.NSParagraphStyleAttributeName: st}); "
        "AppKit.NSString.stringWithString_('Double-click to install').drawInRect_withAttributes_("
        "((20, 102), (w - 40, 20)), {AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_weight_(12, AppKit.NSFontWeightRegular), "
        "AppKit.NSForegroundColorAttributeName: AppKit.NSColor.colorWithCalibratedWhite_alpha_(0.48, 1.0), "
        "AppKit.NSParagraphStyleAttributeName: st}); "
        "ctx.flushGraphics(); AppKit.NSGraphicsContext.restoreGraphicsState(); "
        f"rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, {{}}).writeToFile_atomically_({str(bg)!r}, True)"
    )
    run(str(ROOT / ".venv" / "bin" / "python"), "-c", script)
    return bg


def layout(folder, positions=POSITIONS):
    from ds_store import DSStore
    from mac_alias import Alias

    bg = make_background(folder)
    with DSStore.open(str(folder / ".DS_Store"), "w+") as db:
        db["."]["vSrn"] = ("long", 1)
        db["."]["icvl"] = ("type", b"icnv")
        db["."]["bwsp"] = {
            "WindowBounds": BOUNDS, "ShowToolbar": False, "ShowSidebar": False,
            "ShowStatusBar": False, "ShowPathbar": False, "ShowTabView": False,
            "ContainerShowSidebar": False, "SidebarWidth": 0, "PreviewPaneVisibility": False,
        }
        db["."]["icvp"] = {
            "viewOptionsVersion": 1, "arrangeBy": "none", "backgroundType": 2,
            "backgroundImageAlias": Alias.for_file(str(bg)).to_bytes(),
            "backgroundColorRed": 0.98, "backgroundColorGreen": 0.98, "backgroundColorBlue": 0.99,
            "scrollPositionX": 0.0, "scrollPositionY": 0.0,
            "gridOffsetX": 0.0, "gridOffsetY": 0.0, "gridSpacing": 100.0,
            "iconSize": 128.0, "textSize": 13.0, "labelOnBottom": True,
            "showIconPreview": True, "showItemInfo": False,
        }
        for name, point in positions.items():
            db[name]["Iloc"] = point


def make_disk(app, image, volume=BETA_NAME):
    check(not os.path.lexists(image), f"Already exists: {image}")
    image.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="scrivo-stage-") as tmp:
        folder = Path(tmp) / "src"
        folder.mkdir()
        run("ditto", app, folder / app.name)
        rw = Path(tmp) / "rw.dmg"
        mount = Path(tmp) / "mnt"
        # Build a temporary writable HFS+ image so mac_alias records a real
        # 32-bit HFS+ CNID and the final volume name instead of an APFS temp path.
        run("hdiutil", "create", "-volname", volume, "-srcfolder", folder,
            "-fs", "HFS+", "-format", "UDRW", rw)
        run("hdiutil", "attach", "-readwrite", "-nobrowse", "-noautoopen",
            "-mountpoint", mount, rw)
        try:
            layout(mount, {app.name: ICON})
        finally:
            run("hdiutil", "detach", mount)
        run("hdiutil", "convert", rw, "-format", "UDZO", "-o", image)


def check_window(folder):
    from ds_store import DSStore

    visible = {p.name for p in folder.iterdir() if not p.name.startswith(".")}
    check(visible == POSITIONS.keys(), "Unexpected disk contents")
    with DSStore.open(str(folder / ".DS_Store"), "r") as db:
        check(db["."]["icvl"] == (b"type", b"icnv") and
              db["."]["bwsp"]["WindowBounds"] == BOUNDS and
              db["."]["icvp"]["iconSize"] == 128.0 and
              db["."]["icvp"]["arrangeBy"] == "none" and
              all(db[name]["Iloc"] == xy for name, xy in POSITIONS.items()),
              "Missing Finder icon layout")


def verify_disk(image, expected):
    run("hdiutil", "verify", image)
    with TemporaryDirectory(prefix="scrivo-check-") as tmp:
        mount = Path(tmp) / "mounted"
        run("hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen",
            "-mountpoint", mount, image)
        try:
            check_window(mount)
            check(check_app(mount / APP) == expected, "Disk and original app differ")
        finally:
            run("hdiutil", "detach", mount)


def finish(image, output, expected):
    check(not os.path.lexists(output), f"Already exists: {output}")
    check(image.is_file() and not image.is_symlink(), "Missing staged disk image")
    # Check the exact bytes that will be delivered and never replace an older build.
    with TemporaryDirectory(dir=output.parent) as tmp:
        copy = Path(tmp) / output.name
        run("ditto", image, copy)
        check(signed_by(copy)[0] == expected[0], "Disk and app signing teams differ")
        run("xcrun", "stapler", "validate", copy)
        run("spctl", "--assess", "--type", "open", "--context", "context:primary-signature", copy)
        verify_disk(copy, expected)
        os.link(copy, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["stage", "finish", "disk"])
    parser.add_argument("paths", nargs="*", type=Path, help="disk: the signed app and the image")
    args = parser.parse_args()
    action = args.action
    if action == "disk":  # The release image. build.sh signs and notarizes it.
        app, image = (p.resolve() for p in args.paths)
        make_disk(app, image, volume=app.stem)
        return
    check(re.fullmatch(r"[1-9][0-9]*", BETA_BUILD), "Expected a numeric beta build")
    channel = f"beta-{BETA_BUILD}"
    name = f"Scrivo-Beta-{BETA_BUILD}.dmg"
    app = ROOT / "dist" / channel / APP
    image = ROOT / "build" / channel / name
    output = ROOT / "dist" / name
    expected = check_app(app)
    if action == "stage":
        make_disk(app, image)
        verify_disk(image, expected)
        print(f"Staged for signing and notarization: {image}")
    else:
        finish(image, output, expected)
        print(f"Verified private disk image: {output}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, plistlib.InvalidFileException) as exc:
        raise SystemExit(f"Packaging stopped: {exc}") from None
