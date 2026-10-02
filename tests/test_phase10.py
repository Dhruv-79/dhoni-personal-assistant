import unittest
from security.sandbox_guard import verify_local_isolation

class TestPhase10(unittest.TestCase):
    def test_sandbox(self):
        res = verify_local_isolation()
        self.assertEqual(res["status"], "isolated")

if __name__ == "__main__":
    unittest.main()
