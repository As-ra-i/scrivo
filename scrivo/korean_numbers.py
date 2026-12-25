"""Turn spoken Korean numbers in a transcript into digits.

Qwen3-ASR writes numbers inconsistently: sometimes "2026년", sometimes
"이천이십육년" or "사십이만 원". This post-processor converts Sino-Korean
numerals only when a counter follows them (원, 년, 월, 퍼센트, ...), because
the same syllables are everyday words: 이번, 구분, 오시는, 일시, 사번.

It is conservative on purpose: when a reading is ambiguous the text is left
alone. A missed conversion is harmless; a wrong one corrupts what was said.

    사십이만 원        -> 42만 원
    삼억 오천만 원     -> 3억 5천만 원
    이천이십육년       -> 2026년
    십이 퍼센트        -> 12%
    세 시 반           -> 3시 반
    삼 점 일사         -> 3.14

Native Korean numerals (세 명, 열두 개) stay as words, except before 시.
"""

from __future__ import annotations

import re

_DIGITS = {
    "영": 0, "공": 0, "일": 1, "이": 2, "삼": 3, "사": 4,
    "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9,
}
_SMALL_UNITS = {"십": 10, "백": 100, "천": 1000}
_BIG_UNITS = {"만": 10**4, "억": 10**8, "조": 10**12}

_SMALL_CHARS = "".join(_DIGITS) + "".join(_SMALL_UNITS)
_BIG_CHARS = "".join(_BIG_UNITS)

# Digits, then optionally "<group><big unit> " repeated: "삼억 오천만", "사십이만".
_NUMERAL = rf"(?:[{_SMALL_CHARS}]*[{_BIG_CHARS}] ?)*[{_SMALL_CHARS}]*"
_NUMERAL_START = rf"(?=[{_SMALL_CHARS}{_BIG_CHARS}])"
_NOT_WORD_BEFORE = r"(?<![가-힣0-9])"

# (spoken counter, written form or None to keep, attach to the number)
# Longest first so 개월 wins over 개 and 킬로미터 over 킬로.
_COUNTERS = [
    ("킬로미터", None, False),
    ("킬로그램", None, False),
    ("센티미터", None, False),
    ("밀리미터", None, False),
    ("퍼센트", "%", True),
    ("페이지", None, False),
    ("달러", None, False),
    ("미터", None, False),
    ("그램", None, False),
    ("리터", None, False),
    ("킬로", None, False),
    ("개월", None, True),
    ("교시", None, True),
    ("학년", None, True),
    ("학기", None, True),
    ("프로", "%", True),
    ("위안", None, False),
    ("원", None, False),
    ("엔", None, False),
    ("년", None, True),
    ("월", None, True),
    ("분", None, True),
    ("초", None, True),
    ("번", None, True),
    ("층", None, True),
    ("호", None, True),
]
_COUNTER_BY_SPOKEN = {spoken: (written, attach) for spoken, written, attach in _COUNTERS}
_COUNTER_ALT = "|".join(spoken for spoken, _, _ in _COUNTERS)

# Counters that only make sense after a big number ("백 명", "삼천 개").
_HEAD_COUNTERS = ("명", "개", "건")
_HEAD_COUNTER_ALT = "|".join(_HEAD_COUNTERS)

# Single-character numeral glued to a counter with no space is a different
# word: 구분 (distinction), 사번 (employee number), 오호 (oh!), 일원 (area).
_AMBIGUOUS_GLUED = {
    "원": "구사일",
    "분": "구사",
    "번": "사",
    "호": "구사오",
}

# What may follow a counter. Anything else (시작, 월요일, 분기) means the
# syllables belonged to a longer word.
_SUFFIXES = (
    "에서", "에는", "에도", "에", "부터", "까지", "의", "쯤", "경", "째", "전", "후",
    "이상", "이하", "이나", "이", "가", "은", "는", "을", "를", "로", "으로",
    "마다", "씩", "짜리", "치", "간", "동안", "정도", "만에", "만", "와", "과",
)
_MONEY_SUFFIXES = ("대",)  # 삼십만 원대
_MONEY_LIKE = {"원", "달러", "엔", "위안", "퍼센트", "프로"}

_NATIVE_HOURS = {
    "한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6,
    "일곱": 7, "여덟": 8, "아홉": 9, "열": 10, "열한": 11, "열두": 12,
}
_NATIVE_HOUR_ALT = "|".join(sorted(_NATIVE_HOURS, key=len, reverse=True))
_HOUR_SUFFIXES = (
    "에는", "에도", "에", "부터", "까지", "쯤", "경", "전", "후", "가", "는", "을",
)

_COUNTER_RE = re.compile(
    rf"{_NOT_WORD_BEFORE}(?P<num>{_NUMERAL_START}{_NUMERAL})(?P<sp> ?)(?P<ctr>{_COUNTER_ALT})"
)
_HEAD_COUNTER_RE = re.compile(
    rf"{_NOT_WORD_BEFORE}(?P<num>{_NUMERAL_START}{_NUMERAL})(?P<sp> ?)(?P<ctr>{_HEAD_COUNTER_ALT})"
)
_DAY_RE = re.compile(
    rf"(?P<pre>(?<![0-9])\d{{1,2}}월 ?)(?P<num>{_NUMERAL_START}{_NUMERAL})(?P<sp> ?)일"
)
_HOUR_RE = re.compile(
    rf"{_NOT_WORD_BEFORE}(?P<num>{_NATIVE_HOUR_ALT})(?P<sp> ?)시"
)
# The fractional digits end at a non-Hangul character or a known suffix, so the
# regex itself backtracks off a digit word that is really a particle
# ("일사일오구이고": the final 이 is 이고, not another digit).
_DECIMAL_END = "(?=$|[^가-힣]|" + "|".join(
    sorted((*_SUFFIXES, *_COUNTER_BY_SPOKEN, "배"), key=len, reverse=True)
) + ")"
_DECIMAL_RE = re.compile(
    rf"{_NOT_WORD_BEFORE}(?P<int>{_NUMERAL_START}{_NUMERAL}) ?점 ?(?P<frac>[{''.join(_DIGITS)}]+){_DECIMAL_END}"
)
# Big amounts said without a counter (십오억밖에). 만 needs two syllables before
# it: 이만, 오만, 천만에요 are ordinary words. So are 일조 and 이조.
_BARE_BIG_RE = re.compile(
    rf"{_NOT_WORD_BEFORE}(?P<num>(?=[{_SMALL_CHARS}]+억|[{_SMALL_CHARS}]{{2,}}만|[{_SMALL_CHARS}]*[십백천]조)"
    rf"{_NUMERAL})"
)
_BARE_SUFFIXES = _SUFFIXES + (
    "밖에", "도", "대", "이야", "야", "이다", "인", "이었", "였", "이라", "입니다", "이에요",
)
# Arithmetic needs no counter. Recognition may split 사십일 into 사십 일.
_SPOKEN = rf"[{_SMALL_CHARS}{_BIG_CHARS}](?: ?[{_SMALL_CHARS}{_BIG_CHARS}])*"
_SUM_RE = re.compile(
    rf"{_NOT_WORD_BEFORE}(?P<a>{_SPOKEN})(?P<op> ?(?:더 ?하기|빼기|곱하기|나누기) ?)(?P<b>{_SPOKEN})"
    rf"(?![{_SMALL_CHARS}{_BIG_CHARS}])(?:(?P<is>[은는] ?)(?P<c>{_SPOKEN})(?=$|[^가-힣]|이|야|입|인|지|죠))?"
)
_DIGIT_PERCENT_RE = re.compile(
    r"(?<![0-9.])(?P<num>\d+(?:\.\d+)?) ?(?P<ctr>퍼센트|프로)"
)


class _Parsed:
    __slots__ = ("value", "groups", "remainder")

    def __init__(self, value, groups, remainder):
        self.value = value
        self.groups = groups  # [(big unit char, group value)]
        self.remainder = remainder  # the part below 만


def _parse(text: str) -> _Parsed | None:
    """Parse a Sino-Korean numeral; None when it is not a well-formed number."""
    text = text.replace(" ", "")
    if not text:
        return None
    if any(ch in "영공" for ch in text):
        return _Parsed(0, [], 0) if len(text) == 1 else None

    total = 0
    groups: list[tuple[str, int]] = []
    group = 0
    digit: int | None = None
    last_small = 10**9
    last_big = 10**18
    for ch in text:
        if ch in _DIGITS:
            if digit is not None:
                return None
            digit = _DIGITS[ch]
        elif ch in _SMALL_UNITS:
            unit = _SMALL_UNITS[ch]
            if unit >= last_small:
                return None
            group += (1 if digit is None else digit) * unit
            digit = None
            last_small = unit
        else:
            unit = _BIG_UNITS[ch]
            part = group + (digit or 0)
            if part == 0 or unit >= last_big:
                return None
            total += part * unit
            groups.append((ch, part))
            group, digit = 0, None
            last_small, last_big = 10**9, unit
    remainder = group + (digit or 0)
    total += remainder
    if total == 0:
        return None
    return _Parsed(total, groups, remainder)


def _format(parsed: _Parsed, counter: str) -> str:
    if not parsed.groups:
        n = parsed.value
        if counter == "년" and 1000 <= n <= 9999:
            return str(n)
        # Bus, room and order numbers are names, not quantities.
        return f"{n:,}" if n >= 1000 and counter not in ("번", "호") else str(n)
    parts = []
    for unit, g in parsed.groups:
        parts.append((f"{g // 1000}천" if g >= 1000 and g % 1000 == 0 else str(g)) + unit)
    if parsed.remainder:
        r = parsed.remainder
        parts.append(f"{r:,}" if r >= 1000 else str(r))
    return " ".join(parts)


def _suffix_ok(text: str, end: int, suffixes, extra=()) -> bool:
    if end >= len(text):
        return True
    ch = text[end]
    if not "가" <= ch <= "힣":
        return True
    return any(text.startswith(s, end) for s in (*suffixes, *extra))


def _counter_sub(m: re.Match) -> str:
    text = m.string
    raw = m.group("num")
    num = raw.replace(" ", "")
    counter = m.group("ctr")
    spaced = bool(m.group("sp")) or raw.endswith(" ")

    # A bare 이 is almost always the demonstrative ("이번", "이 층"). The one
    # safe reading is the month, 이월.
    if num == "이" and not (counter == "월" and not spaced):
        return m.group(0)
    if not spaced and len(num) == 1 and num in _AMBIGUOUS_GLUED.get(counter, ""):
        return m.group(0)
    extra = _MONEY_SUFFIXES if counter in _MONEY_LIKE else ()
    if not _suffix_ok(text, m.end(), _SUFFIXES, extra):
        return m.group(0)
    parsed = _parse(num)
    if parsed is None:
        return m.group(0)

    written, attach = _COUNTER_BY_SPOKEN[counter]
    digits = _format(parsed, counter)
    if written is not None:
        return digits + written
    return digits + ("" if attach or not spaced else " ") + counter


def _head_counter_sub(m: re.Match) -> str:
    num = m.group("num").replace(" ", "")
    parsed = _parse(num)
    if parsed is None or parsed.value < 100:
        return m.group(0)
    if not _suffix_ok(m.string, m.end(), _SUFFIXES):
        return m.group(0)
    return _format(parsed, m.group("ctr")) + m.group("ctr")


def _day_sub(m: re.Match) -> str:
    parsed = _parse(m.group("num"))
    if parsed is None or parsed.groups or not 1 <= parsed.value <= 31:
        return m.group(0)
    if not _suffix_ok(m.string, m.end(), _SUFFIXES):
        return m.group(0)
    return f"{m.group('pre')}{parsed.value}일"


def _hour_sub(m: re.Match) -> str:
    if not _suffix_ok(m.string, m.end(), _HOUR_SUFFIXES):
        return m.group(0)
    return f"{_NATIVE_HOURS[m.group('num')]}시"


def _bare_big_sub(m: re.Match) -> str:
    raw = m.group("num")
    end = m.start("num") + len(raw.rstrip())
    parsed = _parse(raw)
    if (parsed is None or raw.strip() in ("백만", "천만")
            or not _suffix_ok(m.string, end, _BARE_SUFFIXES)):
        return raw
    return _format(parsed, "") + raw[len(raw.rstrip()):]


def _sum_sub(m: re.Match) -> str:
    a, b = _parse(m.group("a")), _parse(m.group("b"))
    if a is None or b is None:
        return m.group(0)
    result = f"{_format(a, '')}{m.group('op')}{_format(b, '')}"
    if m.group("c"):
        c = _parse(m.group("c"))
        result += m.group("is") + (_format(c, "") if c else m.group("c"))
    return result


def _decimal_sub(m: re.Match) -> str:
    whole = m.group("int").replace(" ", "")
    if whole == "이":
        return m.group(0)
    parsed = _parse(whole)
    if parsed is None:
        return m.group(0)
    frac = "".join(str(_DIGITS[ch]) for ch in m.group("frac"))
    return f"{_format(parsed, '')}.{frac}"


def _digit_percent_sub(m: re.Match) -> str:
    if not _suffix_ok(m.string, m.end(), _SUFFIXES, _MONEY_SUFFIXES):
        return m.group(0)
    return f"{m.group('num')}%"


def normalize_numbers(text: str) -> str:
    """Return `text` with spoken Korean numbers rewritten as digits."""
    if not text:
        return text
    # Decimals first so their digit words are not read as separate numbers.
    text = _DECIMAL_RE.sub(_decimal_sub, text)
    text = _SUM_RE.sub(_sum_sub, text)
    text = _COUNTER_RE.sub(_counter_sub, text)
    text = _HEAD_COUNTER_RE.sub(_head_counter_sub, text)
    text = _BARE_BIG_RE.sub(_bare_big_sub, text)
    text = _DAY_RE.sub(_day_sub, text)
    text = _HOUR_RE.sub(_hour_sub, text)
    text = _DIGIT_PERCENT_RE.sub(_digit_percent_sub, text)
    return text
