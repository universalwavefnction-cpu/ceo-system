"""Confine finding commands to their checkout and installed system runtimes, without caller credentials."""
import ast, contextlib, os, re, shutil, stat, subprocess, sys, tempfile
from pathlib import Path
from tools import runtime


def prepare(folder, conf=None, repo=None):
    folder = folder.resolve()
    try:
        selected = runtime.select_node(folder, conf)
    except ValueError as err:
        raise OSError(str(err)) from None
    private = Path(tempfile.mkdtemp(prefix="replay-", dir=folder / ".git"))
    env = dict(PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
               HOME=str(private), TMPDIR=str(private), LC_ALL="C", PYTHONDONTWRITEBYTECODE="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
               GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=os.devnull)
    if selected:
        env["PATH"] = runtime.place_node(env["PATH"], os.path.realpath(selected), private / "node-bin")
    protected = _protected(folder, repo or folder)
    if sys.platform == "darwin":
        command = macos(folder, _trees(Path(os.path.realpath(selected)), None, None, protected) if selected else ())
    elif sys.platform == "linux" and (tool := shutil.which("bwrap", path=os.defpath)):
        command = [tool, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL"]
        system = ("/usr", "/bin", "/sbin", "/lib", "/lib64")
        bound = [Path(p) for p in (*system, "/etc/ld.so.cache", "/etc/alternatives", "/etc/localtime") if Path(p).exists()]
        for path in bound:
            command += ["--ro-bind", str(path), str(path)]
        venv_args, venv_real, venv_bin = venv_mount(repo, folder, system) if repo is not None else ([], None, None)
        if venv_bin is not None:
            env["PATH"] = f"{venv_bin}{os.pathsep}{env['PATH']}"
            command += _merge_mounts([*bound, folder, venv_real], venv_args, interpreter(system, protected), node(system, selected, protected))
            command += ["--dev", "/dev", "--proc", "/proc", "--bind", str(folder), str(folder),
                        "--ro-bind", str(venv_real), str(venv_real), "--chdir", str(folder), "--"]
        else:
            command += interpreter(system, protected) + node(system, selected, protected)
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


def interpreter(system, protected=None):
    """Arguments that bring the Python running this kernel into the box when it lives outside the system trees,
    so a finding command that calls sys.executable by its path finds it: its real prefix, and its path as a link."""
    return bring(sys.executable, system, sys.base_prefix, os.path.dirname(os.__file__), protected)


def node(system, executable=None, protected=None):
    """Arguments that bring the project's or host's node into the box, as interpreter() does Python: node,
    npm and npx are often links into a tree outside the system trees, which would be missing there."""
    return bring(executable or shutil.which("node"), system, protected=protected)


def _held(one, trees):
    for tree in map(Path, trees):
        if one.is_relative_to(tree): return True
        with contextlib.suppress(OSError):
            if one.is_relative_to(tree.resolve()): return True
    return False
def _trees(real, prefix, lib, protected):
    """What the box shows of an executable's runtime: its prefix (else its folder's parent when it stands in a bin
    folder), but only the executable and its library folder when that holds a home or other shared folder (bug 282)."""
    prefix = Path(os.path.realpath(prefix)) if prefix else (real.parent.parent if real.parent.name == "bin" else real.parent)
    lib = Path(os.path.realpath(lib or prefix / "lib" / "node_modules"))
    if not real.is_relative_to(prefix) or prefix == Path(prefix.anchor): prefix = real.parent
    if not _shared(prefix, protected): return [prefix]
    return [real, lib] if lib.is_dir() and not _shared(lib, protected) else [real]
def bring(executable, system, prefix=None, lib=None, protected=None):
    """Arguments that bind what _trees() names of an executable's runtime, and its path as a link, when it lives
    outside the system trees; nothing when it is unnamed or held."""
    if not executable: return []
    path, real = Path(executable), Path(os.path.realpath(executable))
    if not real.exists() or _held(real, system): return []
    trees, args = _trees(real, prefix, lib, _protected() if protected is None else protected), []
    for tree in trees:
        if not _held(tree, system): args += ["--ro-bind", str(tree), str(tree)]
    links = {path: real}
    if trees[0] == real and lib is None:  # npm and npx stand beside node as links into its library folder
        links.update((real.parent / name, Path(os.path.realpath(real.parent / name))) for name in runtime.NODE_TOOLS[1:])
    for link, target in links.items():
        if link != target and _held(target, trees) and not _held(link, (*system, *trees)): args += ["--symlink", str(target), str(link)]
    return args
def _walk_links(path):
    """Resolve an absolute path left-to-right like POSIX lookup; return (real, [(link, target), ...])."""
    cur, parts, links, seen, hops = Path("/"), list(Path(os.path.abspath(path)).parts[1:]), [], set(), 0
    while parts:
        part = parts.pop(0)
        if not part or part == ".": continue
        if part == "..": cur = cur.parent; continue
        cand = cur / part
        try: st = os.lstat(cand)
        except OSError: return None, []
        if stat.S_ISLNK(st.st_mode):
            if (hops := hops + 1) > 40: return None, []
            try: target = os.readlink(cand)
            except OSError: return None, []
            if cand not in seen: seen.add(cand); links.append((cand, target))
            if os.path.isabs(target): cur = Path("/")
            parts = [p for p in target.split("/") if p] + parts
        else: cur = cand
    return cur, links
def _pyvenv(cfg):
    """pyvenv.cfg's keys and values, or {} when it cannot be read."""
    keys = {}
    with contextlib.suppress(OSError):
        for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
            key, sep, val = line.partition("=")
            if sep: keys.setdefault(key.strip(), val.strip())
    return keys
def _runnable(path): return path is not None and path.is_file() and os.access(path, os.X_OK)
def _final_link(path):
    """The path CPython's getpath calls an executable's real path: links of the last part followed, folder links kept."""
    path = Path(os.path.abspath(path))
    for _ in range(40):
        try: target = os.readlink(path)
        except OSError: return path
        path = Path(os.path.normpath(path.parent / target))
    return None
def _venv_info(repo):
    """(venv, venv_real, [(real, links)], starts, versions) for repo's usable .venv with pyvenv.cfg, else None: the
    executables its python and python3 reach, and the folders CPython starts its prefix search in: the home key,
    taken as written (getpath walks it up by name, not by its real path), else each executable's own folder."""
    if repo is None: return None
    venv = Path(os.path.abspath(repo)) / ".venv"
    try:
        cfg = venv / "pyvenv.cfg"
        if not (venv.is_dir() and stat.S_ISREG(os.lstat(cfg).st_mode) and (venv / "bin").is_dir()): return None
        venv_real = venv.resolve(strict=True)
    except OSError: return None
    keys, found, starts = _pyvenv(cfg), [], []
    for name in ("python", "python3"):
        if not os.path.lexists(exe := venv / "bin" / name): continue
        real, links = _walk_links(exe)
        if _runnable(real): found.append((exe, real, links))
    if not found: return None
    versions = [f"{m[1]}.{m[2]}" for m in (re.match(r"(\d+)\.(\d+)", keys.get(k, "")) for k in ("version", "version_info")) if m]
    versions += [m[1] for _, real, _ in found if (m := re.fullmatch(r"python(\d+\.\d+)", real.name))]
    versions = list(dict.fromkeys(versions))
    if (home := Path(keys.get("home", ""))).is_absolute(): starts.append(Path(os.path.normpath(home)))
    else:
        for exe, _, _ in found:
            last = _final_link(exe)
            if last is not None and (r := _walk_links(last)[0]) is not None and not r.is_relative_to(venv_real): starts.append(last.parent)
    return venv, venv_real, [(real, links) for _, real, links in found], list(dict.fromkeys(starts)), versions
def _protected(*folders):
    paths, homes = [Path(folder).resolve() for folder in folders], []
    if candidate := os.environ.get("HOME"):
        with contextlib.suppress(OSError): homes.append(Path(candidate).resolve())
    with contextlib.suppress(OSError, RuntimeError): homes.append(Path.home().resolve())
    for home in homes:
        paths.extend((home, home / ".local", home / ".local" / "share", home / ".local" / "bin", home / "bin"))
    for tmp in (tempfile.gettempdir, lambda: "/tmp"):
        with contextlib.suppress(OSError): paths.append(Path(tmp()).resolve())
    return tuple(dict.fromkeys(paths))
def _shared(tree, protected): return tree == Path(tree.anchor) or any(p.is_relative_to(tree) for p in protected)
def runtime_tree(start, versions, protected):
    """The Python runtime tree a prefix search from folder start loads, found as CPython finds its prefix (the
    nearest of start and its parents by name holding lib/pythonX.Y/os.py): that prefix, else its library folder alone when
    the prefix is the root or holds a shared folder, else None (a built-in prefix, or nothing safe to add)."""
    if start is None: return None
    with contextlib.suppress(OSError):
        for prefix in (start, *start.parents):
            for lib in ("lib", "lib64"):
                stdlibs = [prefix / lib / f"python{v}" for v in versions] or sorted((prefix / lib).glob("python3*"))
                if found := next((d for d in stdlibs if (d / "os.py").is_file() or (d / "os.pyc").is_file()), None):
                    for tree in (prefix.resolve(), found.resolve()):
                        if tree.is_relative_to(prefix.resolve()) and not _shared(tree, protected): return tree
                    return None
    return None
def venv_mount(repo, folder, system):
    """Return (runtime_args, venv_real, venv_bin) for repo's .venv on Linux, or ([], None, None): the executables
    the venv runs and the runtime tree CPython finds from its home, never a folder that holds a home or other shared folder."""
    if (info := _venv_info(repo)) is None: return [], None, None
    venv, venv_real, found, starts, versions = info
    protected = _protected(folder, repo)
    if venv_real == Path(venv_real.anchor) or any(p.is_relative_to(venv_real) for p in protected): return [], None, None
    held, args = [*system, venv_real, folder], []
    for start in starts:
        if (tree := runtime_tree(start, versions, protected)) is not None and not _held(tree, held):
            args += ["--ro-bind", str(tree), str(tree)]; held.append(tree)
    for real, links in found:
        if not _held(real, held):
            args += ["--ro-bind", str(real), str(real)]; held.append(real)
        for link, target in links: args += ["--symlink", target, str(link)]
    return args, venv_real, str(venv / "bin")
def _merge_mounts(bound, *arg_lists):
    """Combine --ro-bind and --symlink arg lists: dedupe binds, skip symlinks inside any bound tree or duplicated."""
    binds, links, trees, seen_binds, seen_links = [], [], list(bound), set(), set()
    for items in arg_lists:
        i = 0
        while i < len(items):
            if items[i] == "--ro-bind" and i + 2 < len(items):
                pair = (items[i + 1], items[i + 2])
                if pair not in seen_binds: seen_binds.add(pair); binds += ["--ro-bind", *pair]; trees.append(Path(pair[1]))
                i += 3
            elif items[i] == "--symlink" and i + 2 < len(items): links.append((items[i + 1], items[i + 2])); i += 3
            else: binds.append(items[i]); i += 1
    for target, dst in links:
        path = Path(dst)
        if not any(path.is_relative_to(s) or s.is_relative_to(path) for s in seen_links) and not _held(path, trees):
            seen_links.add(path); binds += ["--symlink", target, dst]
    return binds


TAIL = 256 * 1024  # trailing bytes of one finding replay inspected for sandbox/network fetch failures
COMMAND_UNSTARTED = "a replayed command exited "  # in-box command failure (126/127, offline fetch or missing module), not a dead sandbox
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
MAKE_ERROR = re.compile(r"^make(?:\[\d+\])?: \*\*\* .* Error \d+$")
PY_EXIT = re.compile(r" returned non-zero exit status \d+\.$")
NODE_VERSION = re.compile(r"^Node\.js v\d+\.\d+\.\d+")
NODE_CP_FRAME = re.compile(r"^    at .*\b(?:node:)?child_process(?:\.js)?:\d+")
NODE_CARET = re.compile(r"^\s*\^+$")
NODE_LOC = re.compile(r"^\S.*:\d+$")
NPM_WORD = re.compile(r"\b(?:npm|npx)\b")
NPM_LINE = re.compile(r"^npm (?:error|ERR!|warn|WARN|notice|info|http|timing|verbose|verb|silly)(?: |$)")
NPM_CODE = re.compile(r"^npm (?:error|ERR!) code ")
NPM_LOG_END = re.compile(r"^npm (?:error|ERR!) A complete log of this run can be found in: ")
NET_CODES = (
    "EAI_AGAIN|EAI_FAIL|EAI_NODATA|EAI_NONAME|ENOTFOUND|ENETUNREACH|EHOSTUNREACH|ENETDOWN|"
    "ETIMEDOUT|ERR_SOCKET_TIMEOUT|ECONNRESET|ECONNREFUSED|ECONNABORTED|ENOTCACHED"
)
NPM_NET = re.compile(
    rf"^npm (?:error|ERR!) (?:network |FetchError: )?(?:"
    rf"(?:(?:code|errno|getaddrinfo) )?({NET_CODES})\b"
    rf"|request to https?://\S+ failed(?:, reason: (getaddrinfo|connect|socket hang up|"
    rf"read ECONNRESET|Client network socket|network timeout)\b|: (cache mode is 'only-if-cached'))"
    rf"|fatal: unable to access 'https?://\S+': (Could not resolve host|Failed to connect|"
    rf"Couldn't connect|Temporary failure in name resolution|Network is unreachable)\b"
    rf")"
)


PY_CMD = re.compile(r"\b(?:python\d*(?:\.\d+)*|pytest|py\.test|unittest)\b")
# A missing module, or a missing submodule of a plain module ("'os' is not a package", "__path__ attribute not found").
NO_MOD = (r"(?:ModuleNotFoundError|ImportError): (?:No module named (?:'([^']+)'(?:; '[^']+' is not a package)?|\"([^\"]+)\"|"
          r"([^\s;]+))|__path__ attribute not found on '[^']+' while trying to find '([^']+)')")
MOD_EXC = re.compile(rf"^(?:E[ \t]+)?{NO_MOD}$")
MOD_RUNPY = re.compile(
    r"^(?:.*/)?python(?:\d+(?:\.\d+)*)?: (?:No module named ([^\s;'\"]+)"
    rf"|Error while finding module specification for '[^']+' \({NO_MOD}\))$"
)
MOD_PYTEST_LINE = re.compile(rf"^(?:.+:\d+:|(?:FAILED|ERROR) \S+ -) {NO_MOD}$")
UNITTEST_FAILED, UNITTEST_RAN = re.compile(r"^FAILED \(.*\)$"), re.compile(r"^Ran \d+ tests? in [0-9.]+s$")
UNITTEST_RULE, UNITTEST_BANNER = re.compile(r"^-{50,}$"), re.compile(r"^={50,}$")
PYTEST_START, PYTEST_HAS_FAIL = re.compile(r"^=+ test session starts =+$"), re.compile(r"\b\d+ (?:failed|errors?)\b")
PYTEST_END = re.compile(r"^=*\s*(?:\d+ (?:failed|passed|skipped|xfailed|xpassed|warnings?|errors?|deselected)(?:, )?)+ in [0-9.]+s.*=*$")
PYTEST_SECTION, PYTEST_SUB = re.compile(r"^=+ (?:ERRORS|FAILURES) =+$"), re.compile(r"^_+ .+ _+$")
PYTEST_STOP = re.compile(r"^(?:=+ (?:warnings summary|short test summary info) =+|!+ Interrupted:)")
PYTEST_CAPTURED = re.compile(r"^-+ Captured (?:stdout|stderr|log)\b")
DOCTEST_END, DOCTEST_HEAD = re.compile(r"^\*\*\*Test Failed\*\*\* (\d{1,9}) failures?\.$"), re.compile(r'^File ".*", line \d+, in (.+)$')
DOCTEST_TB = re.compile(r"^Traceback \((?:most recent call last|innermost last)\):\s*$")
NAME_ERROR = re.compile(r"^NameError: name '(\w+)' is not defined(?:\. Did you mean: .*)?$")


def unstarted(code, log, since):
    """Why a non-zero finding replay could not run for a host or box reason (shell exit 126/127, a trailing npm
    package-fetch failure without network or cache, or a trailing Python missing-module failure),
    or '' when its exit counts as the command's own result."""
    if code is None or code <= 0:
        return ""
    if code in (126, 127):
        return f"{COMMAND_UNSTARTED}{code}, which the shell gives a command it could not start"
    end = log.seek(0, os.SEEK_END)
    if end <= since:
        return ""
    start = max(since, end - TAIL)
    log.seek(start)
    raw = b""
    while len(raw) < end - start and (chunk := log.read(end - start - len(raw))):
        raw += chunk
    log.seek(0, os.SEEK_END)
    if start > since:
        raw = raw.split(b"\n", 1)[1] if b"\n" in raw else b""
    text = raw.decode("utf-8", "replace")
    if detail := npm_fetch_failure(text):
        return f"{COMMAND_UNSTARTED}{code} because a package fetch could not reach the network ({detail})"
    if mods := missing_modules(text):
        return f"{COMMAND_UNSTARTED}{code} because module {mods[0]!r} could not be found"
    return ""



def box_lacks(stopped):
    """The note for a finding whose replay stopped only on a Python module the box lacks (bug 247), else ''."""
    found = re.search(r" because module '([^']+)' could not be found$", stopped)
    return f"not replayed: {found[1]} missing in the box; cure: a .venv in the checkout that holds it" if found else ""

def _mod_from(line, *patterns):
    for pat in patterns:
        if found := pat.match(line):
            name = next(g for g in found.groups() if g)
            if name and all(part.isidentifier() for part in name.split(".")): return name
    return ""
def _unittest_missing(lines):
    idx = len(lines) - 2
    while idx >= 0 and not lines[idx]: idx -= 1
    if idx < 1 or not UNITTEST_RAN.match(lines[idx]) or not UNITTEST_RULE.match(lines[idx - 1]): return []
    rule_idx, banners, scan = idx - 1, [], idx - 2
    while scan >= 0 and not UNITTEST_RAN.match(lines[scan]):
        if UNITTEST_BANNER.match(lines[scan]) and scan + 1 < rule_idx and lines[scan + 1].startswith(("ERROR: ", "FAIL: ")):
            banners.append(scan)
        scan -= 1
    if not banners: return []
    mods = []
    for pos, b in enumerate(banners := list(reversed(banners))):
        stop = banners[pos + 1] if pos + 1 < len(banners) else rule_idx
        if (sep := next((j for j in range(b + 2, stop) if UNITTEST_RULE.match(lines[j])), None)) is None: return []
        body = lines[sep + 1:stop]
        cut = next((j for j, ln in enumerate(body) if ln in ("Stdout:", "Stderr:")), len(body))
        if (doc := next((j for j, ln in enumerate(body[:cut]) if ln.startswith("AssertionError: Failed doctest test for ")), None)) is not None:
            if not (found := _doctest_missing(body[doc + 1:cut])): return []
            mods += found
        elif not (mod := _mod_from(next((ln for ln in reversed(body[:cut]) if ln), ""), MOD_EXC)): return []
        else: mods.append(mod)
    return list(dict.fromkeys(mods))
def _pytest_block_mod(block):
    body = block[:next((j for j, ln in enumerate(block) if PYTEST_CAPTURED.match(ln)), len(block))]
    end = next((i for i in range(len(body) - 1, -1, -1) if re.match(r"^E[ \t]+", body[i])), -1)
    if end >= 0:
        while end > 0 and re.match(r"^E[ \t]+", body[end - 1]): end -= 1
        return _mod_from(body[end], MOD_EXC)
    return _mod_from(next((ln for ln in reversed(body) if ln), ""), MOD_EXC, MOD_PYTEST_LINE)
def _pytest_missing(lines):
    start = 0
    for i in range(len(lines) - 2, -1, -1):
        if PYTEST_START.match(lines[i]): start = i; break
        if PYTEST_END.match(lines[i]): start = i + 1; break
    chunk = lines[start:-1]
    if (sec := next((i for i, ln in enumerate(chunk) if PYTEST_SECTION.match(ln)), None)) is not None:
        end = next((i for i in range(sec + 1, len(chunk)) if PYTEST_STOP.match(chunk[i])), len(chunk))
        region = chunk[sec + 1:end]
        if subs := [i for i, ln in enumerate(region) if PYTEST_SUB.match(ln)]:
            mods = [_pytest_block_mod([ln for ln in region[s + 1:(subs[pos + 1] if pos + 1 < len(subs) else len(region))]
                                       if not PYTEST_SECTION.match(ln)]) for pos, s in enumerate(subs)]
            return list(dict.fromkeys(mods)) if all(mods) else []
        rows = [ln for ln in region if ln and not PYTEST_SECTION.match(ln)]
        mods = [_mod_from(ln, MOD_PYTEST_LINE) for ln in rows]
        return list(dict.fromkeys(mods)) if rows and all(mods) else []
    if (summary := next((i for i, ln in enumerate(chunk) if re.match(r"^=+ short test summary info =+$", ln)), None)) is not None:
        end = next((i for i in range(summary + 1, len(chunk)) if PYTEST_STOP.match(chunk[i])), len(chunk))
        rows = [ln for ln in chunk[summary + 1:end] if ln.startswith(("FAILED ", "ERROR "))]
        mods = [_mod_from(ln, MOD_PYTEST_LINE) for ln in rows]
        return list(dict.fromkeys(mods)) if rows and all(mods) else []
    return []
def _imported_names(source):
    """Names the import statements in a doctest example's source bind."""
    with contextlib.suppress(SyntaxError, ValueError, RecursionError, MemoryError):
        return {alias.asname or (alias.name.split(".")[0] if isinstance(node, ast.Import) else alias.name)
                for node in ast.walk(ast.parse("\n".join(source))) if isinstance(node, (ast.Import, ast.ImportFrom))
                for alias in node.names}
    return set()
def _indented(lines, j):
    """The block of four-space indented lines from j (doctest leaves blank lines in it unindented), and the next index."""
    start = j
    while j < len(lines) and (lines[j].startswith("    ") or not lines[j]): j += 1
    while j > start and not lines[j - 1]: j -= 1
    return [line[4:] for line in lines[start:j]], j
def _doctest_missing(lines, count=None):
    """Module name(s) when each doctest failure report in lines raised a missing module, or a NameError for a name a
    failed import before it in the same test would have bound (and there are count reports when given), else []."""
    mods, bound, reports = [], {}, 0
    for i, line in enumerate(lines):
        if not ((head := DOCTEST_HEAD.match(line)) and lines[i + 1:i + 2] == ["Failed example:"]): continue
        source, j = _indented(lines, i + 2)
        reports, part = reports + 1, lines[j:j + 1]
        if part == ["Expected:"]:  # an expected-exception check: the exception it got is in the Got: block
            want, j = _indented(lines, j + 1)
            if not (want and DOCTEST_TB.match(want[0])) or lines[j:j + 1] != ["Got:"]: return []
        elif part != ["Exception raised:"]: return []
        if (exc := _last_tb_exc(body := _indented(lines, j + 1)[0])) < 0: return []
        names = bound.setdefault(head[1], set())
        if mod := _mod_from(body[exc], MOD_EXC): mods.append(mod); names |= _imported_names(source)
        elif not ((unbound := NAME_ERROR.match(body[exc])) and unbound[1] in names): return []
    return list(dict.fromkeys(mods)) if mods and count in (None, reports) else []
def _last_tb_exc(lines):
    """Index of the exception line ending the last Python traceback in lines, or -1."""
    for tb in range(len(lines) - 1, -1, -1):
        if lines[tb] == "Traceback (most recent call last):":
            j = tb + 1
            while j < len(lines) and lines[j].startswith((" ", "\t")): j += 1
            return j if j < len(lines) and lines[j] else -1
    return -1
def missing_modules(text):
    """Module name(s) from a trailing Python/unittest/pytest ModuleNotFoundError or No module named failure."""
    lines = [ANSI.sub("", line.rstrip("\r").rsplit("\r", 1)[-1]).rstrip()
             for line in text.replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]: lines.pop()
    while lines and MAKE_ERROR.match(lines[-1]): lines.pop()
    while lines and not lines[-1]: lines.pop()
    if (lines and lines[-1].startswith("subprocess.CalledProcessError: Command ")
            and PY_EXIT.search(lines[-1]) and PY_CMD.search(lines[-1])):
        index = len(lines) - 2
        while index >= 0 and lines[index].startswith((" ", "\t")): index -= 1
        if index >= 0 and lines[index] == "Traceback (most recent call last):": del lines[index:]
    while lines and not lines[-1]: lines.pop()
    if not lines: return []
    # A trailing missing-module line after a traceback ending on another exception is that exception's message text.
    if MOD_EXC.match(lines[-1]) and 0 <= _last_tb_exc(lines) != len(lines) - 1: return []
    if mod := _mod_from(lines[-1], MOD_EXC, MOD_RUNPY, MOD_PYTEST_LINE): return [mod]
    # Pick the latest failure marker (stdout may flush after stderr's traceback/summary when sharing a log file).
    u_idx = next((i for i in range(len(lines) - 1, -1, -1) if UNITTEST_FAILED.match(lines[i])), -1)
    p_idx = next((i for i in range(len(lines) - 1, -1, -1)
                  if PYTEST_END.match(lines[i]) and PYTEST_HAS_FAIL.search(lines[i])), -1)
    t_idx = _last_tb_exc(lines)
    r_idx = next((i for i in range(len(lines) - 1, -1, -1) if _mod_from(lines[i], MOD_RUNPY)), -1)
    d_idx = next((i for i in range(len(lines) - 1, -1, -1) if DOCTEST_END.match(lines[i])), -1)
    best = max(u_idx, p_idx, t_idx, r_idx, d_idx)
    if best < 0 or any(re.match(r"^(?:[A-Z]\w*Error|Error):", ln) for ln in lines[best + 1:]): return []
    if best == u_idx: return _unittest_missing(lines[:u_idx + 1])
    if best == p_idx: return _pytest_missing(lines[:p_idx + 1])
    if best == r_idx: return [_mod_from(lines[r_idx], MOD_RUNPY)]
    if best == d_idx:
        start = next((i + 1 for i in range(d_idx - 1, -1, -1) if DOCTEST_END.match(lines[i])), 0)
        return _doctest_missing(lines[start:d_idx], int(DOCTEST_END.match(lines[d_idx])[1]))
    return [mod] if (mod := _mod_from(lines[t_idx], MOD_EXC)) else []


def _unwrap_node_npm(lines):
    """Return the npm output lines behind a trailing Node child_process failure for npm/npx, or None."""
    end = len(lines)
    while end and not lines[end - 1]:
        end -= 1
    if end and NODE_VERSION.match(lines[end - 1]):
        end -= 1
        while end and not lines[end - 1]:
            end -= 1
    captured_stderr = False
    if end and lines[end - 1] == "}":
        prop = end - 2
        while prop >= 0 and lines[prop].startswith("  ") and not lines[prop].startswith("    at "):
            if lines[prop].startswith("  stderr:") and lines[prop].strip().rstrip(",") != "stderr: null":
                captured_stderr = True
            prop -= 1
        if prop < 0 or not (lines[prop].startswith("    at ") and lines[prop].endswith(" {")):
            return None
        end = prop + 1
    frame = end
    has_cp = False
    while frame > 0 and lines[frame - 1].startswith("    at "):
        frame -= 1
        has_cp = has_cp or bool(NODE_CP_FRAME.match(lines[frame]))
    if frame == end or not has_cp:
        return None
    header = frame - 1
    while header >= 0 and not lines[header]:
        header -= 1
    if header < 0:
        return None
    if not lines[header].startswith("Error: Command failed: "):
        if not NPM_LINE.match(lines[header]):
            return None
        header -= 1
        while header >= 0 and not lines[header].startswith("Error: Command failed: "):
            if (lines[header].startswith(("    at ", "Error: ", "Node.js v"))
                    or lines[header] == "}" or NODE_CARET.match(lines[header])):
                return None
            header -= 1
    if header < 0 or not NPM_WORD.search(lines[header]):
        return None
    embedded = lines[header + 1:frame]
    if any(embedded):
        return embedded
    if captured_stderr:
        return None
    top = header - 1
    while top >= 0 and not lines[top]:
        top -= 1
    if top >= 2 and NODE_CARET.match(lines[top]) and NODE_LOC.match(lines[top - 2]):
        top -= 3
    return lines[:top + 1]


def npm_fetch_failure(text):
    """The network or offline-cache error tag from a trailing npm failure block, or ''."""
    lines = [ANSI.sub("", line.rstrip("\r").rsplit("\r", 1)[-1]).rstrip()
             for line in text.replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    while lines and MAKE_ERROR.match(lines[-1]):
        lines.pop()
    while lines and not lines[-1]:
        lines.pop()
    if (lines and lines[-1].startswith("subprocess.CalledProcessError: Command ")
            and PY_EXIT.search(lines[-1]) and NPM_WORD.search(lines[-1])):
        index = len(lines) - 2
        while index >= 0 and lines[index].startswith((" ", "\t")):
            index -= 1
        if index >= 0 and lines[index] == "Traceback (most recent call last):":
            del lines[index:]
    if (unwrapped := _unwrap_node_npm(lines)) is not None:
        lines = unwrapped
    while lines and not lines[-1]:
        lines.pop()
    block, seen_err = [], False
    for line in reversed(lines):
        if not NPM_LINE.match(line):
            break
        if seen_err and NPM_LOG_END.match(line):
            break
        block.append(line)
        seen_err = seen_err or line.startswith(("npm error", "npm ERR!"))
        if NPM_CODE.match(line):
            break
    for line in reversed(block):
        if found := NPM_NET.match(line):
            return next(group for group in found.groups() if group)
    return ""


def starts(scratch):
    """Whether a finding replay's sandbox starts now, tried in a folder of its own under scratch, then removed."""
    try:
        with tempfile.TemporaryDirectory(prefix=".probe-", dir=scratch) as folder:
            (Path(folder) / ".git").mkdir()  # where prepare() puts a replay's private home
            prepare(Path(folder))
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def macos(folder, extra=()):
    command = ["/usr/bin/sandbox-exec", "-D", f"copy={folder}"]
    reads = ['(subpath (param "copy"))']
    # System executables and their libraries are readable, but no host home or temporary folder is.
    for index, name in enumerate(("/System/Library", "/System/iOSSupport", "/System/Volumes/Preboot/Cryptexes/OS",
                                  "/bin", "/sbin", "/usr/bin", "/usr/sbin", "/usr/lib", "/usr/libexec", "/usr/share",
                                  "/usr/local/bin", "/usr/local/lib", "/usr/local/Cellar", "/opt/homebrew/bin",
                                  "/opt/homebrew/lib", "/opt/homebrew/Cellar", "/opt/homebrew/share",
                                  "/Library/Frameworks", "/Library/Developer",
                                  "/opt/homebrew/etc/openssl@3/openssl.cnf", "/opt/homebrew/etc/openssl@4/openssl.cnf", *extra)):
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
