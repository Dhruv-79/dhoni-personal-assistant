import json
import os
import shutil
import unittest

from brain.actions import route_intent, validate
from brain.tool_executor import execute_action, _FILE_ROOTS


class TestActionRouter(unittest.TestCase):
    def test_open_google(self):
        hit = route_intent("open google on my laptop", use_llm=False)
        self.assertEqual(hit["action"], "browser.open")
        self.assertEqual(hit["args"]["site"], "google")
        self.assertEqual(hit["args"]["url"], "https://www.google.com")

    def test_open_youtube_account(self):
        hit = route_intent("open youtube on my account", use_llm=False)
        self.assertEqual(hit["action"], "browser.open")
        self.assertEqual(hit["args"]["site"], "youtube")

    def test_open_gmail(self):
        hit = route_intent("open gmail", use_llm=False)
        self.assertEqual(hit["args"]["site"], "gmail")

    def test_create_folder_called(self):
        hit = route_intent("create a folder on desktop named Projects", use_llm=False)
        self.assertEqual(hit["action"], "files.create_folder")
        self.assertEqual(hit["args"]["name"], "Projects")
        self.assertEqual(hit["args"]["parent"], "desktop")

    def test_create_folder_alt_order(self):
        hit = route_intent("make a folder called Work Files on the desktop", use_llm=False)
        self.assertEqual(hit["action"], "files.create_folder")
        self.assertEqual(hit["args"]["name"], "Work Files")

    def test_open_app(self):
        hit = route_intent("open notepad", use_llm=False)
        self.assertEqual(hit["action"], "app.open")
        self.assertEqual(hit["args"]["app"], "notepad")

    def test_plain_chat_not_routed(self):
        self.assertIsNone(route_intent("what is the capital of France", use_llm=False))
        self.assertIsNone(route_intent("tell me a joke", use_llm=False))
        self.assertIsNone(route_intent("open question about life", use_llm=False))

    def test_validate_rejects_bad_urls(self):
        self.assertIsNone(validate({"action": "browser.open",
                                    "args": {"site": "evil", "url": "https://evil.example"}}))
        self.assertIsNone(validate({"action": "browser.open",
                                    "args": {"site": "google", "url": "http://google.com"}}))
        self.assertIsNone(validate({"action": "browser.open",
                                    "args": {"site": "google", "url": "file:///C:/Windows"}}))


class TestActionExecutor(unittest.TestCase):
    def test_bad_folder_names_rejected(self):
        for bad in ("..", "a/b", 'a"b', "con:", "", "   "):
            r = execute_action("files.create_folder", {"name": bad, "parent": "desktop"})
            self.assertFalse(r["ok"], f"expected reject for {bad!r}")

    def test_unknown_parent_rejected(self):
        r = execute_action("files.create_folder", {"name": "x", "parent": "C:\\"})
        self.assertFalse(r["ok"])

    def test_create_folder_success_and_cleanup(self):
        name = "dhoni_selftest_a1"
        root = _FILE_ROOTS["desktop"]
        path = os.path.join(root, name)
        shutil.rmtree(path, ignore_errors=True)
        r = execute_action("files.create_folder", {"name": name, "parent": "desktop"})
        try:
            self.assertTrue(r["ok"], r.get("detail"))
            self.assertTrue(os.path.isdir(path))
        finally:
            shutil.rmtree(path, ignore_errors=True)

    def test_duplicate_folder_rejected(self):
        name = "dhoni_selftest_dup"
        root = _FILE_ROOTS["desktop"]
        path = os.path.join(root, name)
        os.makedirs(path, exist_ok=True)
        try:
            r = execute_action("files.create_folder", {"name": name, "parent": "desktop"})
            self.assertFalse(r["ok"])
        finally:
            shutil.rmtree(path, ignore_errors=True)

    def test_unknown_action(self):
        r = execute_action("system.shutdown", {})
        self.assertFalse(r["ok"])

    def test_browser_rejects_non_https(self):
        r = execute_action("browser.open", {"site": "google", "url": "http://google.com"})
        self.assertFalse(r["ok"])


if __name__ == "__main__":
    unittest.main()
