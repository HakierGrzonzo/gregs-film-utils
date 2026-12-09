import time
from pathlib import Path

import numpy
import pytest
from PIL import Image
from PySide6.QtCore import Qt

from film_scanner import camera
from film_scanner.camera import CameraError, CameraWorker, FakeSource, to_qimage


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


class StubSource:
    name = "stub"

    def __init__(self, frames):
        self.frames = list(frames)
        self.advanced = 0
        self.closed = False

    def read(self):
        time.sleep(0.005)
        return self.frames.pop(0) if self.frames else None

    def advance(self):
        self.advanced += 1

    def close(self):
        self.closed = True


def test_worker_hands_out_each_frame_once(qapp):
    frame = numpy.full((2, 2, 3), 7, dtype=numpy.uint8)
    source = StubSource([frame])
    worker = CameraWorker(source)
    worker.start()
    try:
        first = worker.capture()
        assert first is not None and first.getpixel((0, 0)) == (7, 7, 7)
        assert worker.capture(timeout_ms=100) is None
        assert source.advanced == 1
    finally:
        worker.stop()
    assert source.closed


def test_worker_reports_dead_camera(qapp):
    worker = CameraWorker(StubSource([]))
    messages = []
    worker.failed.connect(messages.append, Qt.ConnectionType.DirectConnection)
    worker.start()
    assert worker.wait(5000)
    assert messages and "stopped sending" in messages[0]


def test_quick_captures_neither_repeat_nor_skip(qapp):
    class StripSource(StubSource):
        """Like FakeSource: shows the strip position, advanced by capture."""

        def __init__(self):
            super().__init__([])

        def read(self):
            time.sleep(0.03)
            return numpy.full((2, 2, 3), self.advanced, dtype=numpy.uint8)

    source = StripSource()
    worker = CameraWorker(source)
    worker.start()
    try:
        positions = [worker.capture().getpixel((0, 0))[0] for _ in range(3)]
    finally:
        worker.stop()
    assert positions == [0, 1, 2]


def test_capture_without_running_worker_returns_at_once(qapp):
    worker = CameraWorker(StubSource([]))
    started = time.monotonic()
    assert worker.capture(timeout_ms=5000) is None
    assert time.monotonic() - started < 1


def test_failed_open_releases_device(monkeypatch):
    released = []

    class ClosedCapture:
        def __init__(self, *args):
            pass

        def isOpened(self):
            return False

        def release(self):
            released.append(True)

    monkeypatch.setattr(camera.cv2, "VideoCapture", ClosedCapture)
    with pytest.raises(CameraError):
        camera.V4L2Source("/dev/video99")
    assert released
