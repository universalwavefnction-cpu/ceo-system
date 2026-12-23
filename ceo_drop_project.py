"""Drop a whole project's CEO on the owner's literal word `delete`: its open intents on its authoritative main, the
running builds of their orders stopped by the cut path before the jobs that would stop them, its jobs on this host,
its fleet entry and board file, all moved into a dated backup folder of $CEO_HOME/backups whose README says how each
goes back; `restore` puts the entry and the board file back from the newest such folder."""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from book_check import intents_at
from ceo_base import (KERNEL, Refused, claim, held, home, now, plistlib, rev, settings, slugify, text_of, write_json,
                      write_whole)
from ceo_drop import drop, tree_paths
from ceo_findings import remote_main
from ceo_orders import order_families, order_snapshot

DATED = r"(\d{4}-\d{2}-\d{2}|\d{8})(?:-([0-9]+))?"  # a backup folder's day, as 2026-12-16 or 20261216 (the
# folder made by hand for price-watch), and its count when one day holds several
WAIT = 600  # seconds a delete waits for a cut build to stop, or for a pull of the CEO to end


def inside(path, folder):
    """Whether the absolute path lies in folder (or is it), both read through their links."""
    if not path or not os.path.isabs(path := os.path.expanduser(path)):
        return False
    try:
        path = Path(path).resolve()
    except (OSError, RuntimeError):
        path = Path(os.path.abspath(path))
    return path == folder or folder in path.parents


def unit_paths(file):
    """(working directory, program, name to stop) of a launchd agent or systemd user unit file, or None unread."""
    if file.suffix == ".plist":
        try:
            with open(file, "rb") as data:
                job = plistlib.load(data)
            args = job.get("ProgramArguments") or [""]
            return job.get("WorkingDirectory", ""), job.get("Program") or args[0], job.get("Label") or file.stem
        except Exception:  # plistlib raises its own, ValueError, XML and type errors on a damaged file
            return None
    keys = {}
    for line in text_of(file).splitlines():
        key, eq, value = line.strip().partition("=")
        if eq and key.strip() in ("WorkingDirectory", "ExecStart") and key.strip() not in keys:
            keys[key.strip()] = value.strip().replace("%%", "%")
    try:
        program = shlex.split(keys.get("ExecStart", ""))[:1]
    except ValueError:
        program = []
    program = program[0].lstrip("@-:+!") if program else ""
    return keys.get("WorkingDirectory", "").lstrip("-"), program, file.name


def project_jobs(folder, live):
    """([(file, name)] of this host's jobs whose working directory or program lies in folder, [live ones left]):
    launchd agents on macOS, systemd user units elsewhere, a timer going with its service."""
    darwin = sys.platform == "darwin"
    units = Path.home() / ("Library/LaunchAgents" if darwin else ".config/systemd/user")
    if not folder or not units.is_dir():
        return [], []
    jobs, kept = [], []
    for file in sorted(units.iterdir()):
        if file.suffix != (".plist" if darwin else ".service") or not file.is_file():
            continue
        read = unit_paths(file)
        if not read or not (inside(read[0], folder) or inside(read[1], folder)):
            continue
        names = {file.name, file.stem, read[2]}
        timer = file.with_suffix(".timer")
        if names & live or (not darwin and {timer.name, timer.stem} & live):
            kept.append(file.name)
            continue
        if not darwin and timer.is_file():
            jobs.append((timer, timer.name))
        jobs.append((file, read[2]))
    return jobs, kept


def manager(*args):
    """Run launchctl or systemctl; a CompletedProcess, failing when the tool is missing or hangs."""
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as err:
        return subprocess.CompletedProcess(args, 127, "", str(err))


def stop_job(file, name):
    """Stop and unregister one job through its service manager; "" once it is not running, else why it still is."""
    if file.suffix == ".plist":
        domain = f"gui/{os.getuid()}"
        done = manager("launchctl", "bootout", f"{domain}/{name}")
        if done.returncode and manager("launchctl", "print", f"{domain}/{name}").returncode == 0:
            return f"launchctl bootout {domain}/{name} failed: {' '.join((done.stderr or done.stdout).split())}"
        return ""
    done = manager("systemctl", "--user", "stop", name)
    manager("systemctl", "--user", "disable", name)
    if done.returncode and manager("systemctl", "--user", "is-active", name).stdout.strip() in (
            "active", "activating", "reloading", "deactivating"):
        return f"systemctl --user stop {name} failed: {' '.join((done.stderr or done.stdout).split())}"
    return ""


def saved_json(path):
    """The JSON saved at path; refuses when it cannot be read."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as err:
        raise Refused(f"{path} cannot be read: {err}") from None


def fleet_read(path):
    """The parsed fleet.json at path, whose `ceos` is a list of entries."""
    data = saved_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("ceos"), list):
        raise Refused(f"{path} cannot be read: it has no list `ceos`")
    return data


def named(entries, name):
    """(the entries called name, every other one) of a list of fleet.json, which may hold none."""
    entries = entries if isinstance(entries, list) else []
    mine = [one for one in entries if isinstance(one, dict) and one.get("name") == name]
    return mine, [one for one in entries if one not in mine]


def main_of(repo):
    """The authoritative main drop() records on: origin's, fetched now (as last fetched when the fetch fails), when
    there is an origin with a main; else main here; "" when neither is there."""
    base, _, empty = remote_main(repo, "the drop")
    return base or empty and rev(repo, "refs/remotes/origin/main") or rev(repo, "refs/heads/main")


def open_orders(repo, base):
    """Each order family on base neither merged, landed by hand, picked nor cut, by its latest round's path: a
    queued, building or held order of a plan, standing alone or fixing a bug; [] with no base."""
    families = order_families(order_snapshot(repo, base, disk=False)) if base else {}
    return sorted({family["latest"] for family in families.values() if not family["finished"]})


def drop_intents(repo, intents, say):
    """Drop each open intent of repo, those listed first and any a fresh read of its main shows open after them;
    return (the intents dropped, the slugs of the orders the drops cut)."""
    dropped, cut, tried = [], [], set()
    while todo := [one for one in intents if one not in tried]:
        for intent in todo:
            tried.add(intent)
            try:
                print(f"ceo: {drop(repo, intent, 'delete', cut)}.", flush=True)
            except Refused as why:
                if intent not in intents_at(repo, main_of(repo))[1]:
                    continue  # closed meanwhile, on its main, by another hand
                raise Refused(f"{intent} could not be dropped ({why}); dropped before it: {say(dropped)}, and nothing "
                              "else was changed") from None
            dropped.append(intent)
        intents = intents_at(repo, main_of(repo))[1]
    return dropped, cut


def cut_orders(repo):
    """The slugs of every order cut in repo's folder or on its authoritative main, where the tick reads cuts: an
    order the drop cut now, and one cut before it whose build may still run."""
    stems = {cut.stem for cut in (repo / "orders").glob("*.cut")}
    base = main_of(repo)
    stems.update(Path(path).stem for path in (tree_paths(repo, base, "orders") if base else ())
                 if path.endswith(".cut") and Path(path).parent == Path("orders"))
    return [slugify(stem) for stem in sorted(stems)]


def stop_builds(repo, slugs):
    """Stop the running build of each cut order of slugs by the cut path, as the tick would, and wait for each to
    end: the tick that handles cuts is unloaded next. The slugs of builds still running at the deadline."""
    from ceo_run import stop_cut
    locks = repo / ".ceo" / "locks"
    running = [slug for slug in dict.fromkeys(slugs) if slug and held(locks / f"{slug}.run")]
    for slug in running:
        stop_cut(repo, slug)
    deadline = time.monotonic() + WAIT
    while (running := [slug for slug in running if held(locks / f"{slug}.run")]) and time.monotonic() < deadline:
        time.sleep(0.2)
    return running


@contextmanager
def pull_lock(board, name):
    """Hold the lock tools/fleet.py pull holds while it collects and writes name's status file; True once held,
    False when a pull still holds it at the deadline."""
    destination = board.resolve()
    lock = destination.parent / f".{destination.name}-pulls" / name
    deadline = time.monotonic() + WAIT
    while (fd := claim(lock)) is None and time.monotonic() < deadline:
        time.sleep(0.2)
    try:
        yield fd is not None
    finally:
        if fd is not None:
            os.close(fd)


def readme(name, day, board, moved_jobs, entry_ssh, dropped):
    """The backup folder's README: what was moved, from where, and how each goes back."""
    darwin = sys.platform == "darwin"
    # Run as written from anywhere: the python that ran this delete runs ceo.py, no executable in its checkout.
    restore = shlex.join([sys.executable, str(KERNEL), "drop", "--project", name, "--word", "restore"])
    lines = [f"# The CEO of {name}, deleted on {day}", "",
             f"`ceo.py drop --project {name} --word delete` moved here what made {name} a CEO on this host. Nothing was "
             "destroyed: its folder, repo and records are where they were.", "", "## What was moved, and how it goes back", "",
             f"- `fleet-entry.json`: its entry of `{board.parent / 'fleet.json'}`. Back, with its status file: "
             f"`CEO_HOME={shlex.quote(os.path.abspath(board.parent))} {restore}`.",
             f"- `{name}.json`: `{board / (name + '.json')}`, its last status file.",
             ]
    for file, origin in moved_jobs:
        load = (f"launchctl bootstrap gui/$(id -u) {shlex.quote(str(origin))}" if darwin else
                f"systemctl --user daemon-reload && systemctl --user enable --now {shlex.quote(origin.name)}")
        lines.append(f"- `jobs/{file.name}`: `{origin}`. Back, a live act: "
                     f"`mv {shlex.quote(str(file))} {shlex.quote(str(origin))} && {load}`.")
    if entry_ssh:
        lines.append(f"- Its host, `{entry_ssh}`, was not touched: its jobs and folder there are as they were.")
    for intent in dropped:
        lines.append(f"- `{intent}` was dropped on main of its repo (`{intent[:-3]}.closed`, its orders `.cut`): to "
                     "reopen it, remove that `.closed` and refile the orders.")
    return "\n".join(lines) + "\n"


def drop_project(name, word, idle=False):
    """`ceo.py drop --project <name> --word delete|restore`: remove a whole CEO from this host into a dated backup
    folder of $CEO_HOME/backups, or put its fleet entry and board file back from the newest; one sentence back. With
    idle (the app's Delete) it refuses before any change while its main, fetched now, holds an open intent or an
    unfinished order, or a build of it runs here."""
    if word not in ("delete", "restore"):
        raise Refused("dropping a project requires --word delete or --word restore")
    if not name or name in (".", "..") or "/" in name or "\0" in name:
        raise Refused(f"{name!r} cannot name a project")
    ceo = home()
    fleet_path, board, backups = ceo / "fleet.json", ceo / "board", ceo / "backups"
    if word == "restore":
        return restore_project(name, fleet_path, board, backups)
    entries, _ = named(fleet_read(fleet_path)["ceos"], name)
    if not entries:
        raise Refused(f"{fleet_path} has no CEO named {name}")
    local = next((one for one in entries if "ssh" not in one), None)
    ssh = "" if local else str(entries[0]["ssh"])
    folder = None
    if local and isinstance(local.get("folder"), str):
        folder = Path(os.path.expanduser(local["folder"])).resolve()
    repo = folder if folder and (folder / ".git").exists() else None
    live = settings(folder).get("live_jobs") or () if folder and folder.is_dir() else ()
    live = {live} if isinstance(live, str) else set(live)  # one name written bare is a list of one
    base = main_of(repo) if repo else ""
    intents = intents_at(repo, base)[1] if base else []
    builds = sorted(lock.stem for lock in (repo / ".ceo" / "locks").glob("*.run") if held(lock)) if repo else []
    if idle and (work := [f"{one} is open" for one in intents] + [f"{one} is not finished" for one in (
            open_orders(repo, base))] + [f"{slug} is building" for slug in builds]):
        raise Refused(f"{name} has open work, which a delete would drop: {'; '.join(work)}")
    jobs, left = project_jobs(folder, {str(one) for one in live}) if local else ([], [])
    say = lambda items: ", ".join(items) or "none"
    print(f"ceo: deleting the CEO of {name}: open intents {say(intents)}; running builds {say(builds)}; "
          f"jobs {say([file.name for file, _ in jobs])}" + (f"; live, left running: {say(left)}" if left else "")
          + (f"; its host {ssh} is not touched" if ssh else "") + ".", flush=True)
    dropped, cut = drop_intents(repo, intents, say) if repo else ([], [])
    # Before the jobs, as the tick among them would: the builds of the orders the drops cut, and of those cut before.
    building = stop_builds(repo, cut + cut_orders(repo)) if repo else []
    day = now()[:10]
    kept, count = backups / f"deleted-{name}-{day}", 1
    backups.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            kept.mkdir()
            break
        except FileExistsError:
            count += 1
            kept = backups / f"deleted-{name}-{day}-{count}"
    moved, running = [], []
    # A delete killed from here on leaves a folder that says how what it moved so far goes back.
    write_json(kept / "fleet-entry.json", entries[0] if len(entries) == 1 else entries)
    note = lambda: write_whole(kept / "README.md", readme(name, day, board, moved, ssh, dropped))
    note()
    for file, unit in jobs:
        if why := stop_job(file, unit):
            running.append(why)
            continue
        (kept / "jobs").mkdir(exist_ok=True)
        shutil.move(str(file), str(kept / "jobs" / file.name))
        moved.append((kept / "jobs" / file.name, file))
        note()
    if moved and sys.platform != "darwin":
        manager("systemctl", "--user", "daemon-reload")
    fleet = fleet_read(fleet_path)  # read again: another writer may have changed it since the first read
    _, fleet["ceos"] = named(fleet["ceos"], name)
    _, gone = named(fleet.get("deleted"), name)
    fleet["deleted"] = gone + [{"name": name, "on": day, "backup": str(kept)}]  # why a fleet is empty
    write_json(fleet_path, fleet)
    status = board / f"{name}.json"
    with pull_lock(board, name) as locked:  # a pull already collecting it checks the list again under this lock
        had_board = os.path.lexists(status)
        if had_board:
            shutil.move(str(status), str(kept / status.name))
    parts = [f"{len(dropped)} intent{'s' * (len(dropped) != 1)} dropped",
             f"{len(moved)} job{'s' * (len(moved) != 1)} stopped and moved",
             "its fleet entry" + (" and status file" if had_board else "") + f" moved to {kept}"]
    parts += [f"live, left running: {say(left)}"] if left else []
    parts += [f"still running: {'; '.join(running)}"] if running else []
    parts += [f"builds still running: {say(building)}"] if building else []
    parts += ["a pull of it still runs, and may write its status file again"] if not locked else []
    parts += [f"its host {ssh} was not touched"] if ssh else []
    return f"deleted the CEO of {name}: {', '.join(parts)}; its folder, repo and records are untouched"


def saved(folder):
    """When a backup folder's fleet entry was saved, in ns (the folder's own time without one): which of one day's
    folders is newest, whichever way their dates are written."""
    for path in (folder / "fleet-entry.json", folder):
        try:
            return path.stat().st_mtime_ns
        except OSError:
            continue
    return 0


def restore_project(name, fleet_path, board, backups):
    """Put the fleet entry and board file of name back from its newest backup folder; its jobs stay there."""
    found = [(hit[1].replace("-", ""), saved(one), int(hit[2] or 1), one.name, one)
             for one in (backups.iterdir() if backups.is_dir() else ())
             if (hit := re.fullmatch(rf"deleted-{re.escape(name)}-{DATED}", one.name)) and one.is_dir()]
    if not found:
        raise Refused(f"{backups} holds no deleted-{name}-<date> folder")
    kept = max(found, key=lambda one: one[:4])[4]
    entry = saved_json(kept / "fleet-entry.json")
    entries = entry if isinstance(entry, list) else [entry]
    if named(entries, name)[1]:
        raise Refused(f"{kept / 'fleet-entry.json'} is not an entry of {name}")
    fleet = fleet_read(fleet_path) if fleet_path.exists() else {"ceos": []}
    if named(fleet["ceos"], name)[0]:
        raise Refused(f"{fleet_path} already has a CEO named {name}")
    fleet["ceos"] += entries
    if "deleted" in fleet:
        _, fleet["deleted"] = named(fleet["deleted"], name)
        if not fleet["deleted"]:
            del fleet["deleted"]
    fleet_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(fleet_path, fleet)
    status, back = board / f"{name}.json", kept / f"{name}.json"
    copied = back.is_file() and not os.path.lexists(status)
    if copied:
        board.mkdir(parents=True, exist_ok=True)
        shutil.copy2(back, status)
    jobs = sorted(one.name for one in (kept / "jobs").iterdir()) if (kept / "jobs").is_dir() else []
    return (f"restored the CEO of {name} from {kept}: its fleet entry" + (" and status file" if copied else "")
            + (f"; its jobs {', '.join(jobs)} stay there, each loaded again by the command its README names" if jobs else ""))
