import unittest
from fastapi.testclient import TestClient
from main import app


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)

    def rpc(self, method: str, params: dict | None = None, request_id: int = 1) -> dict:
        response = self.client.post(
            "/mcp/",
            headers={"Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_rest_health(self) -> None:
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_rest_addition(self) -> None:
        response = self.client.post("/add", json={"a": 7, "b": 3})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"result": 10})

    def test_rest_validation(self) -> None:
        self.assertEqual(self.client.post("/add", json={"a": "invalid", "b": 3}).status_code, 422)

    def test_mcp_protocol(self) -> None:
        initialized = self.rpc("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "learning-lab-test", "version": "1.0"},
        })
        self.assertIn("serverInfo", initialized["result"])
        notification = self.client.post("/mcp/", headers={"Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual(notification.status_code, 202)
        listed = self.rpc("tools/list", request_id=2)
        self.assertEqual({tool["name"] for tool in listed["result"]["tools"]}, {"add", "echo"})
        added = self.rpc("tools/call", {"name": "add", "arguments": {"a": 7, "b": 3}}, 3)
        self.assertFalse(added["result"].get("isError", False))
        self.assertEqual(float(added["result"]["content"][0]["text"]), 10)
        echoed = self.rpc("tools/call", {"name": "echo", "arguments": {"text": "hello"}}, 4)
        self.assertEqual(echoed["result"]["content"][0]["text"], "hello")
        missing = self.rpc("tools/call", {"name": "missing", "arguments": {}}, 5)
        self.assertTrue(missing.get("error") or missing.get("result", {}).get("isError"))


if __name__ == "__main__":
    unittest.main()
