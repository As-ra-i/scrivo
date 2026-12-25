"""macOS dictation consent. Only explicit actions can open a system prompt."""

from dataclasses import dataclass
from enum import Enum, IntEnum, auto
from functools import lru_cache
import subprocess

import ApplicationServices as AX
import AVFoundation as AV
import objc
from AppKit import NSWorkspace
from Foundation import NSBundle, NSOperationQueue, NSProcessInfo, NSURL

from scrivo import APP_BUNDLE_IDENTIFIER
from scrivo.locales import t


class Pane(Enum):
    ACCESSIBILITY = "accessibility"    # through macOS 26
    DEVICE_CONTROL = "device_control"  # macOS 27.0 through 27.2
    OVERRIDE = "override"              # macOS 27.3 and later


def control_pane():
    os_info = NSProcessInfo.processInfo()
    if os_info.isOperatingSystemAtLeastVersion_((27, 3, 0)):
        return Pane.OVERRIDE
    if os_info.isOperatingSystemAtLeastVersion_((27, 0, 0)):
        return Pane.DEVICE_CONTROL
    return Pane.ACCESSIBILITY


def label(key, **values):
    return t("onboarding.permissions." + key, **values)


class Control(Enum):
    MISSING = auto()
    SELECTED = auto()  # added with "Choose Apps": no global shortcut
    ALLOWED = auto()


class Mic(IntEnum):
    NEW = AV.AVAuthorizationStatusNotDetermined
    RESTRICTED = AV.AVAuthorizationStatusRestricted
    DENIED = AV.AVAuthorizationStatusDenied
    ALLOWED = AV.AVAuthorizationStatusAuthorized


@dataclass(frozen=True)
class Access:
    control: Control
    mic: Mic

    @property
    def ready(self):
        # "Choose Apps" cannot hear the recording shortcut, so it isn't enough.
        return self.control == Control.ALLOWED and self.mic == Mic.ALLOWED


@lru_cache(maxsize=1)
def _target_keys():
    """Resolve public 27.3 SDK symbols missing in older PyObjC metadata.

    Cache the symbol addresses, never the user's grants. Older macOS versions
    have neither symbol. No 'all apps' prompt is issued.
    """
    if control_pane() != Pane.OVERRIDE:
        return None
    names = ("kAXTrustedCheckOptionTargetBundleIdentifier", "kAXTrustedCheckTargetAllApplications")
    if all(hasattr(AX, name) for name in names):
        return tuple(getattr(AX, name) for name in names)
    symbols = {}
    try:
        bundle = NSBundle.bundleWithPath_(
            "/System/Library/Frameworks/ApplicationServices.framework")
        if bundle is not None:
            objc.loadBundleVariables(bundle, symbols, [(name, b"@") for name in names])
        return tuple(symbols[name] for name in names)
    except (KeyError, AttributeError, ValueError, objc.error):
        return None


def can_control(bundle_id):
    """A passive last check before posting a keystroke to another app."""
    keys = _target_keys()
    if keys is None:
        # Older systems have no per-app authorization. Keep existing AX
        # focus and selection checks for them.
        return control_pane() != Pane.OVERRIDE
    key, all_apps = keys
    return bool(AX.AXIsProcessTrustedWithOptions({
        key: bundle_id or all_apps,
        AX.kAXTrustedCheckOptionPrompt: False,
    }))


def microphone():
    return Mic(AV.AVCaptureDevice.authorizationStatusForMediaType_(AV.AVMediaTypeAudio))


def read():
    control = Control.MISSING
    if AX.AXIsProcessTrusted():
        # In 27.3 the unscoped check can also mean "selected apps only".
        control = Control.ALLOWED if can_control(None) else Control.SELECTED
    return Access(control, microphone())


def _open_privacy(anchor):
    # The historical Privacy_Accessibility anchor opens System & App
    # Protection Override on 27.3, not the designated assistive apps list.
    workspace = NSWorkspace.sharedWorkspace()
    for prefix in ("com.apple.preference.security", "com.apple.settings.PrivacySecurity.extension"):
        url = NSURL.URLWithString_(f"x-apple.systempreferences:{prefix}?Privacy_{anchor}")
        if url is not None and workspace.openURL_(url):
            return True
    return False


# Every list that can hold this app's control consent. Never the microphone.
_CONTROL_SERVICES = tuple(name + kind for name in ("Accessibility", "PostEvent", "ListenEvent")
                          for kind in ("", "PerTarget"))


def forget_stale_control():
    """Drop an entry left by a copy signed differently.

    macOS keeps listing it but never applies it to this app, and adding the app
    again doesn't replace it. Only call this while control is missing, when no
    entry of ours is doing anything.
    """
    bundle = NSBundle.mainBundle()
    if bundle is None or str(bundle.bundleIdentifier() or "") != APP_BUNDLE_IDENTIFIER:
        return  # a source run must not reset the installed app's consent
    for service in _CONTROL_SERVICES:
        try:
            subprocess.run(["/usr/bin/tccutil", "reset", service, APP_BUNDLE_IDENTIFIER],
                           capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return


def open_control():
    if not AX.AXIsProcessTrusted():
        # Asking is what puts this app on the list: with a switch through
        # 27.2, under Recently Requested from 27.3. Without it the pane opens
        # with nothing to turn on. 27.3 may show no prompt of its own.
        forget_stale_control()
        AX.AXIsProcessTrustedWithOptions({AX.kAXTrustedCheckOptionPrompt: True})
    return _open_privacy("Accessibility")


def open_microphone(state, refresh):
    if state == Mic.NEW:
        def answered(_granted):
            NSOperationQueue.mainQueue().addOperationWithBlock_(refresh)
        AV.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
            AV.AVMediaTypeAudio, answered)
        return True
    if state == Mic.DENIED:
        return _open_privacy("Microphone")
    refresh()
    return True


def reveal_bundle(path):
    if path and path.endswith(".app"):
        NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_(
            [NSURL.fileURLWithPath_(path)])


def open_sound_input():
    workspace = NSWorkspace.sharedWorkspace()
    for anchor in ("com.apple.Sound-Settings.extension?input",
                   "com.apple.preference.sound?input"):
        url = NSURL.URLWithString_("x-apple.systempreferences:" + anchor)
        if url is not None and workspace.openURL_(url):
            return True
    return False
