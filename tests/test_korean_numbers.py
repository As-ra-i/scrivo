"""Tests for spoken-number to digits conversion."""
import unittest

from scrivo.korean_numbers import normalize_numbers


class TestConverts(unittest.TestCase):
    def check(self, spoken, written):
        self.assertEqual(normalize_numbers(spoken), written)

    def test_money(self):
        self.check("사십이만 원에 샀는데", "42만 원에 샀는데")
        self.check("삼십만 원대로 떨어졌어", "30만 원대로 떨어졌어")
        self.check("삼억 오천만 원이 됐어", "3억 5천만 원이 됐어")
        self.check("오십만 원, 이백오십만 원", "50만 원, 250만 원")
        self.check("삼천이백 원짜리 커피", "3,200 원짜리 커피")
        self.check("천 원짜리", "1,000 원짜리")

    def test_bare_big_unit_is_left_alone(self):
        self.check("만 원만 줘", "만 원만 줘")

    def test_percent(self):
        self.check("십이 퍼센트 늘어서", "12% 늘어서")
        self.check("12 퍼센트 올랐어", "12% 올랐어")
        self.check("영 점 오 퍼센트 올랐어", "0.5% 올랐어")

    def test_dates_and_times(self):
        self.check("이천이십육년 십일월 일일에 시작해", "2026년 11월 1일에 시작해")
        self.check("삼월 이십일 오후", "3월 20일 오후")
        self.check("이십일 이후에 와", "이십일 이후에 와")  # 21 or the 20th: unknown
        self.check("십이월 이십오일", "12월 25일")
        self.check("이월 십사일", "2월 14일")
        self.check("오분 뒤에 십오 분 뒤", "5분 뒤에 15분 뒤")
        self.check("세 시 반에 보자", "3시 반에 보자")
        self.check("열두 시에 만나", "12시에 만나")

    def test_counts_and_ordinals(self):
        self.check("백이십삼 번 버스", "123번 버스")
        self.check("백 명이 왔고 삼천 개를 팔았어", "100명이 왔고 3,000개를 팔았어")
        self.check("일 년 전에", "1년 전에")

    def test_amounts_sums_and_numbers_from_real_dictation(self):
        for spoken, written in [
            ("이십억 원을 송금해줬어.", "20억 원을 송금해줬어."),
            ("남은 건 십오억밖에 없었지.", "남은 건 15억밖에 없었지."),
            ("삼억 오천만 정도야", "3억 5천만 정도야"),
            ("삼천만 있으면 돼", "3천만 있으면 돼"),
            ("삼만 원 보내줘.", "3만 원 보내줘."),
            ("이천칠백삼십칠번 타면 되겠다.", "2737번 타면 되겠다."),
            ("사십일 더하기 십육은 육십일 맞나?", "41 더하기 16은 61 맞나?"),
            ("사십 일 더 하기 십육은 육십 일 맞나?", "41 더 하기 16은 61 맞나?"),
            ("삼 곱하기 사는 십이야", "3 곱하기 4는 12야"),
        ]:
            with self.subTest(spoken=spoken):
                self.check(spoken, written)

    def test_words_that_look_like_big_numbers(self):
        for text in ("천만에요", "천만다행이야", "백만장자", "이만 갈게", "오만한 태도", "일조했어",
                     "좋은 추억이야", "기억 안 나", "억울해", "빵을 더하기로 했어", "이 더하기는 뭐야"):
            with self.subTest(text=text):
                self.check(text, text)

    def test_decimals(self):
        self.check("삼 점 일사", "3.14")
        self.check("삼 점 일사일오구이고 끝", "3.14159이고 끝")


class TestLeavesWordsAlone(unittest.TestCase):
    def test_homographs_and_plain_speech(self):
        for text in [
            "이번 주에 이 번호로 연락해",
            "구분이 어렵다 사번을 알려줘",
            "오시는 길과 일시 정지",
            "한 시간 동안 한 시대를 이야기했다",
            "사분기 실적과 월요일 일정",
            "구원이 필요해 서울 일원에서",
            "할 일 시작하자 삼 시간 걸려",
            "세 명이 와서 사과 열두 개를 먹었어",
            "오 점 이상이야",
            "점수는 삼 점 슛",
            "이 층에서 내렸어",
            "I paid forty-two dollars",
            "",
        ]:
            with self.subTest(text=text):
                self.assertEqual(normalize_numbers(text), text)

    def test_existing_digits_are_untouched(self):
        text = "2026년 12월 25일 오후 3시에 42만 원"
        self.assertEqual(normalize_numbers(text), text)

    def test_idempotent(self):
        once = normalize_numbers("사십이만 원에 삼월 이십일 십이 퍼센트")
        self.assertEqual(normalize_numbers(once), once)


if __name__ == "__main__":
    unittest.main()
