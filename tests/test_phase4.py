import unittest
import os
from scheduler.task_queue import enqueue_task, process_tasks

class TestPhase4(unittest.TestCase):
    def test_task_queue(self):
        enqueue_task("test_task", {"msg": "hello"})
        processed = process_tasks()
        self.assertTrue(len(processed) > 0)
        self.assertEqual(processed[0]["type"], "test_task")
        self.assertEqual(processed[0]["status"], "completed")

if __name__ == "__main__":
    unittest.main()
