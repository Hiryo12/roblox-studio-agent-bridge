#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlparse


ROOT = Path(__file__).resolve().parent
STATE_DIR = ROOT / ".state"
QUEUE_PATH = STATE_DIR / "queue.json"
RESULTS_PATH = STATE_DIR / "results.jsonl"
BRIDGE_VERSION = "0.4.1"
PROTOCOL_VERSION = 3


class CommandStore:
    def __init__(self) -> None:
        self.lock = Lock()
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        if not QUEUE_PATH.exists():
            QUEUE_PATH.write_text("[]\n", encoding="utf-8")

    def _read_queue(self) -> list[dict]:
        try:
            return json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _write_queue(self, queue: list[dict]) -> None:
        QUEUE_PATH.write_text(json.dumps(queue, indent=2) + "\n", encoding="utf-8")

    def enqueue(self, command: dict) -> dict:
        with self.lock:
            queue = self._read_queue()
            entry = {
                "id": command.get("id") or uuid.uuid4().hex,
                "type": command["type"],
                "payload": command.get("payload") or {},
                "createdAt": time.time(),
            }
            queue.append(entry)
            self._write_queue(queue)
            return entry

    def pop_next(self) -> dict | None:
        with self.lock:
            queue = self._read_queue()
            if not queue:
                return None

            command = queue.pop(0)
            self._write_queue(queue)
            return command

    def list_queue(self) -> list[dict]:
        with self.lock:
            return self._read_queue()

    def record_result(self, result: dict) -> dict:
        result.setdefault("receivedAt", time.time())
        with self.lock:
            with RESULTS_PATH.open("a", encoding="utf-8") as file:
                file.write(json.dumps(result) + "\n")
        return result

    def list_results(self, limit: int = 50) -> list[dict]:
        if not RESULTS_PATH.exists():
            return []

        lines = RESULTS_PATH.read_text(encoding="utf-8").splitlines()
        rows: list[dict] = []
        for line in lines[-limit:]:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return rows

    def find_result(self, command_id: str) -> dict | None:
        if not RESULTS_PATH.exists():
            return None

        lines = RESULTS_PATH.read_text(encoding="utf-8").splitlines()

        for line in reversed(lines):
            try:
                result = json.loads(line)
            except json.JSONDecodeError:
                continue

            if result.get("id") == command_id:
                return result

        return None


STORE = CommandStore()


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "StudioAgentBridge/0.1"

    def _send_json(self, status: int, payload: dict | list) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}

        body = self.rfile.read(length).decode("utf-8")
        return json.loads(body)

    def log_message(self, format: str, *args: object) -> None:
        timestamp = time.strftime("%H:%M:%S")
        print(f"[{timestamp}] {self.address_string()} {format % args}")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)

        if parsed.path == "/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "service": "studio-agent-bridge",
                    "bridgeVersion": BRIDGE_VERSION,
                    "protocolVersion": PROTOCOL_VERSION,
                },
            )
            return

        if parsed.path == "/next":
            command = STORE.pop_next()
            self._send_json(200, {"command": command})
            return

        if parsed.path == "/queue":
            self._send_json(200, {"queue": STORE.list_queue()})
            return

        if parsed.path == "/results":
            params = parse_qs(parsed.query)
            limit = int(params.get("limit", ["50"])[0])
            self._send_json(200, {"results": STORE.list_results(limit)})
            return

        if parsed.path == "/result":
            params = parse_qs(parsed.query)
            command_id = params.get("id", [""])[0]

            if not command_id:
                self._send_json(400, {"ok": False, "error": "missing id"})
                return

            self._send_json(200, {"result": STORE.find_result(command_id)})
            return

        self._send_json(404, {"ok": False, "error": "unknown endpoint"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)

        try:
            payload = self._read_json()
        except json.JSONDecodeError:
            self._send_json(400, {"ok": False, "error": "invalid json"})
            return

        if parsed.path == "/enqueue":
            if "type" not in payload:
                self._send_json(400, {"ok": False, "error": "missing command type"})
                return

            entry = STORE.enqueue(payload)
            self._send_json(200, {"ok": True, "command": entry})
            return

        if parsed.path == "/result":
            result = STORE.record_result(payload)
            self._send_json(200, {"ok": True, "result": result})
            return

        self._send_json(404, {"ok": False, "error": "unknown endpoint"})


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Roblox Studio agent bridge server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=37641, type=int)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), BridgeHandler)
    print(f"Studio Agent Bridge listening on http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
