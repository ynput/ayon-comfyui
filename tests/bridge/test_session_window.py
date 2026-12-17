"""Tests for the "AYON - ComfyUI" session window of the AYON host.

Drives `ComfyUIBridge` (see `client/ayon_comfyui/api/bridge.py`) with a fake
connection, offscreen. Needs aiohttp, qtpy and a Qt binding, but not AYON:

    python tests/bridge/test_session_window.py
"""

import concurrent.futures
import contextlib
import importlib.util
import os
import sys
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from qtpy import QtWidgets
except ImportError:  # e.g. ComfyUI's embedded Python
    QtWidgets = None

REPO = Path(__file__).resolve().parents[2]
API = REPO / "client/ayon_comfyui/api"
FAILS = []


def check(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        FAILS.append(label)


def load_bridge_module():
    """Load `api/bridge.py` with stand-ins for what needs AYON."""
    for name, path in (
        ("ayon_comfyui", API.parent),
        ("ayon_comfyui.api", API),
    ):
        package = types.ModuleType(name)
        package.__path__ = [str(path)]
        sys.modules[name] = package
    menu_actions = types.ModuleType("ayon_comfyui.api.menu_actions")
    menu_actions.TOOL_NAMES = frozenset()
    menu_actions.save_current_workfile = lambda: None
    menu_actions.show_tool_by_name = lambda name: None
    sys.modules[menu_actions.__name__] = menu_actions
    rpc_stub = types.ModuleType("ayon_comfyui.api.rpc_stub")
    rpc_stub.RPCStub = lambda client: None
    rpc_stub.target_workflow = lambda target: contextlib.nullcontext()
    sys.modules[rpc_stub.__name__] = rpc_stub
    pickers = types.ModuleType("ayon_comfyui.api.pickers")
    pickers.register_picker_handlers = lambda bridge: None
    sys.modules[pickers.__name__] = pickers

    spec = importlib.util.spec_from_file_location(
        "ayon_comfyui.api.bridge", API / "bridge.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    mod.get_session_info = lambda: {"project": "test"}
    return mod


class FakeClient:
    """The parts of `BridgeClient` the bridge uses, without a connection."""

    def __init__(self):
        self.registered = True
        self.tab_connected = False
        self.info = {}
        self.codes = 0

    def call_nowait(self, method, params=None, timeout=None):
        future = concurrent.futures.Future()
        if method is None:
            self.codes += 1
            future.set_result(f"code{self.codes}")
        else:
            future.set_result(None)
        return future

    def pairing_url(self, code):
        return f"http://127.0.0.1:8191/ayon/pair#code={code}"

    def stop(self):
        pass


def make_bridge(bridge_mod, **kwargs):
    bridge = bridge_mod.ComfyUIBridge("http://127.0.0.1:8191", **kwargs)
    bridge.client = FakeClient()
    return bridge


def answer_quit(answer):
    QtWidgets.QMessageBox.question = staticmethod(
        lambda *args, **kwargs: answer)


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    bridge_mod = load_bridge_module()
    Yes = QtWidgets.QMessageBox.StandardButton.Yes
    No = QtWidgets.QMessageBox.StandardButton.No

    # Without opening the browser, the window shows the code to pair with.
    bridge = make_bridge(bridge_mod, open_browser=False)
    bridge._handle_event("connected", {"tab_connected": False})
    window = bridge._window
    check(window.isVisible() and window._code.text() == "code1",
          "without opening the browser, the pairing code shows at once")
    bridge._update_state()
    check(window.isVisible(), "...and stays shown")
    bridge.client.tab_connected = True
    bridge._handle_event("tab_connected", {})
    check(not window.isVisible(), "...until a tab connects")
    bridge.client.tab_connected = False
    bridge._handle_event("tab_disconnected", {})
    check(not window.isVisible(),
          "after a tab was connected, the window waits for the grace time")

    # The tab closed, the window shows; closing it asks to quit.
    bridge = make_bridge(bridge_mod)
    quits = []
    bridge.shutdown = lambda: quits.append(True)
    window = bridge._window
    window.set_wanted(True)

    # The window refreshes every second; the code stays selectable.
    bridge._pairing_code = "code1"
    bridge._pairing_url = bridge.client.pairing_url("code1")
    window.update_view()
    for line_edit in (window._code, window._link):
        line_edit.selectAll()
    window.set_wanted(True)
    window.update_view()
    check(window._code.selectedText() == "code1"
          and window._link.selectedText() == bridge.pairing_url,
          "refreshing keeps the pairing code and link selected")

    answer_quit(No)
    window.close()
    check(window.isVisible() and not quits,
          "closing the window and answering No keeps it open")
    answer_quit(Yes)
    window.close()
    check(not window.isVisible() and quits,
          "closing the window and answering Yes quits the session")

    window.set_wanted(False)
    app.processEvents()
    print("FAILURES:", FAILS or "none")
    return 1 if FAILS else 0


def test_session_window():
    """Run all session window checks (for pytest)."""
    if QtWidgets is None:
        import pytest
        pytest.skip("needs qtpy and a Qt binding")
    # `load_bridge_module` replaces `ayon_comfyui` modules with stand-ins;
    # the other tests need theirs back.
    theirs = {
        name: module for name, module in sys.modules.items()
        if name.split(".")[0] == "ayon_comfyui"
    }
    try:
        assert main() == 0, FAILS
    finally:
        for name in [
            name for name in sys.modules
            if name.split(".")[0] == "ayon_comfyui"
        ]:
            del sys.modules[name]
        sys.modules.update(theirs)


if __name__ == "__main__":
    if QtWidgets is None:
        print("SKIP: needs qtpy and a Qt binding")
        sys.exit(0)
    sys.exit(main())
