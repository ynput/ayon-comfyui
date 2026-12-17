from __future__ import annotations

import inspect

import pyblish.api
from ayon_core.pipeline import registered_host
from ayon_core.pipeline.publish import (
    PublishValidationError,
    get_errored_instances_from_context,
)


def get_errored_instance_ids(
    context: pyblish.api.Context, plugin: type[pyblish.api.Plugin]
) -> list[str]:
    return [
        instance.data["instance_id"]
        for instance in get_errored_instances_from_context(context, plugin)
    ]


def check_nodes_found(node_count: int | None) -> None:
    # `None` when the call failed in ComfyUI, e.g. an outdated page
    if not node_count:
        msg = (
            "ComfyUI handled no publish nodes. Reload the ComfyUI page "
            "(Ctrl+Shift+R) and try again."
        )
        raise RuntimeError(msg)


class SelectInvalidAction(pyblish.api.Action):
    """Select the nodes without output in ComfyUI."""

    label = "Select invalid"
    on = "failed"
    icon = "search"

    def process(self, context, plugin):  # noqa: D102
        instance_ids = get_errored_instance_ids(context, plugin)
        check_nodes_found(
            registered_host().stub.select_publish_nodes(instance_ids)
        )


class EnableRecookAction(pyblish.api.Action):
    """Enable "Recook on publish" on the nodes without output."""

    label = "Enable recook on publish"
    on = "failed"
    icon = "refresh"

    def process(self, context, plugin):  # noqa: D102
        instance_ids = get_errored_instance_ids(context, plugin)
        check_nodes_found(
            registered_host().stub.set_publish_nodes_recook(
                instance_ids, recook=True
            )
        )
        self.log.info("Enabled recook on publish. Publish again.")


class CookNowAction(pyblish.api.Action):
    """Run the workflow for the nodes without output."""

    label = "Cook now"
    on = "failed"
    icon = "play"

    def process(self, context, plugin):  # noqa: D102
        instance_ids = get_errored_instance_ids(context, plugin)
        check_nodes_found(
            registered_host().stub.cook_publish_nodes(instance_ids)
        )
        self.log.info("Workflow finished. Publish again.")


class ValidateOutputs(pyblish.api.InstancePlugin):
    """Validate that the product's node has an output to publish.

    A node only has outputs after the workflow ran in ComfyUI.
    """

    order = pyblish.api.ValidatorOrder
    label = "Validate Outputs"
    hosts = ["comfyui"]
    families = ["image", "render", "model"]
    actions = [SelectInvalidAction, EnableRecookAction, CookNowAction]

    def process(self, instance: pyblish.api.Instance) -> None:
        if instance.data.get("representations"):
            return

        product_name = instance.data["productName"]
        msg = (
            f"'{product_name}' has no output to publish. Run the workflow "
            "in ComfyUI or enable 'Recook on publish' on its node, then "
            "publish again."
        )
        raise PublishValidationError(
            msg,
            title="No output to publish",
            description=self.get_description(),
        )

    @staticmethod
    def get_description() -> str:
        return inspect.cleandoc("""
            ### No output to publish

            The node of this product has no output yet. A node only has
            outputs after the workflow ran in ComfyUI.

            Press **Run** in ComfyUI or use the **Cook now** action, wait
            for the workflow to finish and then publish again.

            To avoid this, enable **Recook on publish** on the node, e.g.
            with the **Enable recook on publish** action. Publishing then
            runs the workflow for the node itself, so it always publishes
            the output of the current workflow.

            If the workflow did run, the publish log of the collector shows
            why its output was skipped, e.g. an unsupported file type.
        """)
