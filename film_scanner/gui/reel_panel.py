"""Side panel: the scans in this reel, undo, framerate and making the video."""

import html
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFormLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from film_scanner.gui.widgets import big_button
from film_scanner.gui.workers import run_task
from film_scanner.project import Project


class ReelPanel(QWidget):
    scan_selected = Signal(Path)
    scans_changed = Signal()
    framerate_changed = Signal(int)
    busy_changed = Signal(bool)

    def __init__(self, project: Project, parent=None) -> None:
        super().__init__(parent)
        self.project = project
        self.busy = False
        self.reviewing = False  # a new capture is waiting for Keep/Take again
        self.setFixedWidth(280)

        self.title = QLabel()
        self.scan_list = QListWidget()
        self.scan_list.setToolTip("Click a scan to look at it again")
        self.scan_list.itemClicked.connect(self.item_clicked)

        self.remove_button = QPushButton("Remove last scan")
        self.remove_button.clicked.connect(self.remove_last)

        self.fps = QSpinBox()
        self.fps.setRange(1, 60)
        self.fps.setValue(project.settings.framerate)
        self.fps.setSuffix(" frames/s")
        self.fps.setToolTip("Regular 8mm film was usually shot at 16 or 18")
        self.fps.valueChanged.connect(self.fps_edited)
        # Give Space/Backspace back to the window once a number is entered.
        self.fps.editingFinished.connect(self.fps.clearFocus)
        speed = QFormLayout()
        speed.addRow("Speed:", self.fps)

        self.export_button = big_button("Make video", primary=True)
        self.export_button.setDefault(False)
        self.export_button.clicked.connect(self.export)
        self.stage = QLabel()
        self.stage.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.hide()
        self.show_button = QPushButton("Open reel folder")
        self.show_button.clicked.connect(self.show_video)

        for button in (self.remove_button, self.show_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space is a shortcut

        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(self.scan_list, 1)
        layout.addWidget(self.remove_button)
        layout.addSpacing(16)
        layout.addLayout(speed)
        layout.addWidget(self.export_button)
        layout.addWidget(self.progress)
        layout.addWidget(self.stage)
        layout.addWidget(self.show_button)

        self.refresh()

    def refresh(self) -> None:
        paths = self.project.scan_paths()
        name = html.escape(self.project.name)
        self.title.setText(f"<h3>{name}</h3>{len(paths)} scans")
        self.scan_list.clear()
        for number, path in enumerate(paths, start=1):
            item = QListWidgetItem(f"Scan {number}")
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            self.scan_list.addItem(item)
        self.scan_list.scrollToBottom()
        self.update_enabled()

    def update_enabled(self) -> None:
        has_scans = self.scan_list.count() > 0
        self.remove_button.setEnabled(
            has_scans and not self.busy and not self.reviewing
        )
        self.export_button.setEnabled(has_scans and not self.busy)
        self.scan_list.setEnabled(not self.busy and not self.reviewing)
        self.fps.setEnabled(not self.busy)

    def item_clicked(self, item: QListWidgetItem) -> None:
        self.scan_selected.emit(Path(item.data(Qt.ItemDataRole.UserRole)))

    def remove_last(self) -> None:
        paths = self.project.scan_paths()
        if not paths or self.busy or self.reviewing:
            return
        answer = QMessageBox.question(
            self,
            "Remove last scan?",
            f"Remove scan {len(paths)} from the reel? Do this if you want to "
            "scan that part of the film again.\n\nThe picture is kept in the "
            "“removed” folder, just in case.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.project.remove_last()
        self.refresh()
        self.scans_changed.emit()

    def fps_edited(self, value: int) -> None:
        self.project.settings.framerate = value
        self.project.save_settings()
        self.framerate_changed.emit(value)

    def set_reviewing(self, reviewing: bool) -> None:
        self.reviewing = reviewing
        self.update_enabled()

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.update_enabled()
        self.busy_changed.emit(busy)

    def export(self) -> None:
        self.set_busy(True)
        self.progress.show()
        self.progress.setRange(0, 0)
        self.stage.setText("Starting…")
        run_task(
            self.project.export,
            on_done=self.export_done,
            on_failed=self.export_failed,
            on_progress=self.export_progress,
        )

    def export_progress(self, stage: str, done: int, total: int) -> None:
        self.stage.setText(stage + "…")
        self.progress.setRange(0, total)
        self.progress.setValue(done)

    def export_done(self, output: Path) -> None:
        self.set_busy(False)
        self.progress.hide()
        self.stage.setText(f"Video saved as {output.name}")

    def export_failed(self, message: str) -> None:
        self.set_busy(False)
        self.progress.hide()
        self.stage.setText("")
        QMessageBox.critical(self, "Couldn't make the video", message)

    def show_video(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project.folder)))
