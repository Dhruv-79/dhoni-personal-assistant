"""Wake reliability suite (user obs 2026-10-19: "MAHI not always responsive").

Regression-locks the false-wake fixes:
- direct wake needs the mah[iy] core (no bare "my he" on PARTIAL probes)
- "my he" accepted only as a FULL vosk result
- fusion EN token never matches bare "my" / "may he"
"""
import unittest

from gateway.listen_daemon import (WAKE_RE, WAKE_FULL_RE, EN_MAHI_RE,
                                   HI_MAR_RE, HI_MAHI_RE, strip_wake)


def wake(text, is_full=False):
    """Mirror of the daemon's direct-wake check."""
    return bool(WAKE_RE.search(text)) or (is_full and bool(WAKE_FULL_RE.search(text)))


class TestDirectWake(unittest.TestCase):
    def test_real_mahi(self):
        for t in ("mahi", "MAHI", "Mahi,", "mahendra", "mahe", "hey mahi there"):
            self.assertTrue(wake(t), t)

    def test_mangling_full_result_only(self):
        self.assertTrue(wake("my he", is_full=True))
        self.assertFalse(wake("my he", is_full=False))   # truncated partial

    def test_english_no_wake(self):
        for t in ("my health", "my hero", "my head hurts", "maybe later",
                  "because that", "huh", "hum", "her", "what", "obama",
                  "may he live long", "my husband"):
            self.assertFalse(wake(t, is_full=True), t)   # even as FULL results


class TestFusionTokens(unittest.TestCase):
    def test_en_token_requires_mahi_core(self):
        for t in ("my name is", "my health", "may he come", "yes sir",
                  "i am going", "the man is here"):
            self.assertFalse(EN_MAHI_RE.search(t), t)

    def test_en_token_catches_manglings(self):
        for t in ("mahi mar raha", "mahe", "morry", "mohe"):
            self.assertTrue(EN_MAHI_RE.search(t), t)

    def test_hindi_tokens_still_work(self):
        self.assertTrue(HI_MAR_RE.search("मर रहा है"))
        self.assertTrue(HI_MAHI_RE.search("मही"))


class TestStripWake(unittest.TestCase):
    def test_mahi_stripped(self):
        self.assertEqual(strip_wake("mahi open google"), "open google")
        self.assertEqual(strip_wake("MAHI, what time is it"), "what time is it")

    def test_mangling_stripped_from_full_wake(self):
        self.assertEqual(strip_wake("my he delete report"), "delete report")

    def test_plain_text_untouched(self):
        self.assertEqual(strip_wake("my health checkup"), "my health checkup")
        self.assertEqual(strip_wake("hello there"), "hello there")

    def test_ack_echo_always_stripped(self):
        self.assertEqual(strip_wake("Yes boss lets get to work what time is it"),
                         "what time is it")


if __name__ == "__main__":
    unittest.main()
