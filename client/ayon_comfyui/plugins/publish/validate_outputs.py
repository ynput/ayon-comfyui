from __future__ import annotations

import inspect

import pyblish.api
from ayon_core.pipeline import registered_host
from ayon_core.pipeline.publish import (
    PublishValidationError,
    get_errored_instances_from_context,
)

from ayon_comfyui.api.publish_lib import COMFYUI_KEY


def get_errored_instance_ids(
    context: pyblish.api.Context, plugin: type[pyblish.api.Plugin]
) -> list[str]:
    return [
        instance.data["instance_id"]
        for instance in get_errored_instances_from_context(context, plugin)
    ]


def check_nodes_found(context: pyblish.api.Context, node_count: int) -> None:
    if not node_count:
        label = (context.data.get("comfyuiWorkflow") or {}).get(
            "workflow_label"
        )
        msg = (
            f"The published ComfyUI workflow '{label or '?'}' no longer has "
            "the publish nodes of these products."
        )
        raise RuntimeError(msg)


class SelectInvalidAction(pyblish.api.Action):
    """Select the nodes without output in the published ComfyUI workflow."""

    label = "Select invalid"
    on = "failed"
    icon = "search"

    def process(self, context, plugin):  # noqa: D102
        instance_ids = get_errored_instance_ids(context, plugin)
        stub = registered_host().stub
        with stub.target_workflow(context.data.get("comfyuiWorkflow")):
            count = stub.select_publish_nodes(instance_ids)
        check_nodes_found(context, count)


class EnableRecookAction(pyblish.api.Action):
    """Enable "Recook on publish" on the nodes without output."""

    label = "Enable recook on publish"
    on = "failed"
    icon = "refresh"

    def process(self, context, plugin):  # noqa: D102
        instance_ids = get_errored_instance_ids(context, plugin)
        stub = registered_host().stub
        with stub.target_workflow(context.data.get("comfyuiWorkflow")):
            count = stub.set_publish_nodes_recook(instance_ids, recook=True)
        check_nodes_found(context, count)
        self.log.info("Enabled recook on publish. Publish again.")


class CookNowAction(pyblish.api.Action):
    """Run the published ComfyUI workflow for the nodes without output."""

    label = "Cook now"
    on = "failed"
    icon = "play"

    def process(self, context, plugin):  # noqa: D102
        instance_ids = get_errored_instance_ids(context, plugin)
        stub = registered_host().stub
        with stub.target_workflow(context.data.get("comfyuiWorkflow")):
            count = stub.cook_publish_nodes(instance_ids)
        check_nodes_found(context, count)
        self.log.info(
            "Queued the workflow in ComfyUI. Publish again once it finished."
        )


class ValidateOutputs(pyblish.api.InstancePlugin):
    """Validate that the product's node has an output to publish.

    A node only has outputs after the workflow ran in ComfyUI. With "Recook
    on publish" the publish runs it, so there is nothing to check here.
    """

    order = pyblish.api.ValidatorOrder
    label = "Validate Outputs"
    hosts = ["comfyui"]
    families = ["image", "render", "model"]
    actions = [SelectInvalidAction, EnableRecookAction, CookNowAction]

    def process(self, instance: pyblish.api.Instance) -> None:
        run = instance.data[COMFYUI_KEY]
        if run["recooked"] or run["outputs"]:
            return

        product_name = instance.data["productName"]
        msg = (
            f"'{product_name}' has no output to publish. Run the workflow "
            "in this session's ComfyUI tab or enable 'Recook on publish' on "
            "its node, then publish again."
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

            Only runs of this workflow that were started from this AYON
            session or its ComfyUI tab count, and only when they finished
            successfully. Runs of a copy of the workflow, or from another
            browser tab or artist, are never published.

            To avoid this, enable **Recook on publish** on the node, e.g.
            with the **Enable recook on publish** action. Publishing then
            runs the workflow for the node itself, so it always publishes
            the output of the current workflow.
        """)
