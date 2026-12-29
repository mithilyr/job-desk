"""Put a Job Desk shortcut on the Windows desktop."""

import os
import subprocess
import sys
from pathlib import Path

APP_ID = "mithilyr.JobDesk"  # the same on the window and the shortcut, so a pinned icon and the open window are one button

# Windows offers no simple command for setting a shortcut's app id, so this calls its property store.
SET_ID = r"""
using System; using System.Runtime.InteropServices;
[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IStore { void GetCount(out uint c); void GetAt(uint i, out Key k); void GetValue(ref Key k, out Value v); void SetValue(ref Key k, ref Value v); void Commit(); }
[StructLayout(LayoutKind.Sequential, Pack = 4)] struct Key { public Guid id; public uint pid; }
[StructLayout(LayoutKind.Sequential)] struct Value { public ushort vt, a, b, c; public IntPtr p, q; }
public static class AppId {
  [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
  static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr ctx, uint flags, ref Guid iid, out IStore store);
  public static void Set(string path, string id) {
    var iid = typeof(IStore).GUID; IStore s; SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2, ref iid, out s);
    var k = new Key { id = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
    var v = new Value { vt = 31, p = Marshal.StringToCoTaskMemUni(id) };
    s.SetValue(ref k, ref v); s.Commit(); Marshal.FreeCoTaskMem(v.p); Marshal.ReleaseComObject(s);
  }
}
"""


def make():
    target = Path(sys.executable).with_name("pythonw.exe")
    icon = Path(__file__).parent / "web" / "icon.ico"
    script = ("$p = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Job Desk.lnk'; "
              "$w = New-Object -ComObject WScript.Shell; $s = $w.CreateShortcut($p); "
              "$s.TargetPath = $env:JD_TARGET; $s.Arguments = '-m job_desk'; $s.WorkingDirectory = $env:USERPROFILE; "
              "$s.IconLocation = $env:JD_ICON; $s.Save(); "
              "try { Add-Type -TypeDefinition $env:JD_CODE; [AppId]::Set($p, $env:JD_ID) } catch { Write-Host $_ }")  # the shortcut works without the id too
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True,
                   env={**os.environ, "JD_TARGET": str(target), "JD_ICON": str(icon), "JD_CODE": SET_ID, "JD_ID": APP_ID})
