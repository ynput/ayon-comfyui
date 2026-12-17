"""Tests of the creators against the real ayon-core.

Needs `ayon_core`, its vendored modules and Qt bindings, like
`test_pickers_ayon_core.py`; they are skipped unless those import (see
`AYON_TEST_SYS_PATH` there).
"""

from __future__ import annotations

import importlib
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
for _path in reversed(
    [p for p in os.environ.get("AYON_TEST_SYS_PATH", "").split(os.pathsep)
     if p]
):
    sys.path.insert(0, os.path.expandvars(_path))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import _stubs  # noqa: E402

try:
    import qtpy  # noqa: F401
    from ayon_core.pipeline import CreatedInstance  # noqa: F401
except Exception as exc:  # noqa: BLE001
    SKIP_REASON = f"ayon-core with Qt isn't importable: {exc}"
else:
    SKIP_REASON = ""

_other_modules: dict = {}


def _pop_ayon_comfyui_modules() -> dict:
    return {
        name: sys.modules.pop(name) for name in list(sys.modules)
        if name == "ayon_comfyui" or name.startswith("ayon_comfyui.")
    }


def setUpModule() -> None:  # noqa: N802
    """Use the real `ayon_comfyui` package, see `test_pickers_ayon_core.py`."""
    if SKIP_REASON:
        return
    _other_modules.update(_pop_ayon_comfyui_modules())
    sys.path.insert(0, str(_stubs.CLIENT_DIR))


def tearDownModule() -> None:  # noqa: N802
    if SKIP_REASON:
        return
    _pop_ayon_comfyui_modules()
    sys.modules.update(_other_modules)
    sys.path.remove(str(_stubs.CLIENT_DIR))


CREATORS = {
    "image": "CreateImage",
    "model": "CreateModel",
    "video": "CreateVideo",
}


@unittest.skipIf(SKIP_REASON, SKIP_REASON)
class CreateTests(unittest.TestCase):
    def test_no_instance_when_its_node_is_refused(self) -> None:
        # E.g. the Publisher's workflow isn't the active tab: ComfyUI
        # refuses to add the save node, and the instance must not be left
        # in the Publisher, where saving would write it without a node.
        for name, class_name in CREATORS.items():
            with self.subTest(name):
                module = importlib.import_module(
                    f"ayon_comfyui.plugins.create.create_{name}"
                )
                creator = object.__new__(getattr(module, class_name))
                added = []
                creator.create_context = mock.Mock(
                    creator_adds_instance=added.append
                )
                stub = mock.Mock()
                stub.create_publish_node.side_effect = RuntimeError(
                    "To add its AYON save node, switch to the workflow."
                )
                pre_create_data = {
                    attr_def.key: attr_def.default
                    for attr_def in creator.get_pre_create_attr_defs()
                    if hasattr(attr_def, "default")
                }
                with mock.patch.object(
                    type(creator), "stub", stub
                ), mock.patch.object(module, "list_instances", list):
                    with self.assertRaisesRegex(RuntimeError, "switch to"):
                        creator.create(
                            "Main",
                            {"folderPath": "/sh010", "task": "comp",
                             "variant": "Main"},
                            pre_create_data,
                        )
                self.assertEqual(added, [])
                stub.update_instance.assert_not_called()


if __name__ == "__main__":
    unittest.main()
