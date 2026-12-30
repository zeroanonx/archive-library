"""OS integration shared by the command, viewer and scheduled sync."""

import errno
import os
import subprocess
import sys
import time
from pathlib import Path

WINDOWS = os.name == "nt"
LOCAL = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
ROAMING = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")


def lock_file(handle, wait=False):
    """Lock byte zero on Windows. Both systems release the lock on close."""
    if not WINDOWS:
        import fcntl

        fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        return
    import msvcrt

    handle.seek(0)
    while True:
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            if not wait:
                raise BlockingIOError("归档正在操作中") from exc
            time.sleep(0.1)


def windows_task(agent, action, at="00:00"):
    """Use a per-profile task name and the logged-in user's interactive token."""
    import hashlib

    name = (
        "ArchiveDesk-" + hashlib.sha256(str(agent).casefold().encode()).hexdigest()[:16]
    )
    args = [
        str(Path(os.environ["SystemRoot"]) / "System32/schtasks.exe"),
        "/" + action,
        "/TN",
        name,
    ]
    if action == "Create":
        command = subprocess.list2cmdline(
            [sys.executable, "-X", "utf8", str(agent.parent / "sync.py"), "sync"]
        )
        args.extend(["/SC", "DAILY", "/ST", at, "/TR", command, "/IT", "/F"])
    elif action == "Delete":
        args.append("/F")
    result = subprocess.run(args, capture_output=True, timeout=20, check=False)
    if action == "Query":
        return result.returncode == 0
    if result.returncode:
        raise ValueError(
            f"无法更改 Windows 计划任务 {name}，请检查任务计划程序和当前账户权限"
        )
