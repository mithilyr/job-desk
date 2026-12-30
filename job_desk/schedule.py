"""Run the daily check and watch for email when the window is closed, using the computer's own scheduler. No administrator rights needed.

Windows: Task Scheduler. macOS: a launch agent. Linux: a systemd user timer.
One task runs `job-desk daily`, which does nothing if today's check is already done or Job Desk is paused.
The other keeps `job-desk watch` running, which reads replies when they arrive.
"""

import os
import plistlib
import subprocess
import sys
from pathlib import Path

from . import db

NAME, LABEL = "Job Desk", "io.github.mithilyr.job-desk"


def command(verb="daily") -> list[str]:
    exe = Path(sys.executable)
    if sys.platform == "win32" and exe.with_name("pythonw.exe").exists():
        exe = exe.with_name("pythonw.exe")  # no black window
    home = os.environ.get("JOB_DESK_HOME")
    return [str(exe), "-m", "job_desk", verb, *(["--data", home] if home else [])]


def _do(args, **kw):
    try:
        r = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=60, **kw)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError(f"Your computer's scheduler could not be used ({type(e).__name__}).") from None
    if r.returncode != 0:
        raise ValueError("Your computer's scheduler said no: " + ((r.stderr or r.stdout).strip()[:200] or "no reason given"))


def turn_on(at: str):
    {"win32": _windows_on, "darwin": _mac_on}.get(sys.platform, _linux_on)(at)
    db.put("watch_task", True)


def add_watching():
    """For people who switched this on before 0.6.0, when only the daily check was scheduled."""
    if db.settings()["when_closed"] and not db.get("watch_task"):
        turn_on(db.settings()["daily_time"])


def turn_off():
    {"win32": _windows_off, "darwin": _mac_off}.get(sys.platform, _linux_off)()


# ---------- Windows ----------

def _powershell(script, **env):
    _do(["powershell", "-NoProfile", "-NonInteractive", "-Command", "$ErrorActionPreference='Stop'; " + script],
        env={**os.environ, **env}, creationflags=subprocess.CREATE_NO_WINDOW)


def _windows_on(at):
    # StartWhenAvailable catches up after the computer was off. Without the battery settings a laptop would skip it.
    exe, *args = command()
    _powershell("$a = New-ScheduledTaskAction -Execute $env:JD_EXE -Argument $env:JD_ARGS; "
                "$t = New-ScheduledTaskTrigger -Daily -At $env:JD_AT; "
                "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3); "
                "Register-ScheduledTask -TaskName $env:JD_NAME -Description 'Runs the daily job check. Turn it off in Job Desk, Settings.' -Action $a -Trigger $t -Settings $s -Force | Out-Null; "
                # Windows leaves a running copy alone, so this starts the watcher now and again within 5 minutes if it ever ends.
                "$a = New-ScheduledTaskAction -Execute $env:JD_EXE -Argument $env:JD_WATCH; "
                "$t = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5); "
                "$s = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero); "
                "Register-ScheduledTask -TaskName ($env:JD_NAME + ' email') -Description 'Reads replies from employers when they arrive. Turn it off in Job Desk, Settings.' -Action $a -Trigger $t -Settings $s -Force | Out-Null",
                JD_EXE=exe, JD_ARGS=subprocess.list2cmdline(args), JD_WATCH=subprocess.list2cmdline(command("watch")[1:]), JD_AT=at, JD_NAME=NAME)


def _windows_off():
    _powershell("foreach ($n in $env:JD_NAME, ($env:JD_NAME + ' email')) { if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) "
                "{ Stop-ScheduledTask -TaskName $n; Unregister-ScheduledTask -TaskName $n -Confirm:$false } }", JD_NAME=NAME)


# ---------- macOS ----------

def _plist(label=LABEL) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"


def _mac_on(at):
    _mac_off()
    _plist().parent.mkdir(parents=True, exist_ok=True)
    path = {"EnvironmentVariables": {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}}
    _plist().write_bytes(plistlib.dumps({
        "Label": LABEL, "ProgramArguments": command(), "StartCalendarInterval": {"Hour": int(at[:2]), "Minute": int(at[3:])}, **path}))
    _plist(LABEL + ".email").write_bytes(plistlib.dumps({
        "Label": LABEL + ".email", "ProgramArguments": command("watch"), "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 60, **path}))
    try:
        for label in (LABEL, LABEL + ".email"):
            _do(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(_plist(label))])
    except ValueError:
        _mac_off()
        raise


def _mac_off():
    for label in (LABEL, LABEL + ".email"):
        if _plist(label).exists():
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"], capture_output=True)
            _plist(label).unlink(missing_ok=True)


# ---------- Linux ----------

def _units() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd" / "user"


def _quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def _linux_on(at):
    folder = _units()
    folder.mkdir(parents=True, exist_ok=True)
    path = f"Environment={_quote('PATH=' + os.environ.get('PATH', '/usr/bin:/bin'))}"
    (folder / "job-desk-email.service").write_text(
        f"[Unit]\nDescription=Job Desk, watching for replies\n\n[Service]\n{path}\nRestart=always\nRestartSec=60\n"
        f"ExecStart={' '.join(_quote(c) for c in command('watch'))}\n\n[Install]\nWantedBy=default.target\n", "utf-8")
    (folder / "job-desk.service").write_text(
        f"[Unit]\nDescription=Job Desk daily check\n\n[Service]\nType=oneshot\n{path}\n"
        f"ExecStart={' '.join(_quote(c) for c in command())}\n", "utf-8")
    (folder / "job-desk.timer").write_text(
        f"[Unit]\nDescription=Job Desk daily check\n\n[Timer]\nOnCalendar=*-*-* {at}:00\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n", "utf-8")
    try:
        _do(["systemctl", "--user", "daemon-reload"])
        _do(["systemctl", "--user", "enable", "--now", "job-desk.timer", "job-desk-email.service"])
        _do(["systemctl", "--user", "restart", "job-desk.timer", "job-desk-email.service"])  # picks up a new time
    except ValueError:
        _linux_off()
        raise


def _linux_off():
    if (_units() / "job-desk.timer").exists():
        try:
            subprocess.run(["systemctl", "--user", "disable", "--now", "job-desk.timer", "job-desk-email.service"], capture_output=True)
        except OSError:
            pass  # no systemd here, so nothing was running
        for f in ("job-desk.timer", "job-desk.service", "job-desk-email.service"):
            (_units() / f).unlink(missing_ok=True)
