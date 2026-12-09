import shutil
from pathlib import Path

import pytest
from PIL import Image

from film_scanner.project import Project
from tests.conftest import wait_for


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


def capture_and_wait(qapp, window):
    window.capture()
    assert window.pages.currentWidget() is window.review
    wait_for(qapp, lambda: window.review.keep_button.isEnabled(), 60000)


def test_capture_is_reviewed_then_kept(qapp, window):
    wait_for(qapp, lambda: window.live.view._pixmap is not None)
    capture_and_wait(qapp, window)
    assert window.project.scan_paths() == []  # nothing saved before "Keep"
    assert window.review.side_a.clip.frames
    assert not any(window.review.side_a.clip.from_previous)

    window.keep()
    assert [p.name for p in window.project.scan_paths()] == ["0001.png"]
    assert window.pages.currentWidget() is window.live
    assert "1 scan so far" in window.live.hint.text()

    capture_and_wait(qapp, window)
    clip = window.review.side_a.clip
    assert clip.from_previous[0] and not clip.from_previous[-1]
    clip = window.review.side_b.clip
    assert not clip.from_previous[0] and clip.from_previous[-1]


def test_retake_discards_capture(qapp, window):
    wait_for(qapp, lambda: window.live.view._pixmap is not None)
    window.capture()
    window.retake()  # before the analysis has even finished
    assert window.pages.currentWidget() is window.live
    qapp.processEvents()
    window.keep()
    assert window.project.scan_paths() == []


def test_start_dialog_rejects_non_reel_folder(
    qapp, clean_settings, tmp_path, monkeypatch
):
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


def test_new_reel_problem(tmp_path):
    from film_scanner.gui.start_dialog import new_reel_problem

    assert new_reel_problem(tmp_path / "not-yet") is None
    assert new_reel_problem(tmp_path) is None
    (tmp_path / "holiday.jpg").write_text("x")
    assert "empty folder" in new_reel_problem(tmp_path)
    assert "is a file" in new_reel_problem(tmp_path / "holiday.jpg")
    (tmp_path / "project.json").write_text("{}")
    assert new_reel_problem(tmp_path) is None


def test_recent_reels_order_dedupe_and_limit(qapp, clean_settings, tmp_path):
    from film_scanner.gui.start_dialog import MAX_RECENT, recent_reels, remember_reel

    reels = []
    for i in range(MAX_RECENT + 2):
        Project(tmp_path / f"reel{i}").save_settings()
        reels.append(tmp_path / f"reel{i}")
        remember_reel(reels[-1])
    remember_reel(reels[3])
    recent = recent_reels()
    assert recent[0] == reels[3]
    assert len(recent) == MAX_RECENT and len(set(recent)) == MAX_RECENT

    (reels[3] / "project.json").unlink()
    assert reels[3] not in recent_reels()


def test_no_scanner_disables_capture(qapp, tmp_path, monkeypatch):
    from film_scanner.gui import main_window

    monkeypatch.setattr(main_window, "list_devices", list)
    window = main_window.MainWindow(Project(tmp_path))
    assert not window.live.capture_button.isEnabled()
    assert "No scanner found" in window.live.view.placeholder
    window.close()


def test_camera_failure_disables_capture(qapp, window, monkeypatch):
    from film_scanner.gui import main_window

    shown = []
    monkeypatch.setattr(
        main_window.QMessageBox, "warning", lambda *a: shown.append(a[2])
    )
    window.show_camera_error("unplugged")
    assert window.camera is None
    assert not window.live.capture_button.isEnabled()
    assert shown == ["unplugged"]


def test_full_reel_warns_instead_of_capturing(qapp, window, monkeypatch):
    from film_scanner.gui import main_window

    shown = []
    monkeypatch.setattr(
        main_window.QMessageBox, "warning", lambda *a: shown.append(a[1])
    )
    monkeypatch.setattr(window.project, "is_full", lambda: True)
    window.capture()
    assert shown == ["Reel is full"]
    assert window.project.scan_paths() == []


def test_signals_from_replaced_camera_are_ignored(qapp, window, monkeypatch):
    from film_scanner.gui import main_window

    monkeypatch.setattr(main_window.QMessageBox, "warning", lambda *a: None)
    old = window.camera
    old.frame_ready.disconnect()  # stop live frames racing the check below
    window.device_chosen(0)  # replaces the camera
    new = window.camera
    assert new is not old

    old.failed.emit("old scanner unplugged")
    qapp.processEvents()
    assert window.camera is new
    assert window.live.capture_button.isEnabled()


def test_picking_a_scanner_clears_no_scanner_message(qapp, tmp_path, monkeypatch):
    from film_scanner.gui import main_window

    monkeypatch.setattr(main_window, "list_devices", list)
    window = main_window.MainWindow(Project(tmp_path / "reel"))
    assert "No scanner found" in window.live.view.placeholder

    window.fake_camera = Path(__file__).parent / "data-not-needed"
    monkeypatch.setattr(main_window, "FakeSource", lambda folder: StubSource())
    window.device_box.addItem("fake", "fake")
    window.device_chosen(0)
    assert window.live.view.placeholder == "Waiting for the scanner…"
    window.close()


class StubSource:
    name = "stub"

    def read(self):
        import time

        time.sleep(0.01)

    def advance(self):
        pass

    def close(self):
        pass


def test_space_shortcut_does_not_auto_repeat(qapp, window):
    from PySide6.QtGui import QShortcut

    shortcuts = window.findChildren(QShortcut)
    assert shortcuts and not any(s.autoRepeat() for s in shortcuts)


@pytest.mark.parametrize("make", ["file", "non_empty"])
def test_command_line_rejects_bad_reel_folder(tmp_path, monkeypatch, make):
    from film_scanner.gui import app

    target = tmp_path / "target"
    if make == "file":
        target.write_text("x")
    else:
        target.mkdir()
        (target / "holiday.jpg").write_text("x")
    monkeypatch.setattr("sys.argv", ["film-scanner-gui", str(target)])
    with pytest.raises(SystemExit) as exit_info:
        app.main()
    assert exit_info.value.code == 2
    assert not (target.parent / "target" / "scans").exists()
