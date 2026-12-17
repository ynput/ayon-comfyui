"""Tests for the ComfyUI creators, with stand-ins for AYON and the tab.

Run from the repository root with `python -m pytest tests`.
"""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

CLIENT_DIR = Path(__file__).parents[1] / "client"
CREATE_DIR = CLIENT_DIR / "ayon_comfyui" / "plugins" / "create"


class AttrDef:
    """Stands in for ayon_core's attribute definitions."""

    def __init__(self, key, default=None, items=None, **_kwargs):
        self.key = key
        self.default = default if items is None else next(iter(items))


class CreatedInstance:
    """Stands in for ayon_core's."""

    def __init__(self, product_type, product_name, data, _creator):
        self.data = dict(data, productType=product_type)
        self.data["productName"] = product_name

    def data_to_store(self):
        return dict(self.data)


class ComfyUICreator:
    """Stands in for the ComfyUI creators' base class."""

    def __init__(self):
        self.stub = mock.Mock()

    def _add_instance_to_context(self, _instance):
        pass


def load_creator(module_name, class_name, instances=()):
    """Import a creator plugin with stand-ins for what it imports."""
    lib = types.ModuleType("ayon_core.lib")
    lib.BoolDef = lib.EnumDef = lib.NumberDef = lib.TextDef = AttrDef
    lib.MaterialSymbolsIcon = lambda _name: None
    pipeline = types.ModuleType("ayon_core.pipeline")
    pipeline.CreatedInstance = CreatedInstance
    pipeline.CreatorError = type("CreatorError", (Exception,), {})
    create = types.ModuleType("ayon_core.pipeline.create")
    create.PRODUCT_NAME_ALLOWED_SYMBOLS = "a-zA-Z0-9_."
    host_pipeline = types.ModuleType("ayon_comfyui.api.pipeline")
    host_pipeline.list_instances = lambda: list(instances)
    plugin = types.ModuleType("ayon_comfyui.api.plugin")
    plugin.ComfyUICreator = ComfyUICreator
    rpc_stub = types.ModuleType("ayon_comfyui.api.rpc_stub")
    rpc_stub.PublishType = mock.Mock()
    stubs = {
        "ayon_core": types.ModuleType("ayon_core"),
        "ayon_core.lib": lib,
        "ayon_core.pipeline": pipeline,
        "ayon_core.pipeline.create": create,
        "ayon_comfyui": types.ModuleType("ayon_comfyui"),
        "ayon_comfyui.api": types.ModuleType("ayon_comfyui.api"),
        "ayon_comfyui.api.pipeline": host_pipeline,
        "ayon_comfyui.api.plugin": plugin,
        "ayon_comfyui.api.rpc_stub": rpc_stub,
    }
    with mock.patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location(
            module_name, CREATE_DIR / f"{module_name}.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return getattr(module, class_name)


class ProductNameTests(unittest.TestCase):
    """The product name is the one AYON built from the product name
    profiles, without a prefix or unique name of the creator's own. Products
    in other folders may share it: save nodes write per instance."""

    CREATORS = (
        ("create_image", "CreateImage", "imageMain"),
        ("create_video", "CreateVideo", "renderMain"),
        ("create_model", "CreateModel", "modelMain"),
    )

    @staticmethod
    def create(creator, product_name):
        pre_create_data = {
            definition.key: definition.default
            for definition in creator.get_pre_create_attr_defs()
        }
        creator.create(product_name, {}, pre_create_data)
        return creator.stub.create_publish_node.call_args[0][0]

    def test_creators_keep_the_product_name(self):
        for module_name, class_name, product_name in self.CREATORS:
            with self.subTest(class_name):
                creator = load_creator(module_name, class_name)()
                node = self.create(creator, product_name)
                self.assertEqual(node["productName"], product_name)
                self.assertFalse(
                    {"prefix", "unique_name", "use_unique_name"}
                    & set(node["creator_attributes"])
                )

    def test_creators_allow_a_product_name_in_use(self):
        for module_name, class_name, product_name in self.CREATORS:
            with self.subTest(class_name):
                creator_cls = load_creator(module_name, class_name)
                existing = {
                    "productType": creator_cls.product_type,
                    "productName": product_name,
                    "folderPath": "/shots/sh010",
                }
                creator_cls = load_creator(
                    module_name, class_name, instances=[existing]
                )
                node = self.create(creator_cls(), product_name)
                self.assertEqual(node["productName"], product_name)


if __name__ == "__main__":
    unittest.main()
