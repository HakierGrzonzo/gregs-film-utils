# Greg's film utils for his GF

Cuts a scan of an (tested on standard 2x8mm) film strip, cuts away the margins,
then cuts the frames out and stitches them back together in ffmpeg.

## Desktop app

`film-scanner-gui` walks through a whole reel:

1. **Start a new reel** (pick an empty folder) or continue one you started before.
2. Put the film in the scanner and press **Capture** (or Space).
3. Check the result: every frame found is boxed and numbered. On the right,
   both sides play as a loop, joined to the end of the previous scan (side 1)
   or the start of it (side 2), so you can see whether frames were skipped or
   repeated. Press **Keep and continue** (Space) or **Take again** (Backspace).
4. Move the film on and repeat. Click a scan in the list to look at it again,
   or **Remove last scan** to redo it. Removed pictures go to `removed/`.
5. Pick the speed and press **Make video**. The video is saved as `film.mp4`
   in the reel folder.

A reel folder contains `project.json`, the kept scans in `scans/` and the
video. Closing the app and opening the folder again carries on where you
stopped.

### Install

Needs `ffmpeg` and a V4L2 scanner (any `/dev/video*` device).

```sh
pipx install .                      # puts film-scanner-gui on your PATH
install -Dm644 film-scanner.desktop ~/.local/share/applications/film-scanner.desktop
```

Then start **Film Scanner** from the applications menu.

### Development

```sh
poetry install
poetry run film-scanner-gui --fake-camera raw/   # replay saved scans, no scanner needed
poetry run pytest
poetry run ruff check && poetry run ruff format --check
```

`raw/` is not in git: put your own `scan*.png` captures there for the fake
camera. The tests that need real scans are skipped without them.

## Command line

```sh
poetry run film-scanner scan1.png scan2.png ... -o film.mp4 -r 16
```
