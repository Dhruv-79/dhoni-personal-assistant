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


class TestTasksBoard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_task_creates_and_stores(self):
        self.assertTrue(notes.add_task("buy milk", base=self.base))
        text = notes.read_tasks(base=self.base)
        self.assertIn(notes.TASKS_HEADER, text)
        self.assertIn("- [ ] buy milk", text)

    def test_add_task_dedupe_case_insensitive(self):
        self.assertTrue(notes.add_task("Buy Milk", base=self.base))
        self.assertFalse(notes.add_task("buy milk", base=self.base))
        text = notes.read_tasks(base=self.base)
        self.assertEqual(text.lower().count("buy milk"), 1)

    def test_add_task_empty_rejected(self):
        self.assertFalse(notes.add_task("", base=self.base))
        self.assertFalse(notes.add_task("   ", base=self.base))

    def test_promote_moves_line_to_tasks(self):
        line = "- [2026-12-10 09:00] a@b.c - Reply to boss"
        notes.append_mails("personal", [
            {"account": "personal", "sender_email": "a@b.c",
             "subject": "Reply to boss",
             "date": "Wed, 10 Dec 2026 09:00:00 +0530",
             "kind": "mail", "snippet": ""}], base=self.base)
        # grab the stored line so strip/format match exactly
        stored = [l for l in notes.read_note("personal", base=self.base).splitlines()
                  if "Reply to boss" in l]
        self.assertTrue(stored, "mail line should exist before promote")
        self.assertTrue(notes.promote_from_note("personal", stored[0], base=self.base))
        self.assertNotIn("Reply to boss", notes.read_note("personal", base=self.base))
        self.assertIn("Reply to boss", notes.read_tasks(base=self.base))

    def test_promote_missing_line_false(self):
        notes.ensure_tasks(base=self.base)
        self.assertFalse(notes.promote_from_note(
            "personal", "- [2026-01-01 00:00] x@y.z - ghost", base=self.base))

    def test_promote_non_bullet_false(self):
        self.assertFalse(notes.promote_from_note(
            "personal", "# Personal", base=self.base))

    def test_purge_expired_drops_old_keeps_new(self):
        notes.append_mails("personal", [
            {"account": "personal", "sender_email": "old@x.com",
             "subject": "Old mail",
             "date": "Mon, 01 Dec 2026 10:00:00 +0530",
             "kind": "mail", "snippet": ""}], base=self.base)
        # overwrite the line with a >48h-old timestamp matching _MAIL_LINE
        p = notes.note_path("personal", base=self.base)
        with open(p, "a", encoding="utf-8") as f:
            f.write("- [2026-12-08 09:00] old@x.com - Stale subject\n")
        with open(p, "a", encoding="utf-8") as f:
            f.write("- [2026-12-10 09:00] new@x.com - Fresh subject\n")
        import datetime
        removed = notes.purge_expired(base=self.base,
                                      now=datetime.datetime(2026, 12, 10, 12, 0))
        text = notes.read_note("personal", base=self.base)
        self.assertGreaterEqual(removed, 1)
        self.assertNotIn("Stale subject", text)
        self.assertIn("Fresh subject", text)

    def test_purge_keeps_important_section(self):
        notes.set_important("personal", "2026-12-01",
                            ["boss@x.com - Old important"], base=self.base)
        import datetime
        removed = notes.purge_expired(base=self.base,
                                      now=datetime.datetime(2026, 12, 10, 12, 0))
        self.assertEqual(removed, 0)
        self.assertIn("Old important", notes.read_note("personal", base=self.base))


if __name__ == "__main__":
    unittest.main()
