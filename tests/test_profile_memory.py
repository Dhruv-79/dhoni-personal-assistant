"""C1 Obsidian memory bridge: raw append, wiki rebuild (mocked LLM), routing."""
import os
import tempfile
import unittest

from brain import profile_memory as pm
from brain.actions import route_intent


class TestProfileMemory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_remember_appends_and_dedupes(self):
        self.assertTrue(pm.remember("I prefer tea over coffee", base=self.base))
        self.assertFalse(pm.remember("I prefer tea over coffee", base=self.base))
        raw = pm.raw_text(base=self.base)
        self.assertIn("- I prefer tea over coffee", raw)
        self.assertIn("# Raw facts", raw)

    def test_remember_empty_false(self):
        self.assertFalse(pm.remember("   ", base=self.base))
        self.assertFalse(pm.remember(None, base=self.base))

    def test_load_profile_missing(self):
        self.assertEqual(pm.load_profile(base=self.base), "")
        self.assertIn("I do not have a profile on you yet",
                      pm.show_profile(base=self.base))
        self.assertEqual(pm.profile_block(base=self.base), "")

    def test_rebuild_profile_with_mock_llm(self):
        pm.remember("prefers tea", base=self.base)
        pm.remember("hates morning meetings", base=self.base)
        ok, msg = pm.rebuild_profile(
            base=self.base,
            llm_fn=lambda p: "# Profile\n## About\n- student\n## Preferences\n- prefers tea")
        self.assertTrue(ok)
        self.assertIn("2 facts", msg)
        prof = pm.load_profile(base=self.base)
        self.assertIn("# Profile", prof)
        self.assertIn("prefers tea", prof)
        # block is capped and labelled
        block = pm.profile_block(base=self.base)
        self.assertIn("Profile of Dhruv", block)

    def test_rebuild_profile_no_facts(self):
        ok, msg = pm.rebuild_profile(base=self.base, llm_fn=lambda p: "x")
        self.assertFalse(ok)
        self.assertIn("Nothing to distill", msg)

    def test_show_profile_caps(self):
        pm.remember("fact", base=self.base)
        pm.rebuild_profile(base=self.base, llm_fn=lambda p: "# Profile\n" + ("x" * 2000))
        out = pm.show_profile(base=self.base)
        self.assertLessEqual(len(out), pm._SHOW_CAP + 50)
        self.assertIn("Obsidian", out)


class TestMemoryRouting(unittest.TestCase):
    def test_remember_phrases(self):
        for text in ("remember that I prefer tea",
                     "note that deadlines scare me",
                     "my name is Dhruv",
                     "don't forget my charger"):
            hit = route_intent(text, use_llm=False)
            self.assertIsNotNone(hit, text)
            self.assertEqual(hit["action"], "memory.remember", text)
            self.assertTrue(hit["args"]["text"], text)

    def test_remember_not_stealing_tasks(self):
        hit = route_intent("remind me to buy milk", use_llm=False)
        self.assertEqual(hit["action"], "notes.add_task")
        hit = route_intent("don't forget to lock the door", use_llm=False)
        self.assertEqual(hit["action"], "notes.add_task")

    def test_show_profile_phrases(self):
        for text in ("what do you know about me",
                     "tell me what you know about me",
                     "show my profile"):
            hit = route_intent(text, use_llm=False)
            self.assertIsNotNone(hit, text)
            self.assertEqual(hit["action"], "memory.show", text)

    def test_update_profile_phrases(self):
        for text in ("update your profile",
                     "update what you know about me",
                     "rebuild your profile"):
            hit = route_intent(text, use_llm=False)
            self.assertIsNotNone(hit, text)
            self.assertEqual(hit["action"], "memory.update", text)

    def test_validate_rejects_empty_remember(self):
        from brain.actions import validate
        self.assertIsNone(validate({"action": "memory.remember",
                                    "args": {"text": " "}}))


if __name__ == "__main__":
    unittest.main()
