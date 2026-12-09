"""A reel being scanned: a folder holding the accepted scans and settings.

Layout::

    <folder>/project.json      settings (framerate, device, output name)
    <folder>/scans/0001.png    accepted scans, in strip order
    <folder>/removed/          scans taken back with "undo" (never deleted)
    <folder>/<output>          the exported video
"""

import json
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image

from film_scanner.frame_extractor import (
    AnalysedScan,
    analyse_scan,
    encode_video,
    frame_geometry,
    iter_movie_frames,
    movie_frame_count,
)

Progress = Callable[[str, int, int], None]

SETTINGS_FILE = "project.json"
MAX_SCANS = 9999  # scans are named 0001.png ... 9999.png


@dataclass
class Settings:
    framerate: int = 12
    device: str | None = None
    output: str = "film.mp4"


class Project:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.scans_dir = folder / "scans"
        self.removed_dir = folder / "removed"
        self.scans_dir.mkdir(parents=True, exist_ok=True)
        self.settings = self._load_settings()
        self._analysed: dict[Path, AnalysedScan] = {}

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def output_path(self) -> Path:
        return self.folder / self.settings.output

    def _load_settings(self) -> Settings:
        path = self.folder / SETTINGS_FILE
        if not path.exists():
            return Settings()
        known = Settings.__dataclass_fields__
        data = json.loads(path.read_text())
        return Settings(**{k: v for k, v in data.items() if k in known})

    def save_settings(self) -> None:
        path = self.folder / SETTINGS_FILE
        temp = path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(asdict(self.settings), indent=2))
        temp.replace(path)

    def scan_paths(self) -> list[Path]:
        return sorted(self.scans_dir.glob("[0-9][0-9][0-9][0-9].png"))

    def is_full(self) -> bool:
        paths = self.scan_paths()
        return bool(paths) and int(paths[-1].stem) >= MAX_SCANS

    def add_scan(
        self, image: Image.Image, analysed: AnalysedScan | None = None
    ) -> Path:
        paths = self.scan_paths()
        number = int(paths[-1].stem) + 1 if paths else 1
        if number > MAX_SCANS:  # callers should check is_full() first
            raise ValueError(f"A reel can hold at most {MAX_SCANS} scans.")
        path = self.scans_dir / f"{number:04}.png"
        image.save(path)
        if analysed is not None:
            self._analysed[path] = analysed
        return path

    def remove_last(self) -> Path | None:
        """Move the newest scan out of the reel. Returns where it went."""
        paths = self.scan_paths()
        if not paths:
            return None
        last = paths[-1]
        self._analysed.pop(last, None)
        self.removed_dir.mkdir(exist_ok=True)
        target = self.removed_dir / last.name
        suffix = 1
        while target.exists():
            target = self.removed_dir / f"{last.stem}-{suffix}.png"
            suffix += 1
        shutil.move(last, target)
        return target

    def analysed(self, path: Path) -> AnalysedScan:
        """Analysis of a saved scan, cached (it takes about a second)."""
        if path not in self._analysed:
            self._analysed[path] = analyse_scan(path)
        return self._analysed[path]

    def analysed_scans(self) -> list[AnalysedScan]:
        return [self.analysed(path) for path in self.scan_paths()]

    def export(self, progress: Progress | None = None) -> Path:
        """Write the video.

        progress(stage, done, total) is called for each scan while the scans
        are measured, then for each frame while the video is written, then
        once with total 0 while ffmpeg encodes.
        Not safe to run while scans are being added or removed.
        """
        report = progress or (lambda stage, done, total: None)
        paths = self.scan_paths()
        if not paths:
            raise ValueError("There are no scans to make a video from yet.")

        scans = []
        for done, path in enumerate(paths):
            report("Finding frames", done, len(paths))
            scans.append(self.analysed(path))

        total = movie_frame_count(scans)
        geom = frame_geometry(scans)

        def frames():
            for done, frame in enumerate(iter_movie_frames(scans, geom)):
                report("Writing frames", done, total)
                yield frame
            # ffmpeg runs once the frames are written and gives no progress.
            report("Encoding video", 0, 0)

        encode_video(frames(), self.settings.framerate, self.output_path)
        return self.output_path
