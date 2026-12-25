"""Strings for the Writing settings UI.

Kept apart from scrivo/locales so the writing UI can ship on its own. English
and Korean live here; the other UI languages come from writing_translations,
and any key missing there falls back to English.
"""

from scrivo.locales import get_locale

from scrivo.writing_translations import TRANSLATIONS

_EN = {
    "beta.already_running": "Quit Scrivo from the menu bar before using Scrivo Beta so the recording shortcut works in only one app.",
    "tab": "Writing",
    "manage": "Manage…",
    "done": "Done",
    "cancel": "Cancel",
    "save": "Save",
    "add": "Add…",
    "edit": "Edit…",
    "delete": "Delete",
    "search": "Search",

    # Writing pane
    "apps.title": "Apps",
    "apps.enable": "Adjust for each app",
    "apps.enable.hint": "Uses different rules for chat, documents and code.",
    "apps.rules": "App rules",
    "apps.rules.hint": "Set rules by app kind or for a single app.",

    # Dictionary section (Language pane)
    "dict.section": "Dictionary",
    "dict.row": "Replacements and snippets",
    "dict.locked": "Dictionary unavailable. Check Keychain.",
    "dict.count": "{n} entries",
    "learn": "Learn from corrections",
    "learn.hint": "After the same fix twice, suggests an entry in the menu bar.",
    "learn.note": "Scrivo briefly checks only the last dictation it added at the end of a "
                  "text field. Sensitive fields such as passwords are skipped, and nothing "
                  "leaves this Mac.",
    "suggest.title": "Dictionary Suggestion",
    "suggest.word": "Add to your frequent words?",
    "suggest.accept": "Add to Dictionary",
    "suggest.dismiss": "Dismiss",

    # Dictionary sheet
    "dict.title": "Dictionary",
    "dict.note": "Replacements swap a phrase for other text. Snippets expand a short phrase into longer text.",
    "col.source": "Spoken",
    "col.target": "Written as",
    "col.kind": "Type",
    "col.origin": "Source",
    "kind.replacement": "Replacement",
    "kind.snippet": "Snippet",
    "origin.manual": "Manual",
    "origin.learned": "Learned",
    "delete.confirm": "Delete “{name}”?",
    "delete.info": "This can’t be undone.",
    "editor.add": "New Entry",
    "editor.edit": "Edit Entry",
    "editor.kind": "Type",
    "editor.source.phrase": "When I say",
    "editor.target": "Write",
    "editor.hint.replacement": "Replaces the spoken phrase with other text.",
    "editor.hint.snippet": "Expands a short phrase into longer text. Line breaks are kept.",
    "err.source": "Enter a word or phrase.",
    "err.target": "Enter the text to write.",
    "err.invalid": "This entry can’t be saved. It may already exist.",
    "err.save": "Couldn’t save the dictionary.",

    # App rules sheet
    "prof.title": "App Rules",
    "group.chat": "Chat apps",
    "group.assistant": "AI assistants",
    "group.document": "Document apps",
    "group.code": "Code and terminal",
    "prof.add_app": "Add App…",
    "prof.remove_app": "Remove App",
    "prof.reset": "Reset",
    "prof.choose": "Choose an App",
    "prof.note.group": "Applies to every app of this kind.",
    "prof.note.app": "Takes priority over the rules for its kind.",
    "prof.note.off": "“Adjust for each app” is off, so these rules are saved but not used.",
    "rule.trim_period": "Drop the final period",
    "rule.protect_code": "Keep code as written",
}

_KO = {
    "beta.already_running": "녹음 단축키가 겹치지 않도록 메뉴 막대에서 기존 Scrivo를 종료한 뒤 확인을 누르세요.",
    "tab": "쓰기",
    "manage": "관리…",
    "done": "완료",
    "cancel": "취소",
    "save": "저장",
    "add": "추가…",
    "edit": "편집…",
    "delete": "삭제",
    "search": "검색",
    "apps.title": "앱별 설정",
    "apps.enable": "앱에 맞춰 다듬기",
    "apps.enable.hint": "메신저, 문서, 코드에 서로 다른 규칙을 씁니다.",
    "apps.rules": "앱별 규칙",
    "apps.rules.hint": "앱 종류나 개별 앱의 규칙을 정합니다.",

    "dict.section": "사전",
    "dict.row": "바꾸기와 단축 문구",
    "dict.locked": "사전을 열 수 없습니다. 키체인을 확인하세요.",
    "dict.count": "항목 {n}개",
    "learn": "수정에서 배우기",
    "learn.hint": "두 번 고치면 메뉴 막대에서 등록을 제안합니다.",
    "learn.note": "입력칸 끝에 붙인 마지막 받아쓰기 범위만 잠깐 확인합니다. 비밀번호 같은 "
                  "민감한 입력은 제외하며, 내용은 이 Mac 안에만 둡니다.",
    "suggest.title": "사전 등록 제안",
    "suggest.word": "자주 쓰는 단어에 등록할까요?",
    "suggest.accept": "사전에 추가",
    "suggest.dismiss": "무시",

    "dict.title": "사전",
    "dict.note": "바꾸기는 말한 표현을 다른 글로 바꾸고, 단축 문구는 짧은 말을 긴 글로 펼칩니다.",
    "col.source": "말하는 표현",
    "col.target": "쓰는 내용",
    "col.kind": "종류",
    "col.origin": "출처",
    "kind.replacement": "바꾸기",
    "kind.snippet": "단축 문구",
    "origin.manual": "직접",
    "origin.learned": "학습",
    "delete.confirm": "“{name}” 항목을 삭제할까요?",
    "delete.info": "삭제하면 되돌릴 수 없습니다.",
    "editor.add": "새 항목",
    "editor.edit": "항목 편집",
    "editor.kind": "종류",
    "editor.source.phrase": "이렇게 말하면",
    "editor.target": "이렇게 씁니다",
    "editor.hint.replacement": "말한 표현을 다른 글로 바꿉니다.",
    "editor.hint.snippet": "짧은 말을 긴 글로 펼칩니다. 줄바꿈도 그대로 들어갑니다.",
    "err.source": "단어나 표현을 입력하세요.",
    "err.target": "쓸 내용을 입력하세요.",
    "err.invalid": "저장할 수 없는 항목입니다. 이미 있는 항목인지 확인하세요.",
    "err.save": "사전을 저장하지 못했습니다.",

    "prof.title": "앱별 규칙",
    "group.chat": "메신저",
    "group.assistant": "AI 어시스턴트",
    "group.document": "문서 앱",
    "group.code": "코드와 터미널",
    "prof.add_app": "앱 추가…",
    "prof.remove_app": "앱 제거",
    "prof.reset": "기본값으로",
    "prof.choose": "앱 선택",
    "prof.note.group": "이 종류의 모든 앱에 적용됩니다.",
    "prof.note.app": "앱 종류의 규칙보다 먼저 적용됩니다.",
    "prof.note.off": "‘앱에 맞춰 다듬기’가 꺼져 있어 규칙은 저장만 됩니다.",
    "rule.trim_period": "마지막 마침표 생략",
    "rule.protect_code": "코드 표기 유지",
}

_TABLES = {**TRANSLATIONS, "en": _EN, "ko": _KO}


def w(key, **kwargs):
    """Writing-UI string for the current UI language (English fallback)."""
    text = _TABLES.get(get_locale(), _EN).get(key) or _EN.get(key, key)
    return text.format(**kwargs) if kwargs else text
