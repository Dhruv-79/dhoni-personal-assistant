import unittest
import os
from gateway.dashboard import setup_dashboard

class TestPhase9(unittest.TestCase):
    def test_dashboard_creation(self):
        setup_dashboard()
        self.assertTrue(os.path.exists(r"D:\DHONI\gateway\static\index.html"))

if __name__ == "__main__":
    unittest.main()
