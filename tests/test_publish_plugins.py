"""Tests for the ComfyUI publish plugins (no ComfyUI or AYON needed).

They run against stand-ins for AYON and for ComfyUI's HTTP API, and need
`pyblish` (pyblish-base) and `aiohttp`.
"""

from __future__ import annotations

import contextlib
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import pyblish.api

sys.path.insert(0, os.path.dirname(__file__))
import _stubs  # noqa: E402

# Imported for real first, so they outlive the stubbed imports below.
from ayon_comfyui.api import comfy_http, comfy_publish  # noqa: E402, F401
from test_comfy_publish import (  # noqa: E402
    INSTANCE,
    FakeHttp,
    history_entry,
    save_node,
)

PLUGINS_DIR = _stubs.CLIENT_DIR / "ayon_comfyui" / "plugins" / "publish"


class KnownPublishError(Exception):
    """Stands in for ayon_core's."""


class PublishValidationError(Exception):
    """Stands in for ayon_core's."""

    def __init__(self, message: str, **_kwargs: object) -> None:
        super().__init__(message)


def probe_video(_path: str, logger: object = None) -> dict:
    """Stands in for ffprobe: a 49 frame video at 24 fps."""
    return {"streams": [
        {"codec_type": "video", "nb_frames": "49", "r_frame_rate": "24/1"},
    ]}


def load_plugins(*names: str) -> list[types.ModuleType]:
    """Import the plugins with stubs for AYON and the host's bridge."""
    publish = types.ModuleType("ayon_core.pipeline.publish")
    publish.KnownPublishError = KnownPublishError
    publish.PublishValidationError = PublishValidationError
    publish.get_errored_instances_from_context = lambda *_args: []
    publish_lib = types.ModuleType("ayon_core.pipeline.publish.lib")
    publish_lib.get_instance_staging_dir = (
        lambda instance: instance.data["stagingDir"]
    )
    publish.lib = publish_lib
    pipeline = types.ModuleType("ayon_core.pipeline")
    pipeline.registered_host = lambda: None
    pipeline.publish = publish
    transcoding = types.ModuleType("ayon_core.lib.transcoding")
    transcoding.get_ffprobe_data = probe_video
    lib = types.ModuleType("ayon_core.lib")
    lib.transcoding = transcoding
    bridge = types.ModuleType("ayon_comfyui.api.bridge")
    bridge.get_bridge = lambda: None
    stubs = {
        "ayon_core": types.ModuleType("ayon_core"),
        "ayon_core.lib": lib,
        "ayon_core.lib.transcoding": transcoding,
        "ayon_core.pipeline": pipeline,
        "ayon_core.pipeline.publish": publish,
        "ayon_core.pipeline.publish.lib": publish_lib,
        "ayon_comfyui.api.bridge": bridge,
    }
    modules = []
    with mock.patch.dict(sys.modules, stubs):
        for name in names:
            spec = importlib.util.spec_from_file_location(
                name, PLUGINS_DIR / f"{name}.py"
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            modules.append(module)
    return modules


collect, validate, extract, frame_range = load_plugins(
    "collect_comfyui_outputs",
    "validate_outputs",
    "extract_comfyui_outputs",
    "collect_frame_range",
)
OUTPUT_PLUGINS = sorted(
    (
        collect.CollectComfyUIOutputs,
        validate.ValidateOutputs,
        extract.ExtractComfyUIOutputs,
        frame_range.CollectFrameRange,
    ),
    key=lambda plugin: plugin.order,
)


def output(name: str, role: str = "main") -> dict:
    """Return an output file of the run "run" of the save node."""
    return {
        "filename": name,
        "subfolder": f"AYON/{INSTANCE}/run",
        "type": "output",
        "role": role,
    }


def instance_with_run(**run) -> pyblish.api.Instance:
    """Return an instance as `CollectComfyUIOutputs` leaves it."""
    context = pyblish.api.Context()
    instance = context.create_instance("imageMain")
    instance.data.update(
        productName="imageMain",
        productType="image",
        instance_id=INSTANCE,
        comfyui={
            "promptId": None,
            "prompt": None,
            "workflow": None,
            "outputNodeId": "2",
            "recooked": False,
            "outputs": [],
            **run,
        },
    )
    return instance


class ValidateOutputsTests(unittest.TestCase):
    def validate(self, instance: pyblish.api.Instance) -> None:
        validate.ValidateOutputs().process(instance)

    def test_recook_publish_passes_before_anything_ran(self):
        # The outputs only exist once the publish ran the workflow.
        self.validate(instance_with_run(promptId="p1", recooked=True))

    def test_earlier_run_with_outputs_passes(self):
        self.validate(instance_with_run(
            promptId="p1", outputs=[output("imageMain_00001_.png")],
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
            validate,
            registered_host=lambda: host,
            get_errored_instance_ids=lambda *_args: ["i1"],
        ):
            getattr(validate, action)().process(
                context, validate.ValidateOutputs
            )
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


class ProductBaseTypeTests(unittest.TestCase):
    """Custom product types act like the base type of their creator."""

    def publish(
        self, product_type: str, base_type: str, files: list[dict]
    ) -> pyblish.api.Instance:
        """Publish the run "run" of the save node with the output plugins."""
        http = FakeHttp({("GET", "/history/run"): {
            "run": history_entry("run", files=files),
        }})
        context = pyblish.api.Context()
        context.data.update(
            fps=25.0,
            comfyuiApiPrompt={
                "prompt": {"2": save_node(recook=False)},
                "workflow_id": "w1",
            },
            comfyuiPromptId="new",
            comfyuiTabPrompts=[{"prompt_id": "run", "workflow_id": "w1"}],
        )
        instance = context.create_instance("product")
        staging_dir = tempfile.TemporaryDirectory()
        self.addCleanup(staging_dir.cleanup)
        instance.data.update(
            instance_id=INSTANCE,
            productName="product",
            productType=product_type,
            productBaseType=base_type,
            families=[base_type],
            stagingDir=staging_dir.name,
        )
        with mock.patch.object(collect, "get_comfy_http", lambda: http), \
                mock.patch.object(extract, "get_comfy_http", lambda: http):
            for plugin in OUTPUT_PLUGINS:
                plugin().process(instance)
        return instance

    def test_custom_image_type_publishes_reviewed_sequence(self):
        instance = self.publish("conceptArt", "image", [
            output(f"ayon_{frame:04}.png") for frame in (1, 2, 3)
        ])
        self.assertTrue(instance.data["review"])
        self.assertIn("review", instance.data["families"])
        review, thumbnail = instance.data["representations"]
        self.assertEqual(review["tags"], ["review"])
        self.assertEqual(len(review["files"]), 3)
        self.assertEqual(thumbnail["tags"], ["thumbnail"])
        self.assertEqual(
            (instance.data["frameStart"], instance.data["frameEnd"]), (1, 3)
        )

    def test_custom_video_type_publishes_reviewed_video(self):
        instance = self.publish("shotVideo", "render", [
            output("ayon.mp4"), output("ayon_mp4_thumb.png", "thumbnail"),
        ])
        self.assertIn("review", instance.data["families"])
        review, thumbnail = instance.data["representations"]
        self.assertEqual(
            (review["files"], review["tags"]), ("ayon.mp4", ["review"])
        )
        self.assertEqual(thumbnail["files"], "ayon_mp4_thumb.png")
        self.assertEqual(
            (instance.data["frameEnd"], instance.data["fps"]), (49, 24.0)
        )

    def test_custom_video_type_checks_the_extension(self):
        with self.assertRaisesRegex(
            KnownPublishError, "'.png' output for a render product"
        ):
            self.publish("shotVideo", "render", [output("ayon.png")])


if __name__ == "__main__":
    unittest.main()
