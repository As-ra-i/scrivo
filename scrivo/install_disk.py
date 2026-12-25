"""The disk Scrivo is installed from.

Opened there, Scrivo installs itself, starts the installed copy and that copy
ejects the disk. Dragging it to Applications still works, but nothing can run
at that moment: macOS only copies the file.
"""

import os
import plistlib
import re
import shutil
import subprocess
import tempfile
import threading
import time

from AppKit import NSAlert, NSAlertFirstButtonReturn, NSApp, NSRunningApplication, NSWorkspace
from Foundation import NSBundle, NSLog, NSURL, NSUserDefaults

from scrivo import APP_BUNDLE_IDENTIFIER, APP_NAME
from scrivo.locales import t
from scrivo.widgets import packaged_app_bundle_path

_KEY = "installed_build"


def outside_applications(path):
    """Opened from the disk itself, or from the hidden copy macOS runs then."""
    return bool(path) and (path.startswith("/Volumes/") or "/AppTranslocation/" in path)


def _run(*args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, timeout=120, check=True).stdout


def mounted(run=_run):
    """Mount points of this app's own .dmg. Reads no file on any disk."""
    ours = re.compile(rf"/Volumes/{re.escape(APP_NAME)}(?: \d+)?")
    images = plistlib.loads(run("/usr/bin/hdiutil", "info", "-plist")).get("images", [])
    return [entity["mount-point"]
            for image in images
            if str(image.get("image-path", "")).lower().endswith(".dmg")
            and not image.get("writeable", True)
            for entity in image.get("system-entities", [])
            if ours.fullmatch(entity.get("mount-point", ""))]


def _alert(title, text, yes):
    alert = NSAlert.alloc().init()
    alert.setMessageText_(t(title, app=APP_NAME))
    alert.setInformativeText_(t(text, app=APP_NAME))
    alert.addButtonWithTitle_(t(yes))
    alert.addButtonWithTitle_(t("install.quit"))
    NSApp.activateIgnoringOtherApps_(True)
    return alert.runModal() == NSAlertFirstButtonReturn


def applications(name, system="/Applications", home="~/Applications"):
    """Where this account may install. Never a second copy beside a locked one."""
    if os.access(system, os.W_OK):
        return system
    if os.path.lexists(os.path.join(system, name)):
        raise PermissionError(system)
    home = os.path.expanduser(home)
    os.makedirs(home, exist_ok=True)
    return home


def _quit_others():
    """Ask a running copy to quit, then force-quit if it stalls."""
    others = [app for app in
              NSRunningApplication.runningApplicationsWithBundleIdentifier_(APP_BUNDLE_IDENTIFIER)
              if app.processIdentifier() != os.getpid()]
    pids = [app.processIdentifier() for app in others]
    for app in others:
        app.terminate()
    deadline = time.monotonic() + 4
    while any(map(_alive, pids)) and time.monotonic() < deadline:
        time.sleep(0.1)
    if any(map(_alive, pids)):
        for app in others:
            if _alive(app.processIdentifier()):
                app.forceTerminate()
        deadline = time.monotonic() + 4
        while any(map(_alive, pids)):
            if time.monotonic() > deadline:
                raise TimeoutError
            time.sleep(0.1)


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def install(source, folder, run=_run, quit_others=_quit_others):
    """Copy, check, then swap. The old version stays unless the new one is whole."""
    target = os.path.join(folder, os.path.basename(source))
    if os.path.islink(target):
        raise OSError("not a plain app")
    work = tempfile.mkdtemp(prefix=".scrivo-install-", dir=folder)
    try:
        new, old = os.path.join(work, "new.app"), os.path.join(work, "old.app")
        run("/usr/bin/ditto", source, new)
        run("/usr/bin/codesign", "--verify", "--deep", "--strict", new)
        # macOS has already checked this app to open it. Left on the copy, the
        # mark would make it run from a hidden place again.
        run("/usr/bin/xattr", "-dr", "com.apple.quarantine", new)
        quit_others()
        had = os.path.lexists(target)
        if had:
            os.rename(target, old)
        try:
            os.rename(new, target)
        except OSError:
            if had:
                os.rename(old, target)
            raise
        return target
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _open_after_exit(target):
    """Only one Scrivo runs at a time, so the new copy waits for this one."""
    subprocess.Popen(
        ["/bin/sh", "-c", 'n=0; while kill -0 "$1" 2>/dev/null && [ $n -lt 100 ]; '
         'do sleep 0.1; n=$((n+1)); done; exec /usr/bin/open "$2"', "sh", str(os.getpid()), target],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)


def offer():
    """Shown instead of starting, when the app was opened from the disk."""
    if not _alert("install.ask", "install.ask_text", "install.go"):
        return
    source = packaged_app_bundle_path()
    try:
        target = install(source, applications(os.path.basename(source)))
    except Exception as e:
        NSLog(f"Scrivo: could not install itself ({type(e).__name__})")
        _show_disk()
        return
    # Even the same version again came from a disk that should go.
    NSUserDefaults.standardUserDefaults().removeObjectForKey_(_KEY)
    NSUserDefaults.standardUserDefaults().synchronize()
    _open_after_exit(target)


def _show_disk():
    if _alert("install.title", "install.text", "install.show"):
        try:
            folder = next(iter(mounted()), "/Applications")
        except Exception:
            folder = "/Applications"
        NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(folder))


def _eject(run=_run, sleep=time.sleep):
    """The installer or Finder may hold the disk a moment longer: try again."""
    for wait in (0, 1, 2, 4):
        sleep(wait)
        try:
            points = mounted(run)
        except Exception as e:  # a tool changed: the disk just stays
            NSLog(f"Scrivo: install disk not found ({type(e).__name__})")
            return
        for point in points:
            try:
                run("/usr/sbin/diskutil", "eject", point)
            except (OSError, subprocess.SubprocessError):
                pass  # one busy disk must not keep the others
        if not points:
            return


def eject_after_install(defaults=None, start=None):
    """Once per installed version, so a newer disk opened later is left alone."""
    path = packaged_app_bundle_path()
    if not path or not path.startswith(("/Applications/", os.path.expanduser("~/Applications/"))):
        return
    defaults = NSUserDefaults.standardUserDefaults() if defaults is None else defaults
    build = str(NSBundle.mainBundle().objectForInfoDictionaryKey_("CFBundleVersion") or "")
    if defaults.stringForKey_(_KEY) == build:
        return
    defaults.setObject_forKey_(build, _KEY)
    (start or (lambda: threading.Thread(target=_eject, daemon=True).start()))()
