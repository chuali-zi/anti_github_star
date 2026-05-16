"""antistar web server launcher.

Usage:
    python start.py            # default port 8000, opens browser
    python start.py --port 8080
    python start.py --no-browser
"""
from __future__ import annotations
import argparse
import sys
import time
import threading
import webbrowser
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="antistar web launcher")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    # Ensure src/ is on path
    _ROOT = Path(__file__).resolve().parent
    _SRC = _ROOT / "src"
    if str(_SRC) not in sys.path:
        sys.path.insert(0, str(_SRC))

    # Dependency check
    try:
        import uvicorn
        import fastapi  # noqa: F401
    except ImportError as e:
        print(f"[start.py] missing dependency: {e}")
        print("[start.py] run: pip install -r eval/requirements.txt")
        return 1

    url = f"http://{args.host}:{args.port}/"
    print(f"[start.py] starting antistar server at {url}")

    if not args.no_browser:
        # open browser after small delay so server has time to bind
        def _open():
            time.sleep(1.2)
            try:
                webbrowser.open(url)
            except Exception:
                pass
        threading.Thread(target=_open, daemon=True).start()

    try:
        uvicorn.run(
            "antistar.server:app",
            host=args.host,
            port=args.port,
            reload=args.reload,
            app_dir=str(_SRC),
        )
    except KeyboardInterrupt:
        print("\n[start.py] shutdown.")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
