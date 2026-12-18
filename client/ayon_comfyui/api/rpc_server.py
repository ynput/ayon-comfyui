from __future__ import annotations

import asyncio
import logging
import sys
from functools import wraps
from threading import Thread
from typing import TYPE_CHECKING, Any, Callable, ClassVar

import aiohttp.web
from ayon_core.pipeline import registered_host
from ayon_core.tools.utils import host_tools
from wsrpc_aiohttp import ClientException, Route, WebSocketAsync, decorators

from ayon_comfyui.api.consts import LOG_LEVEL
from ayon_comfyui.api.util import extract_default_kwargs
from ayon_comfyui.settings_util import ComfyLocalSettings, ComfyRemoteSettings

if TYPE_CHECKING:
    from wsrpc_aiohttp.websocket.common import WSRPCBase

    from ayon_comfyui.api.qtthread_interface import QThread_interface

logging.basicConfig(force=True, stream=sys.stdout, level=LOG_LEVEL)
log = logging.getLogger("ayon_comfyui")


# Keep a reference so the window doesn't get garbage collected instantly
console_window = None


def show_script_editor() -> None:
    """Show the AYON Python Script Editor (console interpreter)."""
    from ayon_core.tools.console_interpreter import InterpreterController
    from ayon_core.tools.console_interpreter.ui import ConsoleInterpreterWindow
    from qtpy import QtCore

    global console_window  # noqa: PLW0603
    if console_window is None:
        controller = InterpreterController(name="comfyui")
        console_window = ConsoleInterpreterWindow(controller)
        console_window.setWindowTitle("Python Script Editor - ComfyUI")
        console_window.setWindowFlags(
            console_window.windowFlags() |
            QtCore.Qt.Dialog |
            QtCore.Qt.WindowMinimizeButtonHint)
    console_window.show()
    console_window.raise_()
    console_window.activateWindow()


def show_tool_by_name(tool_name: str) -> None:
    """Show host tool by name, with default settings."""
    if tool_name == "scripteditor":
        show_script_editor()
        return

    kwargs = {}
    if tool_name == "loader":
        kwargs["use_context"] = True

    if tool_name == "create":
        tool_name = "publisher"
        kwargs["tab"] = "create"
    elif tool_name == "publisher":
        kwargs["tab"] = "publish"

    host_tools.show_tool_by_name(tool_name, **kwargs)


def save_current_workfile() -> None:
    """Save current workfile, or show Workfiles tool if it's unsaved."""
    host = registered_host()
    current_path = host.get_current_workfile()
    if not current_path:
        log.info("Workflow is not an AYON workfile yet, showing Workfiles.")
        show_tool_by_name("workfiles")
        return

    try:
        host.stub.save_workfile(current_path, in_place=True)
    except Exception as exc:
        log.exception("Failed to save workfile: %s", current_path)
        from qtpy import QtWidgets  # noqa: PLC0415

        QtWidgets.QMessageBox.critical(
            None, "AYON - Save Workfile failed", f"{current_path}\n\n{exc}"
        )
        return
    log.info(f"Saved workfile: {current_path}")  # noqa: G004


def pull_origin_from_settings() -> str:
    """Return expected RPC origin adress from settings."""
    settings, profile = ComfyRemoteSettings.pull_committed_settings()
    if isinstance(profile, ComfyRemoteSettings.ComfyRemoteProfile):
        return profile.address_frontend
    if isinstance(settings, ComfyLocalSettings):
        return settings.address_frontend
    return "http://127.0.0.1:5454"


def get_client_from_origin(origin: str) -> WSRPCBase | None:
    """Attempt to get client from socket connections.

    This mimics the photoshop ayon plugin, where the socket
    is read out and the first connection is picked.
    We want to be more thorough though, and make sure the
    connection header checks out!

    Returns:
        None if not found else WSRPCBase
    """
    clients_dict: dict[str, WSRPCBase] = WebSocketAsync.get_clients()
    for client in clients_dict.values():
        if (
            "Origin" in client.request.headers
            and client.request.headers.get("Origin") == origin
        ):
            RPCServerThread.get_thread().flag_valid_client()
            return client
    return None


class AyonLocalHost(Route):
    """Handle Menu calls from JS part of ComfyUI plugin."""

    qt_thread: QThread_interface = None

    def init(self, **kwargs):
        """Override of init method. Can return anything."""
        return kwargs

    @classmethod
    def register_qrpc_manager(cls, qrpc: QThread_interface):
        cls.qt_thread = qrpc

    @decorators.proxy
    async def pingAyonMenu(self, message: str) -> str:  # noqa: PLR6301, N802
        """Returns message sent from server."""
        return message

    @decorators.proxy
    async def requestToolByName(self, tool_name: str) -> None:  # noqa: N802
        """Schedule tool in thread."""
        log.debug(f"origin {self.socket.request.headers}")  # noqa: G004
        if self.qt_thread:
            self.qt_thread.schedule(show_tool_by_name, tool_name)
            return f"{tool_name} scheduled in qt_thread"
        return tool_name

    @decorators.proxy
    async def requestSaveWorkfile(self) -> str | None:  # noqa: N802
        """Schedule saving the current workfile in thread."""
        if self.qt_thread:
            self.qt_thread.schedule(save_current_workfile)
            return "save workfile scheduled in qt_thread"
        return None


class RPCServerThread(Thread):
    """Manages event loop for the server that recieves messages.

    In particular, deal with the JavaScript part of the plugin.
    """

    _instance: ClassVar[RPCServerThread] = None

    def __init__(
        self,
        port: int = 55056,
        qthread: QThread_interface = None,
        *,
        https: bool = False,
    ):
        self._app = None
        self._port = port
        self._setup = False
        self._is_running = False
        self._is_https = https
        self._loop: asyncio.AbstractEventLoop = None
        self._shutdown_event = None
        self._had_first_client = False

        self._origin = pull_origin_from_settings()
        log.info(self._origin)
        AyonLocalHost.register_qrpc_manager(qthread)
        self._qt_thread = qthread
        self.__class__._instance = self  # noqa: SLF001

        super().__init__()

    @classmethod
    def get_thread(cls) -> RPCServerThread:
        """Return stored thread."""
        return cls._instance

    def setup_server(self) -> None:
        """Set up server, do not start it yet."""
        self._app = aiohttp.web.Application()
        self._app.router.add_route("*", "/ws/", WebSocketAsync)

        WebSocketAsync.add_route("ayonComfyUI", AyonLocalHost)
        self._setup = True

    def run(self) -> None:
        """Do server run."""
        if not self.is_set_up:
            return
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._shutdown_event = asyncio.Event()
        self._loop.run_until_complete(self.async_run())

    async def async_run(self) -> None:
        """Run server async."""
        runner = aiohttp.web.AppRunner(self._app)
        await runner.setup()
        site = aiohttp.web.TCPSite(runner, "127.0.0.1", self._port)
        await site.start()
        log.info(
            f"Websocket Server running on ws://127.0.0.1:{self._port}/ws/"  # noqa: G004
        )

        # Shutdown conditional
        # await self._shutdown_event.wait()
        await self.check_any_origin_client()

        try:
            # Close all websocket conns
            await WebSocketAsync.close()
        except TypeError as e:
            log.info(f"Error {e} ignored. Already closed Websocket.")  # noqa: G004

        # stopping server and clean up
        await site.stop()
        await runner.cleanup()
        log.info("RPC webocket thread stopped and cleaned up.")

    async def check_any_origin_client(self) -> None:
        """If shutdown flag isn't set, check for valid frontend conns."""
        while not self._shutdown_event.is_set():
            if (
                get_client_from_origin(self._origin) is None
                and self._had_first_client
            ):
                self._qt_thread.sig_onfrontendcon_fail.emit()
                break
            await asyncio.sleep(0.5)

    def flag_valid_client(self) -> None:
        """Notify server a verified origin client connection has been made."""
        self._had_first_client = True

    @property
    def is_set_up(self) -> bool:
        """Return whether the server is set up.

        This doesn't mean that the server is running,
        but it means that the server is ready to run.
        """
        return self._setup

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        """Return contained loop."""
        return self._loop

    def stop(self) -> None:
        """Stop server from running."""
        self._loop.call_soon_threadsafe(self._shutdown_event.set)


def call_on_origin(
    origin: str | None = None,
    namespace: str | None = None,
    *,
    wait_forever: bool = False,
) -> Callable:
    """Decorator to send a function to a specific client on websocket thread.

    Function signature should be like this:
    ```
    @call_on_origin(
        origin = "http://expected-origin.com",
        namespace = "namespace"
    )
    def name_of_method(*, arg1='default1', arg2='default2') -> T:
        pass
    ```

    And will result in a:
    ```
    future = asyncio.run_coroutine_threadsafe(
        found_client_for_origin.call(namespace.name_of_method)
    )
    return future.result()
    ```
    """  # noqa : DOC201

    def _outer_wrapper(func: Callable) -> Callable:
        @wraps(func)
        def _inner_wrapper(*args: list[Any], **kwargs: dict[str, Any]) -> Any:  # noqa: ARG001, ANN401
            _origin_ = (
                RPCServerThread.get_thread()._origin  # noqa: SLF001
                if origin is None
                else origin
            )

            client = get_client_from_origin(origin=_origin_)
            log.debug(f"FOR ORIGIN: {_origin_}")  # noqa :G004
            log.debug(f"GOT CLIENT: {client!s}")  # noqa :G004
            if client is None:
                return None

            ws_loop = RPCServerThread.get_thread().loop
            default_kw = extract_default_kwargs(func)

            kwargs = default_kw | kwargs
            func_name = func.__qualname__

            # Remove class namespace
            if "." in func_name:
                func_name = func.__qualname__.split(".")[-1]

            # Add specified namespace if applicable
            if namespace is not None and namespace:
                func_name = f"{namespace}.{func_name}"

            fut = asyncio.run_coroutine_threadsafe(
                client.call(func_name, **kwargs), ws_loop
            )
            # Set default timeout to prevent any operation
            # decorated with @call_from_origin from permanently blocking
            timeout = 10.0 if not wait_forever else None
            try:
                return fut.result(timeout=timeout)
            except ClientException as exc:
                # Raise the error the ComfyUI page reported, e.g. why ComfyUI
                # refused to run a workflow, instead of the wsrpc payload.
                raise RuntimeError(exc.message) from exc

        return _inner_wrapper

    return _outer_wrapper
