"""The second counter, tools/recount.py: run as the pull runs it, it recounts a plan's share at the commit the status file
names and agrees with `ceo.py board` over every kind of order a map counts; tools/fleet.py puts it on each status file, and
the app's rules say agree, disagree or not checked. Scratch projects only: the real tools in subprocesses, the rules in Node."""
import html, json, os, re, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

from test_board_on_top import order
from test_fleet import SSH

KERNEL = Path(__file__).resolve().parent
TOOL = KERNEL / "tools" / "recount.py"
WANT = {"live": "intents/live.md", "stages": 3, "landed": 5, "all": 11}  # one, named twice: 2 of 3; two: 1 of 3; later: 0 of 2
SHOW = """import {readFileSync} from "node:fs"; import {model} from %s; import {desk} from %s;
const m = model(JSON.parse(readFileSync(0, "utf8")), Number(process.argv[1])), page = desk(m, "", "");
process.stdout.write(JSON.stringify(Object.fromEntries(m.ceos.map(one => [one.name, {check: one.check, map: one.map,
  card: page.split(`data-ceo="${one.name}"`)[1].split("</button>")[0]}]))));"""


class Recount(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.assertTrue(shutil.which("node"), "the app's rules run in Node")
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_NOSYSTEM": "1", "CEO_HOME": str(self.tmp / "home"), "GIT_AUTHOR_NAME": "t",
                    "GIT_AUTHOR_EMAIL": "t@t.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid",
                    "PYTHONDONTWRITEBYTECODE": "1"}
        self.repo = self.tmp / "shop"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.write(".gitignore", ".ceo/\n")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def write(self, path, text):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text, newline="")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def recount(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-I", str(TOOL), *args], cwd=cwd or self.repo, env=self.env,
                              capture_output=True, text=True, timeout=120)

    def counted(self, *args, **kw):
        done = self.recount(*args, **kw)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return json.loads(done.stdout)

    def counts(self, *args, **kw):
        found = self.counted(*args, **kw)
        return {key: found[key] for key in WANT}

    def refused(self, why):
        done = self.recount()
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertRegex(done.stderr, why)

    def agrees(self, live="intents/live.md", **want):
        """The board and the recount both count want of the live intent, and the card says checked."""
        want = dict(live=live, **want)
        seen = self.show({"shop": {**self.board(), "check": self.counted()}})["shop"]
        self.assertEqual((seen["check"]["recount"], seen["check"]["board"], seen["check"]["state"]), (want, want, "agree"))

    def board(self):
        done = subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "board", "--name", "shop", "--host", "here"],
                              cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def show(self, files):
        now = int(time.time())
        feed = dict(dir="", files=[dict(name=f"{name}.json", modified=now, text=json.dumps({**one, "ceo": name}))
                                   for name, one in files.items()])
        ui = [json.dumps((KERNEL / "app" / "ui" / name).as_uri()) for name in ("model.js", "wall.js")]
        done = subprocess.run(["node", "--input-type=module", "-e", SHOW % tuple(ui), "--", str(now * 1000)],
                              input=json.dumps(feed), capture_output=True, text=True, timeout=60)  # Linux: 128 KB an argument
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def project(self):
        """Orders landed by a merge, by hand and by a first round; cut, queued, merged only on a branch and never filed;
        a plan named twice, one not filed, a stage naming none and a closed intent. The commit main stands at."""
        for slug in ("001-landed", "002-by-hand", "003-cut", "004-queued", "005-first", "006-branch", "007-closed-only"):
            self.write(f"orders/{slug}.md", order(slug))
        self.write("orders/005-round-2.md", order("005", "\nORDER: 005\nROUND: 2\nREPLACES: orders/005-first.md\n"))
        self.write("orders/003-cut.cut", "Spent.\n")
        self.write("plans/one.md", "# One\n" + "".join(f"- orders/{slug}.md — It.\n" for slug in (
            "001-landed", "002-by-hand", "003-cut", "004-queued")))
        self.write("plans/two.md", "# Two\n- orders/005-round-2.md — Its round.\n- orders/006-branch.md — On a branch.\n"
                   "- orders/008-gone.md — Never filed.\n")
        self.write("plans/old.md", "# Old\n- orders/007-closed-only.md — Closed.\n")
        self.write("intents/live.md", "# Live\n\n## Map\n### First\n- plans/one.md — the first\n### Second\n- plans/two.md\n"
                   "- plans/one.md — again\n- plans/later.md — not filed\n  - A\n\n  - B\n### Proof\n- a department\n")
        self.write("intents/old.md", "# Old\n\n## Map\n### Gone\n- plans/old.md — closed\n")
        self.write("intents/old.closed", "Met.\n")
        self.commit("base")
        self.git("checkout", "-qb", "side")
        side = self.commit("never on main")
        self.git("checkout", "-q", "main")
        merged = self.commit("the merges")
        for slug, sha in (("001-landed", merged), ("005-first", merged), ("006-branch", side)):
            self.write(f".ceo/runs/{slug}/result.json", json.dumps(dict(state="done", merged=sha)))
        self.write(".ceo/landed-by-hand/002-by-hand", "")
        return merged

    def test_every_kind_of_order_is_counted_as_the_board_counts_it(self):
        merged = self.project()
        found, check = self.board(), self.counted("--at", merged)
        self.assertEqual((found["main"], check["main"], {key: check[key] for key in WANT}), (merged, merged, WANT))
        seen = self.show({"shop": {**found, "check": check}})["shop"]
        self.assertEqual((seen["check"]["state"], seen["check"]["board"], seen["check"]["recount"]), ("agree", WANT, WANT))
        self.assertIn('data-check="agree">checked ', seen["card"])
        self.assertEqual(self.counts(cwd=self.repo / "orders"), WANT, "it counts the project, wherever in it it runs")
        (self.repo / ".ceo/swept").mkdir()
        (self.repo / ".ceo/runs/001-landed/result.json").replace(self.repo / ".ceo/swept/001-landed")
        self.assertEqual(self.counts(), WANT, "a swept record still says its merge")

    def test_a_pick_lands_crlf_reads_alike_and_only_the_newest_rounds_cut_cuts(self):
        self.write("orders/001-mock.md", order("Mock"))
        self.write("orders/002-first.md", order("First"))
        self.write("orders/002-round-2.md", order("Again", "\nROUND: 2\nREPLACES: orders/002-first.md\n"))
        self.write("orders/002-first.cut", "Its round goes on.\n")
        self.write("orders/003-ends.md", order("Ends"))
        self.write("orders/003-round-2.md", order("Ends again", "\nROUND: 2\nREPLACES: orders/003-ends.md\n"))
        self.write("orders/003-round-2.cut", "Spent.\n")
        self.write("plans/a.md", "# A\r\n- orders/001-mock.md — M.\r\n- orders/002-first.md — F.\r\n- orders/003-ends.md — E.\r\n")
        self.write("intents/live.md", "# L\r\n\r\n## Map\r\n### One\r\n- plans/a.md — a\r\n## After\r\n### Not a stage\r\n")
        self.write(".ceo/runs/001-mock/result.json", json.dumps(dict(state="done", mocks=[{}], picked=1, branch="b")))
        self.write(".ceo/runs/002-first/result.json", "[" * 100000)
        self.commit("base")
        self.refused("^recount: .ceo/runs/002-first/result.json holds no record$")
        (self.repo / ".ceo/runs/002-first/result.json").unlink()
        self.assertEqual(self.counts(), {"live": "intents/live.md", "stages": 1, "landed": 1, "all": 2})
        seen = self.show({"shop": {**self.board(), "check": self.counted()}})["shop"]
        self.assertEqual((seen["check"]["state"], seen["check"]["why"]), ("agree", ""))

    def test_origins_main_is_read_and_what_cannot_be_counted_is_refused(self):
        merged = self.project()
        subprocess.run(["git", "init", "-q", "--bare", str(self.tmp / "o.git")], env=self.env, check=True)
        self.git("remote", "add", "origin", str(self.tmp / "o.git"))
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin")
        self.write("orders/004-queued.cut", "In the folder only.\n")
        local = self.commit("not pushed")
        self.assertEqual((self.board()["main"], self.counted()["main"], self.counts()), (merged, merged, WANT))
        for args, why in ((("--at", local), f"{local} is not on refs/remotes/origin/main"),
                          (("--at", "0" * 40), "is no commit of the project"), (("--at", "--all"), "is no commit"),
                          (("--at",), "usage: ")):
            done = self.recount(*args)
            self.assertEqual((done.returncode, done.stdout), (1, ""), args)
            self.assertRegex(done.stderr, "^recount: .*" + re.escape(why))
        empty = self.tmp / "empty"
        subprocess.run(["git", "init", "-q", str(empty)], env=self.env, check=True)
        done = self.recount(cwd=empty)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", "recount: the project has no main\n"))

    def test_nothing_unchecked_says_checked(self):
        self.project()
        found, check = self.board(), self.counted()
        without = {key: value for key, value in found.items() if key != "main"}
        files = {f"off-{key}": {**found, "check": {**check, key: check[key] + 1}} for key in WANT if key != "live"}
        files.update({"off-live": {**found, "check": {**check, "live": "intents/old.md"}}, "liveless": {
            **found, "check": {key: value for key, value in check.items() if key != "live"}}})
        files.update(absent=found, failed={**found, "check": {"why": "a <b> failed"}}, nameless={**without, "check": check},
                     other={**found, "check": {**check, "main": "0" * 40}}, words={**found, "check": {**check, "all": "11"}},
                     undated={**found, "check": {**check, "at": "soon"}}, junk={**found, "check": [check]},
                     half={**found, "check": {**check, "landed": 4.5}})
        for name, main in (("blank", " "), ("short", "a" * 12), ("listed", [check["main"]])):
            files[name] = {**found, "main": main, "check": {**check, "main": main}}
        ahead = {"title": "Proof", "state": "ahead"}  # an intent after the live one: the board's counts stay the recount's
        for name, stage in (("null-orders", {**ahead, "orders": None}), ("no-orders", ahead), ("null-row", {
                **ahead, "orders": [None]}), ("odd-state", {**ahead, "orders": [{"number": "009", "state": "Cut"}]})):
            files[name] = {**found, "maps": found["maps"] + [dict(open=True, stages=[stage])], "check": check}
        for name, more in (("null-stages", [dict(open=True, stages=None)]), ("null-stage", [dict(open=True, stages=[None])]),
                           ("unsaid", [dict(stages=[])]), ("null-intent", [None])):
            files[name] = {**found, "maps": found["maps"] + more, "check": check}
        for name, one in self.show(files).items():
            state = "disagree" if name.startswith("off-") else "none"
            self.assertEqual(one["check"]["state"], state, name)
            self.assertTrue(one["check"]["why"], name)
            self.assertIn(f'title="{one["check"]["why"]}" data-check="{state}">' + (
                "the counts disagree<" if state == "disagree" else "not checked<"), html.unescape(one["card"]))
            self.assertNotIn("<b> failed", one["card"])

    def test_a_record_that_cannot_be_read_is_refused_and_an_abbreviated_merge_is_read(self):
        merged = self.project()
        receipt, tombstone = self.repo / ".ceo/runs/001-landed/result.json", self.repo / ".ceo/swept/001-landed"
        receipt.unlink()
        for said, landed in ((merged[:12], 5), (merged[:12].upper(), 5), (merged[:3], 3), ("main", 3), ("0" * 12, 3),
                             ([], 3), ({}, 3)):
            self.write(".ceo/swept/001-landed", json.dumps(dict(merged=said)))
            self.assertEqual(self.counts(), {**WANT, "landed": landed}, said)
            self.agrees(**{**WANT, "landed": landed})
        self.write(".ceo/runs/001-landed/result.json", json.dumps(dict(merged=merged)))
        for path in (receipt, tombstone, self.repo / ".ceo/landed-by-hand"):
            mode = path.stat().st_mode
            path.chmod(0)
            try:
                if os.access(path, os.R_OK):
                    continue  # a runner that reads any file
                done = self.recount()
            finally:
                path.chmod(mode)
            self.assertEqual((done.returncode, done.stdout), (1, ""), path)
            self.assertRegex(done.stderr, "^recount: .*Permission denied")
        self.assertEqual(self.counts(), WANT)

    def test_a_record_that_holds_no_object_is_refused_and_an_empty_sweep_mark_is_read(self):
        merged = self.project()
        for path, good in ((".ceo/runs/001-landed/result.json", json.dumps(dict(merged=merged))),
                           (".ceo/swept/002-by-hand", "")):  # an old sweep left a bare mark
            for said in ('{"state":"done","merged":', "[]", "null", '"\\ud800', " "):
                self.write(path, said)
                self.refused(f"^recount: {path} holds no record$")
            self.write(path, good)
        self.assertEqual(self.counts(), WANT)
        self.write(".ceo/runs/001-landed/result.json", "")
        self.refused("holds no record")
        self.write(".ceo/runs/001-landed/result.json", json.dumps(dict(merged=merged)))
        self.write(".ceo/runs/007-closed-only/result.json", "{")  # an order no open map needs is never asked
        self.assertEqual(self.counts(), WANT)

    def test_an_order_stands_by_its_family_whatever_its_number_and_an_unfiled_one_lands_by_none(self):
        self.write("intents/live.md", "# L\n\n## Map\n### One\n- plans/a.md\n")
        replaces = "\nROUND: {}\nREPLACES: orders/{}.md\n"
        for slug, head in (("001-different", ""), ("002-first", ""), ("012-again", replaces.format(2, "002-first")),
                           ("003-first", ""), ("013-again", replaces.format(1, "003-first")), ("005-one", replaces.format(2, "004-gone")),
                           ("006-two", replaces.format(3, "004-gone")), ("007-first", "\nROUND: 4\n"),
                           ("017-again", replaces.format(1, "007-first")), ("007-other", "\nROUND: 2\n")):
            self.write(f"orders/{slug}.md", order(slug, head))
        self.write("orders/013-again.cut", "Spent.\n")
        self.write("orders/017-again.cut", "Spent.\n")  # the newest: it replaces the highest round
        self.write("plans/a.md", "# A\n" + "".join(f"- orders/{slug}.md — It.\n" for slug in (
            "001-listed", "002-first", "003-first", "005-one", "007-first")))
        merged = self.commit("base")
        for slug in ("001-different", "012-again", "006-two"):
            self.write(f".ceo/swept/{slug}", json.dumps(dict(merged=merged)))
        self.agrees(stages=1, landed=2, all=3)  # 001 is to land; 002 and 005 landed by their family; 003, 007 cut

    def test_a_filed_plan_still_needs_each_mapped_piece_none_of_its_orders_goes_by(self):
        self.write("orders/001-save.md", order("Save the receipt"))
        self.write("orders/002-send.md", order("Send it"))
        self.write("orders/002-send.cut", "Revised.\n")
        self.write("orders/003-again.md", order("Send it, revised", "\nRevises: orders/002-send.md\n"))
        self.write("orders/004-sum.md", order("Another title"))
        self.write("plans/a.md", "# A\n- orders/001-save.md\n- orders/003-again.md — Its revision.\n"
                   "- orders/004-sum.md after 001, 003 — the receipt is summed.\n")
        pieces = ["SAVE  the receipt.", "Send it", "The receipt is summed"]  # a title, a revised one's, a sentence
        mapped = "# L\n\n## Map\n### One\n- plans/a.md\n" + "".join(f"  - {piece}\n" for piece in pieces)
        self.write("intents/live.md", mapped)
        merged = self.commit("every piece filed")
        for slug in ("001-save", "003-again", "004-sum"):
            self.write(f".ceo/runs/{slug}/result.json", json.dumps(dict(state="done", merged=merged)))
        self.agrees(live="", stages=0, landed=0, all=0)  # every piece landed: the intent is finished, so closed and in no count
        [one] = self.board()["maps"]
        self.assertEqual((one["open"], one["closed"], one["stages"][0]["state"]), (False, "finished", "done"))
        self.write("intents/live.md", mapped + "  - File the receipt\n")
        self.commit("a piece no order goes by")
        self.agrees(stages=1, landed=3, all=4)  # a piece to land opens it again
        [stage] = (top := self.board()["maps"][0])["stages"]
        self.assertNotIn("closed", top)
        self.assertEqual((stage["state"], stage["done_at"], stage["plans"][0]["orders"]), ("running", None, 4))
        self.assertEqual([(one["number"], one["title"]) for one in stage["orders"] if one["state"] == "not filed"],
                         [(None, "File the receipt")])

    def test_a_fenced_comment_is_no_title_and_a_plan_that_cannot_be_read_keeps_its_sentences(self):
        self.write("orders/001-prepare.md", order("Prepare storage"))
        self.write("orders/002-save.md", "```bash\n# Send the receipt\n```\n\n" + order("Save the receipt"))
        self.write("orders/003-archive.md", order("Archive a copy"))
        self.write("plans/prep.md", "# Prep\n- orders/001-prepare.md\n")
        self.write("plans/a.md", "# A\n- orders/002-save.md\n- orders/003-archive.md after 001 — File the receipt\n")
        self.write("intents/live.md", "# L\n\n## Map\n### One\n- plans/a.md\n"
                   "  - Save the receipt\n  - Send the receipt\n  - File the receipt\n")
        merged = self.commit("both listed orders filed")
        for slug in ("002-save", "003-archive"):
            self.write(f".ceo/runs/{slug}/result.json", json.dumps(dict(state="done", merged=merged)))
        for filed in (True, False):  # then plans/a.md cannot be read: no filed plan lists the order it waits for
            with self.subTest(prerequisite_plan_filed=filed):
                if not filed:
                    (self.repo / "plans/prep.md").unlink()
                    self.commit("unfile the prerequisite's plan")
                self.agrees(stages=1, landed=2, all=3)
                [stage] = self.board()["maps"][0]["stages"]
                self.assertEqual([(one["number"], one["title"], one["state"]) for one in stage["orders"]], [
                    ("002", "Save the receipt", "landed"), ("003", "Archive a copy", "landed"),
                    (None, "Send the receipt", "not filed")])

    def test_a_sha256_merge_is_read_by_any_unique_first_digits(self):
        shutil.rmtree(self.repo / ".git")
        self.git("init", "-q", "-b", "main", "--object-format=sha256")
        merged = self.project()
        for said, landed in ((merged[:40], 5), (merged[:48], 5), (merged[:63].upper(), 5), (merged.upper(), 5), ("0" * 48, 3)):
            self.write(".ceo/runs/001-landed/result.json", json.dumps(dict(merged=said)))
            self.assertEqual(self.counts(), {**WANT, "landed": landed}, said)

    def test_the_pull_puts_the_recount_on_each_file_here_and_over_ssh(self):
        merged = self.project()
        home, bin_, old = self.tmp / "home", self.tmp / "bin", self.tmp / "old kernel"
        for folder in (home, bin_, old):
            folder.mkdir()
        (bin_ / "ssh").write_text(f"#!{sys.executable}\n{SSH}")
        (bin_ / "ssh").chmod(0o755)
        (old / "ceo.py").symlink_to(KERNEL / "ceo.py")  # a kernel that predates the recount, at a quoted path
        far = dict(host="far", ssh="far.example.com", folder=str(self.repo), python=sys.executable)
        (home / "fleet.json").write_text(json.dumps(dict(timeout=900, ceos=[
            dict(name="shop", host="here", folder=str(self.repo)), dict(far, name="far", kernel=str(KERNEL / "ceo.py")),
            dict(far, name="old", kernel=f"'{old}/ceo.py'")])))
        done = subprocess.run([sys.executable, "-B", str(KERNEL / "tools" / "fleet.py"), "pull"], cwd=self.tmp, text=True,
                              capture_output=True, timeout=900, env={
                                  **self.env, "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}",
                                  "FLEET_THERE": str(self.tmp), "FLEET_LOG": str(self.tmp / "ssh.log")})
        self.assertIn("3 of 3 CEOs pulled", done.stdout, done.stderr)
        files = {name: json.loads((home / "board" / f"{name}.json").read_bytes()) for name in ("shop", "far", "old")}
        for name in ("shop", "far"):
            self.assertEqual({key: files[name]["check"][key] for key in ("main", *WANT)}, {"main": merged, **WANT})
        self.assertEqual(list(files["old"]["check"]), ["why"])
        self.assertIn("recount.py", files["old"]["check"]["why"])
        self.assertEqual([one["check"]["state"] for one in self.show(files).values()], ["agree", "agree", "none"])

    def scene(self):
        """Six intents: one finished (merged, landed by hand, cut), one closed by hand, and four that must stay open:
        an order queued, a stage naming no plan, a mapped piece no order is filed for, a merge only on a branch."""
        for slug in ("001-merged", "002-by-hand", "003-cut", "004-merged", "005-queued", "006-merged", "007-merged",
                     "008-branch", "009-old"):
            self.write(f"orders/{slug}.md", order(slug))
        self.write("orders/003-cut.cut", "Spent.\n")
        plans = {"done": ("001-merged", "002-by-hand", "003-cut"), "live": ("004-merged", "005-queued"),
                 "sized": ("006-merged",), "owed": ("007-merged",), "branch": ("008-branch",), "old": ("009-old",)}
        for name, slugs in plans.items():
            self.write(f"plans/{name}.md", f"# {name}\n" + "".join(f"- orders/{slug}.md — It.\n" for slug in slugs))
        self.write("intents/done.md", "# Done\n\n## Map\n### One\n- plans/done.md — all of it\n")
        self.write("intents/live.md", "# Live\n\n## Map\n### One\n- plans/live.md — one queued\n")
        self.write("intents/unsized.md", "# Unsized\n\n## Map\n### Built\n- plans/sized.md — landed\n### Not sized\n- a department\n")
        self.write("intents/owed.md", "# Owed\n\n## Map\n### One\n- plans/owed.md — one more piece\n  - A piece no order is filed for\n")
        self.write("intents/branch.md", "# Branch\n\n## Map\n### One\n- plans/branch.md — merged off main\n")
        self.write("intents/old.md", "# Old\n\n## Map\n### One\n- plans/old.md — closed by hand\n")
        self.write("intents/old.closed", "Met.\n")
        self.commit("base")
        self.git("checkout", "-qb", "side")
        side = self.commit("never on main")
        self.git("checkout", "-q", "main")
        merged = self.commit("the merges")
        for slug, sha in (("001-merged", merged), ("004-merged", merged), ("006-merged", merged), ("007-merged", merged),
                          ("008-branch", side), ("009-old", merged)):
            self.write(f".ceo/runs/{slug}/result.json", json.dumps(dict(state="done", merged=sha)))
        self.write(".ceo/landed-by-hand/002-by-hand", "")

    def test_a_finished_intent_closes_by_itself_and_both_counters_leave_it_out(self):
        """An intent whose every stage is done and no family it lists may still land leaves the number by itself, as
        one closed by hand does; work still to land keeps one open; the two counters agree, and nothing is written."""
        self.scene()
        records = sorted(str(p.relative_to(self.repo)) for p in (self.repo / ".ceo").rglob("*"))
        found = self.board()
        said = {one["intent"]: (one["open"], one.get("closed")) for one in found["maps"]}
        self.assertEqual(said, {"intents/done.md": (False, "finished"), "intents/old.md": (False, "by hand"),
                                "intents/live.md": (True, None), "intents/unsized.md": (True, None),
                                "intents/owed.md": (True, None), "intents/branch.md": (True, None)},
                         "a finished intent is not closed by itself, or one with work still to land is")
        self.assertEqual([one["open"] for one in found["maps"]], [True] * 4 + [False] * 2, "the open come first")
        # Open, by path: branch 0 of 1 (running), live 1 of 2 (running), owed 1 of 2, unsized 1 of 1 over two stages; the
        # first running stage's intent is live, and the finished one, before live.md, is never it.
        self.agrees(live="intents/branch.md", stages=1, landed=0, all=1)
        self.write("orders/008-branch.cut", "Spent.\n")
        self.commit("the branch's order cut")
        self.agrees(stages=1, landed=1, all=2)  # branch.md now finished: live.md runs
        self.assertEqual(sorted(str(p.relative_to(self.repo)) for p in (self.repo / ".ceo").rglob("*")), records,
                         "closing wrote or deleted a record")
        self.assertEqual(self.git("status", "--porcelain"), "", "closing wrote a file in the project")

    def test_landed_means_merged_on_main_and_each_row_says_how(self):
        """Merged on main, by hand, a picked mock, merged only on a branch, merged and by hand, merged on the folder's
        main not yet pushed, and a piece not filed: each landed row says how, the recount splits alike, both agree."""
        slugs = ("001-merged", "002-by-hand", "003-mock", "004-branch", "005-both", "006-folder")
        for slug in slugs:
            self.write(f"orders/{slug}.md", order(slug))
        self.write("plans/p.md", "# P\n" + "".join(f"- orders/{slug}.md — It.\n" for slug in slugs))
        self.write("intents/live.md", "# Live\n\n## Map\n### One\n- plans/p.md — the plan\n  - A piece not filed\n")
        self.commit("base")
        self.git("checkout", "-qb", "side")
        side = self.commit("never on main")
        self.git("checkout", "-q", "main")
        merged = self.commit("the merges")
        subprocess.run(["git", "init", "-q", "--bare", str(self.tmp / "o.git")], env=self.env, check=True)
        self.git("remote", "add", "origin", str(self.tmp / "o.git"))
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin")
        folder = self.commit("on the folder's main, not pushed yet")
        for slug, sha in (("001-merged", merged), ("004-branch", side), ("005-both", merged), ("006-folder", folder)):
            self.write(f".ceo/runs/{slug}/result.json", json.dumps(dict(state="done", merged=sha)))
        self.write(".ceo/landed-by-hand/002-by-hand", "")
        self.write(".ceo/landed-by-hand/005-both", "")
        self.write(".ceo/runs/003-mock/result.json", json.dumps(dict(state="done", mocks=[{}], picked=1, branch="b")))
        found = self.board()
        self.assertEqual(found["main"], merged, "the board reads origin's main")
        [stage] = [one for one in found["maps"] if one["open"]][0]["stages"]
        rows = {row["title"]: (row["state"], row.get("how")) for row in stage["orders"]}
        self.assertEqual(rows, {"001-merged": ("landed", "merged"), "002-by-hand": ("landed", "by hand"),
                                "003-mock": ("landed", "mock"), "004-branch": ("held", None),
                                "005-both": ("landed", "merged"), "006-folder": ("landed", "merged"),
                                "A piece not filed": ("not filed", None)})
        self.assertEqual(self.counted("--at", merged)["how"], {"merged": 3, "by hand": 1, "mock": 1})
        self.agrees(stages=1, landed=5, all=7)

    def scoped(self):
        """Two intents signed in one commit. live: three pieces under a plan not yet filed, a stage naming a plan that
        draws nothing, one naming none; later the plan lists four orders, the fourth new, the third cut. edited: two
        pieces, one later dropped from the map with no order cut."""
        self.commit("before")
        self.write("intents/live.md", "# Live\n\n## Map\n### One\n- plans/p.md — the plan\n  - First\n  - Second\n  - Third\n"
                   "### Two\n- plans/q.md — later\n### Three\n- a department\n")
        self.write("intents/edited.md", "# Edited\n\n## Map\n### One\n- plans/e.md — its plan\n  - Alpha\n  - Beta\n")
        self.commit("Intents signed")
        slugs = ("001-first", "002-second", "003-third", "004-fourth")
        for slug in slugs:
            self.write(f"orders/{slug}.md", order(slug[4:].title()))
        self.write("plans/p.md", "# P\n" + "".join(f"- orders/{slug}.md — It.\n" for slug in slugs))
        self.write("orders/003-third.cut", "Not needed.\n")
        self.write("intents/edited.md", "# Edited\n\n## Map\n### One\n- plans/e.md — its plan\n  - Alpha\n")
        self.write(".ceo/runs/001-first/result.json", json.dumps(dict(state="done", merged=self.commit("filed, cut, edited"))))

    def scopes(self, found):
        return {one["intent"]: one.get("scope") for one in found["maps"] if one["open"]}

    def test_every_scope_change_is_counted_from_the_commit_that_signed_the_intent(self):
        """Signed 3, one order added and one cut; signed 2, a piece dropped from the map is cut: both counters alike, each
        adding up to the rows not cut now, and a stage that counts no row says it is not sized."""
        self.scoped()
        found, want = self.board(), {"intents/live.md": dict(signed=3, added=1, cut=1), "intents/edited.md": dict(signed=2, added=0, cut=1)}
        self.assertEqual(self.scopes(found), want)
        for one in found["maps"]:
            need = sum(row["state"] != "cut" for stage in one["stages"] for row in stage["orders"])
            self.assertEqual(one["scope"]["signed"] + one["scope"]["added"] - one["scope"]["cut"], need, one["intent"])
        self.assertEqual({one["intent"]: [stage["sized"] for stage in one["stages"]] for one in found["maps"]},
                         {"intents/live.md": [True, False, False], "intents/edited.md": [True]}, "an unsized stage says nothing")
        self.assertEqual(self.counted()["scopes"], want, "the second counter does not count the same scope")
        self.agrees(stages=3, landed=1, all=3)  # live.md's p.md runs; edited.md, its plan not filed, is ahead

    def test_a_shallow_history_that_cannot_name_the_signing_commit_says_no_scope(self):
        self.scoped()
        shallow = self.tmp / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", self.repo.as_uri(), str(shallow)], env=self.env, check=True)
        self.repo, want = shallow, {"intents/live.md": None, "intents/edited.md": None}
        self.assertEqual(self.scopes(self.board()), want, "a shallow clone's boundary is read as the signing commit")
        self.assertEqual(self.counted()["scopes"], want)


if __name__ == "__main__":
    unittest.main()
