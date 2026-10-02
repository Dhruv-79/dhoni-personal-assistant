import unittest
import os

class TestPhase6(unittest.TestCase):
    def test_setup_script_exists(self):
        self.assertTrue(os.path.exists(r"D:\DHONI\setup.ps1"))

if __name__ == "__main__":
    unittest.main()
