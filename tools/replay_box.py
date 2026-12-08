"""Confine finding commands to their checkout and installed system runtimes, without caller credentials."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def prepare(folder):
    folder = folder.resolve()
    private = Path(tempfile.mkdtemp(prefix="replay-", dir=folder / ".git"))
    env = dict(PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
               HOME=str(private), TMPDIR=str(private), LC_ALL="C", PYTHONDONTWRITEBYTECODE="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
               GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=os.devnull)
    if sys.platform == "darwin":
        command = macos(folder)
    elif sys.platform == "linux" and (tool := shutil.which("bwrap", path=os.defpath)):
        command = [tool, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL"]
        system = ("/usr", "/bin", "/sbin", "/lib", "/lib64")
        for path in (*system, "/etc/ld.so.cache", "/etc/alternatives", "/etc/localtime"):
            if Path(path).exists():
                command += ["--ro-bind", path, path]
        command += interpreter(system) + node(system)
        command += ["--dev", "/dev", "--proc", "/proc", "--bind", str(folder), str(folder),
                    "--chdir", str(folder), "--"]
    else:
        raise OSError("finding replays require sandbox-exec on macOS or bubblewrap on Linux")
    # A missing or unusable sandbox blocks review; it is never counted as a reproduced finding.
    probe = subprocess.run([*command, "/usr/bin/true"], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=10)
    if probe.returncode:
        raise OSError("the finding replay sandbox could not start: " + probe.stderr.decode("utf-8", "replace").strip())
    return [*command, "/bin/bash", "--noprofile", "--norc", "-c"], env


def interpreter(system):
    """Arguments that bring the Python running this kernel into the box when it lives outside the system trees,
    so a finding command that calls sys.executable by its path finds it: its real prefix, and its path as a link."""
    return bring(sys.executable, system, sys.base_prefix)


def node(system):
    """Arguments that bring the node this host's PATH resolves into the box, as interpreter() does Python: node,
    npm and npx are often links into a tree outside the system trees, which would be missing there."""
    return bring(shutil.which("node"), system)


def bring(executable, system, prefix=None):
    """Arguments that bind an executable's real prefix, else its folder's parent when it stands in a bin folder,
    and its path as a link, when it lives outside the system trees; nothing when it is unnamed or held."""
    if not executable:
        return []
    path, real = Path(executable), Path(os.path.realpath(executable))
    if prefix:
        prefix = Path(os.path.realpath(prefix))
    else:
        prefix = real.parent.parent if real.parent.name == "bin" else real.parent

    def held(one, trees):
        return any(one.is_relative_to(tree) or one.is_relative_to(tree.resolve()) for tree in map(Path, trees))

    if not real.exists() or held(real, system):
        return []
    if not real.is_relative_to(prefix) or prefix == Path(prefix.anchor):
        prefix = real.parent
    args = ["--ro-bind", str(prefix), str(prefix)]
    if path != real and not held(path, (*system, prefix)):
        args += ["--symlink", str(real), str(path)]
    return args


def starts(scratch):
    """Whether a finding replay's sandbox starts now, tried in a folder of its own under scratch, then removed."""
    try:
        with tempfile.TemporaryDirectory(prefix=".probe-", dir=scratch) as folder:
            (Path(folder) / ".git").mkdir()  # where prepare() puts a replay's private home
            prepare(Path(folder))
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def macos(folder):
    command = ["/usr/bin/sandbox-exec", "-D", f"copy={folder}"]
    reads = ['(subpath (param "copy"))']
    # System executables and their libraries are readable, but no host home or temporary folder is.
    for index, name in enumerate(("/System/Library", "/System/iOSSupport", "/System/Volumes/Preboot/Cryptexes/OS",
                                  "/bin", "/sbin", "/usr/bin", "/usr/sbin", "/usr/lib", "/usr/libexec", "/usr/share",
                                  "/usr/local/bin", "/usr/local/lib", "/usr/local/Cellar", "/opt/homebrew/bin",
                                  "/opt/homebrew/lib", "/opt/homebrew/Cellar", "/opt/homebrew/share",
                                  "/Library/Frameworks", "/Library/Developer")):
        command += ["-D", f"runtime{index}={Path(name).resolve()}"]
        reads.append(f'(subpath (param "runtime{index}"))')
    profile = '''(version 1) (deny default)
(allow process-fork process-exec sysctl-read)
(allow signal (target same-sandbox))
(allow file-read-metadata)
(allow file-read* file-map-executable READS (literal "/") (literal "/dev/null") (literal "/dev/zero")
    (literal "/dev/random") (literal "/dev/urandom") (literal "/private/etc/localtime")
    (literal "/private/var/db/xcode_select_link"))
(allow file-write* (subpath (param "copy")) (literal "/dev/null"))
'''.replace("READS", " ".join(reads))
    return [*command, "-p", profile]
