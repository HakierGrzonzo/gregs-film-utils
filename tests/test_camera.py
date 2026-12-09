from pathlib import Path

import numpy
import pytest
from PIL import Image

from film_scanner.camera import CameraError, FakeSource, to_qimage


def test_fake_source_cycles_files_on_advance(tmp_path: Path):
    for i, colour in enumerate(["red", "green"]):
        Image.new("RGB", (4, 2), colour).save(tmp_path / f"scan{i}.png")
    source = FakeSource(tmp_path)
    assert tuple(source.read()[0, 0]) == (255, 0, 0)
    source.advance()
    assert tuple(source.read()[0, 0]) == (0, 128, 0)
    source.advance()
    assert tuple(source.read()[0, 0]) == (255, 0, 0)


def test_fake_source_needs_scans(tmp_path: Path):
    with pytest.raises(CameraError):
        FakeSource(tmp_path)


def test_to_qimage_downscales_keeping_aspect():
    frame = numpy.zeros((1440, 2144, 3), dtype=numpy.uint8)
    image = to_qimage(frame, max_width=1072)
    assert (image.width(), image.height()) == (1072, 720)
