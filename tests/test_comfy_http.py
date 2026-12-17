"""Tests for `ayon_comfyui.api.comfy_http` against a local HTTP server.

Run from the repository root with pytest (needs `aiohttp`, which
`bridge_client` imports).
"""

from __future__ import annotations

import importlib
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
import _stubs  # noqa: E402, F401

from ayon_comfyui.api import comfy_http  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    """Answers like ComfyUI: JSON for `/history/...`, bytes for `/view`."""

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/view"):
            body = b"image"
        else:
            body = json.dumps({"path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


class ProxyTests(unittest.TestCase):
    def setUp(self):
        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_address[1]}"

    def test_ignores_proxy_environment(self):
        # Like the bridge websocket, ComfyUI is never reached through the
        # artist's HTTP proxy. The opener reads the proxies when it's made.
        proxy = {"HTTP_PROXY": "http://127.0.0.1:9", "NO_PROXY": ""}
        self.addCleanup(importlib.reload, comfy_http)
        with mock.patch.dict(os.environ, proxy):
            importlib.reload(comfy_http)
            http = comfy_http.ComfyHttp(self.url)
            self.assertEqual(
                http.http_json("GET", "/history/p1"), {"path": "/history/p1"}
            )
            with tempfile.TemporaryDirectory() as folder:
                dest = os.path.join(folder, "a.png")
                size = http.download("/view", dest, params={"filename": "a"})
                self.assertEqual(size, 5)


if __name__ == "__main__":
    unittest.main()
