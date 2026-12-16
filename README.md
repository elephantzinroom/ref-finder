# Weapon Reference Finder

Weapon Reference Finder is a Windows app for 3D artists that collects reference photos of real guns. Type a gun's name,
and it searches the web, filters out wrong and poor pictures, and sorts the rest into a [PureRef](https://www.pureref.com/) board.

## Download

Get the installer or the portable zip from the [latest release](https://github.com/elephantzinroom/ref-finder/releases/latest).
PureRef (free) opens the boards; without it, the pictures are still sorted into folders.

## Features

* Sorts the pictures into board sections: left and right profiles, other angles, close-ups, disassembled, magazines, wear and finish
* Lists each picture's source page and credit in `sources.csv`; in PureRef, Ctrl+Shift+O opens the page a picture came from
* Adds exploded views from owner's manuals and drawings from the gun's patents when it finds them
* Optional section with the gun's typical optics, suppressors and lights
* Board size from a slider, or Max for every picture that passes the filters
* Filters you can switch off: sensitive content, stock photo sites, blurry pictures, small pictures, accessories
* Deeper search: more sites and pages for rare guns, at the cost of a longer search
* Search modes: photos and patents, photos only, or patents only (from the app's built-in patent list)
* Saves every picture as a clean copy without camera and location data (can be switched off)

The pictures belong to their photographers and websites. Use them as reference only.

## Building from source

Windows and Python 3.12:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,ui]"
```

The picture checks need the CLIP model in `models/clip`. Export it once with `pip install -e ".[torch]"` and
`python tools/export_clip_onnx.py`. Then `wrf "Glock 17 Gen 4"` runs a search and `wrf-gui` opens the window.
`wrf "Glock 17" --provider fixtures` runs offline with made-up pictures. Tests: `python -m pytest -q`.

## Questions and problems

Open an [issue](https://github.com/elephantzinroom/ref-finder/issues).

## License

Weapon Reference Finder is licensed under the GNU General Public License, version 3 or later. See the
[license file](LICENSE). Bundled third-party libraries keep their own licenses (MIT, BSD, Apache-2.0, and LGPL for Qt).
