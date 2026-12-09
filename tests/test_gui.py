import shutil
from pathlib import Path

import pytest
from PIL import Image

from film_scanner.project import Project


@pytest.fixture
def fake_scans(tmp_path: Path) -> Path:
    folder = tmp_path / "camera"
    folder.mkdir()
    raw = sorted((Path(__file__).parent.parent / "raw").glob("scan*.png"))[:3]
    if raw:
        for path in raw:
            shutil.copy(path, folder / path.name)
    else:
        for i in range(3):
            Image.new("RGB", (2144, 1440), (i, i, i)).save(folder / f"scan{i}.png")
    return folder


@pytest.fixture
def window(qapp, tmp_path: Path, fake_scans: Path):
    from film_scanner.gui.main_window import MainWindow

    window = MainWindow(Project(tmp_path / "reel"), fake_camera=fake_scans)
    window.show()
    yield window
    window.close()


def wait_for(qapp, condition, timeout_ms=10000):
    from PySide6.QtCore import QDeadlineTimer, QThread

    deadline = QDeadlineTimer(timeout_ms)
    while not condition():
        assert not deadline.hasExpired(), "timed out"
        qapp.processEvents()
        QThread.msleep(10)


def test_live_view_shows_camera_and_capture_saves_scan(qapp, window):
    wait_for(qapp, lambda: window.live.view._pixmap is not None)
    window.capture()
    assert [p.name for p in window.project.scan_paths()] == ["0001.png"]
    assert "1 scans so far" in window.live.hint.text()


def test_start_dialog_rejects_non_reel_folder(qapp, tmp_path, monkeypatch):
    from film_scanner.gui import start_dialog

    messages = []
    monkeypatch.setattr(
        start_dialog.QMessageBox, "warning", lambda *a: messages.append(a[1])
    )
    monkeypatch.setattr(
        start_dialog.QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path)
    )
    dialog = start_dialog.StartDialog()
    dialog.open_reel()
    assert dialog.folder is None and messages == ["Not a reel folder"]

    dialog.new_reel()  # tmp_path is empty, so it's accepted as a new reel
    assert dialog.folder == tmp_path
