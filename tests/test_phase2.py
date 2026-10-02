import unittest
from brain.rag_engine import query_llm
from memory.memory_manager import set_fact, get_fact

class TestPhase2(unittest.TestCase):
    def test_fact_management(self):
        set_fact("test", "assistant", "DHONI")
        fact = get_fact("assistant")
        self.assertEqual(fact["value"], "DHONI")

    def test_llm_ping(self):
        resp = query_llm("Say 'OK'")
        self.assertIn("OK", resp)

if __name__ == "__main__":
    unittest.main()
