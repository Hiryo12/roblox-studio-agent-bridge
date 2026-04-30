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
BRIDGE_VERSION = "0.4.2"
PROTOCOL_VERSION = 3


class CommandStore:
    def __init__(self) -> None:
        self.lock = Lock()
        self.started_at = time.time()
        self.last_poll_at: float | None = None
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

    def mark_poll(self) -> None:
        with self.lock:
            self.last_poll_at = time.time()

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

    def clear_queue(self) -> int:
        with self.lock:
            queue = self._read_queue()
            self._write_queue([])
            return len(queue)

    def record_result(self, result: dict) -> dict:
        result.setdefault("receivedAt", time.time())
        with self.lock:
            with RESULTS_PATH.open("a", encoding="utf-8") as file:
                file.write(json.dumps(result) + "\n")
        return result

    def list_results(self, limit: int = 50) -> list[dict]:
        if not RESULTS_PATH.exists():
            return []

        limit = max(1, min(int(limit), 1000))
        lines = RESULTS_PATH.read_text(encoding="utf-8").splitlines()
        rows: list[dict] = []
        for line in lines[-limit:]:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return rows

    def count_results(self) -> int:
        if not RESULTS_PATH.exists():
            return 0

        return len(RESULTS_PATH.read_text(encoding="utf-8").splitlines())

    def latest_result(self) -> dict | None:
        results = self.list_results(1)
        return results[-1] if results else None

    def latest_result_summary(self) -> dict | None:
        result = self.latest_result()

        if not result:
            return None

        return {
            "id": result.get("id"),
            "type": result.get("type"),
            "ok": result.get("ok"),
            "receivedAt": result.get("receivedAt"),
            "error": result.get("error"),
        }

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

    def clear_results(self) -> int:
        count = self.count_results()

        with self.lock:
            RESULTS_PATH.write_text("", encoding="utf-8")

        return count

    def status(self) -> dict:
        now = time.time()
        queue = self.list_queue()
        last_poll_age = None

        if self.last_poll_at is not None:
            last_poll_age = now - self.last_poll_at

        return {
            "ok": True,
            "service": "studio-agent-bridge",
            "bridgeVersion": BRIDGE_VERSION,
            "protocolVersion": PROTOCOL_VERSION,
            "uptimeSeconds": round(now - self.started_at, 3),
            "queueLength": len(queue),
            "resultsCount": self.count_results(),
            "lastPollAt": self.last_poll_at,
            "lastPollAgeSeconds": round(last_poll_age, 3) if last_poll_age is not None else None,
            "pluginPolling": last_poll_age is not None and last_poll_age < 3,
            "latestResult": self.latest_result_summary(),
        }


STORE = CommandStore()


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = f"StudioAgentBridge/{BRIDGE_VERSION}"

    def _is_allowed_origin(self) -> bool:
        origin = self.headers.get("Origin")

        if not origin:
            return True

        parsed = urlparse(origin)
        return parsed.hostname in {"127.0.0.1", "localhost", "::1"}

    def _send_json(self, status: int, payload: dict | list) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))

        origin = self.headers.get("Origin")
        if origin and self._is_allowed_origin():
            self.send_header("Access-Control-Allow-Origin", origin)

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

    def do_OPTIONS(self) -> None:
        if not self._is_allowed_origin():
            self._send_json(403, {"ok": False, "error": "origin not allowed"})
            return

        origin = self.headers.get("Origin")
        self.send_response(204)

        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)

        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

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

        if parsed.path == "/status":
            self._send_json(200, STORE.status())
            return

        if parsed.path == "/next":
            STORE.mark_poll()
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

        if not self._is_allowed_origin():
            self._send_json(403, {"ok": False, "error": "origin not allowed"})
            return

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

        if parsed.path == "/admin/clear-queue":
            cleared = STORE.clear_queue()
            self._send_json(200, {"ok": True, "cleared": cleared})
            return

        if parsed.path == "/admin/clear-results":
            cleared = STORE.clear_results()
            self._send_json(200, {"ok": True, "cleared": cleared})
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
