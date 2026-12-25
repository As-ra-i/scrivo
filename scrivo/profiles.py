"""Select a local writing policy once per dictation, without inspecting a document."""
from __future__ import annotations

import re

# Only explicit bundle IDs. Never infer an app from a window title or page content.
_PRESETS = {
    "chat": {
        "com.kakao.KakaoTalkMac", "com.apple.iChat", "com.apple.MobileSMS",
        "com.tinyspeck.slackmacgap", "ru.keepcoder.Telegram", "com.hnc.Discord",
        "net.whatsapp.WhatsApp", "com.microsoft.teams2", "org.whispersystems.signal-desktop",
        "jp.naver.line.mac",
    },
    "assistant": {
        "sh.paseo.desktop", "com.openai.chat", "com.anthropic.claudefordesktop",
        "com.openai.codex", "com.perplexity-ai.mac",
    },
    "document": {
        "md.obsidian", "com.apple.mail", "com.apple.TextEdit", "com.apple.Notes",
        "com.apple.iWork.Pages", "com.microsoft.Word", "com.microsoft.Outlook",
        "notion.id", "org.mozilla.thunderbird",
    },
    "code": {
        "com.apple.Terminal", "com.googlecode.iterm2", "com.mitchellh.ghostty",
        "dev.warp.Warp-Stable", "net.kovidgoyal.kitty", "org.alacritty",
        "com.github.wez.wezterm", "co.zeit.hyper", "com.microsoft.VSCode",
        "com.microsoft.VSCodeInsiders", "com.vscodium", "com.apple.dt.Xcode",
        "com.todesktop.230313mzl4w4u92", "com.exafunction.windsurf",
        "com.sublimetext.4", "dev.zed.Zed", "com.macromates.TextMate",
    },
}
GROUPS = tuple(_PRESETS)
_APP_GROUP = {item.casefold(): name for name, items in _PRESETS.items() for item in items}
FEATURES = ("trim_period", "protect_code")
# Betas 1 to 6 had text rules the model now makes unnecessary. Drop them quietly
# so the rest of a saved profile still loads.
_RETIRED = {"punctuation", "cleanup", "paragraphs", "lists"}


def group_for(app: str) -> str:
    key = (app or "").casefold()
    if key in GROUPS:
        return key
    if key.startswith(("com.jetbrains.", "com.sublimetext.")):
        return "code"
    return _APP_GROUP.get(key, "")


def validate_profiles(value) -> dict:
    if not isinstance(value, dict):
        raise ValueError("Expected app profiles")
    result = {}
    for key, rules in value.items():
        if (not isinstance(key, str) or not re.fullmatch(r"[\w.-]{1,255}", key)
                or not isinstance(rules, dict)
                or any(k not in FEATURES and k not in _RETIRED or type(v) is not bool for k, v in rules.items())):
            raise ValueError("Invalid app profile")
        rules = {k: v for k, v in rules.items() if k in FEATURES}
        if rules:
            result[key] = rules
    return result


def profile_values(prefs, key: str) -> dict:
    """Return editable effective values even while per-app overrides are off."""
    key = key or ""
    group = group_for(key)
    settings = dict.fromkeys(FEATURES, False)
    if group == "chat":
        settings.update(trim_period=True)
    elif group == "code":
        settings.update(protect_code=True)
    overrides = {k.casefold(): v for k, v in prefs.app_profiles.items()}
    settings.update(overrides.get(group, {}))
    if group != key:
        settings.update(overrides.get(key.casefold(), {}))
    return settings


def writing_policy(prefs, app: str) -> dict:
    if prefs.app_profiles_enabled:
        return profile_values(prefs, app)
    rules = dict.fromkeys(FEATURES, False)
    # Replacements must not surprise someone dictating a shell command.
    rules["protect_code"] = group_for(app) == "code"
    return rules


def trim_period(text: str) -> str:
    """Remove one ordinary sentence-final dot. Leave ellipses, URLs and tokens alone."""
    if not text.endswith(".") or len(text) < 2 or not text[-2].isalpha():
        return text
    token = text.rsplit(None, 1)[-1][:-1]
    if any(mark in token for mark in (".", ":", "/", "@", "_", chr(92), chr(96))):
        return text
    if token.isascii() and (len(token) <= 2 or token.casefold() in {
            "mr", "mrs", "dr", "prof", "etc", "dept", "st", "approx", "inc", "vs"}):
        return text
    return text[:-1]
