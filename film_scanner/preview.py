"""What the user checks before keeping a scan.

Both sides are previewed together with the neighbouring part of the
previous scan, in the order they will play in the video:

* side A runs down the strip, so the previous scan's last frames come
  *before* this scan's frames;
* side B comes back up the strip (scans in reverse), so this scan's
  frames come *before* the previous scan's first frames.
"""

from dataclasses import dataclass, field
from itertools import islice

from PIL import Image

from film_scanner.frame_extractor import (
    VIDEO_CROP_RIGHT,
    AnalysedScan,
    FrameGeometry,
    frame_geometry,
    side_a_frames,
    side_b_frames,
)

PREVIOUS_FRAMES = 8


@dataclass
class Clip:
    frames: list[Image.Image] = field(default_factory=list)
    from_previous: list[bool] = field(default_factory=list)

    def extend(self, frames, from_previous: bool) -> None:
        frames = [as_in_video(frame) for frame in frames]
        self.frames.extend(frames)
        self.from_previous.extend([from_previous] * len(frames))


@dataclass
class ScanPreview:
    scan: AnalysedScan
    geometry: FrameGeometry
    side_a: Clip
    side_b: Clip
    warning: str | None


def as_in_video(frame: Image.Image) -> Image.Image:
    """Crop the frame the way the video does."""
    w, h = frame.size
    return frame.crop((0, 0, max(1, w - VIDEO_CROP_RIGHT), h))


def build_preview(
    scan: AnalysedScan, previous: AnalysedScan | None = None
) -> ScanPreview:
    geom = frame_geometry([previous, scan] if previous else [scan])

    side_a = Clip()
    side_b = Clip()
    if previous is not None:
        side_a.extend(list(side_a_frames(previous, geom))[-PREVIOUS_FRAMES:], True)
    side_a.extend(side_a_frames(scan, geom), False)
    side_b.extend(side_b_frames(scan, geom), False)
    if previous is not None:
        side_b.extend(islice(side_b_frames(previous, geom), PREVIOUS_FRAMES), True)

    return ScanPreview(scan, geom, side_a, side_b, check_scan(scan, previous))


def check_scan(scan: AnalysedScan, previous: AnalysedScan | None) -> str | None:
    found = len(scan.frame_tops)
    if found == 0:
        return (
            "No frames were found in this picture. Is the film in the "
            "scanner and the light on?"
        )
    if previous is not None:
        usual = len(previous.frame_tops)
        if abs(found - usual) >= 2:
            return (
                f"Found {found} frames on each side, but the previous scan "
                f"had {usual}. Check the picture and the clip before keeping it."
            )
    return None
