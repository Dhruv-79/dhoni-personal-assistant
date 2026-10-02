import unittest
import json
from brain.tool_executor import run_safe_command
from brain.mcp_server import handle_mcp_request

class TestPhase3(unittest.TestCase):
    def test_tool_disk(self):
        res = run_safe_command("disk_space")
        self.assertIn("free_gb", res)

    def test_mcp_handler(self):
        req = json.dumps({"action": "tool", "params": {"name": "system_time"}})
        resp_str = handle_mcp_request(req)
        resp = json.loads(resp_str)
        self.assertEqual(resp["status"], "success")

if __name__ == "__main__":
    unittest.main()
