# Weapon Reference Finder

Weapon Reference Finder speeds up collecting reference pictures of real guns. Type a gun's name, and it finds,
filters and sorts the pictures into a PureRef board for you.

**Download:** [Windows installer, latest release](https://github.com/elephantzinroom/ref-finder/releases/latest).
Free and open source under the GNU General Public License v3 (see [LICENSE](LICENSE)).

## Features

### The board
- **Sections** — Left and right side profiles, other angles, close-ups, disassembled shots, magazines, wear and finish.
- **Sources** — Select a picture in PureRef and press Ctrl+Shift+O to open the page it came from. Every picture's page
  and credit is also listed in `sources.csv`.
- **Manuals and patents** — Exploded views from owner's manuals, and the drawings from the gun's patents, when they can be found.
- **Attachments** — The typical optics, suppressors and lights for the gun, in their own section.

### Filtering
- **Switchable filters** — Allow blurry shots, smaller pictures or accessories when you need more pictures.

### Search
- **Board size** — Choose how many pictures you want on the board.
- **Deeper search** — More sites and more pages for rare guns, at the cost of a longer search.
- **Patents only** — Just the patent drawings for guns in the app's patent list.
- **No account, no key** — Search is built in. Nothing to sign up for, nothing else to install.

### Safety
- **Real pictures only** — Files are checked by their content: only real JPEG, PNG, WebP and GIF files are accepted.
- **Separate process** — Every picture is opened in its own process, with limits on time, file size and pixel count.
- **Clean copies** — Every picture is re-saved by default, removing hidden data such as camera and location details.

## Requirements
- [PureRef](https://www.pureref.com/) to view the boards (free). Without it you still get all pictures sorted into folders.

## Windows warning
For budget reasons, the installer isn't code-signed, so Windows may warn you the first time you run it.
Click **More info → Run anyway**.

## Changelog

### 1.0.2
- Free and open source (GPL-3.0)
- Downloads and updates now come from GitHub

### 1.0.1
- 200+ new sources
- New guns and optics added
- Obscure guns and scopes return more pictures
- Fixed unrelated accessories on some gun boards
- Fixed photos from some sites going missing

The pictures belong to their photographers and websites. Use them as reference only.

## Run from source (Windows, Python 3.12)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,ui]"
```

The picture checks need the CLIP model in `models/clip`. Export it once with
`pip install -e ".[torch]"` and `python tools/export_clip_onnx.py`.
Then `wrf "Glock 17 Gen 4"` runs a search, and `wrf-gui` opens the window.
`wrf "Glock 17" --provider fixtures` is an offline run that uses no network. Tests: `python -m pytest -q`.

## For contributors

`docs/` has the details:
[ARCHITECTURE.md](docs/ARCHITECTURE.md) explains how a run flows, [HOW_TO.md](docs/HOW_TO.md) has recipes,
and [RULES.md](docs/RULES.md) lists the rules every change must keep. `docs/archive/` is finished history.

## License

Copyright (C) 2026 Janko Milic. Weapon Reference Finder is free software: you can redistribute it and/or
modify it under the terms of the GNU General Public License, version 3 or (at your option) any later version.
Bundled third-party libraries keep their own licenses (MIT, BSD, Apache-2.0, and LGPL for Qt).
