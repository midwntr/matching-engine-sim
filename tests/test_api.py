from __future__ import annotations

import unittest

try:
    from fastapi.testclient import TestClient

    from matching_engine.api import create_app

    HAVE_FASTAPI = True
except ImportError:
    HAVE_FASTAPI = False


@unittest.skipUnless(HAVE_FASTAPI, "fastapi is an optional dependency")
class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(create_app())

    def test_health(self) -> None:
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_submit_and_book(self) -> None:
        payload = {
            "order_id": "b1",
            "symbol": "SYN",
            "side": "buy",
            "order_type": "limit",
            "quantity": 5,
            "price": 100,
        }
        response = self.client.post("/orders", json=payload)
        self.assertEqual(response.status_code, 200)
        book = self.client.get("/book/SYN").json()
        self.assertEqual(book["bids"], [[100, 5]])

    def test_invalid_order_is_400(self) -> None:
        payload = {
            "order_id": "b1",
            "symbol": "SYN",
            "side": "buy",
            "order_type": "limit",
            "quantity": 0,
        }
        self.assertEqual(self.client.post("/orders", json=payload).status_code, 400)

    def test_synthetic_and_cancel(self) -> None:
        self.client.post("/synthetic/50")
        book = self.client.get("/book/SYN").json()
        self.assertGreater(book["open_orders"], 0)

    def test_websocket_streams_events(self) -> None:
        with self.client.websocket_connect("/ws") as websocket:
            self.client.post(
                "/orders",
                json={
                    "order_id": "s1",
                    "symbol": "SYN",
                    "side": "sell",
                    "order_type": "limit",
                    "quantity": 1,
                    "price": 10,
                },
            )
            event = websocket.receive_json()
            self.assertEqual(event["event"], "order_accepted")
            self.assertEqual(event["order_id"], "s1")


if __name__ == "__main__":
    unittest.main()
