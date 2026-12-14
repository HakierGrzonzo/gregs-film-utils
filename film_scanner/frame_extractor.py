import subprocess
import tempfile
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from itertools import pairwise
from logging import getLogger
from pathlib import Path
from statistics import median_low

from deskew import determine_skew
from PIL import Image

from film_scanner.crop import crop_film
from film_scanner.frame_detect import detect_frames, naive_height
from film_scanner.image_with_mask import ImageWithMask

logger = getLogger(__name__)

# The video drops this many pixels off the right of every frame (the
# sprocket-hole edge).
VIDEO_CROP_RIGHT = 160


@dataclass
class AnalysedScan:
    """A single scan of the strip, deskewed and cropped, with detected frames.

    The scan is turned a quarter anticlockwise for analysis, so frame_tops
    run from the right end of the strip (as it lies in the scanner) to the
    left. Side A, played first with scans in order, is the bottom row and runs
    left to right; side B, the return pass with scans in reverse, is the top
    row and runs right to left. Side A is the right half of the turned image,
    side B the left half.
    """

    image: ImageWithMask
    frame_tops: list[int]
    skew: float

    @property
    def size(self) -> tuple[int, int]:
        return self.image.image.size


@dataclass(frozen=True)
class FrameGeometry:
    width: int
    height: int


def analyse_scan(source: str | Path | Image.Image) -> AnalysedScan:
    image = ImageWithMask(source)

    skew_angle = determine_skew(image.data, max_angle=5, min_angle=-5)
    if skew_angle is not None and abs(skew_angle) > 0:
        logger.info(f"Fixing skew on image by {skew_angle:02}deg")
        image.rotate(skew_angle)

    crop_film(image)

    frame_tops = list(detect_frames(image))
    name = source if isinstance(source, (str, Path)) else "captured image"
    logger.info(f"Consumed {name} with {len(frame_tops) * 2} frames")
    return AnalysedScan(image, frame_tops, skew_angle or 0.0)


def frame_geometry(scans: Sequence[AnalysedScan]) -> FrameGeometry:
    if not scans:
        raise ValueError("No scans to measure frames from")
    frame_heights = []
    frame_widths = []
    for scan in scans:
        frame_heights.extend(b - a for a, b in pairwise(scan.frame_tops))
        frame_widths.append(scan.size[0])

    # A lone scan with <2 detected frames (e.g. a fresh capture being
    # previewed) has no spacing to measure; fall back to the nominal pitch.
    height = median_low(frame_heights) if frame_heights else naive_height
    width = median_low(frame_widths) // 2
    return FrameGeometry(width, height)


def side_a_boxes(scan: AnalysedScan, geom: FrameGeometry):
    """Crop boxes (in the analysed image's coordinates) of side A, play order."""
    w, _h = scan.size
    return [(w // 2, top, w, top + geom.height) for top in reversed(scan.frame_tops)]


def side_b_boxes(scan: AnalysedScan, geom: FrameGeometry):
    """Crop boxes (in the analysed image's coordinates) of side B, play order."""
    w, _h = scan.size
    return [(0, top, w // 2, top + geom.height) for top in scan.frame_tops]


def side_a_frames(scan: AnalysedScan, geom: FrameGeometry) -> Iterator[Image.Image]:
    for box in side_a_boxes(scan, geom):
        yield scan.image.image.crop(box).resize((geom.width, geom.height))


def side_b_frames(scan: AnalysedScan, geom: FrameGeometry) -> Iterator[Image.Image]:
    for box in side_b_boxes(scan, geom):
        frame = scan.image.image.crop(box).rotate(180)
        yield frame.resize((geom.width, geom.height))


def iter_movie_frames(
    scans: Sequence[AnalysedScan], geom: FrameGeometry
) -> Iterator[Image.Image]:
    """Side A going down the strip, then side B coming back up."""
    for scan in scans:
        yield from side_a_frames(scan, geom)
    for scan in reversed(scans):
        yield from side_b_frames(scan, geom)


def movie_frame_count(scans: Sequence[AnalysedScan]) -> int:
    return 2 * sum(len(scan.frame_tops) for scan in scans)


def encode_video(
    frames: Iterable[Image.Image],
    framerate: int,
    output_path: Path,
):
    with tempfile.TemporaryDirectory(prefix="film_scanner") as tempdir:
        for index, frame in enumerate(frames):
            frame.save(f"{tempdir}/frame_{index:05}.bmp")

        result = subprocess.run(
            [
                "ffmpeg",
                "-framerate",
                str(framerate),
                "-y",
                "-pattern_type",
                "glob",
                "-i",
                f"{tempdir}/*.bmp",
                "-vf",
                f"crop=in_w-{VIDEO_CROP_RIGHT}:x=0,scale=1280:-2",
                "-pix_fmt",
                "yuv420p",
                "-profile:v",
                "baseline",
                "-level",
                "3.0",
                "-preset",
                "slower",
                "-crf",
                "10",
                str(output_path),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            logger.error(result.stderr)
            last_line = (result.stderr.strip().splitlines() or [""])[-1]
            raise RuntimeError(f"ffmpeg failed (exit {result.returncode}): {last_line}")


class FrameExtractor:
    def __init__(self) -> None:
        self.scans = list[AnalysedScan]()

    def feed(self, path: str | Path):
        self.scans.append(analyse_scan(path))

    def extract_frames(self, framerate: int, output_path: Path):
        geom = frame_geometry(self.scans)
        encode_video(iter_movie_frames(self.scans, geom), framerate, output_path)
