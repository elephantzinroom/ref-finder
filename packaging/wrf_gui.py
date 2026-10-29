"""Entry point of the installed window (PyInstaller)."""
import multiprocessing
import sys

from wrf.ui import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # the picture-checking worker processes (imagesafe.py) start this same program
    sys.exit(main())
