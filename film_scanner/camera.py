"""Camera access for the scanner: a V4L2 device via OpenCV, or a fake one.

Frames are negated (the scanner sees a negative) and handed out as RGB
numpy arrays, the same as the old ffmpeg ``-vf negate`` capture.
"""

import threading
import time
from glob import glob
from logging import getLogger
from pathlib import Path
from typing import Protocol

import cv2
import numpy
from PIL import Image
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

logger = getLogger(__name__)

SCANNER_SIZE = (2144, 1440)
LIVE_VIEW_WIDTH = 1280
LIVE_VIEW_FPS = 15


class FrameSource(Protocol):
    name: str

    def read(self) -> numpy.ndarray | None:
        """Return the newest RGB frame (already negated), or None on failure."""
        ...

    def advance(self) -> None:
        """Called after a scan is captured (only meaningful for fakes)."""
        ...

    def close(self) -> None: ...


class V4L2Source:
    def __init__(self, device: str, size: tuple[int, int] = SCANNER_SIZE) -> None:
        self.name = device
        self.capture = cv2.VideoCapture(device, cv2.CAP_V4L2)
        if not self.capture.isOpened():
            self.capture.release()
            raise CameraError(f"Could not open the scanner at {device}.")
        self.capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter.fourcc(*"MJPG"))
        self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
        self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
        self.capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        actual = (
            int(self.capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(self.capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        )
        if actual != size:
            logger.warning(f"{device} gives {actual}, asked for {size}")

    def read(self) -> numpy.ndarray | None:
        ok, frame = self.capture.read()
        if not ok:
            return None
        return cv2.cvtColor(cv2.bitwise_not(frame), cv2.COLOR_BGR2RGB)

    def advance(self) -> None:
        pass

    def close(self) -> None:
        self.capture.release()


class FakeSource:
    """Pretends to be the scanner by showing PNGs from a folder in order.

    Each captured scan moves on to the next file, like advancing the strip.
    The files are assumed to be already negated (as saved by the old script).
    """

    def __init__(self, folder: Path) -> None:
        self.name = f"Fake camera ({folder})"
        self.files = sorted(folder.glob("scan*.png"))
        if not self.files:
            raise CameraError(f"No scan*.png files in {folder}.")
        self.index = 0
        self._cached: tuple[int, numpy.ndarray] | None = None

    def read(self) -> numpy.ndarray | None:
        time.sleep(1 / LIVE_VIEW_FPS)
        if self._cached is None or self._cached[0] != self.index:
            with Image.open(self.files[self.index]) as image:
                self._cached = (self.index, numpy.asarray(image.convert("RGB")))
        return self._cached[1]

    def advance(self) -> None:
        self.index = (self.index + 1) % len(self.files)

    def close(self) -> None:
        pass


class CameraError(Exception):
    pass


def list_devices() -> list[str]:
    """V4L2 capture devices that actually deliver frames."""
    devices = []
    for device in sorted(glob("/dev/video*")):
        capture = cv2.VideoCapture(device, cv2.CAP_V4L2)
        try:
            if capture.isOpened() and capture.read()[0]:
                devices.append(device)
        finally:
            capture.release()
    return devices


def to_qimage(frame: numpy.ndarray, max_width: int | None = None) -> QImage:
    if max_width is not None and frame.shape[1] > max_width:
        scale = max_width / frame.shape[1]
        frame = cv2.resize(
            frame,
            (max_width, round(frame.shape[0] * scale)),
            interpolation=cv2.INTER_AREA,
        )
    frame = numpy.ascontiguousarray(frame)
    h, w, _ = frame.shape
    return QImage(frame.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


class CameraWorker(QThread):
    """Reads frames in the background, emits a small live view, keeps the
    newest full-resolution frame for :meth:`capture`."""

    frame_ready = Signal(QImage)
    failed = Signal(str)

    def __init__(self, source: FrameSource, parent=None) -> None:
        super().__init__(parent)
        self.source = source
        self._latest: numpy.ndarray | None = None
        # Bumped on every capture; a frame read across a capture is dropped,
        # so the next capture can't get a picture from before it.
        self._generation = 0
        self._advance_pending = False
        self._cond = threading.Condition()
        self._running = True

    def run(self) -> None:
        last_emit = 0.0
        failures = 0
        try:
            while self._running:
                with self._cond:
                    if self._advance_pending:
                        self._advance_pending = False
                        self.source.advance()
                    generation = self._generation
                frame = self.source.read()
                if frame is None:
                    failures += 1
                    if failures > 30:
                        self.failed.emit(
                            "The scanner stopped sending pictures. "
                            "Check the cable and pick the device again."
                        )
                        return
                    self.msleep(50)
                    continue
                failures = 0
                with self._cond:
                    if generation != self._generation:
                        continue
                    self._latest = frame
                    self._cond.notify_all()
                now = time.monotonic()
                if now - last_emit >= 1 / LIVE_VIEW_FPS:
                    last_emit = now
                    self.frame_ready.emit(to_qimage(frame, LIVE_VIEW_WIDTH))
        finally:
            self.source.close()
            with self._cond:
                self._running = False
                self._cond.notify_all()

    def capture(self, timeout_ms: int = 1000) -> Image.Image | None:
        """The newest full-resolution frame, as a PIL image.

        Each frame is handed out at most once, so two quick captures never
        return the same picture; the second waits for a fresh frame.
        """
        with self._cond:
            self._cond.wait_for(
                lambda: (
                    self._latest is not None
                    or not self._running
                    or not self.isRunning()
                ),
                timeout_ms / 1000,
            )
            frame, self._latest = self._latest, None
            if frame is None:
                return None
            self._generation += 1
            self._advance_pending = True
        return Image.fromarray(frame)

    def stop(self) -> None:
        with self._cond:
            self._running = False
            self._cond.notify_all()
        self.wait()
