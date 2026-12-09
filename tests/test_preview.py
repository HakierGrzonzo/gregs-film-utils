from PIL import Image

from film_scanner.frame_extractor import AnalysedScan
from film_scanner.image_with_mask import ImageWithMask
from film_scanner.preview import PREVIOUS_FRAMES, build_preview, check_scan


def scan_with(tops: list[int], shade: int) -> AnalysedScan:
    holder = ImageWithMask(Image.new("RGB", (8, 8)))
    holder.image = Image.new("RGB", (400, 4000), (shade, shade, shade))
    return AnalysedScan(holder, tops, 0.0)


def shades(clip):
    return [frame.getpixel((10, 10))[0] for frame in clip.frames]


def test_first_scan_previews_only_itself():
    preview = build_preview(scan_with([0, 200, 400], 10))
    assert shades(preview.side_a) == [10, 10, 10]
    assert shades(preview.side_b) == [10, 10, 10]
    assert not any(preview.side_a.from_previous + preview.side_b.from_previous)


def test_previous_scan_joins_before_on_side_a_and_after_on_side_b():
    tops = [i * 200 for i in range(PREVIOUS_FRAMES + 2)]
    previous = scan_with(tops, 50)
    current = scan_with([0, 200], 90)
    preview = build_preview(current, previous)

    assert shades(preview.side_a) == [50] * PREVIOUS_FRAMES + [90, 90]
    assert preview.side_a.from_previous == [True] * PREVIOUS_FRAMES + [False] * 2
    assert shades(preview.side_b) == [90, 90] + [50] * PREVIOUS_FRAMES
    assert preview.side_b.from_previous == [False] * 2 + [True] * PREVIOUS_FRAMES


def test_warnings():
    assert "No frames" in check_scan(scan_with([], 0), None)
    assert check_scan(scan_with([0, 200, 400], 0), scan_with([0, 200], 0)) is None
    warning = check_scan(scan_with([0], 0), scan_with([0, 200, 400], 0))
    assert "Found 1" in warning and "had 3" in warning


def test_preview_frames_are_cropped_like_the_video():
    from film_scanner.frame_extractor import VIDEO_CROP_RIGHT

    preview = build_preview(scan_with([0, 200, 400], 10))
    assert preview.side_a.frames[0].width == 200 - VIDEO_CROP_RIGHT
