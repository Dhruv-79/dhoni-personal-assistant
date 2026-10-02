import unittest
from skills.summarizer import summarize_vault_topic

class TestPhase8(unittest.TestCase):
    def test_summarizer_module(self):
        self.assertTrue(callable(summarize_vault_topic))

if __name__ == "__main__":
    unittest.main()
