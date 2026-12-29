"""Start the app, or do one run without a window.

job-desk            open the app
job-desk run        do one run now, with no window (for a scheduler)
job-desk schedule   run every day even when the app is closed (Windows), or print the line to add to cron
"""

import argparse
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser

from . import __version__, db


def main():
    p = argparse.ArgumentParser(prog="job-desk", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", nargs="?", default="open", choices=["open", "run", "schedule", "unschedule"])
    p.add_argument("--browser", action="store_true", help="use the web browser instead of a window")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args()
    db.init()
    if a.command == "run":
        from . import pipeline
        try:
            print(pipeline.run())
        except RuntimeError as e:
            sys.exit(str(e))
    elif a.command in ("schedule", "unschedule"):
        schedule(a.command == "schedule")
    else:
        open_app(a.browser)


def open_app(use_browser):
    import uvicorn

    from . import server

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server.PORT["n"] = port
    web = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning", log_config=None))
    threading.Thread(target=web.run, daemon=True).start()
    threading.Thread(target=server.timer, daemon=True).start()
    while not web.started:
        time.sleep(0.05)
    url = f"http://127.0.0.1:{port}/open?t={server.TOKEN}"
    if not use_browser:
        try:
            import webview
            webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
            webview.create_window("Job Desk", url, width=1280, height=860, min_size=(400, 560),
                                  text_select=True, background_color="#f0efea")
            webview.start()
            return
        except Exception as e:  # no window toolkit (common on Linux): the browser works the same
            print(f"Opening in your browser instead ({type(e).__name__}).")
    webbrowser.open(url)
    print("Job Desk is running. Keep this window open; press Ctrl+C to stop.")
    print("If no page opened, go to:", url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def schedule(on):
    at = db.settings()["daily_time"]
    exe = shutil.which("job-desk")
    command = f'"{exe}" run' if exe else f'"{sys.executable}" -m job_desk run'
    if getattr(sys, "frozen", False):
        command = f'"{sys.executable}" run'
    if sys.platform == "win32":
        args = ["schtasks", "/Create", "/F", "/SC", "DAILY", "/TN", "Job Desk", "/ST", at, "/TR", command] if on else ["schtasks", "/Delete", "/F", "/TN", "Job Desk"]
        r = subprocess.run(args, capture_output=True, text=True)
        print((f"Job Desk will run every day at {at}, even when it is closed." if on else "The daily task is removed.") if r.returncode == 0 else r.stderr)
    elif on:
        print(f"Run 'crontab -e' and add this line:\n{int(at[3:])} {int(at[:2])} * * * {command}")
    else:
        print("Run 'crontab -e' and remove the job-desk line.")


if __name__ == "__main__":
    main()
