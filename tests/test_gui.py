import os
import shutil
from pathlib import Path

import pytest
from PIL import Image

from film_scanner.gui import workers
from film_scanner.gui.start_dialog import recent_reels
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
    assert new_reel_problem(tmp_path / "not" / "yet" / "either") is None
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
    try:
        assert "No scanner found" in window.live.view.placeholder

        window.fake_camera = Path("unused")
        monkeypatch.setattr(main_window, "FakeSource", lambda folder: StubSource())
        window.device_box.addItem("fake", "fake")
        window.device_chosen(0)
        assert window.live.view.placeholder == "Waiting for the scanner…"
    finally:
        window.close()


class StubSource:
    name = "stub"

    def read(self):
        import time

        import numpy

        time.sleep(0.01)
        return numpy.zeros((4, 4, 3), dtype=numpy.uint8)

    def advance(self):
        pass

    def close(self):
        pass


def test_space_shortcut_does_not_auto_repeat(qapp, window):
    from PySide6.QtGui import QShortcut

    shortcuts = window.findChildren(QShortcut)
    assert shortcuts and not any(s.autoRepeat() for s in shortcuts)


@pytest.mark.parametrize("make", ["file", "non_empty"])
def test_command_line_rejects_bad_reel_folder(
    qapp, clean_settings, tmp_path, monkeypatch, make
):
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
    assert not (tmp_path / "target" / "scans").exists()
    assert recent_reels() == []


def test_unusable_folders_are_refused(tmp_path):
    from film_scanner.gui.start_dialog import new_reel_problem

    if os.geteuid() == 0:
        pytest.skip("root can read and write anything")
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o300)  # can't list it
    try:
        assert "Can't use" in new_reel_problem(locked)
    finally:
        locked.chmod(0o700)

    read_only = tmp_path / "read-only"
    read_only.mkdir()
    read_only.chmod(0o500)
    try:
        assert "no permission to write" in new_reel_problem(read_only)
        assert "no permission to write" in new_reel_problem(read_only / "new")
    finally:
        read_only.chmod(0o700)


def test_stale_analysis_does_not_replace_newer_capture(qapp, window, monkeypatch):
    import threading

    first_may_finish = threading.Event()
    real = window.analyse_capture
    calls = []

    def analyse(image):
        calls.append(image)
        if len(calls) == 1:
            first_may_finish.wait(10)
        return real(image)

    monkeypatch.setattr(window, "analyse_capture", analyse)
    wait_for(qapp, lambda: window.live.view._pixmap is not None)
    window.capture()
    window.retake()
    wait_for(qapp, lambda: window.live.view._pixmap is not None)
    capture_and_wait(qapp, window)
    second = window.pending_preview
    first_may_finish.set()
    wait_for(qapp, lambda: not workers._running, 60000)
    assert window.pending is calls[1]
    assert window.pending_preview is second


def test_failed_analysis_shows_message_and_blocks_keep(qapp, window, monkeypatch):
    from film_scanner.gui import main_window

    def broken(image):
        raise ValueError("picture is all black")

    monkeypatch.setattr(main_window, "analyse_scan", broken)
    wait_for(qapp, lambda: window.live.view._pixmap is not None)
    window.space_pressed()
    wait_for(qapp, lambda: "all black" in window.review.status.text())
    assert not window.review.keep_button.isEnabled()
    window.space_pressed()
    assert window.project.scan_paths() == []
    window.retake()
    assert window.pages.currentWidget() is window.live


def test_scan_without_frames_cannot_be_kept(qapp, window, monkeypatch):
    from film_scanner.frame_extractor import AnalysedScan
    from film_scanner.gui import main_window
    from film_scanner.image_with_mask import ImageWithMask

    monkeypatch.setattr(
        main_window,
        "analyse_scan",
        lambda image: AnalysedScan(ImageWithMask(Image.new("RGB", (64, 48))), [], 0),
    )
    wait_for(qapp, lambda: window.live.view._pixmap is not None)
    window.space_pressed()
    wait_for(qapp, lambda: window.pending_preview is not None)
    assert not window.review.keep_button.isEnabled()
    assert window.review.warning.isVisibleTo(window.review)
    window.space_pressed()
    window.keep()
    assert window.project.scan_paths() == []


def keep_scans(qapp, window, count):
    wait_for(qapp, lambda: window.live.view._pixmap is not None)
    for _ in range(count):
        capture_and_wait(qapp, window)
        window.keep()


def test_panel_lists_scans_and_undo_asks_first(qapp, window, monkeypatch):
    from film_scanner.gui import reel_panel

    keep_scans(qapp, window, 2)
    assert window.panel.scan_list.count() == 2

    answers = [reel_panel.QMessageBox.StandardButton.No]
    monkeypatch.setattr(reel_panel.QMessageBox, "question", lambda *a: answers[0])
    window.panel.remove_last()
    assert len(window.project.scan_paths()) == 2

    answers[0] = reel_panel.QMessageBox.StandardButton.Yes
    window.panel.remove_last()
    assert len(window.project.scan_paths()) == 1
    assert window.panel.scan_list.count() == 1
    assert "1 scan so far" in window.live.hint.text()


def test_viewing_saved_scan_has_no_keep(qapp, window):
    keep_scans(qapp, window, 2)
    window.view_scan(window.project.scan_paths()[1])
    wait_for(qapp, lambda: window.review.side_a.clip.frames)
    assert not window.review.keep_button.isVisible()
    assert window.review.side_a.clip.from_previous[0]
    window.space_pressed()  # nothing to keep: must not save anything
    assert len(window.project.scan_paths()) == 2
    window.retake()
    assert window.pages.currentWidget() is window.live


def test_framerate_is_saved_and_used_for_playback(qapp, window):
    window.panel.fps.setValue(18)
    assert Project(window.project.folder).settings.framerate == 18
    assert window.review.side_a.timer.interval() == round(1000 / 18)


def test_export_makes_video_and_locks_reel(qapp, window):
    keep_scans(qapp, window, 2)
    window.panel.export()
    assert not window.live.capture_button.isEnabled()
    assert not window.panel.remove_button.isEnabled()
    wait_for(qapp, lambda: not window.panel.busy, 120000)
    assert window.project.output_path.stat().st_size > 0
    assert window.live.capture_button.isEnabled()
    assert "film.mp4" in window.panel.stage.text()


def test_undo_is_locked_while_a_capture_is_reviewed(qapp, window):
    keep_scans(qapp, window, 1)
    capture_and_wait(qapp, window)
    assert not window.panel.remove_button.isEnabled()
    window.panel.remove_last()
    assert len(window.project.scan_paths()) == 1
    window.view_scan(window.project.scan_paths()[0])  # ignored meanwhile
    assert window.viewing is None
    window.retake()
    assert window.panel.remove_button.isEnabled()


def test_removing_the_viewed_scan_returns_to_live(qapp, window, monkeypatch):
    from film_scanner.gui import reel_panel

    monkeypatch.setattr(
        reel_panel.QMessageBox,
        "question",
        lambda *a: reel_panel.QMessageBox.StandardButton.Yes,
    )
    keep_scans(qapp, window, 2)
    window.view_scan(window.project.scan_paths()[1])
    window.panel.remove_last()
    assert window.pages.currentWidget() is window.live
    assert window.viewing is None


def test_keep_and_close_are_blocked_during_export(qapp, window, monkeypatch):
    from film_scanner.gui import main_window

    keep_scans(qapp, window, 1)
    capture_and_wait(qapp, window)
    window.panel.set_busy(True)  # as if an export were running
    assert not window.review.keep_button.isEnabled()
    window.keep()
    assert len(window.project.scan_paths()) == 1

    told = []
    monkeypatch.setattr(
        main_window.QMessageBox, "information", lambda *a: told.append(1)
    )
    window.close()
    assert told and window.isVisible()
    window.panel.set_busy(False)
    assert window.review.keep_button.isEnabled()


def test_failed_export_unlocks_reel(qapp, window, monkeypatch):
    from film_scanner.gui import reel_panel

    errors = []
    monkeypatch.setattr(
        reel_panel.QMessageBox, "critical", lambda *a: errors.append(a[2])
    )
    keep_scans(qapp, window, 1)

    def broken(progress):
        raise RuntimeError("ffmpeg failed (exit 1): no space left")

    monkeypatch.setattr(window.project, "export", broken)
    window.panel.export()
    wait_for(qapp, lambda: not window.panel.busy)
    assert errors == ["ffmpeg failed (exit 1): no space left"]
    assert window.panel.progress.isHidden()
    assert window.live.capture_button.isEnabled()


def test_space_still_captures_after_using_the_panel(qapp, window):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    wait_for(qapp, lambda: window.live.view._pixmap is not None)
    window.activateWindow()
    QTest.mouseClick(window.panel.scan_list.viewport(), Qt.MouseButton.LeftButton)
    QTest.mouseClick(window.live.capture_button, Qt.MouseButton.LeftButton)
    window.retake()
    window.panel.fps.setFocus()
    window.panel.fps.editingFinished.emit()
    assert not window.panel.fps.hasFocus()

    assert window.focusWidget() is not window.live.capture_button
    QTest.keyClick(window, Qt.Key.Key_Space)
    assert window.pages.currentWidget() is window.review
    wait_for(qapp, lambda: window.review.keep_button.isEnabled(), 60000)
    QTest.keyClick(window, Qt.Key.Key_Space)
    assert len(window.project.scan_paths()) == 1


def test_repicking_scanner_during_export_keeps_capture_off(qapp, window):
    window.panel.set_busy(True)
    window.device_chosen(window.device_box.currentIndex())
    assert not window.live.capture_button.isEnabled()
    window.panel.set_busy(False)
    assert window.live.capture_button.isEnabled()


def test_folder_name_is_shown_literally(qapp, tmp_path, monkeypatch):
    from film_scanner.gui.reel_panel import ReelPanel

    panel = ReelPanel(Project(tmp_path / "Tom & <Jerry>"))
    assert "Tom &amp; &lt;Jerry&gt;" in panel.title.text()
