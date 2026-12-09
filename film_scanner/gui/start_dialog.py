from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
)

from film_scanner.gui.widgets import big_button, hint_label
from film_scanner.project import SETTINGS_FILE

RECENT_KEY = "recent_reels"
MAX_RECENT = 8


def recent_reels() -> list[Path]:
    values = QSettings().value(RECENT_KEY, [], type=list) or []
    return [Path(v) for v in values if Path(v, SETTINGS_FILE).exists()]


def remember_reel(folder: Path) -> None:
    folders = [folder, *(p for p in recent_reels() if p != folder)]
    QSettings().setValue(RECENT_KEY, [str(p) for p in folders[:MAX_RECENT]])


class StartDialog(QDialog):
    """First screen: start a new reel or continue one."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Film Scanner")
        self.setMinimumWidth(480)
        self.folder: Path | None = None

        title = QLabel("<h1>Film Scanner</h1>")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        new_button = big_button("Start a new reel…", primary=True)
        new_button.clicked.connect(self.new_reel)
        open_button = big_button("Continue another reel…")
        open_button.clicked.connect(self.open_reel)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(
            hint_label("Each reel of film gets its own folder for its scans and video.")
        )
        layout.addWidget(new_button)

        recent = recent_reels()
        if recent:
            layout.addWidget(QLabel("Continue where you left off:"))
            self.recent_list = QListWidget()
            for folder in recent:
                item = QListWidgetItem(f"{folder.name}    ({folder.parent})")
                item.setData(Qt.ItemDataRole.UserRole, str(folder))
                self.recent_list.addItem(item)
            self.recent_list.itemActivated.connect(self.open_recent)
            layout.addWidget(self.recent_list)

        layout.addWidget(open_button)

    def new_reel(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Choose or create an empty folder for this reel",
            str(Path.home()),
        )
        if not folder:
            return
        path = Path(folder)
        if any(path.iterdir()) and not (path / SETTINGS_FILE).exists():
            QMessageBox.warning(
                self,
                "Folder is not empty",
                "Please pick an empty folder (you can create one in the "
                "folder picker) so the scans don't get mixed with other files.",
            )
            return
        self.accept_folder(path)

    def open_reel(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Choose the folder of the reel", str(Path.home())
        )
        if not folder:
            return
        path = Path(folder)
        if not (path / SETTINGS_FILE).exists():
            QMessageBox.warning(
                self,
                "Not a reel folder",
                "This folder doesn't contain a reel started with Film Scanner.",
            )
            return
        self.accept_folder(path)

    def open_recent(self, item: QListWidgetItem) -> None:
        self.accept_folder(Path(item.data(Qt.ItemDataRole.UserRole)))

    def accept_folder(self, folder: Path) -> None:
        self.folder = folder
        remember_reel(folder)
        self.accept()
