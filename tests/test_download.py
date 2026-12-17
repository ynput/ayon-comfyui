"""Tests for downloading ComfyUI outputs.

Run from the repository root with `python -m pytest tests`.
"""

from __future__ import annotations

import http.server
import importlib.util
import os
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

UTIL_PATH = (
    Path(__file__).parents[1] / "client" / "ayon_comfyui" / "api" / "util.py"
)
BODY = b"png bytes"


def load_util():
    """Import `ayon_comfyui.api.util` without the AYON packages."""
    spec = importlib.util.spec_from_file_location("comfyui_util", UTIL_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ComfyUIView(http.server.BaseHTTPRequestHandler):
    """Answers every GET like ComfyUI's `/view`."""

    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Length", str(len(BODY)))
        self.end_headers()
        self.wfile.write(BODY)

    def log_message(self, *_args):
        pass


def closed_port() -> int:
    """Return a local port nothing listens on."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class DownloadTests(unittest.TestCase):
    def test_download_ignores_proxy_settings(self):
        server = http.server.HTTPServer(("127.0.0.1", 0), ComfyUIView)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        port = server.server_address[1]
        url = f"http://127.0.0.1:{port}/view?filename=a.png&type=output"
        destination = os.path.join(tmp.name, "a.png")
        proxy = f"http://127.0.0.1:{closed_port()}"
        with mock.patch.dict(
            os.environ, {"HTTP_PROXY": proxy, "http_proxy": proxy}
        ):
            load_util().download(url, destination)

        self.assertEqual(Path(destination).read_bytes(), BODY)


if __name__ == "__main__":
    unittest.main()
