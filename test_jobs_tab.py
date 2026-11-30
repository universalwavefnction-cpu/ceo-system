"""The Jobs tab (order 476): model.js reads each status file's `jobs` as order 474 writes it and works each state out again
at the later of now and the file's own time; wall.js draws a Desk and a Jobs tab only when a job exists, jobs.js draws each
CEO's own jobs and each machine's once, and plan.js adds a CEO's own jobs to its page. Run in Node on invented files."""
import json
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from test_app import NODE, feed

UI = Path(__file__).resolve().parent / "app" / "ui"
SHOW = ("const {model} = await import(%s), {desk} = await import(%s), {plan} = await import(%s);"
        " const m = model(JSON.parse(process.argv[1]), Number(process.argv[2]));"
        " process.stdout.write(JSON.stringify({m, desk: desk(m, '', ''), jobs: desk(m, '', '', 'jobs'),"
        " plans: Object.fromEntries(m.ceos.map(one => [one.name, plan(one, '', false)]))}));")
MIN = 60


def row(job, state, due=None, grace=10, owner="north", host="mac", code=0, proof="", why="", start=-60):
    """One jobs row as order 474 writes it; times in seconds from the test's now."""
    return dict(job=job, owner=owner, host=host, schedule="every 5 min", grace=grace, state=state, due=due, start=start,
                end=None, exit=code, proof=proof, why=why)


@unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
class JobsTab(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder, self.now = Path(scratch.name), int(time.time())

    def at(self, seconds):
        return None if seconds is None else datetime.fromtimestamp(self.now + seconds, timezone.utc).isoformat()

    def status(self, name, read=60, jobs=None, host="mac"):
        """A status file read `read` seconds ago; jobs None leaves the key out, as a kernel before order 474 does."""
        one = dict(ceo=name, host=host, time=self.at(-read), last_tick=self.at(-read), status=dict(rows=[], agents=[]),
                   wave=dict(orders=[]), maps=[])
        stamped = lambda r: dict(r, **{key: self.at(r.get(key)) for key in ("due", "start", "end")}) if isinstance(r, dict) else r
        if isinstance(jobs, dict) and isinstance(jobs.get("rows"), list):
            jobs = dict(jobs, rows=[stamped(r) for r in jobs["rows"]])
        if jobs is not None:
            one["jobs"] = jobs
        (self.folder / f"{name}.json").write_text(json.dumps(one))

    def show(self, later=0):
        uri = lambda name: json.dumps((UI / name).as_uri())
        done = subprocess.run([NODE, "--input-type=module", "-e", SHOW % (uri("model.js"), uri("wall.js"), uri("plan.js")),
                               json.dumps(feed(self.folder)), str((self.now + later) * 1000)],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_no_job_anywhere_leaves_the_desk_and_every_page_as_without_jobs(self):
        self.status("north", jobs=dict(rows=[], error=None))
        self.status("older")
        seen = self.show()
        self.assertEqual(seen["m"]["jobs"], {"ceos": [], "machines": []})
        self.assertEqual([one["jobs"] for one in seen["m"]["ceos"]], [{"rows": [], "error": None}] * 2)
        self.assertNotIn("data-tab=", seen["desk"])
        self.assertEqual(seen["jobs"], seen["desk"])  # no tab to draw, whatever the view asks
        for page in seen["plans"].values():
            self.assertNotIn("data-jobs-of", page)

    def test_each_ceo_shows_its_own_jobs_and_each_machine_job_once_from_the_newest_reading(self):
        self.status("north", 60, dict(error=None, rows=[
            row("alpha", "on time", 3 * MIN, proof="pulled 10 of 10"), row("beta", "late", -3 * MIN),
            row("gamma", "missed", -25 * MIN, grace=1), row("house", "on time", 4 * MIN, owner="machine", proof="by north")]))
        self.status("south", 180, dict(error=None, rows=[
            row("delta", "failed", 26 * MIN, owner="south", code=3, proof="the disk is <full>"),
            row("epsilon", "not reported", owner="south", why="no heartbeat file", start=None),
            row("house", "on time", 4 * MIN, owner="machine", proof="by south")]))
        self.status("west", jobs=dict(rows=[], error="jobs.json cannot be read"), host="lab")
        seen = self.show()
        groups = {one["name"]: {r["job"]: r["state"] for r in one["rows"]} for one in seen["m"]["jobs"]["ceos"]}
        self.assertEqual(groups, {"north": {"alpha": "on time", "beta": "late", "gamma": "missed"},
                                  "south": {"delta": "failed", "epsilon": "not reported"}, "west": {}})
        self.assertEqual([(one["host"], [(r["job"], r["proof"]) for r in one["rows"]]) for one in seen["m"]["jobs"]["machines"]],
                         [("mac", [("house", "by north")])])
        tab = seen["jobs"]
        self.assertIn('data-tab="jobs" aria-pressed="true"', tab)
        self.assertIn('data-tab="jobs" aria-pressed="false"', seen["desk"])
        self.assertNotIn("data-tiles", tab)
        self.assertEqual(tab.count('data-job="house"'), 1)
        self.assertIn("the disk is &lt;full&gt;", tab)  # file text is escaped
        self.assertIn("last started never", tab)
        self.assertIn("jobs.json cannot be read", tab)
        self.assertIn('data-jobs-host="mac"><h2>machine · mac</h2>', tab)
        self.assertIn('data-jobs-of="north"', seen["plans"]["north"])
        self.assertNotIn('data-job="house"', seen["plans"]["north"])
        self.assertIn("jobs.json cannot be read", seen["plans"]["west"])

    def test_an_old_reading_escalates_and_never_shows_fresher(self):
        self.status("north", 60, dict(error=None, rows=[row("alpha", "on time", 3 * MIN), row("beta", "late", -3 * MIN),
                                                        row("delta", "failed", 26 * MIN, code=3)]))
        states = lambda seen: {r["job"]: r["state"] for r in seen["m"]["ceos"][0]["jobs"]["rows"]}
        self.assertEqual(states(self.show()), {"alpha": "on time", "beta": "late", "delta": "failed"})
        self.assertEqual(states(self.show(10 * MIN)), {"alpha": "late", "beta": "missed", "delta": "failed"})
        self.assertEqual(states(self.show(2 * 3600)), {"alpha": "missed", "beta": "missed", "delta": "missed"})
        # A clock behind the file's own time reads at the file's time, never earlier.
        self.assertEqual(states(self.show(-3600)), {"alpha": "on time", "beta": "late", "delta": "failed"})

    def test_what_cannot_be_read_is_said_never_shown_on_time(self):
        self.status("north", 60, dict(error=None, rows=[
            row("odd", "great", 3 * MIN), row("nodue", "on time", None), row("nograce", "on time", 3 * MIN, grace="ten"),
            row("half", "on time", 3 * MIN, grace=0.5),
            "a line", dict(owner="north")]))
        self.status("south", 60, dict(error="the file's own error", rows=[7]))
        self.status("east", 60, dict(rows="none", error=None))
        self.status("west", 60, ["a list"])
        seen = self.show()
        ceos = {one["name"]: one["jobs"] for one in seen["m"]["ceos"]}
        self.assertEqual({r["job"]: (r["state"], r["why"]) for r in ceos["north"]["rows"]},
                         {"odd": ("not reported", 'its state "great" is none the desk knows'),
                          "nodue": ("not reported", "its due time cannot be read"),
                          "nograce": ("not reported", "its grace is not whole minutes"),
                          "half": ("not reported", "its grace is not whole minutes")})
        self.assertEqual(ceos["north"]["error"], "a job row cannot be read")
        self.assertEqual(ceos["south"], {"rows": [], "error": "the file's own error"})
        for name in ("east", "west"):
            self.assertEqual(ceos[name], {"rows": [], "error": "the status file's jobs cannot be read"})
            self.assertIn("data-jobs-error", seen["plans"][name])
        self.assertNotIn('data-job-state="on time"', seen["jobs"])

    def test_a_huge_grace_and_any_fraction_of_a_second_read_as_the_board_writes_them(self):
        # 10**309 minutes is whole minutes to jobs.py; JSON.parse reads it as Infinity. Python 3.11 writes any fraction.
        self.status("north", 60, dict(error=None, rows=[row("huge", "on time", 3 * MIN, grace=10**309),
                                                        row("fine", "on time", 3 * MIN)]))
        path = self.folder / "north.json"
        written = json.loads(path.read_text())
        written["jobs"]["rows"][1]["start"] = self.at(-60)[:19] + ".1234+00:00"
        path.write_text(json.dumps(written))
        rows = {r["job"]: r for r in self.show()["m"]["ceos"][0]["jobs"]["rows"]}
        self.assertEqual((rows["huge"]["state"], rows["huge"]["why"]), ("on time", ""))
        self.assertEqual(rows["fine"]["start"], (self.now - 60) * 1000 + 123)


if __name__ == "__main__":
    unittest.main()
