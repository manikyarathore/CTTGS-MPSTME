"""Offline desktop launcher: runs the generator on this computer and opens it in the browser.
No internet needed. Data is kept in ~/.mpstme-timetable (change with --home).

    python launcher.py            # offline mode, no login
    python launcher.py --auth     # require login (admin / admin unless TT_ADMIN_PASSWORD is set)
    python launcher.py --host 0.0.0.0 --port 8000 --auth    # share on the college LAN
"""
import argparse
import os
import socket
import sys
import threading
import time
import webbrowser


def free_port(preferred):
    for p in [preferred] + list(range(preferred + 1, preferred + 50)):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return preferred


def main():
    ap = argparse.ArgumentParser(description="MPSTME Timetable Generator")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--auth", action="store_true", help="require login")
    ap.add_argument("--home", help="data folder")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    os.environ.setdefault("TT_AUTH", "on" if a.auth else "off")
    if a.home:
        os.environ["TT_HOME"] = a.home
    import uvicorn
    from app.main import app
    port = free_port(a.port) if a.host == "127.0.0.1" else a.port
    url = f"http://127.0.0.1:{port}/"
    server = uvicorn.Server(uvicorn.Config(app, host=a.host, port=port, log_level="info"))
    if not a.no_browser:
        def opener():
            for _ in range(100):
                if server.started:
                    webbrowser.open(url)
                    return
                time.sleep(0.1)
        threading.Thread(target=opener, daemon=True).start()
    print(f"\n  Timetable Generator running at {url}  (Ctrl+C to stop)\n", flush=True)
    server.run()


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        import multiprocessing
        multiprocessing.freeze_support()
    main()
