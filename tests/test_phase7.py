import unittest
from notifications.ntfy_bridge import send_notification

class TestPhase7(unittest.TestCase):
    def test_bridge_module(self):
        # We test that the module imports and structure is correct
        self.assertTrue(callable(send_notification))

if __name__ == "__main__":
    unittest.main()
