#!/usr/bin/env python3
"""The Kernel's own page, the owner's glance at every project: the calm column of tools/glance.py, in Rhythm's wall ink,
from the status files in $CEO_HOME/board (~/.ceo by default) (standard library only; it imports no kernel module but its
sibling glance.py, as tools/fleet.py imports none).

    tools/phone.py [--port N] [--beat SECONDS]

It listens on 127.0.0.1 alone, on 8791 unless --port names another (0 lets the system pick), and once listening prints
http://127.0.0.1:<port>/ and nothing else on stdout; a port it cannot take is one sentence on stderr and exit 1. GET /
answers the page, whole, its sheet (tools/phone.css) inline, with no script; every other path, method and Host is
refused, and a request that fails is one sentence on stderr. It reads the board afresh at every request. What it says on
stderr is never left in a buffer: a stderr shut or failing (a pipe with no reader) takes nothing, and changes neither the
page's serving nor its exit status.

It tells Rhythm's desk where the page is, by Rhythm's contract: each beat writes shape(<its port>) to kernel.json in the
desk folder ($RHYTHM_APPS when set and not empty, else ~/.rhythm/apps; read once at start, never made). The file names
the page as the Kernel's screen (who.screen), which Rhythm shows as the Kernel's wall, and as the offer the phone opens;
it carries no wall of its own, so a beat reads no board. One thread does it all, in
one loop after the address line: a beat when none was tried yet or --beat seconds (60 by default, 1 to 299 in ASCII
digits, inside the desk's 300 seconds of silence) have passed since the last try, then one request waited for until the
next beat is due, and answered. So a request being answered delays the next beat until it ends. One beat opens
.kernel.json.tmp in that folder (write, create, truncate, mode 644), writes all of it, closes it and renames it over
kernel.json, and calls nothing else. A failed step closes the file if it is still open, tries once to remove
.kernel.json.tmp and ends the beat, retrying nothing: a folder not there is said once a run on stderr, any other failure
at its beat, and the page goes on serving. A stop by signal is Python's own (Ctrl-C ends it quietly), and it may leave
.kernel.json.tmp behind, which the next beat truncates and renames away.
"""
import argparse
import errno
import json
import os
import re
import stat
import sys
import time
from contextlib import suppress
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

if __package__:  # imported as tools.phone; run as a script, its own folder is first on the path
    from . import glance
else:
    import glance

PORT = 8791
SILENT_AFTER, BEAT = 300, 60  # the desk calls a file older than SILENT_AFTER seconds silent; a beat lands every BEAT
SHEET = Path(__file__).resolve().parent / "phone.css"
POLICY = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
GONE = object()  # a board entry that is no regular file when read
FOREIGN = "This page answers only its own address.\n"


def regular(path, unsure=False):
    """Path.is_file() for path (it follows a link), an error it raises (a name too long, a folder shut) taken as no. Unsure, for
    a file found regular that failed to open: a fresh stat, where an error not saying nothing is there leaves it regular."""
    try:
        return stat.S_ISREG(path.stat().st_mode) if unsure else path.is_file()
    except (OSError, ValueError) as err:
        return unsure and getattr(err, "errno", None) not in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP, errno.ENAMETOOLONG)


def read(path):
    """path's text; None when it cannot be read or is no UTF-8; GONE when, as it is read, it is no regular file (a pipe,
    never waited on; a folder; a socket; a link gone dead), which draws no pane."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except (OSError, ValueError):
        return None if regular(path, unsure=True) else GONE
    try:
        return b"".join(iter(lambda: os.read(fd, 1 << 16), b"")).decode("utf-8") if stat.S_ISREG(os.fstat(fd).st_mode) else GONE
    except (OSError, UnicodeDecodeError):
        return None
    finally:
        os.close(fd)


def board():
    """The board's files as the Mac app's feed.rs lists them: each name ending .json and not starting with a dot, and only
    those Path.is_file() holds for (it follows a link; a folder, a pipe, a socket, a dead link of any kind are never opened,
    and the scan goes on past each), in sorted() order, with its text or None, less any that read() finds no regular file.
    A folder it cannot list has none."""
    folder = Path(os.environ.get("CEO_HOME") or "~/.ceo").expanduser() / "board"
    try:
        names = [n for n in sorted(os.listdir(folder)) if n.endswith(".json") and n[:1] != "." and regular(folder / n)]
    except (OSError, ValueError):
        return []
    return [(name, text) for name in names if (text := read(folder / name)) is not GONE]


class Page(BaseHTTPRequestHandler):
    error_content_type, error_message_format = "text/plain; charset=utf-8", "%(message)s.\n"

    def log_message(self, *args):  # no request line, no error line
        pass

    def answer(self, code, body, kind="text/plain; charset=utf-8"):
        data = body.encode("utf-8", "replace")
        self.send_response(code)
        for key, value in (("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                           ("Content-Security-Policy", POLICY), ("X-Content-Type-Options", "nosniff"),
                           ("Referrer-Policy", "no-referrer"), *[("Allow", "GET")] * (code == 405)):
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(b"" if self.command == "HEAD" else data)

    def own(self):
        """Whether the request names this server's own address in its one Host header."""
        port, hosts = self.server.server_address[1], self.headers.get_all("Host") or []
        return len(hosts) == 1 and hosts[0].lower() in (f"127.0.0.1:{port}", f"localhost:{port}")

    def parse_request(self):  # the Host first, for every method, known or not: a foreign one is 403; then all but GET is 405
        mine = super().parse_request() and (self.own() or self.answer(403, FOREIGN))
        return mine and (self.command == "GET" or self.answer(405, "This page only shows; it takes nothing.\n"))

    def do_GET(self):
        if self.requestline.split()[1].split("?", 1)[0] != "/":  # as sent: http.server folds a leading // into /
            return self.answer(404, "Nothing is here but the page, at /.\n")
        try:
            sheet = SHEET.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return self.answer(500, "The page's sheet, tools/phone.css, cannot be read.\n")
        self.answer(200, glance.page(board(), datetime.now(), sheet), "text/html; charset=utf-8")


class Server(HTTPServer):
    allow_reuse_port = False  # it never shares a port: one taken is refused

    def handle_error(self, request, client_address):
        """A request that failed (a client gone mid-way) is one sentence by say(), not socketserver's traceback, which print()
        would send to stdout when stderr is shut and which a stderr that fails would turn into the end of the one loop."""
        err = sys.exc_info()[1]
        say(f"a request from {client_address[0]} failed: {type(err).__name__}: {' '.join(str(err).split())}.")


def shape(port):
    """The desk file for a page on port, as Rhythm's contract reads it: the page is the Kernel's screen and the offer."""
    page = f"http://127.0.0.1:{port}/"
    return {"who": {"id": "kernel", "name": "Kernel", "silent_after": SILENT_AFTER, "app": "open:kernel-page", "screen": page},
            "now": [], "offers": [{"id": "open:kernel-page", "label": "Every project, in Rhythm's look", "press": "Open app", "href": page}]}


def put(text):
    """text on stderr alone, every error ignored. A stderr that is not there (sys.stderr is None when fd 2 was shut at start,
    and print() would take stdout for it) takes nothing. A real one takes it unbuffered, on the raw stream beneath its buffer,
    so a stderr that fails (a pipe with no reader) leaves nothing waiting that Python's exit would fail on again, turning the
    page's own exit status into 120; a stream of text alone (a test's) takes it by write()."""
    err = sys.stderr
    if err is None:
        return
    raw = getattr(getattr(err, "buffer", None), "raw", None)
    with suppress(OSError, ValueError):
        err.flush()  # what others left waiting goes first, if it can
        if raw is None:
            err.write(text)
            err.flush()
            return
        data = text.encode(err.encoding or "utf-8", "backslashreplace")
        while data:
            written = raw.write(data)
            if not written:  # None: a stderr that would block takes nothing now, and nothing is waited on
                return
            data = data[written:]


def say(sentence):
    """One line on stderr alone, by put(), its unprintable characters escaped."""
    put("phone: " + "".join(c if c.isprintable() else ascii(c)[1:-1] for c in sentence) + "\n")


def tell(folder, port):
    """One beat: shape(port) to folder/kernel.json by four calls on the module's os and no other: open
    .kernel.json.tmp (write, create, truncate, mode 644), write until every byte is written, close, rename it over
    kernel.json. A failed step closes the file if it is still open and tries once to remove .kernel.json.tmp (each error
    ignored), then the beat ends; nothing is retried. True when the opening found no folder, said nothing; False otherwise,
    a failure said."""
    temp, desk = os.path.join(folder, ".kernel.json.tmp"), os.path.join(folder, "kernel.json")
    data, fd, opened = json.dumps(shape(port)).encode("utf-8"), None, False
    try:
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        opened = True
        while data:
            data = data[os.write(fd, data):]
        one, fd = fd, None  # closed once, failing or not: never again below
        os.close(one)
        os.replace(temp, desk)
        return False
    except OSError as err:
        if fd is not None:
            with suppress(OSError):
                os.close(fd)
        with suppress(OSError):
            os.unlink(temp)
        if not opened and isinstance(err, FileNotFoundError):
            return True
        why = " ".join(str(err.strerror or err).split()).rstrip(".")
        say(f"the desk file {desk} cannot be written: {why}.")
        return False


def seconds(text):
    """--beat: whole seconds from 1 to SILENT_AFTER - 1 in ASCII digits, leading zeros allowed (dropped before int() reads
    them, so no length of them is refused), so a beat always lands inside the desk's silence."""
    digits = text.lstrip("0")
    if re.fullmatch(r"[0-9]+", text) and len(digits) <= 3 and 1 <= int(digits or "0") < SILENT_AFTER:
        return int(digits)
    raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of seconds from 1 to {SILENT_AFTER - 1}")


class Args(argparse.ArgumentParser):
    def error(self, message):
        """argparse's refusal: its usage and its sentence, as argparse prints them, by put(), then its exit 2."""
        put(f"{self.format_usage()}{self.prog}: error: {message}\n")
        self.exit(2)


def main(argv=None):
    parser = Args(description="Serve the Kernel's page for the phone on 127.0.0.1 alone.")
    parser.add_argument("--port", type=int, default=PORT, help=f"the port to listen on (default {PORT}; 0 lets the system pick)")
    parser.add_argument("--beat", type=seconds, default=BEAT, metavar="SECONDS",
                        help=f"seconds between writes of Rhythm's desk file (default {BEAT}; 1 to {SILENT_AFTER - 1})")
    args = parser.parse_args(argv)
    port, folder = args.port, os.environ.get("RHYTHM_APPS") or os.path.expanduser("~/.rhythm/apps")
    try:
        server = Server(("127.0.0.1", port), Page)
    except (OSError, OverflowError) as err:
        why = " ".join(str(getattr(err, "strerror", None) or err).split()).rstrip(".")
        say(f"port {port} on 127.0.0.1 cannot be taken: {why}.")
        return 1
    port = server.server_address[1]
    print(f"http://127.0.0.1:{port}/", flush=True)
    last, said = None, False
    with server, suppress(KeyboardInterrupt):  # leaving it closes the server
        while True:
            if last is None or time.monotonic() - last >= args.beat:
                last = time.monotonic()
                if tell(folder, port) and not said:
                    said = True
                    say(f"the desk folder {folder} is not there, so Rhythm's desk is not told where the page is.")
            server.timeout = max(0.0, last + args.beat - time.monotonic())
            server.handle_request()
    return 0


if __name__ == "__main__":
    sys.exit(main())
