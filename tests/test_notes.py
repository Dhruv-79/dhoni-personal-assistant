"""B2 sticky-note store: dedupe, sections, per-account stems (no network)."""
import os
import tempfile
import unittest

from brain import notes


def _mail(account="personal", sender="a@example.com", subject="Hello",
          date="Sun, 19 Oct 2026 10:00:00 +0530"):
    return {"account": account, "sender_email": sender, "subject": subject,
            "date": date, "kind": "mail", "snippet": ""}


class TestNotesStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_account_mapping_stems(self):
        self.assertEqual(notes.ACCOUNT_NOTES["personal"][0], "personal")
        self.assertEqual(notes.ACCOUNT_NOTES["work"][0], "professional")

    def test_append_and_dedupe(self):
        added = notes.append_mails("personal", [_mail()], base=self.base)
        self.assertEqual(added, 1)
        again = notes.append_mails("personal", [_mail()], base=self.base)
        self.assertEqual(again, 0)                       # duplicate ignored
        text = notes.read_note("personal", base=self.base)
        self.assertIn("# Personal", text)
        self.assertIn("a@example.com", text)
        self.assertIn("Hello", text)
        self.assertIn(notes.SECTION_NEW, text)

    def test_new_mails_on_top_and_cap(self):
        mails = [_mail(subject=f"S{i}", sender=f"s{i}@x.example")
                 for i in range(6)]
        notes.append_mails("personal", mails[:3], base=self.base)
        notes.append_mails("personal", mails[3:], base=self.base)
        text = notes.read_note("personal", base=self.base)
        self.assertLess(text.index("S5"), text.index("S0"))  # newest first
        big = [_mail(subject=f"B{i}", sender=f"b{i}@x.example")
               for i in range(notes._NEW_CAP + 10)]
        notes.append_mails("professional", big, base=self.base)
        text2 = notes.read_note("professional", base=self.base)
        body = text2.split(notes.SECTION_NEW)[1]
        self.assertEqual(body.count("- ["), notes._NEW_CAP)  # capped

    def test_set_important_replaces(self):
        notes.set_important("professional", "2026-10-20",
                            ["boss@work.com - Contract review"],
                            base=self.base)
        notes.set_important("professional", "2026-10-21",
                            ["hr@work.com - Leave approval"],
                            base=self.base)
        text = notes.read_note("professional", base=self.base)
        self.assertIn("Leave approval", text)
        self.assertNotIn("Contract review", text)
        self.assertIn(notes.SECTION_IMPORTANT, text)
        self.assertIn("# Professional", text)

    def test_empty_append(self):
        self.assertEqual(notes.append_mails("personal", [], base=self.base), 0)

    def test_read_missing_note(self):
        self.assertEqual(notes.read_note("nope", base=self.base), "")


if __name__ == "__main__":
    unittest.main()
