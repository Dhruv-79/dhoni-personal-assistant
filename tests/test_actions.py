import json
import os
import shutil
import tempfile
import unittest

from brain.actions import route_intent, validate, requires_confirmation, confirm_prompt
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

    def test_notes_show_variants(self):
        for q in ("show me notes", "show my notes", "open the sticky notes",
                  "bring up my notes", "display notes"):
            hit = route_intent(q, use_llm=False)
            self.assertIsNotNone(hit, q)
            self.assertEqual(hit["action"], "notes.show", q)

    def test_notes_hide_variants(self):
        for q in ("hide notes", "close my notes", "dismiss the sticky notes",
                  "put away notes", "remove my notes"):
            hit = route_intent(q, use_llm=False)
            self.assertIsNotNone(hit, q)
            self.assertEqual(hit["action"], "notes.hide", q)

    def test_notes_beat_file_delete(self):
        # "remove notes" must never become files.delete
        hit = route_intent("remove notes", use_llm=False)
        self.assertEqual(hit["action"], "notes.hide")

    def test_validate_notes_passthrough(self):
        self.assertEqual(validate({"action": "notes.show", "args": {}})["action"],
                         "notes.show")
        self.assertEqual(validate({"action": "notes.hide", "args": {}})["action"],
                         "notes.hide")
        self.assertEqual(validate({"action": "notes.important", "args": {}})["action"],
                         "notes.important")

    def test_board_show_phrases(self):
        for q in ("open work", "show my tasks", "show the tasks",
                  "open my todo list", "bring up work"):
            hit = route_intent(q, use_llm=False)
            self.assertIsNotNone(hit, q)
            self.assertEqual(hit["action"], "notes.show", q)

    def test_add_task_phrases(self):
        for q, expect in (
                ("remind me to call mom", "call mom"),
                ("add task buy milk", "buy milk"),
                ("todo: file taxes", "file taxes"),
                ("don't forget to water plants", "water plants")):
            hit = route_intent(q, use_llm=False)
            self.assertIsNotNone(hit, q)
            self.assertEqual(hit["action"], "notes.add_task", q)
            self.assertIn(expect, hit["args"]["text"], q)

    def test_add_task_validate(self):
        ok = validate({"action": "notes.add_task", "args": {"text": "x"}})
        self.assertEqual(ok["action"], "notes.add_task")
        self.assertIsNone(validate({"action": "notes.add_task", "args": {}}))

    def test_important_phrases(self):
        for q in ("this is important", "mark this as important",
                  "move it to work", "add this to tasks"):
            hit = route_intent(q, use_llm=False)
            self.assertIsNotNone(hit, q)
            self.assertEqual(hit["action"], "notes.important", q)

    def test_show_beats_add_task(self):
        # "remind me to show my tasks" opens the board, not a task
        hit = route_intent("show my tasks", use_llm=False)
        self.assertEqual(hit["action"], "notes.show")

    def test_move_to_work_not_files_move(self):
        hit = route_intent("move it to work", use_llm=False)
        self.assertEqual(hit["action"], "notes.important")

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


class TestA2Router(unittest.TestCase):
    def test_delete_simple(self):
        hit = route_intent("delete report.pdf", use_llm=False)
        self.assertEqual(hit["action"], "files.delete")
        self.assertEqual(hit["args"]["name"], "report.pdf")

    def test_delete_with_root(self):
        hit = route_intent("delete the file report from documents", use_llm=False)
        self.assertEqual(hit["args"]["name"], "report")
        self.assertEqual(hit["args"]["root"], "documents")

    def test_delete_multiword_name(self):
        hit = route_intent("delete DHONI Test A1", use_llm=False)
        self.assertEqual(hit["args"]["name"], "DHONI Test A1")

    def test_delete_needs_confirmation(self):
        hit = route_intent("delete report.pdf", use_llm=False)
        self.assertTrue(requires_confirmation(hit))
        self.assertIn("report.pdf", confirm_prompt(hit))

    def test_rename(self):
        hit = route_intent("rename report.pdf to final.pdf", use_llm=False)
        self.assertEqual(hit["action"], "files.rename")
        self.assertEqual(hit["args"]["name"], "report.pdf")
        self.assertEqual(hit["args"]["new_name"], "final.pdf")
        self.assertFalse(requires_confirmation(hit))

    def test_move(self):
        hit = route_intent("move report to documents", use_llm=False)
        self.assertEqual(hit["action"], "files.move")
        self.assertEqual(hit["args"]["name"], "report")
        self.assertEqual(hit["args"]["dest"], "documents")

    def test_copy(self):
        hit = route_intent("copy report to downloads", use_llm=False)
        self.assertEqual(hit["action"], "files.copy")
        self.assertEqual(hit["args"]["dest"], "downloads")

    def test_rename_beats_move(self):
        # both phrased "X to Y" - rename must win
        hit = route_intent("rename old name to new name", use_llm=False)
        self.assertEqual(hit["action"], "files.rename")

    def test_validate_rejects_bad_dest(self):
        hit = validate({"action": "files.move", "args": {"name": "x", "dest": "system32"}})
        self.assertIsNone(hit)

    def test_read_mail_route(self):
        for q in ("read my mail", "check my emails", "check my inbox",
                  "any new mail?", "do I have any unread mail"):
            hit = route_intent(q, use_llm=False)
            self.assertIsNotNone(hit, q)
            self.assertEqual(hit["action"], "mail.read", q)

    def test_open_gmail_still_browser(self):
        # "open gmail" is the web inbox (A1 live behavior), not the IMAP check
        hit = route_intent("open gmail", use_llm=False)
        self.assertEqual(hit["action"], "browser.open")


class TestA2Executor(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="dhoni_a2_")
        self.roots = {k: os.path.join(self.td, k.capitalize())
                      for k in ("desktop", "documents", "downloads")}
        for p in self.roots.values():
            os.makedirs(p)
        self.file = os.path.join(self.roots["desktop"], "report.pdf")
        with open(self.file, "w") as f:
            f.write("x")

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_delete_to_trash(self):
        r = execute_action("files.delete", {"name": "report.pdf", "root": "desktop"},
                           roots=self.roots)
        self.assertTrue(r["ok"])
        self.assertFalse(os.path.exists(self.file))
        self.assertIn("trash", r["detail"])

    def test_rename(self):
        r = execute_action("files.rename", {"name": "report.pdf", "new_name": "final.pdf"},
                           roots=self.roots)
        self.assertTrue(r["ok"])
        self.assertTrue(os.path.exists(os.path.join(self.roots["desktop"], "final.pdf")))

    def test_move(self):
        r = execute_action("files.move", {"name": "report.pdf", "dest": "documents"},
                           roots=self.roots)
        self.assertTrue(r["ok"])
        self.assertTrue(os.path.exists(os.path.join(self.roots["documents"], "report.pdf")))

    def test_copy_leaves_source(self):
        r = execute_action("files.copy", {"name": "report.pdf", "dest": "downloads"},
                           roots=self.roots)
        self.assertTrue(r["ok"])
        self.assertTrue(os.path.exists(self.file))
        self.assertTrue(os.path.exists(os.path.join(self.roots["downloads"], "report.pdf")))

    def test_no_overwrite(self):
        os.makedirs(os.path.join(self.roots["documents"], "report.pdf"))
        r = execute_action("files.move", {"name": "report.pdf", "dest": "documents"},
                           roots=self.roots)
        self.assertFalse(r["ok"])
        self.assertTrue(os.path.exists(self.file))

    def test_path_escape_refused(self):
        outside = os.path.join(self.td, "outside.txt")
        with open(outside, "w") as f:
            f.write("x")
        r = execute_action("files.delete", {"name": outside}, roots=self.roots)
        self.assertFalse(r["ok"])

    def test_missing_file(self):
        r = execute_action("files.delete", {"name": "ghost.txt"}, roots=self.roots)
        self.assertFalse(r["ok"])


if __name__ == "__main__":
    unittest.main()
