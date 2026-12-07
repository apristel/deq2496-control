"""Launcher (also the PyInstaller entry point)."""
import sys

from deqctl.gui.main import main

if __name__ == "__main__":
    sys.exit(main())
