from pathlib import Path

import pytest
from PIL import Image

from film_scanner import project as project_module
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


def test_given_analysis_is_reused(tmp_path: Path, monkeypatch):
    analyses = []
    monkeypatch.setattr(
        project_module, "analyse_scan", lambda path: analyses.append(path) or path
    )
    project = Project(tmp_path)
    marker = object()
    path = project.add_scan(blank(), analysed=marker)
    assert project.analysed(path) is marker
    assert analyses == []


def test_undo_forgets_analysis_of_reused_name(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(project_module, "analyse_scan", lambda path: "fresh")
    project = Project(tmp_path)
    project.add_scan(blank(), analysed="old")
    project.remove_last()
    path = project.add_scan(blank())
    assert project.analysed(path) == "fresh"


def test_settings_write_leaves_no_temp_file(tmp_path: Path):
    Project(tmp_path).save_settings()
    assert [p.name for p in tmp_path.iterdir() if p.is_file()] == ["project.json"]


def test_full_reel_refuses_more_scans(tmp_path: Path):
    project = Project(tmp_path)
    assert not project.is_full()
    blank().save(project.scans_dir / "9999.png")
    assert project.is_full()
    with pytest.raises(ValueError):
        project.add_scan(blank())
    assert not (project.scans_dir / "10000.png").exists()


def test_export_progress_stages(tmp_path: Path, monkeypatch):
    project = Project(tmp_path)
    project.add_scan(blank(), analysed="scan")
    monkeypatch.setattr(project_module, "movie_frame_count", lambda scans: 2)
    monkeypatch.setattr(project_module, "frame_geometry", lambda scans: None)
    monkeypatch.setattr(
        project_module, "iter_movie_frames", lambda scans, geom: iter("ab")
    )
    monkeypatch.setattr(
        project_module, "encode_video", lambda frames, *args: list(frames)
    )
    calls = []
    project.export(lambda *args: calls.append(args))
    assert calls == [
        ("Finding frames", 0, 1),
        ("Writing frames", 0, 2),
        ("Writing frames", 1, 2),
        ("Encoding video", 0, 0),
    ]


RAW_SCANS = sorted((Path(__file__).parent.parent / "raw").glob("scan*.png"))


@pytest.mark.skipif(len(RAW_SCANS) < 2, reason="no raw scans available")
def test_export_real_scans(tmp_path: Path):
    project = Project(tmp_path)
    for path in RAW_SCANS[:2]:
        with Image.open(path) as image:
            project.add_scan(image)
    calls = []
    output = project.export(lambda *args: calls.append(args))
    assert output.stat().st_size > 0
    assert calls[0] == ("Finding frames", 0, 2)
    assert calls[-1] == ("Encoding video", 0, 0)
