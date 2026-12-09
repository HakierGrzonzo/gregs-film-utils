from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from film_scanner.camera import (
    CameraError,
    CameraWorker,
    FakeSource,
    FrameSource,
    V4L2Source,
    list_devices,
)
from film_scanner.gui.widgets import ImageView, big_button, hint_label
from film_scanner.project import Project


class LivePage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.view = ImageView("Waiting for the scanner…")
        self.hint = hint_label(
            "Place the film in the scanner, then press <b>Capture</b>."
        )
        self.capture_button = big_button("Capture  [Space]", primary=True)

        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.capture_button)
        buttons.addStretch()

        layout = QVBoxLayout(self)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.hint)
        layout.addLayout(buttons)

    def set_scan_count(self, count: int) -> None:
        if count:
            scans = "1 scan" if count == 1 else f"{count} scans"
            self.hint.setText(
                f"{scans} so far. Move the film on to the next part "
                "(keep a little overlap), then press <b>Capture</b>."
            )


class MainWindow(QMainWindow):
    def __init__(self, project: Project, fake_camera: Path | None = None) -> None:
        super().__init__()
        self.project = project
        self.fake_camera = fake_camera
        self.camera: CameraWorker | None = None

        self.setWindowTitle(f"Film Scanner — {project.name}")
        self.resize(1280, 860)

        self.device_box = QComboBox()
        self.device_box.setMinimumWidth(220)
        self.device_box.activated.connect(self.device_chosen)
        refresh = QPushButton("Look for scanners")
        refresh.clicked.connect(self.refresh_devices)

        top = QHBoxLayout()
        top.addWidget(QLabel("Scanner:"))
        top.addWidget(self.device_box)
        top.addWidget(refresh)
        top.addStretch()

        self.live = LivePage()
        self.live.capture_button.clicked.connect(self.capture)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.live)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addLayout(top)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(central)

        space = QShortcut(QKeySequence(Qt.Key.Key_Space), self, self.space_pressed)
        space.setAutoRepeat(False)  # holding Space must not take several scans

        self.live.set_scan_count(len(project.scan_paths()))
        self.refresh_devices()

    def refresh_devices(self) -> None:
        self.stop_camera()
        self.device_box.clear()
        if self.fake_camera is not None:
            self.device_box.addItem(f"Fake camera ({self.fake_camera.name})", "fake")
        else:
            for device in list_devices():
                self.device_box.addItem(device, device)
        if self.device_box.count() == 0:
            self.live.view.placeholder = (
                "No scanner found. Plug it in and press “Look for scanners”."
            )
            self.live.view.set_image(None)
            self.live.capture_button.setEnabled(False)
            return
        preferred = self.device_box.findData(self.project.settings.device)
        self.device_box.setCurrentIndex(max(preferred, 0))
        self.device_chosen(self.device_box.currentIndex())

    def device_chosen(self, index: int) -> None:
        device = self.device_box.itemData(index)
        if device is None:
            return
        self.stop_camera()
        try:
            source: FrameSource = (
                FakeSource(self.fake_camera)
                if device == "fake" and self.fake_camera is not None
                else V4L2Source(device)
            )
        except CameraError as error:
            self.show_camera_error(str(error))
            return
        if device != "fake":
            self.project.settings.device = device
            self.project.save_settings()
        self.live.view.placeholder = "Waiting for the scanner…"
        self.camera = CameraWorker(source, self)
        self.camera.frame_ready.connect(self.show_live_frame)
        self.camera.failed.connect(self.camera_failed)
        self.camera.start()
        self.live.capture_button.setEnabled(True)

    def stop_camera(self) -> None:
        if self.camera is not None:
            self.camera.stop()
            self.camera.deleteLater()
            self.camera = None

    # Signals from a camera that was replaced may still be queued; ignore them.

    def show_live_frame(self, image: QImage) -> None:
        if self.sender() is self.camera:
            self.live.view.set_image(image)

    def camera_failed(self, message: str) -> None:
        if self.sender() is self.camera:
            self.show_camera_error(message)

    def show_camera_error(self, message: str) -> None:
        self.stop_camera()
        self.live.capture_button.setEnabled(False)
        self.live.view.placeholder = message
        self.live.view.set_image(None)
        QMessageBox.warning(self, "Scanner problem", message)

    def space_pressed(self) -> None:
        if self.pages.currentWidget() is self.live:
            self.capture()

    def capture(self) -> None:
        if self.camera is None or not self.live.capture_button.isEnabled():
            return
        if self.project.is_full():
            QMessageBox.warning(
                self, "Reel is full", "This reel can't hold any more scans."
            )
            return
        image = self.camera.capture()
        if image is None:
            QMessageBox.warning(
                self, "Scanner problem", "Couldn't get a picture from the scanner."
            )
            return
        try:
            self.project.add_scan(image)
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Couldn't save the scan", str(error))
            return
        self.live.set_scan_count(len(self.project.scan_paths()))

    def closeEvent(self, event: QCloseEvent) -> None:
        self.stop_camera()
        super().closeEvent(event)
