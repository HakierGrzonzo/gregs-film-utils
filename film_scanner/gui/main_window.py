from pathlib import Path

from PIL import Image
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
from film_scanner.frame_extractor import analyse_scan
from film_scanner.gui.reel_panel import ReelPanel
from film_scanner.gui.review import RenderedPreview, ReviewPage, render_preview
from film_scanner.gui.widgets import ImageView, big_button, hint_label
from film_scanner.gui.workers import run_task
from film_scanner.preview import build_preview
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
        # The capture being reviewed, and its analysis once it is ready.
        self.pending: Image.Image | None = None
        self.pending_preview: RenderedPreview | None = None
        self.viewing: Path | None = None  # an accepted scan being looked at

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
        self.review = ReviewPage()
        self.review.set_fps(project.settings.framerate)
        self.review.keep_button.clicked.connect(self.keep)
        self.review.retake_button.clicked.connect(self.retake)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.live)
        self.pages.addWidget(self.review)

        self.panel = ReelPanel(project)
        self.panel.scan_selected.connect(self.view_scan)
        self.panel.scans_changed.connect(self.scans_changed)
        self.panel.framerate_changed.connect(self.review.set_fps)
        self.panel.busy_changed.connect(self.set_exporting)

        left = QVBoxLayout()
        left.addLayout(top)
        left.addWidget(self.pages, 1)
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.addLayout(left, 1)
        layout.addWidget(self.panel)
        self.setCentralWidget(central)

        refresh.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space is a shortcut
        space = QShortcut(QKeySequence(Qt.Key.Key_Space), self, self.space_pressed)
        space.setAutoRepeat(False)  # holding Space must not take several scans
        back = QShortcut(QKeySequence(Qt.Key.Key_Backspace), self, self.retake)
        back.setAutoRepeat(False)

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
        self.live.capture_button.setEnabled(not self.exporting)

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
        else:
            self.keep()

    @property
    def exporting(self) -> bool:
        return self.panel.busy

    def set_exporting(self, exporting: bool) -> None:
        """The reel can't change while the video is being made."""
        self.live.capture_button.setEnabled(self.camera is not None and not exporting)
        self.review.keep_button.setEnabled(self.can_keep())

    def can_keep(self) -> bool:
        # A scan with no frames adds nothing, and the next scan's join
        # check needs frames to compare against.
        return (
            self.pending is not None
            and self.pending_preview is not None
            and bool(self.pending_preview.preview.scan.frame_tops)
            and not self.exporting
        )

    def capture(self) -> None:
        if (
            self.camera is None
            or self.exporting
            or not self.live.capture_button.isEnabled()
        ):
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
        self.pending = image
        self.pending_preview = None
        self.viewing = None
        # The preview joins to the current last scan, so it must stay put.
        self.panel.set_reviewing(True)
        self.review.set_viewing(False)
        self.review.show_busy()
        self.pages.setCurrentWidget(self.review)
        run_task(
            self.analyse_capture,
            image,
            on_done=lambda rendered: self.analysis_done(image, rendered),
            on_failed=lambda message: self.analysis_failed(image, message),
        )

    def analyse_capture(self, image: Image.Image) -> RenderedPreview:
        """Runs on a worker thread."""
        scan = analyse_scan(image)
        paths = self.project.scan_paths()
        previous = self.project.analysed(paths[-1]) if paths else None
        return render_preview(build_preview(scan, previous))

    def analysis_done(self, image: Image.Image, rendered: RenderedPreview) -> None:
        if image is not self.pending:
            return  # the user already chose "Take again"
        self.pending_preview = rendered
        self.review.show_preview(rendered)
        self.review.keep_button.setEnabled(self.can_keep())

    def analysis_failed(self, image: Image.Image, message: str) -> None:
        if image is not self.pending:
            return
        self.review.show_busy(f"Couldn't find frames in this picture: {message}")

    def keep(self) -> None:
        if not self.can_keep():
            return
        try:
            self.project.add_scan(self.pending, self.pending_preview.preview.scan)
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Couldn't save the scan", str(error))
            return
        self.panel.refresh()
        self.back_to_live()

    def view_scan(self, path: Path) -> None:
        """Show an accepted scan again, joined to the one before it."""
        if self.pending is not None:
            return  # finish reviewing the new capture first
        paths = self.project.scan_paths()
        if path not in paths:
            return
        self.viewing = path
        self.review.set_viewing(True)
        self.review.show_busy()
        self.pages.setCurrentWidget(self.review)
        index = paths.index(path)
        previous = paths[index - 1] if index else None
        run_task(
            self.analyse_saved,
            path,
            previous,
            on_done=lambda rendered: self.saved_analysis_done(path, rendered),
            on_failed=lambda message: self.saved_analysis_failed(path, message),
        )

    def analyse_saved(self, path: Path, previous: Path | None) -> RenderedPreview:
        """Runs on a worker thread."""
        scan = self.project.analysed(path)
        before = self.project.analysed(previous) if previous else None
        return render_preview(build_preview(scan, before))

    def saved_analysis_done(self, path: Path, rendered: RenderedPreview) -> None:
        if path == self.viewing:
            self.review.show_preview(rendered)

    def saved_analysis_failed(self, path: Path, message: str) -> None:
        if path == self.viewing:
            self.review.show_busy(f"Couldn't find frames in this picture: {message}")

    def scans_changed(self) -> None:
        if self.viewing is not None and not self.viewing.exists():
            self.back_to_live()
        self.live.set_scan_count(len(self.project.scan_paths()))

    def retake(self) -> None:
        if self.pages.currentWidget() is self.review:
            self.back_to_live()

    def back_to_live(self) -> None:
        self.pending = None
        self.pending_preview = None
        self.viewing = None
        self.panel.set_reviewing(False)
        self.review.stop()
        self.live.set_scan_count(len(self.project.scan_paths()))
        self.pages.setCurrentWidget(self.live)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.exporting:
            QMessageBox.information(
                self,
                "Video not finished",
                "The video is still being made. Please wait until it is done.",
            )
            event.ignore()
            return
        self.stop_camera()
        super().closeEvent(event)
