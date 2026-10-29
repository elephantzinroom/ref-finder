"""Entry point of the installed command-line tool (PyInstaller): wrf "Glock 17"."""
import multiprocessing
import sys

from wrf.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # the picture-checking worker processes (imagesafe.py) start this same program
    sys.exit(main())
