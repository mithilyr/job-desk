"""Start the app, or do one run without a window.

job-desk            open the app
job-desk run        do one check now, with no window
job-desk schedule   check every day even when the app is closed (the same switch as in Settings)
job-desk unschedule stop that
job-desk news       print what happened since the last time you asked, for another tool to send to your phone
job-desk daily      what the scheduler runs: one check, if today's isn't done yet
job-desk watch      what the scheduler keeps running: read replies when they arrive
job-desk connect    let your Claude app read your jobs and update them (job-desk disconnect stops that)
job-desk mcp        what the Claude app starts to do so
"""

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import __version__, db


def main():
    p = argparse.ArgumentParser(prog="job-desk", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", nargs="?", default="open", choices=["open", "run", "daily", "watch", "news", "schedule", "unschedule", "connect", "disconnect", "mcp"])
    p.add_argument("--browser", action="store_true", help="use the web browser instead of a window")
    p.add_argument("--data", metavar="FOLDER", help="keep the database in this folder")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args()
    if a.data:
        os.environ["JOB_DESK_HOME"] = a.data
    if a.command == "mcp":  # before anything touches the data: the Claude app may see a private copy of it
        from . import claude_app
        return claude_app.serve()
    db.init()
    if a.command in ("connect", "disconnect"):
        from . import claude_app
        try:
            print(getattr(claude_app, a.command)())
        except (ValueError, OSError) as e:
            sys.exit(str(e))
    elif a.command in ("run", "daily"):
        from . import pipeline
        if a.command == "daily" and not pipeline.due():
            return
        try:
            print(pipeline.run())
        except RuntimeError as e:
            sys.exit(str(e))
        except Exception as e:  # nobody sees a scheduled run fail, so leave a note in the app
            db.log("problem", f"The check stopped early: {type(e).__name__}: {e}")
            raise
    elif a.command == "watch":
        from . import watch
        watch.run(background=True)
    elif a.command == "news":
        print(news())
    elif a.command in ("schedule", "unschedule"):
        schedule(a.command == "schedule")
    else:
        open_app(a.browser)


def news() -> str:
    """The updates since the last call, oldest first, and what is waiting for the person. Empty when nothing happened."""
    last = db.get("news_until") or 0
    fresh = [u for u in db.updates(200) if u["id"] > last]
    if not fresh:
        return ""
    db.put("news_until", max(u["id"] for u in fresh))
    waiting = len(db.jobs("stage IN ('held','site','unclear')"))
    lines = ["Job Desk"] + [f"- {u['text']}" for u in reversed(fresh[:30])]
    return "\n".join(lines + ([f"{waiting} waiting for you under Needs you."] if waiting else []))


def open_app(use_browser):
    import uvicorn

    from . import server, watch

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server.PORT["n"] = port
    web = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning", log_config=None))
    threading.Thread(target=web.run, daemon=True).start()
    threading.Thread(target=server.timer, daemon=True).start()
    threading.Thread(target=watch.run, daemon=True).start()
    while not web.started:
        time.sleep(0.05)
    url = f"http://127.0.0.1:{port}/open?t={server.TOKEN}"
    if not use_browser:
        if sys.platform == "win32":  # without this the taskbar treats the window as Python, not as Job Desk
            import ctypes

            from .shortcut import APP_ID
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        try:
            import webview
            webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
            w = webview.create_window("Job Desk", url, width=1280, height=860, min_size=(400, 560),
                                  text_select=True, background_color="#171310" if db.settings()["theme"] == "dark" else "#f0efea")
            if sys.platform == "win32":
                server.WINDOW["paint"] = lambda theme: title_bar(w, theme)
                w.events.shown += lambda: title_bar(w, db.settings()["theme"])
            webview.start(icon=str(Path(__file__).parent / "web" / "icon.ico"))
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


def title_bar(window, theme):
    """Match the Windows title bar to the app's colours instead of the computer's."""
    import ctypes
    try:
        dark = ctypes.c_int(theme == "dark")
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(window.native.Handle.ToInt64()), 20, ctypes.byref(dark), 4)
    except Exception:  # only a colour: older Windows versions don't have it
        pass


def schedule(on):
    from . import schedule as scheduler
    at = db.settings()["daily_time"]
    try:
        scheduler.turn_on(at) if on else scheduler.turn_off()
    except ValueError as e:
        sys.exit(str(e))
    db.save_settings({"when_closed": on})
    print(f"Job Desk will check every day at {at} and read replies when they arrive, even when it is closed." if on else "The scheduled tasks are removed.")


if __name__ == "__main__":
    main()
