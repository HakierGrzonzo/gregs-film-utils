import sys
from argparse import ArgumentParser
from logging import basicConfig
from pathlib import Path

from PySide6.QtWidgets import QApplication

from film_scanner.gui.main_window import MainWindow
from film_scanner.gui.start_dialog import StartDialog, new_reel_problem, remember_reel
from film_scanner.project import Project


def main() -> None:
    parser = ArgumentParser(prog="film-scanner-gui", description="Scan 8mm film")
    parser.add_argument(
        "reel", type=Path, nargs="?", help="Folder of the reel to open directly"
    )
    parser.add_argument(
        "--fake-camera",
        type=Path,
        metavar="DIR",
        help="Use saved scan*.png files from DIR instead of the scanner",
    )
    parser.add_argument("--verbose", "-v", action="count", default=0)
    args, qt_args = parser.parse_known_args()
    basicConfig(level=30 - 10 * args.verbose)

    folder = args.reel
    if folder is not None:
        folder = folder.expanduser().resolve()
        problem = new_reel_problem(folder)
        if problem:
            parser.error(problem)

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("Film Scanner")
    app.setOrganizationName("film-scanner")
    app.setDesktopFileName("film-scanner")

    if folder is None:
        dialog = StartDialog()
        if not dialog.exec() or dialog.folder is None:
            return
        folder = dialog.folder
    else:
        remember_reel(folder)

    project = Project(folder)
    project.save_settings()
    window = MainWindow(project, fake_camera=args.fake_camera)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
