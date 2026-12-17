from __future__ import annotations

from ayon_comfyui.api.plugin import ComfyUIAutoCreator
from ayon_core.lib import MaterialSymbolsIcon


class CreateWorkfile(ComfyUIAutoCreator):
    identifier = "io.ayon.creators.comfyui.workfile"
    label = "Workfile"
    product_type = "workfile"
    product_base_type = "workfile"
    icon = MaterialSymbolsIcon("home_repair_service")

    default_variant = "Main"

    def get_detail_description(self):
        return """Auto creator Workfiles."""
