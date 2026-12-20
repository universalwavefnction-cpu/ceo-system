"""Project Node runtime selection and mismatch refusal across worker, review, replay, door and night."""
import contextlib, hashlib, json, os, posixpath, re, stat, subprocess, threading, time
from pathlib import Path
PIN_FILES, NODE_TOOLS = (".node-version", ".nvmrc"), ("node", "npm", "npx", "corepack")
PIN_MAX, PKG_MAX, PROBE_TIMEOUT = 65536, 4 * 1024 * 1024, 5
_NUM, _PRE = r"(?:0|[1-9][0-9]{0,8})", r"[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*"
PIN_RE = re.compile(rf"^v?({_NUM})(?:\.({_NUM})(?:\.({_NUM})(?:-({_PRE}))?)?)?$")
VER_RE = re.compile(rf"^v({_NUM})\.({_NUM})\.({_NUM})(?:-({_PRE}))?$")
def _fail(strict, message):
    if strict: raise ValueError(message)
def parse_pin(text):
    """Parse an exact or major/major.minor numeric Node version pin as (parts, prerelease, label), or None."""
    if not (found := PIN_RE.fullmatch(text.strip())): return None
    parts = tuple(int(g) for g in found.groups()[:3] if g is not None)
    return parts, found[4], "v" + ".".join(map(str, parts)) + (f"-{found[4]}" if found[4] else "")
def parse_version(text):
    """Parse `node --version` stdout as ((major, minor, patch), prerelease, label), or None."""
    found = VER_RE.fullmatch(text.strip())
    return ((int(found[1]), int(found[2]), int(found[3])), found[4], found[0]) if found else None
def matches(version, pin):
    """Whether parsed `node --version` satisfies parsed pin; prefix pins accept only stable releases."""
    (vp, vpre, _), (pp, ppre, _) = version, pin
    return (vp == pp and vpre == ppre) if len(pp) == 3 else (vp[:len(pp)] == pp and vpre is None)
def _combine(current, candidate):
    if current is None: return candidate
    (sa, (ap, apre, al)), (sb, (bp, bpre, bl)) = current, candidate
    n = min(len(ap), len(bp))
    if (ap[:n] != bp[:n] or (len(ap) == len(bp) == 3 and apre != bpre)
            or (len(ap) < 3 and bpre is not None) or (len(bp) < 3 and apre is not None)):
        raise ValueError(f"conflicting Node pins: {sa} pins {al} and {sb} pins {bl}")
    return current if (len(ap), apre is not None) >= (len(bp), bpre is not None) else candidate
def _read_dir_file(tree, name, max_bytes, strict):
    root, open_path = os.path.realpath(tree), tree / name
    try: lst = os.lstat(open_path)
    except FileNotFoundError: return None
    except OSError as err: return _fail(strict, f"cannot read Node pin from {name}: {err}")
    if stat.S_ISLNK(lst.st_mode):
        try: open_path = os.path.realpath(open_path, strict=True)
        except FileNotFoundError: return _fail(strict, f"cannot read Node pin from {name}: dangling symlink")
        except OSError as err: return _fail(strict, f"cannot read Node pin from {name}: {err}")
        if not Path(open_path).is_relative_to(root): return _fail(strict, f"Node pin file {name} points outside the checkout")
    try: fd = os.open(open_path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))
    except OSError as err: return _fail(strict, f"cannot read Node pin from {name}: {err}")
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode): return _fail(strict, f"Node pin file {name} is not a regular file")
        chunks, total = [], 0
        while chunk := os.read(fd, min(65536, max_bytes - total + 1)):
            if (total := total + len(chunk)) > max_bytes: return _fail(strict, f"Node pin file {name} is larger than {max_bytes} bytes")
            chunks.append(chunk)
        return b"".join(chunks)
    except OSError as err: return _fail(strict, f"cannot read Node pin from {name}: {err}")
    finally: os.close(fd)
def _git_bytes(repo, *args, label):
    try: done = subprocess.run(["git", *args], cwd=repo, capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as err: raise ValueError(f"cannot read Node pin from {label}: {err}") from None
    if done.returncode: raise ValueError(f"cannot read Node pin from {label}: git {args[0]} failed")
    return done.stdout
def _ls_tree(repo, commit, *paths, label):
    return {os.fsdecode(rel): (fields[0], fields[2])
            for row in _git_bytes(repo, "ls-tree", "-z", commit, "--", *paths, label=label).split(b"\0")
            for header, _, rel in (row.partition(b"\t"),)
            if len(fields := header.decode("ascii", "replace").split()) >= 3}
def _resolve_commit_entry(repo, commit, name, entry, strict):
    current, seen = name, set()
    for _ in range(8):
        if current in seen: return _fail(strict, f"cannot read Node pin from {name}: symlink loop")
        seen.add(current)
        if entry[0] != "120000": return entry
        try: link = _git_bytes(repo, "cat-file", "blob", entry[1], label=name).decode("utf-8")
        except UnicodeDecodeError: return _fail(strict, f"cannot read Node pin from {name}: invalid symlink target")
        if not link or link.startswith("/") or "\x00" in link: return _fail(strict, f"Node pin file {name} points outside the checkout")
        parent = posixpath.dirname(current)
        current = posixpath.normpath(posixpath.join(parent, link) if parent else link)
        if current in ("", ".", "..") or current.startswith("../"): return _fail(strict, f"Node pin file {name} points outside the checkout")
        if (entry := _ls_tree(repo, commit, current, label=name).get(current)) is None:
            return _fail(strict, f"cannot read Node pin from {name}: dangling symlink")
    return _fail(strict, f"cannot read Node pin from {name}: too many symlinks")
def _read_commit_files(repo, commit):
    if not commit: return {}
    specs = [*((name, PIN_MAX, True) for name in PIN_FILES), ("package.json", PKG_MAX, False)]
    top, out = _ls_tree(repo, commit, *(name for name, _, _ in specs), label=commit), {}
    for name, max_bytes, strict in specs:
        if name not in top or (entry := _resolve_commit_entry(repo, commit, name, top[name], strict)) is None: continue
        mode, oid = entry
        if mode not in ("100644", "100755"): _fail(strict, f"Node pin file {name} is not a regular file"); continue
        size = _git_bytes(repo, "cat-file", "-s", oid, label=name).strip()
        if not size.isdigit() or int(size) > max_bytes: _fail(strict, f"Node pin file {name} is larger than {max_bytes} bytes"); continue
        out[name] = _git_bytes(repo, "cat-file", "blob", oid, label=name)
    return out
def _parse_pin_file(name, raw):
    try: text = raw.decode("utf-8").lstrip("\ufeff")
    except UnicodeDecodeError: raise ValueError(f"cannot read Node pin from {name}: invalid UTF-8") from None
    lines = [clean for line in text.splitlines() if (s := line.strip()) and not s.startswith("#")
             and (clean := re.split(r"\s+#", s, 1)[0].strip())]
    if not lines: return None
    if len(lines) > 1: raise ValueError(f"unsupported Node pin in {name}: multiple lines")
    if (parsed := parse_pin(lines[0])) is None: raise ValueError(f"unsupported Node pin {lines[0]!r} in {name}")
    return parsed
def _parse_package_json(raw):
    try: data = json.loads(raw.decode("utf-8"), parse_constant=lambda t: (_ for _ in ()).throw(ValueError(t)))
    except (UnicodeDecodeError, ValueError, RecursionError): return None
    engines = data.get("engines") if isinstance(data, dict) else None
    if not isinstance(spec := engines.get("node") if isinstance(engines, dict) else None, str): return None
    spec = spec.strip()
    return parse_pin(spec[1:].strip() if spec.startswith("=") and not spec.startswith("==") else spec)
def read_pin(repo, target, conf=None):
    """Return (explicit_bin, (source, pin) | None) from ceo.toml and .node-version/.nvmrc/package.json."""
    explicit = None
    if conf and "node" in conf:
        if not isinstance(raw := conf["node"], str):
            raise ValueError("node in ceo.toml must be a version string or an absolute executable path")
        if not (raw := raw.strip()): raise ValueError("node in ceo.toml must not be empty")
        if "/" in raw or raw.startswith("~"):
            if not os.path.isabs(explicit := os.path.expanduser(raw)):
                raise ValueError(f"node path in ceo.toml must be an absolute path: {raw}")
        else:
            if (parsed := parse_pin(raw)) is None: raise ValueError(f"unsupported Node pin {raw!r} in ceo.toml")
            return None, ("ceo.toml", parsed)
    files = ({n: d for n, m, s in (*((f, PIN_MAX, True) for f in PIN_FILES), ("package.json", PKG_MAX, False))
              if (d := _read_dir_file(target, n, m, s)) is not None} if isinstance(target, Path)
             else _read_commit_files(repo, target))
    chosen = None
    for name in PIN_FILES:
        if name in files and (parsed := _parse_pin_file(name, files[name])) is not None: chosen = _combine(chosen, (name, parsed))
    if "package.json" in files and (parsed := _parse_package_json(files["package.json"])) is not None:
        chosen = _combine(chosen, ("package.json", parsed))
    return explicit, chosen
def _probe(candidate, env, cwd):
    try: done = subprocess.run([candidate, "--version"], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, errors="replace", timeout=PROBE_TIMEOUT)
    except subprocess.TimeoutExpired: return None, "timed out"
    except OSError as err: return None, err.strerror or str(err)
    if done.returncode != 0: return None, f"exited {done.returncode}"
    return (parsed, parsed[2]) if (parsed := parse_version(done.stdout)) else (
        None, f"printed {(' '.join(done.stdout.split())[:80] or 'empty output')!r}")
def _is_exec_file(path):
    with contextlib.suppress(OSError): return os.path.isfile(path) and os.access(path, os.X_OK)
    return False
def select_node(target, conf=None, env=None, repo=None):
    """Return path to the project's matching `node` executable, None when unpinned, or raise ValueError."""
    base_env = os.environ if env is None else env
    explicit, pin_info = read_pin(target if repo is None else repo, target, conf)
    if explicit is None and pin_info is None: return None
    cwd = target if isinstance(target, Path) and target.is_dir() else (repo if isinstance(repo, Path) and repo.is_dir() else None)
    if explicit is not None:
        if not _is_exec_file(explicit): raise ValueError(f"configured node in ceo.toml is not an executable file: {explicit}")
        ver, detail = _probe(explicit, base_env, cwd)
        if ver is None: raise ValueError(f"configured node {explicit} did not report a version ({detail})")
        if pin_info is not None and not matches(ver, pin_info[1]):
            raise ValueError(f"project pins Node {pin_info[1][2]} ({pin_info[0]}), but ceo.toml configures node {ver[2]} ({explicit})")
        return explicit
    (source, pin), first, seen, others = pin_info, None, {}, []
    for folder in base_env.get("PATH", "").split(os.pathsep):
        if not folder or not os.path.isabs(folder) or not _is_exec_file(candidate := os.path.join(folder, "node")): continue
        real = os.path.realpath(candidate)
        if real not in seen: seen[real] = _probe(candidate, base_env, cwd)
        ver, detail = seen[real]
        if first is None: first = (ver, detail, candidate)
        elif ver is not None and ver[2] not in others: others.append(ver[2])
        if ver is not None and matches(ver, pin): return candidate
    if first is None: raise ValueError(f"project pins Node {pin[2]} ({source}), but no node executable was found on PATH")
    ver, detail, path = first
    if ver is not None:
        raise ValueError(f"project pins Node {pin[2]} ({source}), but PATH resolves node {ver[2]} ({path}); no matching Node is on PATH")
    extra = f"; also saw {', '.join(others)}" if others else ""
    raise ValueError(f"project pins Node {pin[2]} ({source}), but node at {path} did not report a version ({detail}){extra}; no matching Node is on PATH")
def node_prefix(executable):
    """The real installation prefix of executable, or None."""
    if not executable or not (real := Path(os.path.realpath(executable))).exists(): return None
    prefix = real.parent.parent if real.parent.name == "bin" else real.parent
    return str(real.parent if prefix == Path(prefix.anchor) else prefix)
def _shadows(bin_dir, earlier):
    try: own = {n for n in os.listdir(bin_dir) if n not in NODE_TOOLS and _is_exec_file(os.path.join(bin_dir, n))}
    except OSError: return True
    for folder in earlier if own else ():
        if not folder or not os.path.isabs(folder): return True
        with contextlib.suppress(OSError):
            if any(n in own and _is_exec_file(os.path.join(folder, n)) for n in os.listdir(folder)): return True
    return False
def _shim_dir(selected, cache_dir):
    target = os.path.realpath(selected)
    folder = Path(os.path.abspath(cache_dir)) / hashlib.sha256(os.fsencode(target)).hexdigest()[:16]
    folder.mkdir(parents=True, exist_ok=True)
    wanted = {"node": target}
    for name in NODE_TOOLS[1:]:
        if tool := next((p for d in (os.path.dirname(target), os.path.dirname(selected)) if _is_exec_file(p := os.path.join(d, name))), None):
            wanted[name] = os.path.realpath(tool)
    for name in NODE_TOOLS:
        dst, link_to = folder / name, wanted.get(name)
        if link_to is None: dst.unlink(missing_ok=True); continue
        with contextlib.suppress(OSError):
            if os.path.islink(dst) and os.readlink(dst) == link_to: continue
        tmp = folder / f".{name}.{os.getpid()}.{threading.get_ident()}.{time.time_ns()}"
        try: os.symlink(link_to, tmp); os.replace(tmp, dst)
        finally:
            with contextlib.suppress(OSError):
                if os.path.lexists(tmp): tmp.unlink()
    return str(folder)
def place_node(path_str, selected, cache_dir=None):
    """Ensure `node` resolves to selected first on path_str without shadowing unrelated tools."""
    entries, target_real, first_idx, match_idx = path_str.split(os.pathsep) if path_str else [], os.path.realpath(selected), None, None
    for index, folder in enumerate(entries):
        if not folder or not os.path.isabs(folder):
            if first_idx is None: first_idx = index
            continue
        if not _is_exec_file(candidate := os.path.join(folder, "node")): continue
        if first_idx is None: first_idx = index
        if os.path.realpath(candidate) == target_real: match_idx = index; break
    if match_idx is not None and match_idx == first_idx: return path_str
    bin_dir, insert_at = os.path.dirname(selected), 0 if first_idx is None else first_idx
    moved = entries[match_idx] if match_idx is not None else bin_dir
    if cache_dir is not None and (Path(selected).name != "node" or os.pathsep in moved or _shadows(moved, entries[insert_at:match_idx])):
        entries.insert(insert_at, _shim_dir(selected, cache_dir))
    else:
        entries.insert(insert_at, entries.pop(match_idx) if match_idx is not None else bin_dir)
    return os.pathsep.join(entries)
def node_env(repo, target, conf=None, env=None):
    """Return a copy of env with PATH aligned to the project's pinned Node, or raise ValueError."""
    out = dict(os.environ if env is None else env)
    if (selected := select_node(target, conf, out, repo=repo)) is not None:
        out["PATH"] = place_node(out.get("PATH", ""), selected, Path(repo) / ".ceo" / "node")
    return out
