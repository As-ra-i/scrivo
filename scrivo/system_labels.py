"""The exact words System Settings shows for the macOS 27.3 consent flow.

The guide must name the buttons a person actually sees. Those follow the
language of macOS, not Scrivo's, and Apple can reword them in an update, so
they are read from System Settings itself. English and Korean copies from
27.3.1 cover a future release that moves the file.
"""

import plistlib
from functools import lru_cache

from Foundation import NSBundle, NSLocale

_TABLE = ("/System/Library/ExtensionKit/Extensions/SecurityPrivacyExtension.appex"
          "/Contents/Resources/Localizable.loctable")
_KEYS = {
    "pane": "ACCESSIBILITY",
    "recent": "ACCESSIBILITY_ADD_MENU_RECENTLY_REQUESTED",
    "choose_app": "ACCESSIBILITY_ADD_MENU_CHOOSE_APP",  # finds the app to add
    "choose_apps": "ACCESSIBILITY_ADD_CHOOSE_APPS",     # limits it: the wrong turn
    "override": "ACCESSIBILITY_ADD_BYPASS",
    "ok": "BYPASS_APPROVAL_OK",
    "allow": "ACCESSIBILITY_BYPASS_ALLOW",
    # In the order the review sheet lists them.
    "data": "BYPASS_REVIEW_ALL_DATA",
    "photos": "BYPASS_REVIEW_HIDDEN_PHOTOS",
    "websites": "BYPASS_REVIEW_WEBSITES",
    "control": "ACCESSIBILITY_BYPASS_CONTROL_MAC_TITLE",
    "monitor": "ACCESSIBILITY_BYPASS_MONITOR_TITLE",
}
REVIEW = ("data", "photos", "websites", "control", "monitor")

_FALLBACK = {
    "en": {
        "pane": "System & App Protection Override",
        "recent": "Recently Requested",
        "choose_app": "Choose App…",
        "choose_apps": "Choose Apps",
        "override": "Override System Protections",
        "ok": "OK",
        "allow": "Allow System & App Protection Override",
        "data": "Read, Change, Delete, and Export All Your Data",
        "photos": "View Hidden and Recently Deleted Photos",
        "websites": "View History and Browse As You on Websites",
        "control": "Control Your Mac, Apps, and Settings",
        "monitor": "Read and Monitor Everything",
    },
    "ko": {
        "pane": "시스템 및 앱 보호 기능 오버라이드",
        "recent": "최근 요청",
        "choose_app": "앱 선택…",
        "choose_apps": "앱 선택",
        "override": "시스템 보호 기능 오버라이드",
        "ok": "확인",
        "allow": "‘시스템 및 앱 보호 기능 오버라이드’ 허용",
        "data": "사용자의 모든 데이터 읽기, 변경, 삭제 및 내보내기",
        "photos": "‘가려진 항목’ 및 ‘최근 삭제된 항목’ 사진 보기",
        "websites": "방문 기록 보기 및 사용자 본인처럼 웹사이트 브라우징",
        "control": "Mac, 앱 및 설정 제어",
        "monitor": "모든 활동 읽기 및 모니터링",
    },
}


def load(languages, path=_TABLE):
    """Labels for the first supported language, complete even without the file."""
    korean = bool(languages) and str(languages[0]).split("-")[0] == "ko"
    result = dict(_FALLBACK["ko" if korean else "en"])
    try:
        with open(path, "rb") as f:
            table = plistlib.load(f)
        names = [k for k, v in table.items() if isinstance(v, dict) and _KEYS["override"] in v]
        chosen = NSBundle.preferredLocalizationsFromArray_forPreferences_(names, languages)
        found = table[str(chosen[0])]
    except (OSError, ValueError, KeyError, IndexError, plistlib.InvalidFileException):
        return result
    values = {name: found.get(key) for name, key in _KEYS.items()}
    # Never mix two languages: a partial table is as good as none.
    if all(isinstance(v, str) and v for v in values.values()):
        result = values
    return result


@lru_cache(maxsize=1)
def current():
    return load(list(NSLocale.preferredLanguages() or []))
