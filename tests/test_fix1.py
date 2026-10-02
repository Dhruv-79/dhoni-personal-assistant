import unittest
import json
import urllib.request


class TestFix1(unittest.TestCase):
    def test_status_endpoint(self):
        with urllib.request.urlopen("http://127.0.0.1:8000/status", timeout=5) as r:
            data = json.load(r)
        self.assertEqual(data["gateway"], "online")
        self.assertIn(data["ollama"], ("online", "offline"))
        self.assertIn("vault", data)
        self.assertIn("scheduler", data)
        self.assertIn("last_heartbeat", data)

    def test_status_fields(self):
        with urllib.request.urlopen("http://127.0.0.1:8000/status", timeout=5) as r:
            data = json.load(r)
        self.assertTrue(data["vault"]["dir_exists"])
        self.assertIsInstance(data["vault"]["notes"], int)


if __name__ == "__main__":
    unittest.main()
