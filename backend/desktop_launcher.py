import argparse
import os
from pathlib import Path
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from backend.core.local_profile import APP_VERSION, resolve_local_data_dir


def _find_free_port(preferred: int) -> int:
    for port in (preferred, preferred + 1, preferred + 2, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return int(sock.getsockname()[1])
            except OSError:
                continue
    return preferred


def _wait_and_open_browser(url: str, stop_event: threading.Event) -> None:
    health_url = f"{url.rstrip('/')}/api/health"
    deadline = time.monotonic() + 25.0
    while time.monotonic() < deadline and not stop_event.is_set():
        try:
            with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                if resp.status == 200:
                    webbrowser.open(url)
                    return
        except Exception:
            time.sleep(0.4)


def _open_folder(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(folder))
    else:
        webbrowser.open(folder.as_uri())


def _run_with_system_tray(url: str, server: uvicorn.Server, stop_event: threading.Event) -> bool:
    try:
        from PIL import Image, ImageDraw
        import pystray
    except Exception:
        return False

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=(21, 24, 23, 255))
    draw.polygon(
        [(32, 12), (38, 26), (52, 32), (38, 38), (32, 52), (26, 38), (12, 32), (26, 26)],
        fill=(200, 222, 118, 255),
    )

    def on_open(_icon: object, _item: object) -> None:
        webbrowser.open(url)

    def on_data(_icon: object, _item: object) -> None:
        _open_folder(resolve_local_data_dir())

    def on_quit(icon: object, _item: object) -> None:
        stop_event.set()
        server.should_exit = True
        try:
            getattr(icon, "stop")()
        except Exception:
            return

    menu = pystray.Menu(
        pystray.MenuItem(f"Open AlphaVN v{APP_VERSION}", on_open, default=True),
        pystray.MenuItem("Open Local Data Folder", on_data),
        pystray.MenuItem("Quit AlphaVN", on_quit),
    )
    tray = pystray.Icon("AlphaVN", img, f"AlphaVN Terminal v{APP_VERSION}", menu)
    tray.run()
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="AlphaVN Local Terminal Launcher")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--allow-lan", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-tray", action="store_true")
    args = parser.parse_args()

    if getattr(sys, "frozen", False):
        os.environ.setdefault("ALPHAVN_USE_APPDATA", "1")
    if args.allow_lan:
        os.environ["ALPHAVN_ALLOW_LAN"] = "1"

    host = "0.0.0.0" if args.allow_lan else "127.0.0.1"
    port = _find_free_port(args.port)
    url = f"http://127.0.0.1:{port}/"

    from backend.main import create_app

    app = create_app()
    config = uvicorn.Config(
        app=app,
        host=host,
        port=port,
        log_level="warning" if getattr(sys, "frozen", False) else "info",
    )
    server = uvicorn.Server(config)
    stop_event = threading.Event()

    if not args.no_browser:
        threading.Thread(
            target=_wait_and_open_browser,
            args=(url, stop_event),
            daemon=True,
        ).start()

    if not args.no_tray:
        srv_thread = threading.Thread(target=server.run, daemon=True)
        srv_thread.start()
        used_tray = _run_with_system_tray(url, server, stop_event)
        if used_tray:
            srv_thread.join(timeout=6.0)
            return
        try:
            while srv_thread.is_alive():
                srv_thread.join(timeout=0.5)
        except KeyboardInterrupt:
            stop_event.set()
            server.should_exit = True
            srv_thread.join(timeout=5.0)
        return

    server.run()


if __name__ == "__main__":
    main()
