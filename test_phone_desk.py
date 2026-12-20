"""tools/phone.py telling Rhythm's desk where the page is: one beat's exact calls on a strict stand-in for os, a real folder,
and the one loop that answers the page and beats between requests, served from scratch folders."""
import errno, io, json, os, re, shutil, signal, socket, socketserver, stat, struct, subprocess, sys, tempfile, threading, time
import unittest
from contextlib import redirect_stderr, redirect_stdout, suppress
from http.server import HTTPServer
from pathlib import Path
from unittest import mock

from tools import phone

TOOL = Path(__file__).resolve().parent / "tools" / "phone.py"
FLAGS = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
T, K, FD = "/desk/.kernel.json.tmp", "/desk/kernel.json", 7
SHUT = ("sh", "-c", 'exec "$@" 2>&-', "sh")  # the command after it starts with no fd 2, so Python's sys.stderr is None


def shape(port):
    """The desk file, as Rhythm's contract reads it, for a page on port: the page is the Kernel's screen and its offer."""
    return {"who": {"id": "kernel", "name": "Kernel", "silent_after": 300, "app": "open:kernel-page", "screen": f"http://127.0.0.1:{port}/"},
            "now": [], "offers": [{"id": "open:kernel-page", "label": "Every project, in Rhythm's look", "press": "Open app",
                                   "href": f"http://127.0.0.1:{port}/"}]}


def strict(where, names, calls):
    """A stand-in whose only attributes are names: any other one read, set or removed, a dunder too, goes into calls as
    ("other", where + its name) and fails, so a beat that hides the failure (getattr with a default, a bare except) is still
    caught by its record. What it answers and records lives in this closure, out of a beat's reach."""
    def other(self, name, *value):
        calls.append(("other", where + name))
        raise AssertionError(f"a beat used {where}{name}, which the procedure does not name")

    def read(self, name):
        return names[name] if name in names else other(self, name)

    return type("Strict", (), {"__slots__": (), "__getattribute__": read, "__setattr__": other, "__delattr__": other})()


class StrictOs:
    """Its .os is the only `os` a beat may see: open, write, close, replace and unlink, each call recorded; O_WRONLY, O_CREAT,
    O_TRUNC; and path, whose only name is join. Any other name of os or os.path is recorded and fails. Nothing touches a
    disk, and the record (calls, written) is kept here, which the beat never sees."""
    def __init__(self, fail=None, unlink_fails=False, short=None):
        self.calls, self.fail, self.unlink_fails, self.short, self.written = [], fail or {}, unlink_fails, short, b""
        path = strict("os.path.", {"join": os.path.join}, self.calls)
        self.os = strict("os.", {"open": self.open, "write": self.write, "close": self.close, "replace": self.replace,
                                 "unlink": self.unlink, "O_WRONLY": os.O_WRONLY, "O_CREAT": os.O_CREAT, "O_TRUNC": os.O_TRUNC,
                                 "path": path}, self.calls)

    def _step(self, call):
        self.calls.append(call)
        n = sum(c[0] == call[0] for c in self.calls)
        if self.fail.get(call[0]) and n in self.fail[call[0]][1]:
            raise OSError(self.fail[call[0]][0], f"a planted error at {call[0]}")

    def open(self, path, flags, mode=0o777):
        self._step(("open", path, flags, mode))
        return FD

    def write(self, fd, data):
        self._step(("write", fd, len(data)))
        n = min(len(data), self.short or len(data))
        self.written += bytes(data[:n])
        return n

    def close(self, fd):
        self._step(("close", fd))

    def replace(self, src, dst):
        self._step(("replace", src, dst))

    def unlink(self, path):
        self.calls.append(("unlink", path))
        if self.unlink_fails:
            raise OSError(errno.EIO, "a planted error removing the temporary file")


def scenarios(data):
    """Each scenario: its name, planted failures, short writes, the exact calls a beat must make, what tell() returns, how
    many sentences it says, and whether its one try at unlink fails."""
    L, opened = len(data), [("open", T, FLAGS, 0o644)]
    shorts = [("write", FD, L - 5 * k) for k in range(-(-L // 5))]
    done = [("close", FD), ("replace", T, K)]
    out = [("success", {}, None, opened + [("write", FD, L)] + done, False, 0, False),
           ("short writes", {}, 5, opened + shorts + done, False, 0, False)]
    for bad in (False, True):
        tag = ", unlink failing" if bad else ""
        out += [("open EIO" + tag, {"open": (errno.EIO, {1})}, None, opened + [("unlink", T)], False, 1, bad),
                ("folder missing" + tag, {"open": (errno.ENOENT, {1})}, None, opened + [("unlink", T)], True, 0, bad),
                ("write ENOSPC after a short write" + tag, {"write": (errno.ENOSPC, {2})}, 5,
                 opened + shorts[:2] + [("close", FD), ("unlink", T)], False, 1, bad),
                ("close EIO" + tag, {"close": (errno.EIO, {1})}, None, opened + [("write", FD, L), ("close", FD), ("unlink", T)], False, 1, bad),
                ("replace ENOENT" + tag, {"replace": (errno.ENOENT, {1})}, None, opened + [("write", FD, L)] + done + [("unlink", T)], False, 1, bad)]
    return out


def wrong(kind, phone):
    """Three planted wrong beats the check must refuse, each the procedure but for one fault: an extra os.statvfs, the
    open tried again after it failed, a failed write tried again."""
    def tell(folder, port):
        os_ = phone.os
        t, k, data, fd = os_.path.join(folder, ".kernel.json.tmp"), os_.path.join(folder, "kernel.json"), json.dumps(phone.shape(port)).encode(), -1
        opened = False
        try:
            if kind == "statvfs":
                os_.statvfs(folder)
            try:
                fd = os_.open(t, os_.O_WRONLY | os_.O_CREAT | os_.O_TRUNC, 0o644)
            except OSError:
                if kind != "reopen":
                    raise
                fd = os_.open(t, os_.O_WRONLY | os_.O_CREAT | os_.O_TRUNC, 0o644)
            opened = True
            while data:
                try:
                    data = data[os_.write(fd, data):]
                except OSError:
                    if kind != "rewrite":
                        raise
                    data = data[os_.write(fd, data):]
            one, fd = fd, -1
            os_.close(one)
            os_.replace(t, k)
            return False
        except OSError as err:
            if fd >= 0:
                try:
                    os_.close(fd)
                except OSError:
                    pass
            try:
                os_.unlink(t)
            except OSError:
                pass
            if not opened and err.errno == errno.ENOENT:
                return True
            phone.say(f"the desk file {k} cannot be written: {err.strerror}.")
            return False
    return tell


def check(tell, phone):
    """The scenarios a tell() fails, by name: an exact call list, its return and its sentences, or anything it raised."""
    failed, data = [], json.dumps(shape(8791)).encode("utf-8")
    for name, fail, short, calls, missing, said, unlink_fails in scenarios(data):
        fake, err = StrictOs(fail, unlink_fails, short), io.StringIO()
        try:
            with mock.patch.object(phone, "os", fake.os), redirect_stderr(err):
                got = tell("/desk", 8791)
        except BaseException as e:  # an AssertionError from a call the procedure does not name, or an error let out
            failed.append(f"{name}: {type(e).__name__}: {e}")
            continue
        if fake.calls != calls:
            failed.append(f"{name}: calls {fake.calls} != {calls}")
        elif (got, len(err.getvalue().strip().splitlines())) != (missing, said):
            failed.append(f"{name}: returned {got!r} and said {err.getvalue()!r}")
        elif name in ("success", "short writes") and fake.written != data:
            failed.append(f"{name}: wrote {fake.written!r}")
    return failed


class Desk(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.home, self.apps = self.tmp / "home", self.tmp / "apps"
        (self.tmp / "ceo" / "board").mkdir(parents=True)
        self.home.mkdir()
        self.apps.mkdir()
        self.env = {**{k: v for k, v in os.environ.items() if k != "RHYTHM_APPS"}, "HOME": str(self.home),
                    "CEO_HOME": str(self.tmp / "ceo"), "TZ": "UTC"}
        self.procs = []
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def tearDown(self):
        os.chmod(self.apps, 0o755)
        for proc in self.procs:
            proc.kill()
            proc.wait()
            proc.stdout.close()

    def serve(self, env, *args, shut=False, stderr=None):
        err = self.tmp / f"err{len(self.procs)}.log"
        log = open(err, "w")  # left empty when stderr names another; Ctrl-C is the child's own, even where the runner ignores it
        proc = subprocess.Popen([*(SHUT if shut else ()), sys.executable, "-B", str(TOOL), "--port", "0", *args],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log if stderr is None else stderr, text=True,
                                env=env, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        log.close()  # the child holds its own copy
        self.procs.append(proc)
        timer = threading.Timer(30, proc.kill)
        timer.start()
        line = proc.stdout.readline()
        timer.cancel()
        found = re.fullmatch(r"http://127\.0\.0\.1:([0-9]+)/\n", line)
        self.assertTrue(found, f"the server's first line is {line!r}, not its address; stderr: {err.read_text()}")
        return proc, int(found.group(1)), err

    def stop(self, proc):
        proc.kill()  # how it ends is outside the order; only what it wrote is read
        proc.wait(timeout=20)

    def wait(self, test, seconds=10):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if test():
                return True
            time.sleep(0.05)
        return test()

    def test_one_beat_makes_exactly_the_procedures_calls_in_every_scenario(self):
        self.assertEqual((phone.PORT, phone.SILENT_AFTER, phone.BEAT), (8791, 300, 60))
        self.assertEqual(phone.shape(8791), shape(8791), "the desk file is not the one the contract and Rhythm's CEO were told")
        self.assertEqual(len(scenarios(b"x" * 12)), 12)
        names = [s[0] for s in scenarios(json.dumps(shape(8791)).encode())]
        for kind, fails in (("statvfs", names), ("reopen", [n for n in names if n.startswith(("open EIO", "folder missing"))]),
                            ("rewrite", [n for n in names if n.startswith("write ENOSPC")])):  # the check refuses each planted wrong beat
            self.assertEqual([f.split(":")[0] for f in check(wrong(kind, phone), phone)], fails,
                             f"the check does not refuse a beat that makes {kind} exactly where it differs")
        self.assertEqual(check(phone.tell, phone), [], "a beat's calls are not exactly the procedure's")

    def test_a_beat_on_a_real_folder_overwrites_a_leftover_and_needs_only_write_and_search(self):
        desk, temp = self.apps / "kernel.json", self.apps / ".kernel.json.tmp"
        for mode, port in ((0o755, 8791), (0o300, 8792)):  # write and search only: no listing and no probing, so it takes the write
            desk.write_bytes(b"{}")  # before each beat, an old desk file and a failed beat's leftover: truncated and renamed over it
            temp.write_bytes(b"x" * 4000)
            leftover = temp.stat().st_ino
            os.chmod(self.apps, mode)
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertFalse(phone.tell(str(self.apps), port))
            os.chmod(self.apps, 0o755)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(json.loads(desk.read_bytes()), shape(port), f"the beat at mode {mode:o} wrote no fresh kernel.json")
            self.assertEqual(desk.stat().st_ino, leftover, f"the beat at mode {mode:o} did not rename the leftover over kernel.json")
            self.assertEqual(sorted(os.listdir(self.apps)), ["kernel.json"], "the temporary file was left")
        with redirect_stderr(io.StringIO()):
            self.assertTrue(phone.tell(str(self.tmp / "nowhere"), 8791), "a missing folder is not told to the caller")
        self.assertFalse((self.tmp / "nowhere").exists(), "a folder was made")

    def test_one_loop_answers_the_page_and_beats_between_requests(self):
        self.assertTrue(issubclass(phone.Server, HTTPServer) and not issubclass(phone.Server, socketserver.ThreadingMixIn),
                        "the server is not one plain HTTPServer")
        proc, port, err = self.serve({**self.env, "RHYTHM_APPS": str(self.apps)}, "--beat", "1")
        file = self.apps / "kernel.json"
        self.assertTrue(self.wait(file.exists, 5), "the first beat did not follow the address line")
        self.assertEqual(json.loads(file.read_text(encoding="utf-8")), shape(port))
        for _ in range(2):
            first = file.stat().st_mtime_ns
            with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
                s.sendall(f"GET / HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
                raw = b""
                while chunk := s.recv(65536):
                    raw += chunk
            self.assertEqual(raw.split(b" ", 2)[1], b"200", "the page was not answered between beats")
            self.assertTrue(self.wait(lambda: file.stat().st_mtime_ns > first, 5), "no beat came once its second had passed")
        self.stop(proc)

    def test_the_folder_is_rhythm_apps_when_set_and_not_empty_else_the_home_s_and_none_is_made(self):
        own = self.home / ".rhythm" / "apps"
        own.mkdir(parents=True)  # both exist, so a build that ignores RHYTHM_APPS fails here
        proc, port, err = self.serve({**self.env, "RHYTHM_APPS": str(self.apps)}, "--beat", "1")
        self.assertTrue(self.wait((self.apps / "kernel.json").exists), "RHYTHM_APPS's folder was not written")
        time.sleep(1.5)
        self.stop(proc)
        self.assertEqual(os.listdir(own), [], "the home's folder was written though RHYTHM_APPS names another")
        for env in ({**self.env}, {**self.env, "RHYTHM_APPS": ""}):
            proc, port, err = self.serve(env, "--beat", "1")
            self.assertTrue(self.wait((own / "kernel.json").exists), "the home's folder was not written")
            self.stop(proc)
            (own / "kernel.json").unlink()
        own.rmdir()
        (self.home / ".rhythm").rmdir()
        proc, port, err = self.serve({**self.env}, "--beat", "1")
        time.sleep(3.5)
        self.stop(proc)
        self.assertFalse((self.home / ".rhythm").exists(), "a desk folder was made where Rhythm has none")
        self.assertEqual(sum(".rhythm" in line for line in err.read_text().splitlines()), 1,
                         f"a missing desk folder was not said exactly once: {err.read_text()}")

    def test_beat_takes_ascii_digits_from_1_to_299_and_a_refused_start_writes_nothing(self):
        env = {**self.env, "RHYTHM_APPS": str(self.apps)}
        for text in ("1", "299", "0000299", "060"):
            proc, port, err = self.serve(env, "--beat", text)
            self.assertTrue(self.wait((self.apps / "kernel.json").exists), f"--beat {text} was not taken")
            self.stop(proc)
            (self.apps / "kernel.json").unlink()
        for text in ("0", "000", "300", "0300", "1000", "-1", "+5", " 5", "5 ", "٥", "1e2", "", "x"):
            done = subprocess.run([sys.executable, "-B", str(TOOL), "--port", "0", "--beat", text], stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, env=env, timeout=30)
            self.assertEqual((done.returncode, done.stdout, "--beat" in done.stderr), (2, "", True), f"--beat {text!r} was taken: {done.stderr}")
        with socket.socket() as held:
            held.bind(("127.0.0.1", 0))
            held.listen()
            done = subprocess.run([sys.executable, "-B", str(TOOL), "--port", str(held.getsockname()[1])], stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(os.listdir(self.apps), [], "a refused start wrote in the desk folder")

    def answer(self, port):
        """The status code of one GET / to the page on port."""
        with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
            s.sendall(f"GET / HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
            raw = b""
            while chunk := s.recv(65536):
                raw += chunk
        return raw.split(b" ", 2)[1]

    def test_a_beat_s_sentence_goes_to_stderr_alone_and_nowhere_when_stderr_is_shut(self):
        out, broken = io.StringIO(), io.StringIO()
        broken.close()
        with redirect_stdout(out):
            with mock.patch.object(sys, "stderr", None):  # what Python makes of an fd 2 shut at start
                phone.say("the desk folder is missing.")
            with redirect_stderr(broken):  # a stderr that fails
                phone.say("the desk folder is missing.")
        self.assertEqual(out.getvalue(), "", "a sentence went to stdout")
        (self.apps / "kernel.json").mkdir()  # a desk file that is a folder: each beat's rename fails, and is said
        for folder, said in ((self.tmp / "nowhere", "is not there"), (self.apps, "cannot be written")):
            for shut in (False, True):  # the first beat comes before the first request is answered
                proc, port, err = self.serve({**self.env, "RHYTHM_APPS": str(folder)}, "--beat", "1", shut=shut)
                self.assertEqual(self.answer(port), b"200")
                self.stop(proc)
                self.assertEqual(proc.stdout.read(), "", f"a sentence went to stdout, stderr {'shut' if shut else 'open'}")
                self.assertEqual(said in err.read_text(), not shut, f"stderr {'shut' if shut else 'open'}: {err.read_text()!r}")
        with socket.socket() as held:  # the refused port says its sentence the same way
            held.bind(("127.0.0.1", 0))
            held.listen()
            done = subprocess.run([*SHUT, sys.executable, "-B", str(TOOL), "--port", str(held.getsockname()[1])],
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", ""))

    def test_a_stderr_with_no_reader_or_shut_stops_no_page_and_changes_no_exit_status(self):
        def broken():  # a pipe's write end whose reader is gone: every write to it fails (EPIPE)
            reader, writer = os.pipe()
            os.close(reader)
            self.addCleanup(os.close, writer)
            return writer

        for args in (("--beat", "0"), ("--bogus",)):  # argparse's refusal keeps its exit 2
            done = subprocess.run([sys.executable, "-B", str(TOOL), "--port", "0", *args], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=broken(), env=self.env, timeout=30)
            self.assertEqual((done.returncode, done.stdout), (2, b""), f"{args} refused with a stderr that has no reader")
        (self.apps / "kernel.json").mkdir()  # a desk file that is a folder: each beat's rename fails, and is said
        for shut in (False, True):
            how = "shut" if shut else "with no reader"
            proc, port, err = self.serve({**self.env, "RHYTHM_APPS": str(self.apps)}, "--beat", "1", shut=shut,
                                         stderr=None if shut else broken())
            with socket.create_connection(("127.0.0.1", port), timeout=10) as gone:  # a client that resets: its request fails, said
                gone.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            time.sleep(1.5)  # a second beat, its failure said too
            self.assertEqual(self.answer(port), b"200", f"the page stopped answering, stderr {how}")
            proc.send_signal(signal.SIGINT)  # Ctrl-C: the page's own exit 0, nothing more on stdout
            self.assertEqual((proc.wait(timeout=20), proc.stdout.read()), (0, ""), f"how the page ended, stderr {how}")

    def test_the_check_refuses_a_probe_under_os_path_even_one_a_beat_hides_or_swallows(self):
        tell, names = phone.tell, [s[0] for s in scenarios(json.dumps(shape(8791)).encode())]

        def hidden(folder, port):  # the review's: getattr() with a default would hide a stand-in's AttributeError
            exists = getattr(phone.os.path, "exists", None)
            if exists is not None:
                exists(folder)
            return tell(folder, port)

        def swallowed(folder, port):  # a probe whose failure the beat swallows whole: only the record shows it
            with suppress(BaseException):
                phone.os.path.isdir(folder)
            return tell(folder, port)

        def set_one(folder, port):  # a name set, not read, and its failure swallowed too
            with suppress(BaseException):
                phone.os.path.sep = "/"
            return tell(folder, port)

        for beat, name in ((hidden, "os.path.exists"), (swallowed, "os.path.isdir"), (set_one, "os.path.sep")):
            failed = check(beat, phone)
            self.assertEqual([f.split(":")[0] for f in failed], names, f"the check does not refuse a beat that touches {name}")
            self.assertTrue(all(name in f for f in failed), f"refused, but not for {name}: {failed}")

    def test_the_real_folder_test_fails_a_beat_that_writes_no_fresh_kernel_json_at_either_mode(self):
        tell, real = phone.tell, "test_a_beat_on_a_real_folder_overwrites_a_leftover_and_needs_only_write_and_search"

        def mode(folder):
            with suppress(OSError):
                return stat.S_IMODE(os.stat(folder).st_mode)

        def skips(at):  # the review's at 0300, and the same at 0755: nothing written there, nothing said
            return lambda folder, port: False if mode(folder) == at else tell(folder, port)

        def keeps_old(folder, port):  # at 0300, the leftover removed and the old kernel.json kept
            if mode(folder) != 0o300:
                return tell(folder, port)
            os.unlink(os.path.join(folder, ".kernel.json.tmp"))
            return False

        def in_place(folder, port):  # at 0300, a fresh kernel.json written where it stands, not the leftover renamed over it
            if mode(folder) != 0o300:
                return tell(folder, port)
            with open(os.path.join(folder, "kernel.json"), "w", encoding="utf-8") as desk:
                json.dump(phone.shape(port), desk)
            os.unlink(os.path.join(folder, ".kernel.json.tmp"))
            return False

        for name, beat in (("skips 0300", skips(0o300)), ("skips 0755", skips(0o755)), ("keeps the old file", keeps_old),
                           ("writes in place", in_place)):
            with mock.patch.object(phone, "tell", beat):
                result = Desk(real).run()
            self.assertEqual((len(result.failures), len(result.errors)), (1, 0),
                             f"the real-folder test is not failed by a beat that {name}: {result.errors}")
        result = Desk(real).run()
        self.assertTrue(result.wasSuccessful(), f"the real-folder test fails the page's own beat: {result.failures + result.errors}")


if __name__ == "__main__":
    unittest.main()
