from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QFont, QImage, QPainter, QPaintEvent, QPixmap
from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy, QWidget


class ImageView(QWidget):
    """Shows an image scaled to fit, keeping its aspect ratio."""

    def __init__(self, placeholder: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self.placeholder = placeholder
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(320, 200)

    def set_image(self, image: QImage | QPixmap | None) -> None:
        if isinstance(image, QImage):
            image = QPixmap.fromImage(image)
        self._pixmap = image
        self.update()

    def image_rect(self) -> QRect:
        """Where the image is drawn inside the widget."""
        if self._pixmap is None or self._pixmap.isNull():
            return QRect()
        size = self._pixmap.size().scaled(
            self.size(), Qt.AspectRatioMode.KeepAspectRatio
        )
        left = (self.width() - size.width()) // 2
        top = (self.height() - size.height()) // 2
        return QRect(left, top, size.width(), size.height())

    def sizeHint(self) -> QSize:
        return QSize(800, 540)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if self._pixmap is None or self._pixmap.isNull():
            painter.setPen(Qt.GlobalColor.lightGray)
            painter.drawText(
                self.rect(), Qt.AlignmentFlag.AlignCenter, self.placeholder
            )
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(self.image_rect(), self._pixmap)
        self.paint_overlay(painter)

    def paint_overlay(self, painter: QPainter) -> None:
        """Hook for subclasses to draw on top of the image."""


def big_button(text: str, primary: bool = False) -> QPushButton:
    button = QPushButton(text)
    font = button.font()
    font.setPointSizeF(font.pointSizeF() * 1.4)
    if primary:
        font.setWeight(QFont.Weight.Bold)
    button.setFont(font)
    button.setMinimumHeight(56)
    # Space and Backspace are window shortcuts; a focused button would
    # swallow them.
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setMinimumWidth(200)
    if primary:
        button.setDefault(True)
    return button


def hint_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setWordWrap(True)
    font = label.font()
    font.setPointSizeF(font.pointSizeF() * 1.2)
    label.setFont(font)
    return label
