"""Define collector for the frame range of generated images and videos."""

from __future__ import annotations

import os

import pyblish.api
from ayon_core.lib.transcoding import get_ffprobe_data
from ayon_core.pipeline.publish import KnownPublishError

from ayon_comfyui.api import comfy_publish
from ayon_comfyui.api.publish_lib import get_product_base_type


class CollectFrameRange(pyblish.api.InstancePlugin):
    """Collect the frame range of generated images and videos.

    Each image, or video frame, is one frame, starting at 1, without
    handles. Extract Review needs `frameStart`, `frameEnd` and `fps`; images
    take the frame rate from the task, videos have their own, read with
    ffprobe. Runs once `ExtractComfyUIOutputs` downloaded the outputs.

    The range goes on the instance only: Extract Review reads it there, and
    a `frameStart` on the representation would renumber an image sequence.
    """

    order = pyblish.api.ExtractorOrder - 0.43
    label = "Collect Frame Range"
    hosts = ["comfyui"]
    families = ["image", "render"]

    def process(self, instance: pyblish.api.Instance) -> None:
        """Set the frame range from the review's images or video."""
        review = next(
            (
                repre
                for repre in instance.data.get("representations", [])
                if "review" in repre.get("tags", [])
            ),
            None,
        )
        if not review:
            return

        fps = instance.data.get("fps") or instance.context.data["fps"]
        files = review["files"]
        if get_product_base_type(instance) == "image":
            frame_count = 1 if isinstance(files, str) else len(files)
            data = comfy_publish.frame_range(frame_count, fps)
        else:
            data = self._video_frame_range(
                os.path.join(review["stagingDir"], files), fps
            )
        instance.data.update(data)
        self.log.debug(
            "Frame range: 1-%s at %s fps", data["frameEnd"], data["fps"]
        )

    def _video_frame_range(self, path: str, fps: float) -> dict:
        """Return the frame range of the video at `path`.

        A video ffprobe can't read fails the publish rather than skipping
        its review: Extract Review reads it with ffmpeg as well, so keeping
        the review would only fail there with a less clear error, and
        dropping it would publish a probably broken video without the
        review the artist expects, behind a warning that's easily missed.
        """
        try:
            return comfy_publish.video_frame_range(
                path,
                fps,
                lambda path: get_ffprobe_data(path, logger=self.log),
            )
        except comfy_publish.PublishError as exc:
            msg = (
                f"{exc} Its review can't be made. Check the video in "
                "ComfyUI's output folder and run the workflow again."
            )
            raise KnownPublishError(msg) from exc
