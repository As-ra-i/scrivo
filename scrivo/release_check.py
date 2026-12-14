"""Look up the newest published version so Settings can compare it with ours.

Sparkle owns installing updates. This module only reads the same appcast to
show "current vs latest" side by side. Any failure (offline, missing feed,
malformed XML) is reported as "unknown", never as "up to date".
"""

from __future__ import annotations

import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from scrivo import __version__
from scrivo.updater import DEFAULT_APPCAST_URL

SPARKLE_NS = "http://www.andymatuschak.org/xml-namespaces/sparkle"
TIMEOUT_SECONDS = 10.0

STATUS_CURRENT = "current"
STATUS_NEWER = "newer"
STATUS_UNKNOWN = "unknown"


@dataclass(frozen=True)
class CheckResult:
    status: str
    latest: str | None
    checked_at: float


def parse_version(text: str | None) -> tuple[int, ...] | None:
    """"1.2.0" -> (1, 2, 0). Trailing non-numeric parts ("1.2.0b1") are ignored."""
    if not text:
        return None
    match = re.match(r"\s*v?(\d+(?:\.\d+)*)", str(text))
    if not match:
        return None
    parts = [int(p) for p in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def latest_from_appcast(xml_bytes: bytes) -> str | None:
    """Return the highest marketing version listed in a Sparkle appcast."""
    root = ET.fromstring(xml_bytes)
    short_tag = f"{{{SPARKLE_NS}}}shortVersionString"
    version_tag = f"{{{SPARKLE_NS}}}version"
    best_text, best_key = None, None
    for item in root.iter("item"):
        candidates = [item.findtext(short_tag)]
        enclosure = item.find("enclosure")
        if enclosure is not None:
            candidates.append(enclosure.get(short_tag))
        candidates.append(item.findtext(version_tag))
        if enclosure is not None:
            candidates.append(enclosure.get(version_tag))
        for text in candidates:
            key = parse_version(text)
            if key is None:
                continue
            if best_key is None or key > best_key:
                best_text, best_key = text.strip().lstrip("v"), key
            break
    return best_text


def compare(current: str, latest: str | None) -> str:
    current_key, latest_key = parse_version(current), parse_version(latest)
    if current_key is None or latest_key is None:
        return STATUS_UNKNOWN
    return STATUS_NEWER if latest_key > current_key else STATUS_CURRENT


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": f"Scrivo/{__version__}"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


def check(url: str = DEFAULT_APPCAST_URL, current: str = __version__, fetch=_fetch) -> CheckResult:
    try:
        latest = latest_from_appcast(fetch(url))
    except Exception:
        latest = None
    status = compare(current, latest) if latest else STATUS_UNKNOWN
    return CheckResult(status, latest, time.time())


_last_result: CheckResult | None = None
_lock = threading.Lock()


def last_result() -> CheckResult | None:
    return _last_result


def check_in_background(on_done, url: str = DEFAULT_APPCAST_URL, fetch=_fetch) -> None:
    """Run ``check`` off the main thread, then call ``on_done(result)`` on it."""
    from Foundation import NSOperationQueue

    def work():
        global _last_result
        result = check(url, fetch=fetch)
        with _lock:
            _last_result = result
        NSOperationQueue.mainQueue().addOperationWithBlock_(lambda: on_done(result))

    threading.Thread(target=work, daemon=True).start()
