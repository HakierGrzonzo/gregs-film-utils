from pathlib import Path

import pytest
from PIL import Image

from film_scanner.project import Project


def blank() -> Image.Image:
    return Image.new("RGB", (4, 4))


def test_scans_are_numbered_and_survive_reopening(tmp_path: Path):
    project = Project(tmp_path)
    project.add_scan(blank())
    project.add_scan(blank())
    project.settings.framerate = 16
    project.save_settings()

    reopened = Project(tmp_path)
    assert [p.name for p in reopened.scan_paths()] == ["0001.png", "0002.png"]
    assert reopened.settings.framerate == 16


def test_remove_last_keeps_file_and_frees_number(tmp_path: Path):
    project = Project(tmp_path)
    project.add_scan(blank())
    project.add_scan(blank())

    moved = project.remove_last()
    assert moved is not None and moved.exists()
    assert [p.name for p in project.scan_paths()] == ["0001.png"]

    project.add_scan(blank())
    second_move = project.remove_last()
    assert second_move != moved and second_move.exists()


def test_remove_last_on_empty_project(tmp_path: Path):
    assert Project(tmp_path).remove_last() is None


def test_unknown_settings_are_ignored(tmp_path: Path):
    (tmp_path / "project.json").write_text('{"framerate": 18, "future": 1}')
    assert Project(tmp_path).settings.framerate == 18


def test_export_without_scans_fails_clearly(tmp_path: Path):
    with pytest.raises(ValueError):
        Project(tmp_path).export()


RAW_SCANS = sorted((Path(__file__).parent.parent / "raw").glob("scan*.png"))


@pytest.mark.skipif(len(RAW_SCANS) < 2, reason="no raw scans available")
def test_export_real_scans(tmp_path: Path):
    project = Project(tmp_path)
    for path in RAW_SCANS[:2]:
        with Image.open(path) as image:
            project.add_scan(image)
    calls = []
    output = project.export(lambda done, total: calls.append((done, total)))
    assert output.stat().st_size > 0
    assert calls[-1][0] == calls[-1][1]
