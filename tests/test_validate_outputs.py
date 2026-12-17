"""Tests for the Validate Outputs publish plugin (no ComfyUI or AYON needed).

Needs `pyblish` (pyblish-base) and `aiohttp`.
"""

from __future__ import annotations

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


if __name__ == "__main__":
    unittest.main()
