"""Retries against a real local HTTP provider, through the pinned LiteLLM."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import ClassVar
from unittest.mock import patch

from youcisla_swarm.executor import complete


class _Provider(BaseHTTPRequestHandler):
    statuses: ClassVar[list[int]] = []
    seen = 0

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        status = self.statuses[min(type(self).seen, len(self.statuses) - 1)]
        type(self).seen += 1
        message = {"role": "assistant", "content": "pong"}
        body = json.dumps(
            {
                "id": "x",
                "object": "chat.completion",
                "created": 0,
                "model": "stub",
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
            if status == 200
            else {"error": {"message": "stub says no", "type": "stub"}}
        ).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class ProviderRetryTests(unittest.TestCase):
    def _complete(self, statuses):
        _Provider.statuses, _Provider.seen = statuses, 0
        server = HTTPServer(("127.0.0.1", 0), _Provider)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env = {
            "OPENAI_API_KEY": "stub",
            "OPENAI_API_BASE": f"http://127.0.0.1:{server.server_port}",
            "NO_PROXY": "127.0.0.1",
            "no_proxy": "127.0.0.1",
        }
        try:
            with patch.dict("os.environ", env):
                return complete(
                    [{"role": "user", "content": "ping"}],
                    model="openai/stub",
                    timeout_seconds=20,
                    retries=2,
                )
        finally:
            server.shutdown()
            server.server_close()

    def test_a_temporary_outage_is_retried(self):
        self.assertEqual(self._complete([503, 503, 200])[0], "pong")

    def test_the_provider_message_is_reported(self):
        with self.assertRaisesRegex(Exception, "stub says no"):
            self._complete([401])


if __name__ == "__main__":
    unittest.main()
