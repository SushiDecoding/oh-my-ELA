"""PyInstaller entry point for the ela CLI executable."""

from ela.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
