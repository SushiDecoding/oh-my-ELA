"""PyInstaller entry point for the ela desktop executable."""

from ela.desktop.launch import main

if __name__ == "__main__":
    raise SystemExit(main())
