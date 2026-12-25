"""On-device vocabulary, approved substitutions and correction proposals.

The host owns the dictionary and its storage. This module never reads a field,
records a transcript or changes a preference. Only approved entries are applied.
"""

from __future__ import annotations

import math
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from difflib import SequenceMatcher


MAX_SOURCE = 96
MAX_SNIPPET = 16_384
MAX_HINTS = 24
MAX_HINT_CHARS = 320
_KINDS = ("word", "replacement", "snippet")
_ORIGINS = ("manual", "learned")
_SPACES = re.compile(r"[^\S\r\n]+")
_LINE_BREAKS = "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"
_UNSAFE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")


def _key(value: str) -> str:
    return _SPACES.sub(" ", unicodedata.normalize("NFC", value.strip())).casefold()


def make_entry(kind: str, source: str, target: str = "", origin: str = "manual") -> dict:
    """Validate one user edit. A vocabulary hint has no replacement text."""
    if kind not in _KINDS or origin not in _ORIGINS:
        raise ValueError("Unknown entry type")
    if not isinstance(source, str) or not isinstance(target, str):
        raise ValueError("Expected text")
    source = unicodedata.normalize("NFC", source.strip())
    if (not source or len(source) > MAX_SOURCE or len(source.splitlines()) != 1
            or _UNSAFE.search(source) or not any(c.isalnum() for c in source)):
        raise ValueError("Invalid source")
    if kind == "word":
        if "," in source or target.strip():
            raise ValueError("Expected a single spelling")
        target = ""
    elif kind == "replacement":
        target = unicodedata.normalize("NFC", target.strip())
        if (not target or target == source or len(target) > MAX_SOURCE
                or len(target.splitlines()) != 1 or _UNSAFE.search(target)):
            raise ValueError("Invalid replacement")
    elif not target.strip() or len(target) > MAX_SNIPPET or _UNSAFE.search(target):
        raise ValueError("Invalid expansion")
    return {"kind": kind, "source": source, "target": target, "origin": origin,
            "count": 0, "last_used": 0.0, "apps": {}}


def valid_entry(entry) -> bool:
    """Accept compact entries without optional usage metadata as well."""
    if not isinstance(entry, dict):
        return False
    try:
        make_entry(entry.get("kind"), entry.get("source"), entry.get("target", ""),
                   entry.get("origin", "manual"))
    except ValueError:
        return False
    return True


def search_entries(entries, query: str = "", origin: str = "", kind: str = "") -> list[dict]:
    """Match a trigger or its output, retaining the original order and identity."""
    needle = _key(query)
    return [entry for entry in entries if valid_entry(entry)
            and (not kind or entry["kind"] == kind)
            and (not origin or entry.get("origin", "manual") == origin)
            and (not needle or needle in _key(entry["source"])
                 or needle in _key(entry.get("target", "")))]


def _number(value) -> float:
    if isinstance(value, (int, float)) and 0 < value <= 1e15:
        return float(value)
    return 0.0


def _score(entry: dict, app: str, now: float) -> float:
    """Local relevance, with diminishing returns for frequently repeated words."""
    apps = entry.get("apps")
    local = _number(apps.get(app)) if app and isinstance(apps, dict) else 0
    used = _number(entry.get("last_used"))
    age_days = max(0, now - used) / 86400
    recent = 3.0 / (1 + age_days / 7) if used else 0
    return (4 * math.log2(1 + local) + math.log2(1 + _number(entry.get("count")))
            + recent + (0.5 if entry.get("origin") != "learned" else 0))


def select_hints(custom_words: str, entries, app: str = "", *, now=None,
                 include_triggers=False) -> str:
    """Return a bounded, stable comma-separated spelling hint for the ASR.

    Never include snippet bodies, link destinations or whole corrections in prompts.
    A few short, non-sensitive spoken triggers may assist recognition.
    The ASR echo check is sensitive to the number of terms as well as their size.
    """
    now = time.time() if now is None else now
    ranked = {}

    def add(word: str, score: float):
        word = word.strip()
        if (not word or len(word) > MAX_SOURCE or "," in word or len(word.splitlines()) != 1
                or _UNSAFE.search(word) or any(c in word for c in "@/=<>\\")
                or not any(c.isalnum() for c in word)):
            return
        key = _key(word)
        if key not in ranked or score > ranked[key][0]:
            ranked[key] = (score, word)

    for word in (custom_words or "").split(","):
        add(word, 0.5)
    triggers = []
    for entry in entries:
        if include_triggers and isinstance(entry, dict) and entry.get("kind") == "snippet":
            source = entry.get("source")
            if isinstance(source, str) and len(source) <= 32 and not _SENSITIVE.search(source):
                triggers.append((_score(entry, app, now), source))
            continue
        if not isinstance(entry, dict) or entry.get("kind") not in ("word", "replacement"):
            continue
        word = entry.get("source" if entry["kind"] == "word" else "target")
        if isinstance(word, str):
            add(word, _score(entry, app, now))
    for score, source in sorted(triggers, key=lambda pair: -pair[0])[:6]:
        add(source, score)
    result = []
    remaining = MAX_HINT_CHARS
    for _, word in sorted(ranked.values(), key=lambda item: -item[0]):
        required = len(word) + (2 if result else 0)
        if required <= remaining:
            result.append(word)
            remaining -= required
        if len(result) >= MAX_HINTS:
            break
    return ", ".join(result)


def _snippet(text: str, entries) -> dict | None:
    if len(text.strip().splitlines()) != 1:
        return None
    trigger = _key(text)
    if not trigger or len(trigger) > MAX_SOURCE + 1:
        return None
    # Allow one ASR-generated final full stop, never silently consume a question.
    alt = trigger[:-1].rstrip() if trigger.endswith((".", "。")) else None
    fallback = None
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("kind") != "snippet" or not valid_entry(entry):
            continue
        key = _key(entry["source"])
        if key == trigger:
            return entry
        if key == alt and fallback is None:
            fallback = entry
    return fallback


def expand_snippet(text: str, entries) -> str | None:
    """Expand exactly one whole utterance. The expansion is literal."""
    entry = _snippet(text, entries)
    return entry["target"] if entry else None


# Require a complete particle, not a prefix. In particular, '에서' in
# '에서만든' does not justify changing the noun before it.
_PARTICLES = frozenset("""
    이 가 은 는 을 를 와 과 의 에 에서 에게 에게서 한테 한테서 께 께서
    으로 로 으로서 로서 으로써 로써 으로부터 로부터 부터 까지 보다 처럼 만큼
    라고 이라고 라는 이라는 랑 이랑 하고 이고 이며 이면 이라 이라서 라서
    이다 다 입니다 예요 이에요 인가요 인지 인데 인데요 이죠 죠 이었어 였어 이야 야
    이나 나 이라도 라도 이든 든 이든지 든지 이나마 나마 마다 조차 마저 밖에
    도 만 뿐 엔 에선 에서는 에서도 에서만 에서부터 에서까지 에서의 에는 에도
    에만 에게는 에게도 에게서도 에게서는 으로는 로는 으로도 로도 으로만 로만
    와는 과는 와도 과도 랑은 이랑은 랑도 이랑도 에서부터는 에서조차 에서까지도
    만을 만이 만은 만의 만으로 까지는 까지도 부터는 부터도 처럼은 보다는
""".split())
_PARTICLE_ENDINGS = sorted(_PARTICLES, key=len, reverse=True)
_HANGUL_TAIL = re.compile(r"[가-힣]{1,10}")

# Do not modify code or identifiers, even in an otherwise normal text field.
# Each alternative starts at a delimiter or a token boundary to avoid quadratic
# backtracking on long runs of unpunctuated speech.
_PROTECTED = re.compile(
    r"```[\s\S]*?(?:```|\Z)|`[^`\n]*(?:`|$)"
    r"|<[^<>\n]+>"
    r"|^(?:[ \t]*)(?:[$>] |#!|(?:def |class |import |from \w+ import |func |let |var |const )).*$"
    r"|(?<!\S)(?:[/~]|\.{1,2}/|[\\#@$]|--|[A-Za-z]:\\)\S*"
    r"|(?<!\w)(?:[a-z][a-z0-9+.-]{0,31}://|www\.)\S+"
    r"|(?<![\w+.-])\w[\w+.-]*(?:@|\.(?=\w)|[/\\=]|\()\S*"
    r"|(?<!\w)[#$@][\w.-]+",
    re.MULTILINE | re.IGNORECASE,
)


def _part_of_word(ch: str) -> bool:
    return ch.isalnum() or ch == "_" or unicodedata.category(ch).startswith("M")


# Japanese and Chinese are written without spaces.
_KANA_WORD = re.compile(r"[\u30a0-\u30ff\uff66-\uff9f]")
_UNSPACED = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003ffff]")


def _joined(a: str, b: str) -> bool:
    """Whether two neighbouring characters belong to the same word."""
    if not (_part_of_word(a) and _part_of_word(b)):
        return False
    if _UNSPACED.match(a) or _UNSPACED.match(b):
        # A katakana loanword is one run. Elsewhere any character may end a word.
        return bool(_KANA_WORD.match(a) and _KANA_WORD.match(b))
    return True


def _end_ok(text: str, end: int) -> bool:
    tail = _HANGUL_TAIL.match(text, end)
    if tail:
        if tail.group() not in _PARTICLES:
            return False
        end = tail.end()
    if end == len(text):
        return True
    if text[end] in "'’" and end + 1 < len(text):
        # Closing quotes can be followed immediately by a Korean particle.
        return not _part_of_word(text[end + 1]) or "가" <= text[end + 1] <= "힣"
    return not _joined(text[end - 1], text[end]) and text[end] not in "+-#@"


def _original_offsets(text: str, composed: str) -> list[int | None]:
    """Map NFC boundaries to the original string, including decomposed Hangul.

    Both versions have the same canonical decomposition. Don't split a source
    character if a boundary falls inside its decomposition.
    """
    offsets = [0]
    index = remaining = 0
    for char in composed:
        remaining += len(unicodedata.normalize("NFD", char))
        while remaining > 0:
            remaining -= len(unicodedata.normalize("NFD", text[index]))
            index += 1
        offsets.append(index if not remaining else None)
    return offsets


def _matches(text: str, entries, *, usage=False):
    """Yield non-overlapping (start, end, entry) matches in the original text.

    A trie resolves overlapping phrases longest first without building a
    user-sized regex. Its lifetime is one call; no private dictionary is cached.
    """
    trie = {}

    def add(source: str, entry: dict):
        node = trie
        for ch in _key(source):
            node = node.setdefault(ch, {})
        old = node.get(None)
        if old is None or (old.get("origin") == "learned" and entry.get("origin") != "learned"):
            node[None] = entry

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        kind = entry.get("kind")
        if (kind == "replacement" or (usage and kind == "word")) and valid_entry(entry):
            add(entry["source"], entry)
            if usage and kind == "replacement":
                add(entry["target"], entry)
    if not trie:
        return

    composed = unicodedata.normalize("NFC", text)
    offsets = _original_offsets(text, composed) if text != composed and not usage else None
    text = composed
    protected = _PROTECTED.finditer(text)
    span = next(protected, None)
    i = 0
    while i < len(text):
        if span and i >= span.start():
            i = max(i, span.end())
            span = next(protected, None)
            continue
        # Every trigger is trimmed. Starting a match at each space in a long
        # run would repeatedly scan the same whitespace looking for a phrase.
        if text[i].isspace():
            i += 1
            continue
        if i and (_joined(text[i - 1], text[i]) or text[i - 1] in "-+#@"
                  or (i >= 2 and text[i - 1] in "'’" and _part_of_word(text[i - 2]))):
            i += 1
            continue
        node, j, best = trie, i, None
        limit = span.start() if span else len(text)
        while j < limit:
            ch = text[j]
            if ch in _LINE_BREAKS:
                break
            j += 1
            if ch.isspace():
                while j < limit and text[j].isspace() and text[j] not in _LINE_BREAKS:
                    j += 1
                ch = " "
            for folded in ch.casefold():
                node = node.get(folded)
                if not node:
                    break
            if not node:
                break
            if None in node and _end_ok(text, j):
                best = (i, j, node[None])
        if best is None:
            i += 1
        else:
            if offsets is None:
                yield best
            else:
                start, end = offsets[best[0]], offsets[best[1]]
                if start is not None and end is not None:
                    yield start, end, best[2]
            i = best[1]


def replace_words(text: str, entries) -> str:
    """Apply approved substitutions once. Never feed results back into rules."""
    if not text or not entries:
        return text
    parts = []
    prev = 0
    for start, end, entry in _matches(text, entries):
        parts.extend((text[prev:start], entry["target"]))
        prev = end
    return "".join(parts) + text[prev:] if parts else text


def record_usage(text: str, entries, app: str = "", *, now=None) -> bool:
    """Update only matched entries in place, before substitution or expansion."""
    if not text or not entries:
        return False
    now = time.time() if now is None else now
    snippet = _snippet(text, entries)
    hits = [snippet] if snippet else (e for _, _, e in _matches(text, entries, usage=True))
    changed = False
    for entry in hits:
        entry["count"] = int(_number(entry.get("count"))) + 1
        entry["last_used"] = float(now)
        if app and len(app) <= 180 and re.fullmatch(r"[\w.-]+", app):
            apps = entry.get("apps")
            if not isinstance(apps, dict):
                apps = entry["apps"] = {}
            if app not in apps and len(apps) >= 24:
                del apps[min(apps, key=lambda name: _number(apps.get(name)))]
            apps[app] = int(_number(apps.get(app))) + 1
        changed = True
    return changed


# Automatic proposals have stricter rules than manually authorized entries.
# In particular, the host should never call this on a secure field. Skip a
# whole observation if the surrounding dictation mentions sensitive data.
_SENSITIVE = re.compile(
    r"비밀|비번|계좌|인증|패스워드|암호|토큰|아이디|주민등록|여권|카드[\s가-힣]{0,12}번호|전화번호"
    r"|(?<![a-z])(?:pass(?:word|code|phrase|wd)|secret|pin|otp|api[ _-]?key|token|bearer"
    r"|credential|account|id|ssn|cvv|cvc|private[ _-]?key)(?![a-z])"
    r"|(?:\d[ -]?){4}|[a-z0-9_-]{25,}|[<>{}\\/@=`]",
    re.IGNORECASE,
)
_PROTECTED_WORDS = frozenset("""
    내일 모레 오늘 어제 다음 지금 이번 다음주 일주일 가능 불가능 취소 삭제 변경
    월요일 화요일 수요일 목요일 금요일 토요일 일요일 오전 오후 새벽 저녁
    monday tuesday wednesday thursday friday saturday sunday yesterday today tomorrow
    now later earlier yes no not can cannot could would will without with off on
    enable disable enabled disabled approve deny accept reject send sent add remove
    paid unpaid first last left right morning evening before after
""".split())

_VERB_ENDINGS = ("요", "았어", "었어", "했어", "겠어", "졌어", "있어", "없어", "니다", "니까", "이다", "이지", "했지", "했다", "할게", "겠지", "겠다",
                 "는데", "지만", "면서", "려고", "라고", "다고", "거든", "잖아", "네", "자", "해", "줘")
_ADDED = _PARTICLES | frozenset("요 고 지 네 서 면 들 님 해 한 할 함 된 됨 줘 임 인 적 의 자 게 던 는데 하는 해서 하고 했다".split())


# These particles depend on whether the word before them ends in a consonant,
# which tells 앱이 (a word and a particle) from 제미나이 (one name).
_AFTER_CONSONANT = ("이", "은", "을", "과", "으로")
_AFTER_VOWEL = ("가", "는", "를", "와")
_PAIRED_PARTICLES = (
    ("이라고", "라고"), ("이라는", "라는"), ("이라도", "라도"), ("이에요", "예요"),
    ("으로", "로"), ("이랑", "랑"), ("이란", "란"), ("이든", "든"),
    ("이라", "라"), ("이나", "나"), ("이죠", "죠"), ("이", "가"),
    ("은", "는"), ("을", "를"), ("과", "와"),
)


def _hangul_final(stem: str) -> int | None:
    if stem and "가" <= stem[-1] <= "힣":
        return (ord(stem[-1]) - 0xAC00) % 28
    return None


def _trim_shared_particle(source: str, target: str) -> tuple[str, str]:
    for suffix in _PARTICLE_ENDINGS:
        if not (source.endswith(suffix) and target.endswith(suffix)):
            continue
        stems = source[:-len(suffix)], target[:-len(suffix)]
        if not all(stems):
            continue
        last = [ord(s[-1]) - 0xAC00 for s in stems if "가" <= s[-1] <= "힣"]
        if (suffix.startswith(_AFTER_CONSONANT) and any(n % 28 == 0 for n in last)
                or suffix.startswith(_AFTER_VOWEL) and any(n % 28 for n in last)):
            continue
        return stems
    # When a mishearing changes whether the stem ends in a final consonant
    # (e.g. 스크립을 -> Scrivo를, 백양을 -> 백야를), the particle alternates too.
    for after_c, after_v in _PAIRED_PARTICLES:
        for s_suf, t_suf, s_cons in ((after_c, after_v, True), (after_v, after_c, False)):
            if not (source.endswith(s_suf) and target.endswith(t_suf)):
                continue
            s_stem, t_stem = source[:-len(s_suf)], target[:-len(t_suf)]
            if not s_stem or not t_stem:
                continue
            sf, tf = _hangul_final(s_stem), _hangul_final(t_stem)
            if sf is not None and (bool(sf) != s_cons):
                continue
            if tf is not None and (bool(tf) == s_cons):
                continue
            return s_stem, t_stem
    return source, target


def _is_term(text: str) -> bool:
    """One to three words of letters, in any script."""
    words = text.split(" ")
    # Without spaces a whole clause looks like one word. Don't propose those.
    if _UNSPACED.search(text) and (len(text) > 12 or re.search(r"[\u3040-\u309f]", text)):
        return False
    return len(words) <= 3 and all(
        word and all(unicodedata.category(c)[0] in "LM" for c in word) for word in words)


def _worth_counting(source: str, target: str) -> bool:
    """Refuse grammar and meaning edits. Sound doesn't matter: repetition does."""
    left, right = (s.replace(" ", "").casefold() for s in (source, target))
    if len(right) < 2 or not left or max(len(left), len(right)) > 32:
        return False
    if left == right:
        return " " not in target or " " in source  # open ai -> OpenAI, not a split
    if (left in _PROTECTED_WORDS or right in _PROTECTED_WORDS
            or right.endswith(_VERB_ENDINGS)):
        return False
    short, long = sorted((left, right), key=len)
    if long.endswith(short) or long.startswith(short) and long[len(short):] in _ADDED:
        return False  # 가능 -> 불가능, an added ending
    same = 0
    while same < len(short) and left[same] == right[same]:
        same += 1
    return not {left[same:], right[same:]} <= _ADDED  # 기능을 -> 기능이


def _pair(source: str, target: str) -> tuple[str, str] | None:
    """One learnable spelling, from two versions of the same few words."""
    # Outer punctuation is part of the sentence, not of the word.
    source, target = (re.sub(r"^\W+|\W+$", "", s) for s in (source, target))
    if max(len(source), len(target)) > 48 or not _is_term(source) or not _is_term(target):
        return None
    source, target = (s.strip() for s in _trim_shared_particle(source, target))
    # 스크리보가 -> Scrivo를: the particle changed too. A name in another script shows where.
    latin = re.fullmatch(r"(.*[A-Za-z])([가-힣]+)", target)
    if latin and latin[2] in _PARTICLES:
        target = latin[1]
        source = next((source[:-len(p)] for p in _PARTICLE_ENDINGS
                       if source.endswith(p) and len(source) > len(p) + 1), source)
    if source == target or not _worth_counting(source, target):
        return None
    return source, target


def detect_corrections(before: str, after: str) -> list[tuple[str, str]]:
    """Extract word replacements from a bounded paste span.

    Compare whole words, so a typo never teaches a global one-character
    substitution. Keep shared particles out of the pair, e.g.
    스크리보에서 -> Scrivo에서 learns 스크리보 -> Scrivo. Added or removed words
    and rewritten sentences teach nothing.
    """
    if (not isinstance(before, str) or not isinstance(after, str) or before == after
            or not before or not after or max(len(before), len(after)) > 4096):
        return []
    old, new = (unicodedata.normalize("NFC", s).split() for s in (before, after))
    hunks = [op for op in SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
             if op[0] != "equal"]
    if len(hunks) > 6:
        return []
    found = []
    for op, i, j, k, m in hunks:
        # A password or number close to the edit is never read as a spelling.
        if (op != "replace" or max(j - i, m - k) > 4
                or _SENSITIVE.search(" ".join(old[max(0, i - 3):j + 3]))
                or _SENSITIVE.search(" ".join(new[max(0, k - 3):m + 3]))):
            continue
        pairs = []
        if j - i == m - k > 1:  # Several words fixed side by side.
            pairs = [_pair(a, b) for a, b in zip(old[i:j], new[k:m])]
            if None not in pairs and all(p[1].isascii() for p in pairs):
                # 클라우드 코드 -> Claude Code is one name. 코드 alone is a real word.
                pairs = [tuple(" ".join(p[n] for p in pairs) for n in (0, 1))]
        if not pairs or None in pairs:
            pairs = [_pair(" ".join(old[i:j]), " ".join(new[k:m]))]
        if None not in pairs:  # A partly understood rewrite is not a spelling fix.
            found.extend(p for p in pairs if p not in found)
    return found


class CorrectionTracker:
    """Bounded proposal history. Never store before/after strings.

    Pass one finished edit per dictation to observe(). A repeated result first
    proposes the word alone, as ("", word), whatever was misheard. Once it's a
    known word, the same mistake repeating proposes a replacement. Approval and
    rejection both suppress duplicate prompts until clear(). state() is for
    encrypted storage only.
    """

    _LIMIT = 128

    def __init__(self, threshold: int = 2, ttl_seconds: float = 30 * 86400):
        self.threshold = max(1, int(threshold))
        self.ttl_seconds = max(0.0, float(ttl_seconds))
        self._pending = OrderedDict()
        self._seen = OrderedDict()
        self._lock = threading.Lock()

    def _remember(self, source, target):
        key = _key(source)
        self._pending.pop(key, None)
        self._seen[key, target] = None
        if len(self._seen) > self._LIMIT:
            self._seen.popitem(last=False)

    def observe(self, before: str, after: str, *, known=(), now=None) -> list[tuple[str, str]]:
        """Return the pairs to propose now, usually none. known: registered words."""
        now = time.time() if now is None else now
        known = {_key(word) for word in known}
        offers = []
        with self._lock:
            for key, (_, _, _, last) in list(self._pending.items()):
                if now - last >= self.ttl_seconds:
                    del self._pending[key]
            for source, target in detect_corrections(before, after):
                key = _key(source)
                registered = _key(target) in known
                if (key if registered else "", target) in self._seen:
                    continue
                _, previous, count, _ = self._pending.pop(key, (source, None, 0, now))
                count = count + 1 if previous == target else 1
                self._pending[key] = (source, target, count, now)
                if registered:
                    if count >= self.threshold:
                        self._remember(source, target)
                        offers.append((source, target))
                else:
                    variants = [k for k, v in self._pending.items() if v[1] == target]
                    if sum(self._pending[k][2] for k in variants) >= self.threshold:
                        # Mistakes start counting again once the word is added.
                        for variant in variants:
                            del self._pending[variant]
                        self._remember("", target)
                        offers.append(("", target))
                if len(self._pending) > self._LIMIT:
                    self._pending.popitem(last=False)
        return offers

    def dismiss(self, source: str, target: str) -> None:
        with self._lock:
            self._remember(source, target)

    def clear(self) -> None:
        with self._lock:
            self._pending.clear()
            self._seen.clear()

    def state(self) -> dict:
        with self._lock:
            return {"pending": [list(v) for v in self._pending.values()],
                    "seen": [list(k) for k in self._seen]}

    def restore(self, state) -> None:
        """Ignore anything unexpected. Losing a count is harmless."""
        if not isinstance(state, dict):
            return
        with self._lock:
            for item in list(state.get("pending") or ())[-self._LIMIT:]:
                try:
                    source, target, count, last = item
                    if (valid_entry({"kind": "replacement", "source": source, "target": target})
                            and 0 < int(count) < 1000):
                        self._pending[_key(source)] = (source, target, int(count), float(last))
                except (TypeError, ValueError):
                    continue
            for item in list(state.get("seen") or ())[-self._LIMIT:]:
                if isinstance(item, list) and len(item) == 2 and all(isinstance(x, str) for x in item):
                    self._seen[tuple(item)] = None
