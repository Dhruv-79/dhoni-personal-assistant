"""B2 digest + trickle: idempotency, mapping, no-creds path, catch-up (mocked)."""
import os
import tempfile
import unittest
from datetime import datetime
from unittest import mock

from brain import digest, notes


def _mail(account, sender, subject="Update", kind="mail"):
    return {"account": account, "sender_email": sender, "subject": subject,
            "date": "Mon, 20 Oct 2026 08:00:00 +0530", "kind": kind,
            "snippet": ""}


def _fetch_factory(by_user):
    def fetch(user, pw, since_days=2, **kw):
        return by_user.get(user, []), None
    return fetch


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.notes_dir = os.path.join(t, "notes")
        self.digest_dir = os.path.join(t, "digests")
        self.done_dir = os.path.join(t, "digests", ".done")
        os.makedirs(self.notes_dir)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, now=None, fetch=None, brief=None):
        return digest.run_digest(now=now or datetime(2026, 10, 20, 9, 35),
                                 fetch_fn=fetch,
                                 brief_fn=brief or (lambda m, s: "Brief."),
                                 digest_dir=self.digest_dir,
                                 done_dir=self.done_dir,
                                 note_dir=self.notes_dir)


class TestTimeLogic(unittest.TestCase):
    def test_due_before_and_after(self):
        cfg = {"digest_hour": 9, "digest_minute": 30}
        self.assertFalse(digest.digest_due(datetime(2026, 10, 20, 9, 29), cfg))
        self.assertTrue(digest.digest_due(datetime(2026, 10, 20, 9, 30), cfg))
        self.assertTrue(digest.digest_due(datetime(2026, 10, 20, 14, 0), cfg))

    def test_catchup_needs_missed_marker(self):
        cfg = {"digest_hour": 9, "digest_minute": 30}
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(digest.catchup_needed(datetime(2026, 10, 20, 14, 0),
                                                  cfg, done_dir=t))
            self.assertFalse(digest.catchup_needed(datetime(2026, 10, 20, 8, 0),
                                                   cfg, done_dir=t))
            digest._mark_done("2026-10-20", done_dir=t)
            self.assertFalse(digest.catchup_needed(datetime(2026, 10, 20, 14, 0),
                                                   cfg, done_dir=t))


class TestRunDigest(_Tmp):
    def test_not_due_skips(self):
        r = digest.run_digest(now=datetime(2026, 10, 20, 8, 0),
                              brief_fn=lambda m, s: "",
                              digest_dir=self.digest_dir,
                              done_dir=self.done_dir,
                              note_dir=self.notes_dir)
        self.assertTrue(r["skipped"])
        self.assertEqual(r["reason"], "not due yet")
        self.assertFalse(os.path.exists(os.path.join(self.digest_dir,
                                                     "2026-10-20.md")))

    def test_no_creds_honest_file_and_idempotent(self):
        with mock.patch("brain.vault_manager.get_secret", return_value=None):
            r1 = self._run()
        self.assertFalse(r1["skipped"])
        self.assertFalse(r1["configured"])
        path = os.path.join(self.digest_dir, "2026-10-20.md")
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("not configured", text)
        r2 = self._run()
        self.assertTrue(r2["skipped"])
        self.assertEqual(r2["reason"], "already done")

    def test_mapping_and_promos(self):
        by_user = {
            "me@gmail.com": [_mail("personal", "friend@mail.com", "Trip plans"),
                             _mail("personal", "deals@shop.com", "Flash sale 40% off",
                                   kind="promo")],
            "me@work.com": [_mail("work", "boss@work.com", "Deadline Friday")],
        }
        secrets = {"mail_personal_user": "me@gmail.com",
                   "mail_personal_app_password": "x",
                   "mail_work_user": "me@work.com",
                   "mail_work_app_password": "y"}

        def gs(key):
            return secrets.get(key)

        with mock.patch("brain.vault_manager.get_secret", side_effect=gs):
            r = self._run(fetch=_fetch_factory(by_user))
        self.assertTrue(r["ok"])
        self.assertEqual(r["counts"]["mails"], 2)
        self.assertEqual(r["counts"]["promos_skipped"], 1)
        pers = notes.read_note("personal", base=self.notes_dir)
        prof = notes.read_note("professional", base=self.notes_dir)
        self.assertIn("Trip plans", pers)
        self.assertIn("boss@work.com", prof)
        self.assertNotIn("Flash sale", pers)                 # promo filtered
        self.assertIn(notes.SECTION_IMPORTANT, pers)
        with open(os.path.join(self.digest_dir, "2026-10-20.md"),
                  encoding="utf-8") as f:
            dtext = f.read()
        self.assertIn("Trip plans", dtext)
        self.assertIn("Deadline Friday", dtext)

    def test_trickle_dedupe(self):
        by_user = {"me@gmail.com": [_mail("personal", "a@b.c", "News")]}
        secrets = {"mail_personal_user": "me@gmail.com",
                   "mail_personal_app_password": "x"}
        with mock.patch("brain.vault_manager.get_secret",
                        side_effect=lambda k: secrets.get(k)):
            t1 = digest.run_trickle(fetch_fn=_fetch_factory(by_user),
                                    note_dir=self.notes_dir)
            t2 = digest.run_trickle(fetch_fn=_fetch_factory(by_user),
                                    note_dir=self.notes_dir)
        self.assertEqual(t1["added"].get("personal"), 1)
        self.assertEqual(t2["added"].get("personal"), 0)

    def test_total_fetch_failure_not_marked_done(self):
        """Dec 15 bug: errors + 0 mails marked done -> never retried."""
        def bad_fetch(user, pw, since_days=2, **kw):
            return [], "IMAP timeout"
        with mock.patch("brain.vault_manager.get_secret", return_value="x"):
            r = self._run(fetch=bad_fetch)
        self.assertFalse(r["ok"])
        self.assertFalse(r["skipped"])
        self.assertIn("not marked done", r.get("reason", ""))
        self.assertFalse(os.path.exists(
            os.path.join(self.done_dir, "2026-10-20.done")))
        # catchup can still run later same day
        self.assertTrue(digest.catchup_needed(
            datetime(2026, 10, 20, 14, 0), done_dir=self.done_dir))


if __name__ == "__main__":
    unittest.main()
