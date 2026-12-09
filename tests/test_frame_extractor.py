import subprocess
from itertools import pairwise
from pathlib import Path

import numpy
import pytest
from PIL import Image

from film_scanner.frame_detect import naive_height
from film_scanner.frame_extractor import (
    AnalysedScan,
    FrameGeometry,
    analyse_scan,
    encode_video,
    frame_geometry,
    iter_movie_frames,
    side_a_boxes,
    side_a_frames,
    side_b_boxes,
    side_b_frames,
)
from film_scanner.image_with_mask import ImageWithMask

RAW_SCANS = sorted((Path(__file__).parent.parent / "raw").glob("scan*.png"))


def make_scan(image: Image.Image, tops: list[int]) -> AnalysedScan:
    # ImageWithMask turns its input a quarter, so build it from a dummy and
    # swap in the image we want; these tests never read the mask.
    holder = ImageWithMask(Image.new("RGB", (8, 8), "white"))
    holder.image = image
    return AnalysedScan(holder, tops, 0.0)


def white(width: int, height: int) -> Image.Image:
    return Image.new("RGB", (width, height), "white")


def test_turning_the_scan_keeps_all_of_it():
    image = ImageWithMask(Image.new("RGB", (2144, 1440), "white"))
    assert image.image.size == (1440, 2144)
    assert image.data.min() == 255  # no part was cut off and filled black


def test_geometry_uses_median_spacing_and_half_width():
    scans = [
        make_scan(white(400, 1000), [0, 200, 400]),
        make_scan(white(420, 1000), [0, 210]),
    ]
    assert frame_geometry(scans) == FrameGeometry(200, 200)


def test_geometry_falls_back_to_nominal_height_for_single_frame():
    assert frame_geometry([make_scan(white(400, 1000), [10])]).height == naive_height


def test_side_a_is_right_half_reversed_and_side_b_is_left_half_in_order():
    scan = make_scan(white(400, 1000), [0, 200, 400])
    geom = FrameGeometry(200, 200)
    assert side_a_boxes(scan, geom) == [
        (200, 400, 400, 600),
        (200, 200, 400, 400),
        (200, 0, 400, 200),
    ]
    assert side_b_boxes(scan, geom) == [
        (0, 0, 200, 200),
        (0, 200, 200, 400),
        (0, 400, 200, 600),
    ]


def labelled_scan(scan_no: int, tops: list[int]) -> AnalysedScan:
    """Each frame is filled with a unique grey level and has a black marker
    in its top-left corner, so play order and side-B rotation are visible."""
    image = Image.new("RGB", (400, 1000))
    for i, top in enumerate(tops):
        for side, x in (("A", 200), ("B", 0)):
            image.paste(label(scan_no, side, i), (x, top, x + 200, top + 200))
            image.paste((0, 0, 0), (x, top, x + 20, top + 20))
    return make_scan(image, tops)


def label(scan_no: int, side: str, index: int) -> tuple[int, int, int]:
    value = 40 + scan_no * 60 + index * 10 + (5 if side == "B" else 0)
    return (value, value, value)


def test_movie_plays_a_forwards_then_b_backwards():
    first = labelled_scan(0, [0, 200])
    second = labelled_scan(1, [0, 200, 400])
    frames = list(iter_movie_frames([first, second], FrameGeometry(200, 200)))

    expected = [
        label(0, "A", 1),
        label(0, "A", 0),
        label(1, "A", 2),
        label(1, "A", 1),
        label(1, "A", 0),
        label(1, "B", 0),
        label(1, "B", 1),
        label(1, "B", 2),
        label(0, "B", 0),
        label(0, "B", 1),
    ]
    assert [frame.getpixel((100, 100)) for frame in frames] == expected
    # Side A keeps its orientation, side B is turned upside down.
    assert frames[0].getpixel((5, 5)) == (0, 0, 0)
    assert frames[-1].getpixel((194, 194)) == (0, 0, 0)


def test_geometry_needs_scans():
    with pytest.raises(ValueError):
        frame_geometry([])


def test_encode_video_reports_ffmpeg_error(monkeypatch, tmp_path: Path):
    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args, 1, "", "noise\nUnknown encoder\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    frames = [Image.new("RGB", (4, 4))]
    with pytest.raises(RuntimeError, match="exit 1.*Unknown encoder"):
        encode_video(frames, 12, tmp_path / "out.mp4")


@pytest.mark.skipif(not RAW_SCANS, reason="no raw scans available")
def test_real_scan_finds_frames():
    scan = analyse_scan(RAW_SCANS[0])
    # The scans hold 8 whole frames per side.
    assert len(scan.frame_tops) >= 7


def seam_votes(scans, geom, side_frames, forward: bool) -> tuple[int, int]:
    """How many joins between consecutive scans look smoother in the current
    within-scan order than with each scan's frames reversed."""

    def small(frames):
        return [
            numpy.asarray(f.convert("L").resize((40, 60)), dtype=float) for f in frames
        ]

    def diff(x, y):
        return numpy.abs(x - y).mean()

    current = reversed_ = 0
    for earlier, later in pairwise(small(side_frames(s, geom)) for s in scans):
        first, second = (earlier, later) if forward else (later, earlier)
        if diff(first[-1], second[0]) < diff(first[0], second[-1]):
            current += 1
        else:
            reversed_ += 1
    return current, reversed_


@pytest.mark.skipif(len(RAW_SCANS) < 30, reason="needs a run of real scans")
def test_frames_within_a_scan_join_up_with_the_next_scan():
    # Single joins are noisy (cuts, pans); over 30 scans the order is clear.
    scans = [analyse_scan(path) for path in RAW_SCANS[:30]]
    geom = frame_geometry(scans)
    a_current, a_reversed = seam_votes(scans, geom, side_a_frames, forward=True)
    b_current, b_reversed = seam_votes(scans, geom, side_b_frames, forward=False)
    assert a_current > a_reversed
    assert b_current > b_reversed
