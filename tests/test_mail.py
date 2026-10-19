"""B1 mail check: classification, parsing, not-configured path (no network)."""
import unittest
from email.message import EmailMessage

import brain.mail_check as mc


def _msg(subject="Project deadline moved", sender="boss@work.com",
         list_unsub=None, body="Hi, please confirm by Friday."):
    m = EmailMessage()
    m["Subject"] = subject
    m["From"] = sender
    m["Date"] = "Sun, 19 Oct 2026 10:00:00 +0530"
    if list_unsub:
        m["List-Unsubscribe"] = list_unsub
    m.set_content(body)
    return m


class TestClassify(unittest.TestCase):
    def test_real_mail(self):
        self.assertEqual(mc.classify(_msg()), "mail")

    def test_promo_by_subject(self):
        self.assertEqual(mc.classify(_msg(subject="Flash sale! 40% off everything")), "promo")
        self.assertEqual(mc.classify(_msg(subject="Your weekly newsletter digest")), "promo")

    def test_promo_by_sender(self):
        self.assertEqual(mc.classify(_msg(sender="no-reply@shop.example")), "promo")
        self.assertEqual(mc.classify(_msg(sender="notifications@service.example")), "promo")

    def test_promo_by_list_unsubscribe(self):
        self.assertEqual(mc.classify(_msg(list_unsub="<https://x.example/u>")), "promo")


class TestParse(unittest.TestCase):
    def test_parse_msg_fields(self):
        raw = _msg(body="Hello there,\nplease review the attached report.\nRegards").as_bytes()
        m = mc._parse_msg(raw)
        self.assertEqual(m["subject"], "Project deadline moved")
        self.assertEqual(m["sender_email"], "boss@work.com")
        self.assertIn("please review", m["snippet"])
        self.assertEqual(m["kind"], "mail")
        self.assertTrue(m["date"].startswith("2026-10-19"))

    def test_body_html_stripped(self):
        raw = _msg().as_bytes().replace(b"Hi, please confirm by Friday.",
                                        b"<p>Hi, <b>please</b> confirm &amp; reply</p>")
        m = mc._parse_msg(raw)
        self.assertNotIn("<p>", m["snippet"])
        self.assertIn("please confirm", m["snippet"])


class TestNoCreds(unittest.TestCase):
    def test_read_mail_without_credentials(self):
        import brain.vault_manager as vm
        saved = vm.get_secret
        vm.get_secret = lambda k: None
        try:
            r = mc.read_mail(brief_fn=lambda msgs, skipped: "unused")
        finally:
            vm.get_secret = saved
        self.assertFalse(r["ok"])
        self.assertIn("not have mail credentials", r["spoken"])


if __name__ == "__main__":
    unittest.main()
