import unittest

from scrivo import release_check as rc

APPCAST = b"""<?xml version="1.0"?>
<rss xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle" version="2.0">
<channel>
<item><title>1.1.0</title><sparkle:version>11</sparkle:version>
<sparkle:shortVersionString>1.1.0</sparkle:shortVersionString></item>
<item><title>1.10.0</title><enclosure url="x" sparkle:shortVersionString="1.10.0" sparkle:version="20"/></item>
<item><title>1.9.2</title><sparkle:shortVersionString>1.9.2</sparkle:shortVersionString></item>
</channel></rss>"""


class TestParse(unittest.TestCase):
    def test_numeric_order(self):
        self.assertGreater(rc.parse_version("1.10.0"), rc.parse_version("1.9.2"))
        self.assertEqual(rc.parse_version("1.2"), rc.parse_version("1.2.0"))
        self.assertEqual(rc.parse_version("v2.0b1"), (2,))
        self.assertIsNone(rc.parse_version("beta"))

    def test_latest_from_appcast(self):
        self.assertEqual(rc.latest_from_appcast(APPCAST), "1.10.0")


class TestCheck(unittest.TestCase):
    def test_newer(self):
        result = rc.check(current="1.1.0", fetch=lambda url: APPCAST)
        self.assertEqual((result.status, result.latest), (rc.STATUS_NEWER, "1.10.0"))

    def test_current(self):
        result = rc.check(current="1.10.0", fetch=lambda url: APPCAST)
        self.assertEqual(result.status, rc.STATUS_CURRENT)

    def test_failure_is_unknown_not_current(self):
        def boom(url):
            raise OSError("offline")
        for fetch in (boom, lambda url: b"<html>404</html>", lambda url: b"not xml"):
            result = rc.check(current="1.1.0", fetch=fetch)
            self.assertEqual(result.status, rc.STATUS_UNKNOWN)
            self.assertIsNone(result.latest)


if __name__ == "__main__":
    unittest.main()
