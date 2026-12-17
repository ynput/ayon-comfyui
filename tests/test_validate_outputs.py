"""Tests for the Validate Outputs publish plugin (no ComfyUI or AYON needed).

Needs `pyblish` (pyblish-base) and `aiohttp`.
"""

from __future__ import annotations

import contextlib
import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

import pyblish.api

sys.path.insert(0, os.path.dirname(__file__))
import _stubs  # noqa: E402

# Imported for real first, so they outlive the stubbed import below.
from ayon_comfyui.api import comfy_http, comfy_publish  # noqa: E402, F401

PLUGIN_FILE = (
    _stubs.CLIENT_DIR / "ayon_comfyui" / "plugins" / "publish"
    / "validate_outputs.py"
)


class PublishValidationError(Exception):
    """Stands in for ayon_core's."""

    def __init__(self, message: str, **_kwargs: object) -> None:
        super().__init__(message)


def load_plugin() -> types.ModuleType:
    """Import the plugin with stubs for AYON and the host's bridge."""
    publish = types.ModuleType("ayon_core.pipeline.publish")
    publish.PublishValidationError = PublishValidationError
    publish.get_errored_instances_from_context = lambda *_args: []
    pipeline = types.ModuleType("ayon_core.pipeline")
    pipeline.registered_host = lambda: None
    pipeline.publish = publish
    bridge = types.ModuleType("ayon_comfyui.api.bridge")
    bridge.get_bridge = lambda: None
    stubs = {
        "ayon_core": types.ModuleType("ayon_core"),
        "ayon_core.pipeline": pipeline,
        "ayon_core.pipeline.publish": publish,
        "ayon_comfyui.api.bridge": bridge,
    }
    with mock.patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location(
            "validate_outputs", PLUGIN_FILE
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


plugin = load_plugin()


def instance_with_run(**run) -> pyblish.api.Instance:
    """Return an instance as `CollectComfyUIOutputs` leaves it."""
    context = pyblish.api.Context()
    instance = context.create_instance("imageMain")
    instance.data.update(
        productName="imageMain",
        productType="image",
        instance_id="11111111-2222-3333-4444-555555555555",
        comfyui={
            "promptId": None,
            "prompt": None,
            "workflow": None,
            "outputNodeId": "9",
            "recooked": False,
            "outputs": [],
            **run,
        },
    )
    return instance


class ValidateOutputsTests(unittest.TestCase):
    def validate(self, instance: pyblish.api.Instance) -> None:
        plugin.ValidateOutputs().process(instance)

    def test_recook_publish_passes_before_anything_ran(self):
        # The outputs only exist once the publish ran the workflow.
        self.validate(instance_with_run(promptId="p1", recooked=True))

    def test_earlier_run_with_outputs_passes(self):
        self.validate(instance_with_run(
            promptId="p1",
            outputs=[{"filename": "imageMain_00001_.png", "role": "main"}],
        ))

    def test_no_earlier_run_without_recook_fails(self):
        with self.assertRaisesRegex(
            PublishValidationError, "'imageMain' has no output to publish"
        ):
            self.validate(instance_with_run())


class FakeStub:
    """Records which workflow each publish node call targeted."""

    def __init__(self, node_count: int) -> None:
        self.node_count = node_count
        self.target = None
        self.calls = []

    @contextlib.contextmanager
    def target_workflow(self, target):
        self.target = target
        try:
            yield
        finally:
            self.target = None

    def _call(self, name, instance_ids, **kwargs):
        self.calls.append((name, instance_ids, kwargs, self.target))
        return self.node_count

    def select_publish_nodes(self, instance_ids):
        return self._call("select", instance_ids)

    def set_publish_nodes_recook(self, instance_ids, *, recook):
        return self._call("recook", instance_ids, recook=recook)

    def cook_publish_nodes(self, instance_ids):
        return self._call("cook", instance_ids)


class ActionTests(unittest.TestCase):
    ACTIONS = (
        ("select", "SelectInvalidAction", {}),
        ("recook", "EnableRecookAction", {"recook": True}),
        ("cook", "CookNowAction", {}),
    )

    def run_action(self, action: str, node_count: int) -> FakeStub:
        stub = FakeStub(node_count)
        context = pyblish.api.Context()
        context.data["comfyuiWorkflow"] = {
            "workflow_key": "k1", "workflow_label": "sh010_v002",
        }
        host = types.SimpleNamespace(stub=stub)
        with mock.patch.multiple(
            plugin,
            registered_host=lambda: host,
            get_errored_instance_ids=lambda *_args: ["i1"],
        ):
            getattr(plugin, action)().process(context, plugin.ValidateOutputs)
        return stub

    def test_actions_act_on_the_collected_workflow(self):
        # Not the active tab: the artist may have switched tabs since.
        for name, action, kwargs in self.ACTIONS:
            with self.subTest(action):
                stub = self.run_action(action, node_count=1)
                self.assertEqual(stub.calls, [(
                    name, ["i1"], kwargs,
                    {"workflow_key": "k1", "workflow_label": "sh010_v002"},
                )])

    def test_no_nodes_names_the_collected_workflow(self):
        for _name, action, _kwargs in self.ACTIONS:
            with self.subTest(action), self.assertRaisesRegex(
                RuntimeError, "'sh010_v002' no longer has the publish nodes"
            ):
                self.run_action(action, node_count=0)


if __name__ == "__main__":
    unittest.main()
