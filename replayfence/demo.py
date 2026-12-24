"""Send a tool call to a loopback HTTP service that commits, then drops the reply."""

from __future__ import annotations

import http.client
import json
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .engine import Contract, Fence, Intent, Receipt
from .responses import dispatch


class LocalBookings:
    """Fixed loopback-only adapter for the lab. Never contacts a real booking system."""

    def __init__(self, port):
        self.port = port

    def request(self, key, payload):
        client = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            client.request(
                "GET" if payload is None else "POST",
                "/bookings",
                payload,
                {"Idempotency-Key": key, "Content-Type": "application/json"},
            )
            response = client.getresponse()
            if response.status == 404 and payload is None:
                return None
            if response.status != 200:
                raise ConnectionError("ambiguous service response")
            return Receipt(**json.loads(response.read()))
        finally:
            client.close()

    def write(self, key, payload):
        return self.request(key, payload)

    def lookup(self, key):
        return self.request(key, None)


@contextmanager
def booking_service(*, stale_once=False):
    """Keep the simulated provider alive across independent tool sessions."""
    rows = {}
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            key = self.headers["Idempotency-Key"]
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append("POST")
            if body != {"seat": "14A"}:
                self.send_error(400)
                return
            if key not in rows:
                rows[key] = "booking-" + str(len(rows) + 1)
                self.close_connection = (
                    True  # persisted in provider memory, no response bytes
                )
                return
            self.respond(key)

        def do_GET(self):
            requests.append("GET")
            if stale_once and requests.count("GET") == 1:
                self.send_error(404)
                return
            self.respond(self.headers["Idempotency-Key"])

        def respond(self, key):
            if key not in rows:
                self.send_error(404)
                return
            result = json.dumps({"key": key, "reference": rows[key]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(
            target=server.serve_forever, args=(0.02,), daemon=True
        )
        worker.start()
        try:
            yield LocalBookings(server.server_port), requests, rows
        finally:
            server.shutdown()
            worker.join()


def demo():
    with (
        tempfile.TemporaryDirectory() as folder,
        booking_service() as (service, requests, rows),
    ):
        intent = Intent("student-demo", "order-42/seat-1", "book_seat")
        contract = Contract("demo-v1", replay_seconds=8, lookup=True)
        outputs = []
        for call_id in ("call_1", "call_2", "call_3"):
            # Recorded-shape inputs, no LLM or API credentials involved.
            call = {
                "type": "function_call",
                "name": "book_seat",
                "call_id": call_id,
                "arguments": '{"seat":"14A"}',
            }
            fence = Fence(Path(folder) / "journal.sqlite")
            output = dispatch(fence, intent, call, contract, service)
            outputs.append(json.loads(output["output"]))
        return {"actions": outputs, "http": requests, "bookings": len(rows)}


def main():
    print(json.dumps(demo(), indent=2))


if __name__ == "__main__":
    main()
