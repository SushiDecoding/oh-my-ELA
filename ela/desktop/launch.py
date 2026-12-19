"""`ela desktop` entry point: parse flags, start the bridge and show the window.

Pyloid pins PySide6 to Python < 3.14. When the current interpreter cannot
import pyloid, a sibling ``.venv-desktop`` interpreter is used automatically
(``ELA_DESKTOP_PYTHON`` overrides the lookup). ``--no-window`` only serves the
web UI over loopback, which is handy for tests and plain-browser development.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

from .. import __version__
from .bridge import DesktopBridge
from .server import start_server, stop_server

DESKTOP_EPILOG = """\
examples:
  ela desktop                  open the desktop UI in this directory
  ela desktop --continue       open the latest CLI session here
  ela desktop --resume ID      open a CLI session by id
  ela desktop -smp             start with the minimal preset
  ela desktop --no-window      serve the UI only (print the local URL)

Pyloid needs Python 3.10-3.13 and `pip install -e .[desktop]`. If a sibling
.venv-desktop exists, ela desktop re-executes itself inside it automatically.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ela desktop",
        description="ela desktop — a Pyloid WebUI over the CLI agent and session records.",
        epilog=DESKTOP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--cwd", metavar="PATH", help="workspace directory (default: current directory)")
    parser.add_argument("-c", "--continue", dest="continue_", action="store_true",
                        help="open the latest CLI session of this workspace")
    parser.add_argument("-r", "--resume", metavar="ID", help="open a CLI session by id")
    parser.add_argument("-m", "--model", help="model id (overrides env/config)")
    preset = parser.add_mutually_exclusive_group()
    preset.add_argument("-std", dest="preset", action="store_const", const="std",
                        help="start with the standard preset (remembered)")
    preset.add_argument("-smp", dest="preset", action="store_const", const="smp",
                        help="start with the minimal preset (remembered)")
    preset.add_argument("-chat", "--chat", dest="preset", action="store_const", const="chat",
                        help="chat mode for this run (no tool calls)")
    parser.add_argument("--permission", choices=["auto", "ask", "readonly", "autoreview"],
                        help="permission mode (smp/chat are locked to auto)")
    parser.add_argument("--host", default="127.0.0.1", help="bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=0, help="bind port (default: random free port)")
    parser.add_argument("--width", type=int, default=1440, help="window width (default 1440)")
    parser.add_argument("--height", type=int, default=920, help="window height (default 920)")
    parser.add_argument("--no-window", action="store_true",
                        help="serve the UI without opening the Pyloid window")
    parser.add_argument("--version", action="version", version=f"ela desktop {__version__}")
    return parser


def find_desktop_python() -> Path | None:
    """Locate a Python interpreter that can import pyloid."""
    override = os.environ.get("ELA_DESKTOP_PYTHON")
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override))
    roots = [Path.cwd(), Path(__file__).resolve().parents[2]]
    for root in roots:
        candidates += [
            root / ".venv-desktop" / "Scripts" / "python.exe",
            root / ".venv-desktop" / "bin" / "python",
        ]
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def find_bundled_desktop() -> Path | None:
    """Locate the desktop executable shipped next to a frozen CLI install."""
    if not getattr(sys, "frozen", False):
        return None
    here = Path(sys.executable).resolve().parent
    for candidate in (
        here / "ela-desktop.exe",
        here / "desktop" / "ela-desktop.exe",
        here.parent / "desktop" / "ela-desktop.exe",
        here.parent / "ela-desktop.exe",
    ):
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _reexec_if_needed(argv: list[str]) -> int | None:
    if getattr(sys, "frozen", False):
        return None
    if importlib.util.find_spec("pyloid") is not None:
        return None
    if os.environ.get("ELA_DESKTOP_REEXEC") or "--no-window" in argv:
        return None
    interpreter = find_desktop_python()
    if interpreter is None:
        return None
    env = os.environ.copy()
    env["ELA_DESKTOP_REEXEC"] = "1"
    try:
        return subprocess.call(
            [str(interpreter), "-m", "ela", "desktop", *argv], env=env
        )
    except OSError as exc:
        print(f"ela desktop: could not launch {interpreter}: {exc}", file=sys.stderr)
        return 2


def run_desktop(args: argparse.Namespace) -> int:
    cwd = Path(args.cwd).expanduser() if args.cwd else Path.cwd()
    try:
        cwd = cwd.resolve()
    except OSError as exc:
        print(f"ela desktop: invalid --cwd: {exc}", file=sys.stderr)
        return 2
    if not cwd.is_dir():
        print(f"ela desktop: workspace not found: {cwd}", file=sys.stderr)
        return 2

    bridge = DesktopBridge(
        cwd,
        preset=getattr(args, "preset", None),
        permission=getattr(args, "permission", None),
        model=getattr(args, "model", None),
        resume_id=getattr(args, "resume", None),
        continue_=bool(getattr(args, "continue_", False)),
    )
    if args.no_window:
        server = start_server(bridge, host=args.host, port=args.port)
        print(server.url, flush=True)
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            stop_server(server)
        return 0

    if importlib.util.find_spec("pyloid") is None:
        if getattr(sys, "frozen", False):
            print(
                "ela desktop: 桌面组件未安装。请重新运行安装程序并选择“完整安装（CLI + Desktop）”。",
                file=sys.stderr,
            )
            return 2
        print(
            "ela desktop: Pyloid is not installed for this interpreter "
            f"({sys.executable}).\n"
            "Pyloid requires Python 3.10-3.13:\n"
            "  py -3.13 -m venv .venv-desktop\n"
            "  .venv-desktop\\Scripts\\pip install -e .[desktop]\n"
            "Then run `ela desktop` again (or use --no-window in a browser).",
            file=sys.stderr,
        )
        return 2

    from .pyloid_app import run_window

    return run_window(
        bridge,
        host=args.host,
        port=args.port,
        width=max(960, int(getattr(args, "width", 1440) or 1440)),
        height=max(640, int(getattr(args, "height", 920) or 920)),
    )


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    bundled = find_bundled_desktop()
    if bundled is not None:
        current = Path(sys.executable).resolve()
        if current != bundled.resolve():
            env = os.environ.copy()
            env["ELA_DESKTOP_REEXEC"] = "1"
            try:
                return subprocess.call([str(bundled), *arguments], env=env)
            except OSError as exc:
                print(
                    f"ela desktop: could not launch {bundled}: {exc}",
                    file=sys.stderr,
                )
                return 2
    reexec = _reexec_if_needed(arguments)
    if reexec is not None:
        return reexec
    args = build_parser().parse_args(arguments)
    return run_desktop(args)


if __name__ == "__main__":
    raise SystemExit(main())
