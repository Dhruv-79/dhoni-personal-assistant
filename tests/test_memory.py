import unittest
import os
import shutil
from memory.memory_manager import init_db, set_fact, get_fact, index_vault, search_vault

class TestMemoryManager(unittest.TestCase):
    def setUp(self):
        # Use test paths or standard paths
        init_db()

    def test_fact_storage(self):
        set_fact("test", "greeting", "Hello DHONI")
        fact = get_fact("greeting")
        self.assertIsNotNone(fact)
        self.assertEqual(fact["value"], "Hello DHONI")

    def test_vault_search(self):
        import tempfile
        vault_dir = tempfile.mkdtemp(prefix="dhoni_vault_")
        test_file = os.path.join(vault_dir, "test_note.md")
        with open(test_file, "w", encoding="utf-8") as f:
            f.write("DHONI local assistant project architecture notes.")
        
        try:
            index_vault(vault_dir)
            results = search_vault("architecture")
            self.assertTrue(len(results) > 0)
            self.assertEqual(results[0]["filename"], "test_note.md")
        finally:
            index_vault()

if __name__ == "__main__":
    unittest.main()
