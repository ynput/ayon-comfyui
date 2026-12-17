from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pyblish.api

if TYPE_CHECKING:
    from ayon_comfyui.api.pipeline import ComfyUIHost

from ayon_core.host.interfaces import SaveWorkfileOptionalData
from ayon_core.pipeline import registered_host
from ayon_core.pipeline.publish import (
    PublishError,
    get_errored_plugins_from_context,
)
from ayon_core.pipeline.workfile import (
    save_next_version,
)


class IncrementWorkfile(pyblish.api.InstancePlugin):
    """Increment the current workfile.

    Saves the current scene with an increased version number.
    """

    label = "Increment Workfile"
    order = pyblish.api.IntegratorOrder + 9.0
    hosts = ["comfyui"]
    families = ["workfile"]
    optional = True

    def process(self, instance):
        context = instance.context
        errored_plugins = get_errored_plugins_from_context(context)
        if errored_plugins:
            raise RuntimeError(
                "Skipping incrementing current file because publishing failed."
            )

        version = None
        current_filepath: str = context.data["currentFile"]
        host: ComfyUIHost = registered_host()

        current_filename = os.path.basename(current_filepath)
        try:
            save_next_version(
                version=version,
                description=(
                    f"Incremented by publishing from {current_filename}"
                ),
                # Optimize the save by reducing needed queries for context
                prepared_data=SaveWorkfileOptionalData(
                    project_entity=context.data.get("projectEntity"),
                    project_settings=context.data.get("project_settings"),
                    anatomy=context.data.get("anatomy"),
                ),
            )
        except RuntimeError as exc:
            raise PublishError(
                "The workfile was published, but not incremented to the"
                " next version.",
                title="Can't increment the workfile",
                description=(
                    f"{exc}\n\n"
                    "The workfile itself was published. Instead of publishing"
                    " again, save the next version with the Workfiles tool."
                ),
            ) from exc

        new_scene_path = host.get_current_workfile()
        self.log.info(f"Incremented workfile to: {new_scene_path}")  # noqa: G004
