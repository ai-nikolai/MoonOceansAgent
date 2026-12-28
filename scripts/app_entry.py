"""Launcher script used by PyInstaller to build the single-file app."""
from moonoceans.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
