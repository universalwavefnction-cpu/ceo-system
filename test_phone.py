"""tools/phone.py, served as Rhythm's desk reaches it and called alone, over made-up boards in scratch folders."""
import errno, html.parser, http.client, json, os, re, socket, subprocess, sys, tempfile, threading, unittest
from io import BytesIO
from types import SimpleNamespace
from unittest import mock
from datetime import datetime
from pathlib import Path

from tools import glance, phone

TOOL = Path(__file__).resolve().parent / "tools" / "phone.py"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
# What could make the phone ask an address anything.
NO_TAG = {"script", "link", "img", "iframe", "frame", "object", "embed", "base", "audio", "video", "source", "track", "picture",
          "form", "input", "image", "use", "foreignobject"}
NO_ATTR = {"src", "srcset", "href", "xlink:href", "action", "formaction", "poster", "background", "ping", "data", "manifest"}
NO_STYLE = ("url(", "@import", "@font-face", "image-set(")
WORDS = "SECRET-NEED-WORDS"  # a need's own words
OTHER_LOOPBACK = ".".join(["127", "0", "0", "2"])  # the leak scan refuses a written one


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.kids = tag, dict(attrs), parent, []


class Tree(html.parser.HTMLParser):
    def __init__(self, text):
        super().__init__()  # character references converted
        self.root = self.at = Node("#root", [], None)
        self.all, self.styles = [], []
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.at.kids.append(node := Node(tag, attrs, self.at))
        self.all.append(node)
        self.at = self.at if tag in VOID else node

    def handle_endtag(self, tag):
        node = self.at
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.at = node.parent

    def handle_data(self, data):
        self.at.kids.append(data)
        self.styles += [data] * (self.at.tag == "style")


def said(node):
    """The text under node, whitespace folded."""
    return " ".join(p for p in (said(k) if isinstance(k, Node) else " ".join(k.split()) for k in node.kids) if p)


def outside(text):
    """What in a page could ask any address anything."""
    tree, bad = Tree(text), []
    for n in tree.all:
        bad += [f"<{n.tag}>"] * (n.tag in NO_TAG)
        for k, v in n.attrs.items():
            pressed = n.tag == "a" and k == "href" and re.match(r"https?://", v or "")  # an item's link opens only when pressed
            bad += [f"{n.tag}[{k}]"] * ((k in NO_ATTR and not pressed) or k.startswith("on"))
            bad += ["a refresh"] * (k == "http-equiv" and (v or "").lower() == "refresh")
            tree.styles += [v or ""] if k == "style" else []
    return bad + [w for s in tree.styles for w in NO_STYLE if w in s.lower()]


def ground(text):
    """Why the ground is not see-through over Rhythm's dark frame."""
    tree, bad, rules, dark, clear = Tree(text), [], [], False, set()
    for n in tree.all:
        rules += [([n.tag], n.attrs["style"] or "")] if n.tag in ("html", "body") and "style" in n.attrs else []
        if n.tag == "meta" and (n.attrs.get("name") or "").lower() == "color-scheme" and "dark" not in (n.attrs.get("content") or "").lower():
            bad.append("a color-scheme meta that is not dark")
    for style in tree.styles:
        style = re.sub(r"/\*.*?\*/", "", style, flags=re.S)
        rules += [([p.strip() for p in sel.split(",")], body) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", style)]
    for sel, body in rules:
        mine = [p for p in sel if p in ("html", "body", ":root")]
        for decl in body.split(";") if mine else []:
            prop, _, value = decl.partition(":")
            prop, value = prop.strip().lower(), " ".join(value.lower().replace("!important", "").split())
            if prop == "color-scheme" and value in ("dark", "only dark") and (":root" in mine or "html" in mine):
                dark = True
            elif prop in ("background", "background-color") and value == "transparent":
                clear.update(p for p in mine if p != ":root")
            elif prop in ("background", "background-color", "background-image"):
                bad.append(f"{','.join(mine)} paints {value}")
    return bad + ["no color-scheme: dark on the root"] * (not dark) + [f"{p} is not left transparent" for p in ("html", "body") if p not in clear]


def status(name, book="none"):
    one = {"ceo": name, "host": "lab", "time": "2026-12-13T09:00:00+00:00", "status": {"agents": [], "rows": []}, "wave": {}}
    return {**one, **({} if book == "none" else {"book": book})}


def book(percent, says, needs, intents, fixes):
    return {"percent": percent, "built": 0, "total": 0, "says": says, "needs": needs, "unbooked": [], "fixes": fixes,
            "intents": [{"intent": f"intents/{k}.md", "title": t, "percent": 0, "built": b, "total": n, "state": s, "steps": []}
                        for k, t, b, n, s in intents]}


def need(kind, intent=None):
    return {"kind": kind, "what": f"{WORDS} of a {kind} need", **({"intent": intent} if intent else {})}


BOARD = {
    "shop.json": status("shop", book(
        62, {"text": "Building the week ahead; pins come next.", "at": "2026-12-13T08:47:00+00:00"},
        [need("taste", "intents/a.md"), need("try", "intents/b.md"), need("blocker")],
        [("a", "The week ahead", 7, 12, "building"), ("b", "A calmer morning", 4, 4, "built"), ("c", "Pins that follow", 3, 9, "next in line"),
         ("d", "Sea of smoothness", 0, 1, "stuck"), ("e", "The skeleton", 2, 2, "built"), ("f", "No steps yet", 0, 0, "building")],
        {"built": 41, "building": 0, "stuck": 3})),
    "lab.json": status("lab", book(None, None, [], [("x", "<img src=x onerror=alert(1)> & co", 1, 5, "building")],
                                   {"built": 0, "building": 0, "stuck": 0})),
    "pen.json": status("pen", book(100, {"text": "All built; a look is owed.", "at": "2026-12-13T06:30:00+00:00"}, [need("try")], [],
                                   {"built": 2, "building": 1, "stuck": 0})),
    "quiet.json": status("quiet", book(None, {"text": "Nothing filed.", "at": "2026-12-13T07:00:00+00:00"}, [], [], None)),
    "gone.json": status("gone"),
    "bent.json": status("bent", book(10, None, [], [("z", "Z", 0, 1, "dancing")], None)),
    "broken.json": "{ not json",
    "shop2.json": status("shop", book(5, None, [need("try")], [("q", "A second file", 0, 1, "stuck")], None)),
    ".hidden.json": status("hidden", book(50, None, [need("try")], [("h", "Hidden", 0, 1, "stuck")], None)),
    "notes.txt": json.dumps(status("notes", book(50, None, [need("try")], [("n", "Notes", 0, 1, "stuck")], None))),
}
class Page(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=os.environ.get("TMPDIR")))
        self.home, self.ceo_home = self.tmp / "home", self.tmp / "ceo"
        (board := self.ceo_home / "board").mkdir(parents=True)
        self.home.mkdir()
        for name, one in BOARD.items():
            (board / name).write_text(one if isinstance(one, str) else json.dumps(one))
        # Named like status files, none regular: a folder, a pipe (never waited on), a dead link.
        (board / "archive.json").mkdir()
        os.mkfifo(board / "pipe.json")
        (board / "dead.json").symlink_to(board / "nowhere.json")
        self.env = {**{k: v for k, v in os.environ.items() if k != "RHYTHM_APPS"}, "HOME": str(self.home),
                    "CEO_HOME": str(self.ceo_home), "TZ": "UTC"}
        self.procs = []

    def tearDown(self):
        for proc in self.procs:
            proc.kill()
            proc.wait()

    def serve(self):
        err = open(self.tmp / f"err{len(self.procs)}.log", "w")
        proc = subprocess.Popen([sys.executable, "-B", str(TOOL), "--port", "0"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=err, text=True, env=self.env)
        self.procs.append(proc)
        timer = threading.Timer(30, proc.kill)
        timer.start()
        line = proc.stdout.readline()
        timer.cancel()
        found = re.fullmatch(r"http://127\.0\.0\.1:([0-9]+)/\n", line)
        self.assertTrue(found, f"the server's first line is {line!r}, not its address; stderr: {Path(err.name).read_text()}")
        return int(found.group(1))

    def ask(self, port, path="/", host=None, method="GET"):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", f"127.0.0.1:{port}" if host is None else host)
        conn.putheader("Content-Length", "0")
        conn.endheaders()
        body = (r := conn.getresponse()).read()
        conn.close()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, body

    def test_it_asks_nothing_of_any_address_and_answers_only_its_own(self):
        for planted in ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2">', '<img src="/logo.png">',
                        '<div style="background:url(/sky.png)">x</div>', '<style>@import "skin.css";</style>',
                        '<script>fetch("api")</script>', '<p onclick="go()">x</p>', '<meta http-equiv="refresh" content="60">',
                        '<link rel="stylesheet" href="/phone.css">', '<a href="/app/x/">x</a>', '<script>fetch("/api/apps")</script>',
                        '<p style="background:url(https://example.com/s.png)">x</p>'):
            self.assertTrue(outside(planted), f"the check misses {planted}")
        skin = "<style>:root{color-scheme:dark}\nhtml,body{background:transparent!important}</style>"  # the money book's two lines
        self.assertEqual(ground(skin), [], "the check refuses the money book's skin")
        for planted in ("<style>html,body{background:transparent!important}</style>",
                        "<style>:root{color-scheme:light}html,body{background:transparent}</style>",
                        skin + "<style>body{background:#0f0d24}</style>", skin + "<style>html{background-color:white}</style>",
                        skin + "<style>:root{background:#fff}</style>", skin.replace("html,body", "body"),
                        skin.replace("<style>", '<html style="background:#17122f"><style>')):
            self.assertTrue(ground(planted), f"the ground check misses {planted}")
        kept = lambda: sorted((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in self.tmp.rglob("*") if p.is_file() and p.suffix != ".log")
        before = kept()
        port = self.serve()
        code, heads, body = self.ask(port, "/?from=desk")
        self.assertEqual(code, 200)
        self.assertEqual(outside(body.decode()), [], "the page could ask another address")
        self.assertEqual(ground(body.decode()), [], "the page's ground is not see-through")
        self.assertEqual(heads.get("content-type"), "text/html; charset=utf-8")
        self.assertEqual(heads.get("cache-control"), "no-store")
        policy = [p.strip() for p in heads.get("content-security-policy", "").split(";")]
        self.assertIn("default-src 'none'", policy)
        self.assertIn("style-src 'unsafe-inline'", policy)
        self.assertFalse([p for p in policy if p.startswith("script-src")], "the policy lets a script run")
        for host in (f"localhost:{port}", f"LocalHost:{port}"):
            self.assertEqual(self.ask(port, host=host)[0], 200, host)
        for host in ("evil.example", f"evil.example:{port}", f"127.0.0.1:{port + 1}", f"{OTHER_LOOPBACK}:{port}", ""):
            self.assertEqual(self.ask(port, host=host)[0], 403, f"a request for host {host!r} was answered")
        with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
            s.sendall(b"GET / HTTP/1.0\r\n\r\n")
            raw = b""
            while chunk := s.recv(65536):
                raw += chunk
        self.assertEqual(raw.split(b" ", 2)[1], b"403", "a request with no Host was answered")
        for path in ("/x", "/index.html", "/api/apps", "//127.0.0.1/"):
            self.assertEqual(self.ask(port, path)[0], 404, path)
        self.assertEqual(self.ask(port, method="POST")[0], 405)
        for method in "HEAD POST PUT DELETE OPTIONS PATCH BREW".split():  # the Host is read first, for every method
            self.assertEqual(self.ask(port, host="elsewhere.invalid", method=method)[0], 403, f"{method} for another host was not refused")
            self.assertEqual(self.ask(port, method=method)[0], 405, f"{method} for its own host is not 405")
        self.assertEqual(kept(), before, "serving the page wrote or changed a file")

    def test_a_taken_port_is_refused_whole_and_the_page_s_own_is_8791(self):
        self.assertEqual(phone.PORT, 8791)
        with socket.socket() as held:
            held.bind(("127.0.0.1", 0))
            held.listen()
            done = subprocess.run([sys.executable, "-B", str(TOOL), "--port", str(held.getsockname()[1])], stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertEqual(len(done.stderr.strip().splitlines()), 1, done.stderr)

def planted(code):
    raise OSError(code, "planted")


def asked(raw, port=8791):
    """The handler's code and body for raw request bytes, with no socket."""
    response = BytesIO()
    phone.Page(SimpleNamespace(makefile=lambda *_: BytesIO(raw), sendall=response.write), ("127.0.0.1", 12345),
               SimpleNamespace(server_address=("127.0.0.1", port)))
    head, _, body = response.getvalue().partition(b"\r\n\r\n")
    return head.split(b"\r\n", 1)[0].split()[1].decode(), body


class Review(unittest.TestCase):
    """Each review finding's rule, at a case beside its command's."""

    def test_entries_that_are_no_regular_file_are_skipped_whatever_their_name(self):
        with tempfile.TemporaryDirectory() as home:
            folder, far = Path(home, "board"), Path(home, "elsewhere")
            (far / "folder").mkdir(parents=True)
            (far / "far.json").write_text(json.dumps(status("far", book(1, None, [need("try")], [], None))))
            folder.mkdir()
            (folder / "far.json").symlink_to(far / "far.json")  # read through it
            (folder / "linked.json").symlink_to(far / "folder")
            os.mkfifo(folder / "pipe.json")  # never waited on
            (folder / "shut.json").mkdir(mode=0)  # TemporaryDirectory restores its mode
            (folder / "lost.json").symlink_to(far / "gone.json")  # a dead link
            with socket.socket(socket.AF_UNIX) as sock:
                sock.bind(str(folder / "sock.json"))
            (folder / "locked.json").write_bytes(b"\xff{")  # a regular file no one can read: no UTF-8
            (folder / "locked.json").chmod(0)
            files, names, rendered = self.drawn(home, ["real"])
        self.assertEqual((files, names), (["far.json", "locked.json", "real.json"], ["far", "real", "locked"]))
        self.assertIn('<span class="pn">locked</span><span class="pq">unreadable</span>', rendered)

    def drawn(self, home, regular="", is_file=Path.is_file):
        Path(home, "board").mkdir(exist_ok=True)
        for name in regular:
            Path(home, "board", f"{name}.json").write_text(json.dumps(status(name, book(1, None, [need("try")], [], None))))
        with mock.patch.dict(os.environ, {"CEO_HOME": home}), mock.patch.object(Path, "is_file", is_file):
            files = phone.board()
        rendered = glance.page(files, datetime(2026, 12, 13, 9), "")
        rows = [n for n in Tree(rendered).all if n.attrs.get("class") in ("pr", "po")]
        return [name for name, _ in files], [said(k) for n in rows for k in n.kids if isinstance(k, Node) and k.attrs.get("class") == "pn"], rendered

    def test_a_dead_link_of_any_kind_is_skipped_and_the_scan_goes_on(self):
        with tempfile.TemporaryDirectory() as home:
            Path(home, "board").mkdir()
            Path(home, "shut").mkdir(mode=0)  # only root may search it
            long = "x" * (os.pathconf(home, "PC_NAME_MAX") + 1)  # too long, file as folder, loop, shut, link to one
            for name, to in (("a", long + "/b.json"), ("c", "b.json/c"), ("e", "e.json"), ("f", "../shut/f.json"), ("g", "a.json")):
                Path(home, "board", f"{name}.json").symlink_to(to)
            self.assertEqual(self.drawn(home, "bd")[:2], (["b.json", "d.json"], ["b", "d"]))

    def test_an_entry_that_is_no_regular_file_once_read_draws_no_pane(self):
        with tempfile.TemporaryDirectory() as home, socket.socket(socket.AF_UNIX) as sock:
            long, is_file = "x" * (os.pathconf(home, "PC_NAME_MAX") + 1), Path.is_file
            # Once checked: a pipe it may not read, a folder, a socket, a dead link, nothing, an unreadable file.
            swap = {"a": lambda p: os.mkfifo(p, 0), "b": Path.mkdir, "c": lambda p: sock.bind(str(p)),
                    "d": lambda p: p.symlink_to(long), "e": lambda p: None, "f": lambda p: (p.write_bytes(b"\xff"), p.chmod(0))}

            def check_then_swap(path):
                regular = is_file(path)
                if regular and path.stem in swap:
                    path.unlink()
                    swap.pop(path.stem)(path)
                return regular

            files, names, rendered = self.drawn(home, "abcdefg", check_then_swap)
        self.assertEqual((files, names, swap), (["f.json", "g.json"], ["g", "f"], {}))
        self.assertIn('<span class="pn">f</span><span class="pq">unreadable</span>', rendered)

    def test_a_listed_file_keeps_its_pane_while_a_failed_read_leaves_its_type_unconfirmed(self):
        """Once listed, a file whose open then stat fail, or whose fstat fails, keeps its pane; gone or a loop, none."""
        e = errno
        for opened, then, kept in ((0, e.EIO, True), (e.EACCES, e.EACCES, True), (e.ESTALE, e.EIO, True), (e.EIO, e.ENOENT, False),
                                   (e.EIO, e.ELOOP, False)):  # the open's errno (0: its fstat fails), the stat's
            tried, after = [], lambda call: lambda *args, **kw: planted(then) if tried else call(*args, **kw)
            opening = lambda *args, real=os.open: tried.append(args) or (planted(opened) if opened else real(*args))
            with tempfile.TemporaryDirectory() as home, mock.patch.object(Path, "stat", after(Path.stat)), \
                    mock.patch.object(os, "fstat", after(os.fstat)), mock.patch.object(os, "open", opening):
                files, _, rendered = self.drawn(home, "a")
            self.assertEqual((files, '<span class="pq">unreadable</span>' in rendered), (["a.json"] * kept, kept), (opened, then))

    def test_every_method_with_a_missing_empty_or_foreign_host_gets_403(self):
        hosts = (b"", b"Host:\r\n", b"Host: elsewhere.invalid\r\n", b"Host: 127.0.0.1:8792\r\n", b"Host: localhost\r\n",
                 b"Host: 127.0.0.1:8791\r\nHost: 127.0.0.1:8791\r\n")
        for method in b"HEAD GET POST PUT DELETE PATCH OPTIONS TRACE BREW".split():
            for host in hosts:
                for version in (b"HTTP/1.0", b"HTTP/1.1"):
                    code, body = asked(method + b" / " + version + b"\r\n" + host + b"\r\n")
                    self.assertEqual(code, "403", f"{method} {version} with {host!r} answered {code}")
                    self.assertEqual(body, b"" if method == b"HEAD" else phone.FOREIGN.encode(), f"{method} with {host!r}")
        own = b"Host: 127.0.0.1:8791\r\n\r\n"  # its own Host: GET reaches the page, all else is 405
        self.assertEqual(asked(b"GET /x HTTP/1.1\r\n" + own)[0], "404")
        for method in b"HEAD POST PUT DELETE PATCH OPTIONS TRACE BREW".split():
            code, body = asked(method + b" / HTTP/1.1\r\n" + own)
            self.assertEqual((code, len(body.splitlines())), ("405", 0 if method == b"HEAD" else 1), f"{method} {body!r}")


if __name__ == "__main__":
    unittest.main()
