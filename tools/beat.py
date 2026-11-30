"""`tools/beat.py <job> -- <command> [args...]`: run a recurring job and leave its heartbeat for the board.

It writes `$CEO_HOME/heartbeats/<job>.json` whole at the start (`end` and `exit` null) and at the end: {"job", "start",
"end", "exit", "proof"}. Output passes through as it comes; beat exits with the command's code, 127 when it cannot start,
2 for a name jobs.json refuses. Standard library only, no kernel import: any host's job can carry it (format: jobs.py). Rules:
- A heartbeat belongs to the newest launch, never the clock's newest stamp. Each start replaces the file under an
  exclusive flock on the heartbeats folder itself (no lock file) and keeps it open; the end replaces it while it is still
  that file, or when what replaced it is no heartbeat the board reads (why): only a later start's is kept.
- End and exit are written once the command itself exits (SIGCHLD wakes the wait of a worker process the one started
  only waits for, so stopping that one delays no reading): what is in the pipe then is read, the end written; what a child
  left behind passes on until stdout closes. A writer thread passes output on: a reader that stops holds back no end.
- The proof is the first 300 characters, exactly as printed, of the last stdout line holding a character that is not
  white space (str.isspace), an unfinished last line too; only a newline ends a line, and nothing is stripped."""
import codecs, fcntl, json, os, queue, re, select, signal, subprocess, sys, tempfile, termios, threading  # noqa: E401
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path

JOB = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")  # also a safe file name: no slash, no leading dot
PROOF = 300


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")  # never after the board's own second-cut reading


@contextmanager
def held(folder):  # a lock on the folder itself leaves no file behind
    folder.mkdir(parents=True, exist_ok=True)
    fd = os.open(folder, os.O_RDONLY)
    try:
        yield fcntl.flock(fd, fcntl.LOCK_EX)
    finally:
        os.close(fd)  # closing releases the lock


def write(folder, beat):
    """The heartbeat whole or not at all: a reader never meets half a file."""
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(beat, out)
        os.replace(tmp, folder / f"{beat['job']}.json")
    finally:
        Path(tmp).unlink(missing_ok=True)  # gone once replaced


def utc(stamp):  # tools/score.py's reading, the board's: an ISO time, one without a zone read as UTC; None for no time
    with suppress(ValueError, OverflowError):
        when = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        return when.astimezone(timezone.utc) if when.tzinfo else when.replace(tzinfo=timezone.utc)


def why(beat, job):
    """Why the board reads beat as no heartbeat of job (jobs.py), else ""."""
    if not isinstance(beat, dict) or beat.get("job") != job or not utc(beat.get("start")) or not isinstance(beat.get("proof"), str) or {"end", "exit"} - set(beat):
        return "its heartbeat cannot be read"
    if (ended := beat["end"] is not None) != (beat["exit"] is not None) or ended and (not utc(beat["end"]) or type(beat["exit"]) is not int):
        return "its heartbeat's end and exit are not both null or a time and a whole number"
    return ""


def later(folder, job, mine):  # a later start's: the file is no longer the one this start wrote, and the board reads it
    with suppress(OSError, ValueError, RecursionError):  # none or unreadable, None: no later run
        return not os.path.samestat(os.fstat(mine), os.stat(at := folder / f"{job}.json")) and not why(json.loads(at.read_text("utf-8")), job)


class Proof:
    """The last line holding a character that is not white space, kept to its first 300 characters as it passes."""
    def __init__(self):
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.last, self.head, self.marked = "", "", False

    def feed(self, piece, final=False):
        *done, rest = self.decoder.decode(piece, final).split("\n")
        for part in done:
            self.take(part)
            self.last, self.head, self.marked = self.head if self.marked else self.last, "", False
        self.take(rest)  # the open line: an unfinished last line counts
        return piece  # so a reader can pass it on

    def take(self, part):
        self.head += part[:PROOF - len(self.head)]
        self.marked = self.marked or (bool(part) and not part.isspace())

    def line(self):
        self.feed(b"", final=True)
        return self.head if self.marked else self.last


def relay(job, ended):
    """Pass output on, calling ended(code, proof) once the command exits; a closed reader stops the passing, not the run."""
    passing, proof, out = True, Proof(), queue.Queue()

    def send(piece):
        nonlocal passing
        while passing and piece:
            try:
                piece = piece[os.write(1, piece):]  # os.write, unbuffered: nothing is left to fail at exit
            except OSError:
                passing = False

    (writer := threading.Thread(target=lambda: [send(one) for one in iter(out.get, None)], daemon=True)).start()  # a stalled reader holds it
    wake, alarm = os.pipe()
    os.set_blocking(alarm, False)
    signal.set_wakeup_fd(alarm)
    with job:
        source, open_ = job.stdout.fileno(), True
        while job.poll() is None:  # a stalled writer stops the reading at 16 pieces, so the pipe pushes back
            ready = select.select([wake] + [source] * (open_ and out.qsize() < 16), [], [], .1)[0]
            if wake in ready:
                os.read(wake, 4096)
            elif source in ready and job.poll() is None:
                open_ = bool(piece := os.read(source, 65536))
                out.put(proof.feed(piece))
        # the command has exited: what is in the pipe now is all it printed, read to that count, no further
        left = int.from_bytes(fcntl.ioctl(source, termios.FIONREAD, bytes(4)), sys.byteorder) if open_ else 0
        while left > 0 and (piece := os.read(source, min(left, 65536))):
            left -= len(piece)
            out.put(proof.feed(piece))
        code = job.returncode if job.returncode >= 0 else 128 - job.returncode  # a signal, as a shell says it
        ended(code, proof.line())
        out.put(None)
        writer.join()
        while open_ and (piece := os.read(source, 65536)):  # what a child left behind prints, the heartbeat unchanged
            send(piece)
    return code


def main(argv):
    if len(argv) < 3 or argv[1] != "--" or not JOB.fullmatch(argv[0]):
        print("usage: beat.py <job> -- <command> [args...]; a job is [A-Za-z0-9][A-Za-z0-9._-]{0,63}", file=sys.stderr)
        return 2
    folder = Path(os.environ.get("CEO_HOME") or "~/.ceo").expanduser() / "heartbeats"
    with held(folder):
        beat = dict(job=argv[0], start=stamp(), end=None, exit=None, proof="")
        write(folder, beat)
        mine = os.open(folder / f"{beat['job']}.json", os.O_RDONLY)  # held open, so no other file takes its inode
    if worker := os.fork():
        return code if (code := os.waitstatus_to_exitcode(os.waitpid(worker, 0)[1])) >= 0 else 128 - code  # as relay says it

    def ended(code, proof):
        with held(folder):
            if not later(folder, beat["job"], mine):
                write(folder, dict(beat, end=stamp(), exit=code, proof=proof))

    signal.signal(signal.SIGCHLD, lambda *_: None)  # a handler, so the exit can wake the wait (relay)
    try:
        job = subprocess.Popen(argv[2:], stdout=subprocess.PIPE)
    except OSError as error:
        print(f"beat.py: {argv[2]} cannot start: {error}", file=sys.stderr)
        ended(127, f"cannot start: {error}"[:PROOF])
        return 127
    return relay(job, ended)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
