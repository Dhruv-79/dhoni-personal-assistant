import unittest
from fastapi.testclient import TestClient
from gateway.api import app

client = TestClient(app)

class TestPhase5(unittest.TestCase):
    def test_root(self):
        response = client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["assistant"], "DHONI")

    def test_memory_api(self):
        res = client.post("/memory/set", json={"category": "test", "key": "api_test", "value": "works"})
        self.assertEqual(res.status_code, 200)
        
        get_res = client.get("/memory/get/api_test")
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["value"], "works")

if __name__ == "__main__":
    unittest.main()
