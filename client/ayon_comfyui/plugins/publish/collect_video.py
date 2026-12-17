"""Define collector for video."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlretrieve

import pyblish.api
from ayon_comfyui.api.rpc_stub import PublishType
from ayon_core.lib.transcoding import get_ffprobe_data
from ayon_core.pipeline import registered_host
from ayon_core.pipeline.publish import PublishError
from ayon_core.pipeline.publish.lib import get_instance_staging_dir

if TYPE_CHECKING:
    from ayon_comfyui.api.pipeline import ComfyUIHost


@dataclass
class VideoInfo:
    """Contains information about a video for publishing."""

    video_file: str | None = field(default=None)
    video_extension: str | None = field(default=None)
    thumbnail_file: str | None = field(default=None)
    thumbnail_extension: str | None = field(default=None)


def naive_reconstruct_querydict(qs_parsed: dict[str, list]) -> str:
    """Return reconstructed query string without leading '?'."""
    qs = []
    for key, values in qs_parsed.items():
        qs.extend([f"{key}={value}" for value in values])
    return "&".join(qs)


def parse_frame_rate(value: object) -> float | None:
    """Return an ffprobe frame rate, such as "24000/1001", as a number.

    Returns None for anything but a positive rate, e.g. ffprobe's "0/0".
    """
    try:
        rate = float(Fraction(str(value).strip()))
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    return rate if rate > 0 else None


def _positive_number(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _tag_duration(value: object) -> float | None:
    """Return a Matroska `DURATION` tag, such as "00:00:05.063", in seconds."""
    try:
        hours, minutes, seconds = str(value).split(":")
        return _positive_number(
            int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        )
    except ValueError:
        return None


def video_frame_count_and_fps(
    path: str, default_fps: float | None
) -> tuple[int, float | None]:
    """Return the frame count and frame rate of the video at `path`.

    The frame count is the video stream's `nb_frames`, or else its duration
    times its frame rate (WebM files have no frame count). A WebM video
    stream has its duration only in a tag: the container's duration is
    that of its longest stream, which can be the audio. The frame rate is
    the stream's `r_frame_rate`, else its `avg_frame_rate`, else
    `default_fps`.

    Raises:
        PublishError: When ffprobe can't read the video or its length.
    """
    try:
        data = get_ffprobe_data(path)
    except Exception as exc:  # noqa: BLE001
        msg = f"Unable to read the video '{path}' with ffprobe: {exc}"
        raise PublishError(msg) from exc
    stream = next(
        (
            stream
            for stream in data.get("streams") or []
            if stream.get("codec_type") == "video"
        ),
        None,
    )
    if stream is None:
        msg = f"Unable to read the video '{path}': it has no video stream."
        raise PublishError(msg)

    fps = (
        parse_frame_rate(stream.get("r_frame_rate"))
        or parse_frame_rate(stream.get("avg_frame_rate"))
        or default_fps
    )
    frames = _positive_number(stream.get("nb_frames"))
    if frames is None and fps:
        duration = (
            _positive_number(stream.get("duration"))
            or _tag_duration((stream.get("tags") or {}).get("DURATION"))
            or _positive_number((data.get("format") or {}).get("duration"))
        )
        if duration is not None:
            frames = duration * fps
    frame_count = round(frames) if frames else 0
    if frame_count < 1:
        msg = f"Unable to read the length of the video '{path}'."
        raise PublishError(msg)
    return frame_count, fps


class CollectVideo(pyblish.api.InstancePlugin):
    """Collect video for publish."""

    order = pyblish.api.CollectorOrder + 0.16
    label = "Collect Generated Video + Thumbnail"
    hosts = ["comfyui"]
    families = ["render"]

    default_variant = "Main"

    def process(self, instance: pyblish.api.Instance):
        host: ComfyUIHost = registered_host()
        image_urls = host.stub.get_publish_node_images(
            instance.data, publish_type=PublishType.VIDEO
        )
        if not image_urls:
            product_name = instance.data["productName"]
            msg = (
                f"No video to publish for '{product_name}': its node has"
                " no output yet. Run the workflow in ComfyUI, then publish"
                " again."
            )
            raise PublishError(msg)

        video_info = VideoInfo()
        video_exts = {".mp4", ".webm"}
        video_info.thumbnail_extension = ".png"

        instance.data["anatomyData"] = instance.context.data["anatomyData"]
        staging_dir = get_instance_staging_dir(instance)
        self.log.debug("Outputting video to %s", staging_dir)

        video_link = next(iter(image_urls))
        if video_link is None:
            self.log.warning("Nothing could be collected. (No url returned.)")
            return

        # Download video
        parse = urlsplit(video_link)
        query = parse_qs(parse.query)
        filename = next(iter(query.get("filename")), None)
        if filename is None:
            self.log.warning(
                "Nothing could be collected. (No filename in query.)"
            )
            return
        if (extension := Path(filename).suffix) not in video_exts:
            self.log.warning(
                "Nothing could be collected. "
                "(filename has invalid extension for video.)"
            )
            return
        video_info.video_extension = extension
        destination = os.path.join(
            staging_dir, instance.data.get("productName"), filename
        )
        video_info.video_file = os.path.join(
            instance.data.get("productName"), filename
        )
        Path(destination).parent.mkdir(parents=True, exist_ok=True)
        urlretrieve(video_link, destination)  # noqa: S310

        # retrieve thumbnail
        thumb_filename = f"{Path(filename).stem}_{extension[1:]}_thumb.png"
        query["filename"] = [thumb_filename]
        thumb_url = parse._replace(
            query=naive_reconstruct_querydict(query)
        ).geturl()
        self.log.debug(f"Retrieving generated thumbnail via: {thumb_url}")
        thumb_destination = os.path.join(
            staging_dir, instance.data.get("productName"), thumb_filename
        )
        urlretrieve(thumb_url, thumb_destination)  # noqa: S310
        video_info.thumbnail_file = os.path.join(
            instance.data.get("productName"), thumb_filename
        )

        # Each video frame is one frame, starting at 1, without handles.
        # Extract Review needs `frameStart`, `frameEnd` and `fps`.
        frame_count, fps = video_frame_count_and_fps(
            destination,
            instance.data.get("fps") or instance.context.data.get("fps"),
        )
        instance.data.update({
            "frameStart": 1,
            "frameEnd": frame_count,
            "handleStart": 0,
            "handleEnd": 0,
            "frameStartHandle": 1,
            "frameEndHandle": frame_count,
            "fps": fps,
        })
        self.log.debug("Frame range: 1-%s at %s fps", frame_count, fps)

        # marking instance as reviewable
        instance.data["review"] = True
        instance.data["families"].append("review")

        # creating representation
        instance.data["representations"].append(
            {
                "name": video_info.video_extension[1:],
                "ext": video_info.video_extension[1:],
                "files": video_info.video_file,
                "stagingDir": staging_dir,
                "tags": ["review"],
            }
        )

        # Thumbnail
        thumbnail = {
            "name": "thumbnail",
            "ext": video_info.thumbnail_extension[1:],
            "files": video_info.thumbnail_file,
            "stagingDir": staging_dir,
            "tags": ["thumbnail"],
        }

        instance.data["representations"].append(thumbnail)
