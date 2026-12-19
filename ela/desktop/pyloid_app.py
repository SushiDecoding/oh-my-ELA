"""Pyloid window host for ela desktop."""

from __future__ import annotations

import os
from pathlib import Path

from .bridge import DesktopBridge
from .server import start_server, stop_server


def run_window(
    bridge: DesktopBridge,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    width: int = 1440,
    height: int = 920,
    title: str = "ela desktop",
) -> int:
    """Start the local web server and host it inside a Pyloid window."""
    from pyloid import Pyloid

    server = start_server(bridge, host=host, port=port)
    try:
        app = Pyloid(app_name="ela-desktop", single_instance=False)
        try:
            icon = Path(__file__).resolve().parents[1] / "assets" / "ela.ico"
            if icon.is_file():
                from PySide6.QtGui import QIcon

                app.setWindowIcon(QIcon(str(icon)))
        except Exception:
            pass
        x, y = 120, 80
        try:
            from PySide6.QtWidgets import QApplication

            screen = QApplication.primaryScreen()
            geo = screen.availableGeometry() if screen else None
            if geo is not None:
                x = geo.x() + max(0, (geo.width() - width) // 2)
                y = geo.y() + max(0, (geo.height() - height) // 2)
        except Exception:
            pass
        window = app.create_window(
            title=title,
            width=width,
            height=height,
            x=x,
            y=y,
            frame=True,
            context_menu=True,
            dev_tools=os.environ.get("ELA_DESKTOP_DEVTOOLS", "").lower()
            in {"1", "true", "yes"},
            transparent=False,
            zoomable=True,
        )
        try:
            window.set_minimum_size(980, 640)
        except Exception:
            pass
        window.load_url(server.url)
        window.show_and_focus()
        app.run()
    finally:
        stop_server(server)
    return 0
