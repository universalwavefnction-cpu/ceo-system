"""One command under a time limit, its whole process group stopped past it: how the board pull (tools/fleet.py) asks."""
import contextlib
import os
import signal
import subprocess
import time

GRACE = 5  # seconds a stopped command's process group gets to exit before it is killed


def signal_group(group, sig):
    """Whether the group exists; macOS can briefly deny a signal while its last members exit."""
    deadline = time.monotonic() + GRACE
    while True:
        try:
            os.killpg(group, sig)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(.02)


def attempt(args, cwd, limit, given=None):
    """What args prints, given on its stdin, and None when it exited 0 within limit seconds, else why it failed. Past
    the limit its whole process group is asked to stop, then killed; a process that left the group on purpose may keep
    running."""
    try:
        with subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL if given is None else subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True) as proc:
            try:
                out, err = proc.communicate(given, timeout=limit)
            except subprocess.TimeoutExpired:
                for sig in (signal.SIGTERM, signal.SIGKILL):
                    signal_group(proc.pid, sig)
                    deadline = time.monotonic() + GRACE
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        proc.communicate(timeout=GRACE)
                    # Reaping the leader does not mean its descendants have stopped.
                    while time.monotonic() < deadline and signal_group(proc.pid, 0):
                        time.sleep(.02)
                return b"", f"timed out after {limit:g} s"
    except OSError as why:
        return b"", f"could not start: {why.strerror}" + (f": {why.filename}" if why.filename else "")
    if proc.returncode:
        said = err.decode("utf-8", "replace").strip().splitlines()
        return out, (f"exited {proc.returncode}" if proc.returncode > 0 else f"ended by signal {-proc.returncode}") + (
            f": {' '.join(said[-1].split())[:300]}" if said else "")
    return out, None
