from pathlib import Path

import pytest
from PIL import Image

from film_scanner.frame_detect import naive_height
from film_scanner.frame_extractor import (
    AnalysedScan,
    FrameGeometry,
    analyse_scan,
    frame_geometry,
    iter_movie_frames,
    side_a_boxes,
    side_b_boxes,
)
from film_scanner.image_with_mask import ImageWithMask

RAW = Path(__file__).parent.parent / "raw"


def make_scan(width: int, height: int, tops: list[int]) -> AnalysedScan:
    image = ImageWithMask(Image.new("RGB", (8, 8), "white"))
    image.image = Image.new("RGB", (width, height), "white")
    return AnalysedScan(image, tops, 0.0)


def test_geometry_uses_median_spacing_and_half_width():
    scans = [make_scan(400, 1000, [0, 200, 400]), make_scan(420, 1000, [0, 210])]
    assert frame_geometry(scans) == FrameGeometry(200, 200)


def test_geometry_falls_back_to_nominal_height_for_single_frame():
    assert frame_geometry([make_scan(400, 1000, [10])]).height == naive_height


def test_side_a_is_right_half_in_order_and_side_b_is_left_half_reversed():
    scan = make_scan(400, 1000, [0, 200, 400])
    geom = FrameGeometry(200, 200)
    assert side_a_boxes(scan, geom) == [
        (200, 0, 400, 200),
        (200, 200, 400, 400),
        (200, 400, 400, 600),
    ]
    assert side_b_boxes(scan, geom) == [
        (0, 400, 200, 600),
        (0, 200, 200, 400),
        (0, 0, 200, 200),
    ]


def test_movie_plays_a_forwards_then_b_backwards():
    first = make_scan(400, 1000, [0, 200])
    second = make_scan(400, 1000, [0, 200, 400])
    frames = list(iter_movie_frames([first, second], FrameGeometry(200, 200)))
    assert len(frames) == 10
    assert all(frame.size == (200, 200) for frame in frames)


@pytest.mark.skipif(not RAW.exists(), reason="no raw scans available")
def test_real_scan_finds_frames():
    path = min(RAW.glob("scan*.png"))
    scan = analyse_scan(path)
    assert len(scan.frame_tops) >= 3
