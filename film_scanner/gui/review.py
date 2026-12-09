"""The review step: detection overlay and looping clip of both sides."""

from dataclasses import dataclass

import numpy
from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QTransform
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from film_scanner.camera import to_qimage
from film_scanner.frame_extractor import side_a_boxes, side_b_boxes
from film_scanner.gui.widgets import ImageView, big_button, hint_label
from film_scanner.preview import Clip, ScanPreview

SIDE_A_COLOUR = QColor(60, 200, 90)
SIDE_B_COLOUR = QColor(255, 150, 30)
OVERLAY_SCALE = 0.5


@dataclass
class ClipFrames:
    frames: list[QImage]
    from_previous: list[bool]


@dataclass
class RenderedPreview:
    """A ScanPreview turned into Qt images (built on a worker thread)."""

    preview: ScanPreview
    overlay: QImage
    side_a: ClipFrames
    side_b: ClipFrames


def pil_to_qimage(image: Image.Image) -> QImage:
    return to_qimage(numpy.asarray(image.convert("RGB")))


def render_clip(clip: Clip) -> ClipFrames:
    return ClipFrames([pil_to_qimage(f) for f in clip.frames], clip.from_previous)


def render_overlay(preview: ScanPreview) -> QImage:
    """The scan as the user sees it, with a numbered box on every frame."""
    scan = preview.scan
    base = pil_to_qimage(scan.image.image)
    base = base.scaled(
        round(base.width() * OVERLAY_SCALE),
        round(base.height() * OVERLAY_SCALE),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    sides = [
        ("A", SIDE_A_COLOUR, side_a_boxes(scan, preview.geometry)),
        ("B", SIDE_B_COLOUR, side_b_boxes(scan, preview.geometry)),
    ]

    painter = QPainter(base)
    for _name, colour, boxes in sides:
        painter.setPen(QPen(colour, 3))
        for box in boxes:
            painter.drawRect(scaled_rect(box))
    painter.end()

    # The analysis works on the scan turned a quarter anticlockwise; turn it
    # back so the strip lies the way it does in the scanner.
    turn = QTransform().rotate(90)
    upright = base.transformed(turn)
    to_upright = QImage.trueMatrix(turn, base.width(), base.height())

    painter = QPainter(upright)
    font = QFont()
    font.setPixelSize(22)
    font.setBold(True)
    painter.setFont(font)
    for name, colour, boxes in sides:
        for number, box in enumerate(boxes, start=1):
            centre = to_upright.map(scaled_rect(box).center())
            label = QRectF(centre - QPointF(22, 14), centre + QPointF(22, 14))
            painter.fillRect(label, QColor(0, 0, 0, 170))
            painter.setPen(colour)
            painter.drawText(label, Qt.AlignmentFlag.AlignCenter, f"{name}{number}")
    painter.end()
    return upright


def scaled_rect(box) -> QRectF:
    x0, y0, x1, y1 = (v * OVERLAY_SCALE for v in box)
    return QRectF(x0, y0, x1 - x0, y1 - y0)


def render_preview(preview: ScanPreview) -> RenderedPreview:
    return RenderedPreview(
        preview,
        render_overlay(preview),
        render_clip(preview.side_a),
        render_clip(preview.side_b),
    )


class ClipPlayer(ImageView):
    """Plays a clip in a loop. Frames from the previous scan are marked."""

    def __init__(self, parent=None) -> None:
        super().__init__("", parent)
        self.clip = ClipFrames([], [])
        self.index = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.next_frame)
        self.set_fps(12)
        self.setToolTip("Click to pause or play")

    def set_fps(self, fps: int) -> None:
        self.timer.setInterval(max(1, round(1000 / fps)))

    def set_clip(self, clip: ClipFrames, empty_text: str = "No frames found") -> None:
        self.clip = clip
        self.index = 0
        if clip.frames:
            self.placeholder = ""
            self.set_image(clip.frames[0])
            self.timer.start()
        else:
            self.placeholder = empty_text
            self.set_image(None)
            self.timer.stop()

    def stop(self) -> None:
        self.timer.stop()

    def next_frame(self) -> None:
        if not self.clip.frames:
            return
        self.index = (self.index + 1) % len(self.clip.frames)
        self.set_image(self.clip.frames[self.index])

    def mousePressEvent(self, event) -> None:
        if self.timer.isActive():
            self.timer.stop()
        elif self.clip.frames:
            self.timer.start()
        self.update()

    def paint_overlay(self, painter: QPainter) -> None:
        if not self.clip.frames:
            return
        rect = self.image_rect()
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        text = f"{self.index + 1} / {len(self.clip.frames)}"
        if not self.timer.isActive():
            text += "  (paused)"
        if self.clip.from_previous[self.index]:
            text = "PREVIOUS SCAN   " + text
            painter.setPen(QPen(SIDE_B_COLOUR, 4))
            painter.drawRect(rect.adjusted(2, 2, -2, -2))
        label = QRectF(rect.left() + 8, rect.top() + 8, rect.width() - 16, 26)
        painter.fillRect(label, QColor(0, 0, 0, 170))
        painter.setPen(Qt.GlobalColor.white)
        painter.drawText(label, Qt.AlignmentFlag.AlignCenter, text)


class ReviewPage(QWidget):
    """Shows a fresh scan so the user can keep it or take it again."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.overlay = ImageView("Finding frames…")
        self.side_a = ClipPlayer()
        self.side_b = ClipPlayer()
        self.tabs = QTabWidget()
        self.tabs.addTab(self.side_a, "Side 1 (going down the strip)")
        self.tabs.addTab(self.side_b, "Side 2 (coming back)")

        legend = QLabel(
            "Each frame found is boxed and numbered. The clip on the right "
            "starts with the end of the previous scan (side 1) or ends with "
            "its start (side 2), so check the join is smooth, with no "
            "missing or repeated frames. Click the clip to pause it."
        )
        legend.setWordWrap(True)

        right = QVBoxLayout()
        right.addWidget(self.tabs, 1)
        right.addWidget(legend)

        views = QHBoxLayout()
        views.addWidget(self.overlay, 3)
        views.addLayout(right, 2)

        self.status = hint_label()
        self.warning = hint_label()
        self.warning.setStyleSheet(
            "background: #fff3cd; color: #664d03; padding: 8px; border-radius: 4px"
        )
        self.warning.hide()

        self.retake_button = big_button("Take again  [Backspace]")
        self.keep_button = big_button("Keep and continue  [Space]", primary=True)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.retake_button)
        buttons.addWidget(self.keep_button)
        buttons.addStretch()

        layout = QVBoxLayout(self)
        layout.addLayout(views, 1)
        layout.addWidget(self.warning)
        layout.addWidget(self.status)
        layout.addLayout(buttons)

    def set_fps(self, fps: int) -> None:
        self.side_a.set_fps(fps)
        self.side_b.set_fps(fps)

    def set_viewing(self, viewing: bool) -> None:
        """Viewing a scan already in the reel: nothing to keep, just go back."""
        self.keep_button.setVisible(not viewing)
        self.retake_button.setText(
            "Back to scanning  [Backspace]" if viewing else "Take again  [Backspace]"
        )

    def show_busy(self, message: str = "Finding frames…") -> None:
        self.stop()
        self.overlay.placeholder = message
        self.overlay.set_image(None)
        self.side_a.set_clip(ClipFrames([], []), empty_text="")
        self.side_b.set_clip(ClipFrames([], []), empty_text="")
        self.status.setText(message)
        self.warning.hide()
        self.keep_button.setEnabled(False)

    def show_preview(self, rendered: RenderedPreview) -> None:
        self.overlay.set_image(rendered.overlay)
        self.side_a.set_clip(rendered.side_a)
        self.side_b.set_clip(rendered.side_b)
        found = len(rendered.preview.scan.frame_tops)
        self.status.setText(f"Found {found} frames on each side.")
        if rendered.preview.warning:
            self.warning.setText("⚠ " + rendered.preview.warning)
            self.warning.show()
        else:
            self.warning.hide()
        # A scan with no frames adds nothing to the video and would leave
        # the next scan with no join to check.
        self.keep_button.setEnabled(found > 0)

    def stop(self) -> None:
        self.side_a.stop()
        self.side_b.stop()
