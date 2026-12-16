# Weapon Reference Finder

A desktop tool for 3D weapon artists. You type the name of a real gun, and it finds the best reference
photos of that exact gun and sorts them into a [PureRef](https://www.pureref.com/) board: side views,
angles, close-ups, the gun taken apart, and manual pages.

Free and open source under the GNU General Public License v3 (see [LICENSE](LICENSE)).

## Download

Windows installer: [the latest release](https://github.com/elephantzinroom/ref-finder/releases/latest).

## What it does

- Searches the web in the gun's home languages, plus forums, museums, auction sites and maker sites
  (see [docs/SITES.md](docs/SITES.md)). Search is built in: no keys, no accounts, nothing else to install.
- Checks that each picture really shows the right gun and drops toys, airsoft, renders, look-alikes and duplicates.
- Sorts what is left by angle into a board you open in PureRef.
- Optional: patents and PDF manuals for the gun, a deeper search, and your own SearXNG as an extra engine.

The pictures belong to their photographers and websites. Use them as reference only.

## Run from source (Windows, Python 3.12)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,ui]"
```

The picture checks need the CLIP model in `models/clip`. Export it once with
`pip install -e ".[torch]"` and `python tools/export_clip_onnx.py`.

```powershell
wrf "Glock 17 Gen 4"
```

`wrf-gui` opens the window. `wrf "Glock 17" --provider fixtures` is an offline run that uses no network.
Tests: `python -m pytest -q`.

## For contributors

`docs/` has the details:
[ARCHITECTURE.md](docs/ARCHITECTURE.md) explains how a run flows, [HOW_TO.md](docs/HOW_TO.md) has recipes,
and [RULES.md](docs/RULES.md) lists the rules every change must keep. `docs/archive/` is finished history.

## License

Copyright (C) 2026 Janko Milic. Weapon Reference Finder is free software: you can redistribute it and/or
modify it under the terms of the GNU General Public License, version 3 or (at your option) any later version.
Bundled third-party libraries keep their own licenses (MIT, BSD, Apache-2.0, and LGPL for Qt).
