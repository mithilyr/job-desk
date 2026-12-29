"""Put a Job Desk shortcut on the Windows desktop."""

import os
import subprocess
import sys
from pathlib import Path


def make():
    target = Path(sys.executable).with_name("pythonw.exe")
    icon = Path(__file__).parent / "web" / "icon.ico"
    script = ("$w = New-Object -ComObject WScript.Shell; "
              "$s = $w.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Job Desk.lnk')); "
              "$s.TargetPath = $env:JD_TARGET; $s.Arguments = '-m job_desk'; $s.WorkingDirectory = $env:USERPROFILE; "
              "$s.IconLocation = $env:JD_ICON; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True,
                   env={**os.environ, "JD_TARGET": str(target), "JD_ICON": str(icon)})
