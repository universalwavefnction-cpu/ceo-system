"""The book's needs list holds only taste, blocker or try, enforced at book.need_row; a built intent asks for one try,
its CEO's own, never a per-proof Proof owed row; and app, menu bar and the glance render the three kinds."""
import importlib.util
import json
import os
import re
import subprocess
import unittest
from datetime import datetime
from pathlib import Path

import book
from test_ceo import USED, hand, order_text
from test_tick import TickCase
from tools import glance

ROOT = Path(__file__).resolve().parent
UI = ROOT / "app" / "ui"


def order(title, serves):
    return order_text("test -f built", title=title).replace("\n## Goal", f"\n\nServes: {serves}\n\n## Goal", 1)


class NeedKinds(TickCase):
    def file(self, files, message="filed"):
        for rel, text in files.items():
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / rel).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def land(self, *slugs):
        self.git("commit", "-q", "--allow-empty", "-m", "landed " + " ".join(slugs))
        sha = self.git("rev-parse", "HEAD")
        for slug in slugs:
            self.run_dir(slug).mkdir(parents=True, exist_ok=True)
            (self.run_dir(slug) / "result.json").write_text(json.dumps(dict(order=f"orders/{slug}.md", state="done", merged=sha)))

    def board(self):
        done = self.ceo("board", "--name", "repo", "--host", "here")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_only_taste_blocker_and_try_are_accepted_at_the_single_gate(self):
        self.assertEqual(book.NEEDS, ("taste", "blocker", "try"))
        sha, at = "a" * 40, "2026-12-16T00:00:00+00:00"
        row = book.need_row("taste", 1, "Pick layout", at, sha, "intents/a.md")
        self.assertEqual(list(row), ["need", "id", "what", "intent", "at", "main"])
        plain = book.need_row("blocker", 2, "Add key", at, sha)
        self.assertEqual(list(plain), ["need", "id", "what", "at", "main"])
        self.file({"intents/live.md": "# Live\n\n## Map\n### All\n- plans/live.md — live\n  - Step #p1\n"})
        base = self.git("rev-parse", "main")
        for bad in ("eye", "login", "word", "coffee", "", "say"):
            with self.assertRaises(book.Refused) as ctx:
                book.need_row(bad, 1, "Nope", at, sha)
            self.assertIn("taste, blocker or try", str(ctx.exception))
            with self.assertRaises(book.Refused) as ctx2:
                book.write(self.repo, bad, ["Nope"])
            self.assertIn("taste, blocker or try", str(ctx2.exception))
            res = self.ceo("need", bad, "Nope")
            self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
            self.assertIn("taste, blocker or try", res.stderr)
        self.assertEqual(self.git("rev-parse", "main"), base, "a refused need moved main")
        for words in (("need", "taste", "Pick the layout"), ("need", "blocker", "Add the live key"), hand(self, "Try staging")):
            res = self.ceo(*words, "--intent", "intents/live.md")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual([(n["id"], n["kind"], n["intent"]) for n in self.board()["book"]["needs"]],
                         [(1, "taste", "intents/live.md"), (2, "blocker", "intents/live.md"), (3, "try", "intents/live.md")])

    def test_built_intents_get_one_try_row_never_proof_owed_and_handle_zero_proofs_dropped_and_existing(self):
        checkout = (
            "# Checkout\n\nOpen: http://127.0.0.1:8791/\n\n## Map\n### Build\n- plans/checkout.md — checkout\n"
            "  - Cart totals #p1\n  - Receipt view #p2\n"
            "- Totals match on mobile #q1\n- Receipt prints cleanly #q2\n- Refund emails send #q3\n"
        )
        zero_proof = "# Clean App\n\nTry:   run   ./app  \n\n## Map\n### All\n- plans/clean.md — clean\n  - One step #p1\n"
        default_open = "# Plain App\n\n## Map\n### All\n- plans/plain.md — plain\n  - Only step #p1\n- A proof #q1\n"
        all_dropped = "# Dropped\n\n## Map\n### All\n- plans/dropped.md — dropped\n  - ~~Never built~~ #p1\n- Unused proof #q1\n"
        has_try = "# Already Tried\n\n## Map\n### All\n- plans/tried.md — tried\n  - Built step #p1\n- Proof #q1\n"
        self.file({
            "intents/checkout.md": checkout,
            "plans/checkout.md": "# Checkout\n- orders/001-cart.md\n- orders/002-receipt.md\n",
            "orders/001-cart.md": order("Cart totals", "intents/checkout.md #p1 finishes"),
            "orders/002-receipt.md": order("Receipt view", "intents/checkout.md #p2 finishes"),
            "intents/clean.md": zero_proof,
            "plans/clean.md": "# Clean\n- orders/003-clean.md\n",
            "orders/003-clean.md": order("One step", "intents/clean.md #p1 finishes"),
            "intents/plain.md": default_open,
            "plans/plain.md": "# Plain\n- orders/004-plain.md\n",
            "orders/004-plain.md": order("Only step", "intents/plain.md #p1 finishes"),
            "intents/dropped.md": all_dropped,
            "intents/tried.md": has_try,
            "plans/tried.md": "# Tried\n- orders/005-tried.md\n",
            "orders/005-tried.md": order("Built step", "intents/tried.md #p1 finishes"),
        })
        self.assertEqual(self.ceo(*hand(self, "Already waiting for you", "--intent", "intents/tried.md")).returncode, 0)
        self.land("001-cart", "002-receipt", "003-clean", "004-plain", "005-tried")
        self.idle_tick()  # all-dropped closes immediately with no trial; built intents wait for passing trials and use
        self.assertEqual(subprocess.run(["git", "cat-file", "-e", "main:intents/dropped.closed"], cwd=self.repo, env=self.env, capture_output=True).returncode, 0)
        for path, how, saw in (
            ("intents/checkout.md", "http://127.0.0.1:8791/", "Cart totals and receipt worked."),
            ("intents/clean.md", "run ./app", "Clean app started."),
            ("intents/plain.md", "open intents/plain.md", "Plain app started."),
            ("intents/tried.md", "open intents/tried.md", "Tried app started."),
        ):
            for key in {"intents/checkout.md": ("#q1", "#q2", "#q3"), "intents/clean.md": ()}.get(path, ("#q1",)):
                self.assertEqual(self.ceo("proof", path, key, "true").returncode, 0)
            self.assertNotEqual(subprocess.run(["git", "cat-file", "-e", f"main:{path[:-3]}.closed"], cwd=self.repo, env=self.env, capture_output=True).returncode, 0)
            trials = self.repo / ".ceo" / "trials"
            trials.mkdir(parents=True, exist_ok=True)
            trial = trials / f"{Path(path).stem}.json"
            trial.write_text(json.dumps({
                "intent": path, "main": self.git("rev-parse", "main"), "at": "2026-12-16T00:00:00+00:00",
                "runs": True, "valid": True, "how_to_open": how, "saw": saw,
                "broken": [], "proof_cmd": "", "error": "", "fix_order": "",
            }))
            used = self.ceo(*hand(self, f"{Path(path).stem} — ready for you to try", "--intent", path))
            self.assertEqual(used.returncode, 0, used.stderr)
            tick = self.idle_ceo("tick")
            closed = subprocess.run(["git", "cat-file", "-e", f"main:{path[:-3]}.closed"], cwd=self.repo, env=self.env, capture_output=True)
            if tick.returncode != 0 or closed.returncode != 0:
                out = "" if tick.stdout is None else tick.stdout
                err = "" if tick.stderr is None else tick.stderr
                try:
                    trial_text = trial.read_text(encoding="utf-8", errors="replace")
                except FileNotFoundError:
                    trial_text = "none (file not found)"
                except OSError as exc:
                    trial_text = f"unreadable ({exc})"
                try:
                    entry = next((one for one in self.board()["book"]["intents"] if one.get("intent") == path), None)
                    board_text = json.dumps(entry)
                except Exception as exc:
                    board_text = f"unavailable ({exc})"
                log = subprocess.run(["git", "log", "-n", "8", "--no-show-signature", "--format=%H %cI %s", "main", "--"],
                                     cwd=self.repo, env=self.env, capture_output=True, encoding="utf-8", errors="replace")
                commits = log.stdout.rstrip("\n") if log.returncode == 0 else f"git log failed ({log.returncode}): {log.stderr.strip()}"
                detail = (
                    f"{path} (tick exit {tick.returncode}, closed exit {closed.returncode})\n"
                    f"pass stdout:\n{out}\n"
                    f"pass stderr:\n{err}\n"
                    f"trial ({trial.relative_to(self.repo)}):\n{trial_text}\n"
                    f"board intent:\n{board_text}\n"
                    f"main last 8 commits:\n{commits}"
                )
                self.assertEqual(tick.returncode, 0, detail)
                self.assertEqual(closed.returncode, 0, detail)
        status = self.board()
        by_intent = {}
        for n in status["book"]["needs"]:
            by_intent.setdefault(n["intent"], []).append(n)
        self.assertEqual(len(by_intent["intents/checkout.md"]), 1)
        self.assertEqual(by_intent["intents/checkout.md"][0]["kind"], "try")
        self.assertEqual([(n.get("shows"), n.get("opens"), n["used"]) for name in ("checkout", "clean", "plain") for n in by_intent[f"intents/{name}.md"]],
                         [("http://127.0.0.1:8791/", None, USED), (None, "run ./app", USED), (None, "open intents/plain.md", USED)])
        self.assertNotIn("intents/dropped.md", by_intent, "all-dropped intent got a try row")
        self.assertEqual([n["what"] for n in by_intent["intents/tried.md"]], ["tried — ready for you to try"],
                         "not one try row, the newest, beside the earlier preview")
        rows = book.book_rows(self.repo, self.git("rev-parse", "main"))
        early = next(r["id"] for r in rows if r.get("what") == "Already waiting for you")
        self.assertIn(early, {r["done"] for r in rows if "done" in r}, "the earlier preview try stayed open beside the newest")
        self.assertTrue(all("proof owed" not in n["what"].lower() for n in status["book"]["needs"]))
        proofs = [p["state"] for m in status["maps"] if m["intent"] == "intents/checkout.md" for s in m["stages"] for p in s["proof"]]
        self.assertEqual(proofs, ["passed"] * 3)
        note = subprocess.check_output(["git", "show", "main:intents/checkout.closed"], cwd=self.repo, env=self.env, text=True)
        self.assertTrue(note.startswith("Built and closed by the tick at "), note)
        self.assertTrue(note.endswith(": every step is built or dropped and every proof line passed.\n"), note)
        dropped = subprocess.check_output(["git", "show", "main:intents/dropped.closed"], cwd=self.repo, env=self.env, text=True)
        self.assertTrue(dropped.endswith(": every step is built or dropped.\n"), dropped)
        # Its CEO's words are one line of at most 300 characters: refused past that, never cut.
        for words in ("T" * 301, "Line1\nLine2"):
            self.assertIn("one line of 1 to 300 characters", self.ceo(*hand(self, words)).stderr)

    def test_try_link_reads_the_table(self):
        table = {"open http://127.0.0.1:8000/shop": "http://127.0.0.1:8000/shop", "Visit https://x.test/a.": "https://x.test/a",
                 "(see http://h.test:1/p)": "http://h.test:1/p", "npm start, then http://localhost:3000, log in": "http://localhost:3000",
                 "http://a.test/1 or http://b.test/2": "http://a.test/1", "open ./app": "", "ftp://x.test/f": "",
                 "HTTP://x.test": "", "https://": "", "go http://x.test/" + "a" * 2000: "", "go http://x.test/" + "a" * 1983: "http://x.test/" + "a" * 1983}
        for how, want in table.items():
            self.assertEqual(book.try_link(how), want, how)

    def test_shows_on_another_kind_is_refused(self):
        sha, at = "a" * 40, "2026-12-20T00:00:00+00:00"
        self.assertEqual(book.need_row("try", 1, "Try it", at, sha, "intents/a.md", "http://h.test/", USED, sha)["shows"], "http://h.test/")
        self.assertNotIn("shows", book.need_row("try", 1, "Try it", at, sha, None, "", USED, sha))
        for kind in ("taste", "blocker"):
            self.assertNotIn("shows", book.need_row(kind, 1, "Pick", at, sha))
            with self.assertRaises(book.Refused) as ctx:
                book.need_row(kind, 1, "Pick", at, sha, shows="http://h.test/")
            self.assertIn("only a try carries a link", str(ctx.exception))
            for use in (dict(used=USED), dict(build=sha), dict(used="")):
                with self.assertRaisesRegex(book.Refused, "only a try says what was used"):
                    book.need_row(kind, 1, "Pick", at, sha, **use)
        for use in ({}, dict(used=USED), dict(build=sha), dict(used=USED, build=sha[:12]), dict(used="too short", build=sha)):
            with self.assertRaisesRegex(book.Refused, "a try says what you used"):
                book.need_row("try", 1, "Try it", at, sha, **use)
        # The reader keeps a try's own clean link only, and its use only whole and on a try.
        rows = [dict(need="try", id=1, what="w", shows="http://h.test/a", at=at, main=sha), dict(need="try", id=2, what="w", shows="see http://h.test/a", at=at, main=sha),
                dict(need="taste", id=3, what="w", shows="http://h.test/a", at=at, main=sha), dict(need="try", id=4, what="w", shows=7, at=at, main=sha)]
        got = book.book_rows(self.repo, None, "\n".join(json.dumps(r) for r in rows))
        self.assertEqual([r.get("shows") for r in got], ["http://h.test/a", None, None, None])
        rows = [dict(need=kind, id=1, what="w", at=at, main=sha, **use) for kind, use in (
            ("try", dict(used=USED, build=sha)), ("try", dict(used=USED)), ("try", dict(used="a\ud800" * 9, build=sha)), ("try", dict(used=7, build=[])),
            ("taste", dict(used=USED, build=sha)))]
        got = book.book_rows(self.repo, None, "\n".join(json.dumps(r) for r in rows))
        self.assertEqual([(r.get("used"), r.get("build")) for r in got], [(USED, sha)] + [(None, None)] * 4)

    def test_a_try_opens_by_its_whole_link_however_long_its_words(self):
        self.file({"intents/live.md": "# Live\n"})
        for url in ("https://example.test/?q=" + "u" * 200, "https://example.test/" + "v" * 250):
            what = f"Release candidate: {url}".ljust(300, ".")
            done = self.ceo(*hand(self, what))
            self.assertEqual(done.returncode, 0, done.stderr)
            need = self.board()["book"]["needs"][-1]
            self.assertEqual((need["what"], need["shows"], need["used"]), (what, url, USED))

    def test_app_menubar_and_phone_accept_and_render_the_three_kinds(self):
        script = """
const {readable} = await import(process.argv[1] + "/calm.js");
const b = {
  percent: 50, built: 1, total: 2,
  says: {text: "Half built.", at: "2026-12-16T08:00:00+00:00", main: "a".repeat(40)},
  age: {commits_since: 0, merged_since: 0},
  needs: [
    {id: 1, kind: "taste", what: "Pick layout", at: "2026-12-16T08:00:00+00:00"},
    {id: 2, kind: "blocker", what: "Add key", at: "2026-12-16T08:00:00+00:00"},
    {id: 3, kind: "try", what: "Ready to try", at: "2026-12-16T08:00:00+00:00"},
  ],
  intents: [{intent: "intents/a.md", title: "A", percent: 50, built: 1, total: 2, state: "building", steps: []}],
  fixes: {built: 0, building: 0, stuck: 0},
};
if (!readable(b)) throw new Error("unreadable");
"""
        ran = subprocess.run(["node", "--input-type=module", "-e", script, UI.as_uri()],
                             capture_output=True, text=True, timeout=60, env={**os.environ, "TZ": "UTC"})
        self.assertEqual(ran.returncode, 0, ran.stderr)
        sample = {
            "percent": 100, "built": 1, "total": 1, "says": {"text": "Built.", "at": "2026-12-16T08:00:00+00:00"},
            "needs": [
                {"kind": "taste", "what": "Pick look"},
                {"kind": "blocker", "what": "Add key"},
                {"kind": "try", "what": "Ready to try", "intent": "intents/done.md"},
                {"kind": "eye", "what": "Legacy eye", "intent": "intents/old.md"},
            ],
            "intents": [
                {"intent": "intents/done.md", "title": "Done", "percent": 100, "built": 1, "total": 1, "state": "built", "steps": []},
                {"intent": "intents/old.md", "title": "Old", "percent": 100, "built": 1, "total": 1, "state": "built", "steps": []},
            ],
            "fixes": None,
        }
        self.assertTrue(glance.readable(sample))
        page = glance.page([("shop.json", json.dumps({"ceo": "shop", "status": {"rows": []}, "wave": {}, "book": sample}))],
                           datetime.now(), "")
        self.assertEqual(re.findall(r'<span class="lt"[^>]*>([^<]*)</span>', page), ["Ready to try", "Pick look", "Add key"],
                         "the glance does not draw the three kinds alone, each in its lane")
        spec = importlib.util.spec_from_file_location("menubar_mod", ROOT / "app" / "menubar" / "build.30s.py")
        menubar = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(menubar)
        self.assertTrue(menubar.readable(sample))
        self.assertEqual(menubar.NEED, {"blocker": "Blocker", "taste": "Taste", "try": "Try"})

    def test_unreadable_book_blob_preserves_three_kind_needs_and_refuses_writes(self):
        self.file({"intents/live.md": "# Live\n\n## Map\n### All\n- plans/live.md — live\n  - Step #p1\n"})
        self.assertEqual(self.ceo("need", "taste", "Pick the checkout card").returncode, 0)
        self.assertEqual(self.ceo("need", "blocker", "Add the signing key").returncode, 0)
        self.assertEqual(self.ceo("say", "Two builds are waiting.").returncode, 0)
        before = self.git("rev-parse", "main")
        oid = self.git("rev-parse", f"{before}:book.jsonl")
        blob = self.repo / ".git" / "objects" / oid[:2] / oid[2:]
        saved = self.tmp / "saved-book-blob"
        blob.rename(saved)
        try:
            for args in (("say", "A later update."), hand(self, "Try the preview"), ("need", "done", "1")):
                res = self.ceo(*args)
                self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
                self.assertIn("book.jsonl", res.stderr)
                self.assertEqual(self.git("rev-parse", "main"), before, f"{args!r} moved main with unreadable book")
        finally:
            if saved.exists():
                saved.replace(blob)
        rows = book.book_rows(self.repo, before)
        self.assertEqual([(r.get("need"), r.get("id"), r.get("what"), r.get("say")) for r in rows], [
            ("taste", 1, "Pick the checkout card", None),
            ("blocker", 2, "Add the signing key", None),
            (None, None, None, "Two builds are waiting."),
        ])
        res = self.ceo(*hand(self, "Try the preview"))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual([(n["id"], n["kind"]) for n in self.board()["book"]["needs"]],
                         [(1, "taste"), (2, "blocker"), (3, "try")])

    def test_updating_a_pinned_bug_reproduction_requires_updating_its_pin(self):
        from ceo import parse_order
        repro = lambda kind: (
            "#!/usr/bin/env bash\nset -eu\npython3 -B - <<'PY'\n"
            f"import sys\nsys.path.insert(0, {str(ROOT)!r})\nimport book\n"
            f"book.need_row({kind!r}, 1, 'Check', '2026-12-16T00:00:00+00:00', 'a' * 40)\nPY\n"
        )
        fix_order = lambda pin: (
            "# Bug 9: the fix\n\n## Goal\nFix bug 9.\n\n## Done when\n```bash\nset -e\n"
            f"bash bugs/9/repro.sh\ngit diff --quiet {pin} -- bugs/9/repro.sh\n```\n\n## Not asked\nNothing else.\n"
        )
        self.file({"bugs/9/repro.sh": repro("eye")}, "add legacy bug 9 repro")
        (self.repo / "bugs/9/repro.sh").chmod(0o755)
        self.git("add", "bugs/9/repro.sh")
        self.git("commit", "-q", "--amend", "--no-edit")
        initial_pin = self.git("rev-parse", "HEAD")
        self.file({"orders/009-bug-9-fix.md": fix_order(initial_pin)}, "pin bug 9 repro")
        # Updating the reproduction to a valid need kind without updating its pin fails the pin check.
        self.file({"bugs/9/repro.sh": repro("blocker")}, "update bug 9 repro to blocker")
        updated_pin = self.git("rev-parse", "HEAD")
        check = ("pin=$(awk '$1 == \"git\" && $2 == \"diff\" && $3 == \"--quiet\" && $5 == \"--\" "
                 "&& $6 == \"bugs/9/repro.sh\" {print $4}' orders/009-bug-9-fix.md) "
                 "&& test -n \"$pin\" && git diff --exit-code \"$pin\" HEAD -- bugs/9/repro.sh")
        stale = subprocess.run(["bash", "-c", check], cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertNotEqual(stale.returncode, 0, "stale pin unexpectedly passed")
        done_when = parse_order((self.repo / "orders/009-bug-9-fix.md").read_text())[1]
        self.assertNotEqual(subprocess.run(["bash", "-c", done_when], cwd=self.repo, env=self.env,
                                           capture_output=True, text=True).returncode, 0)
        # Updating the pin in the same round restores both the pin check and the fix order's done-when.
        self.file({"orders/009-bug-9-fix.md": fix_order(updated_pin)}, "update bug 9 pin")
        fresh = subprocess.run(["bash", "-c", check], cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual(fresh.returncode, 0, fresh.stdout + fresh.stderr)
        done_when = parse_order((self.repo / "orders/009-bug-9-fix.md").read_text())[1]
        ran = subprocess.run(["bash", "-c", done_when], cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        # An unrelated commit leaves the updated pin green; another unpinned repro edit breaks it again.
        self.file({"note.txt": "later work\n"}, "unrelated commit")
        self.assertEqual(subprocess.run(["bash", "-c", check], cwd=self.repo, env=self.env,
                                        capture_output=True, text=True).returncode, 0)
        self.file({"bugs/9/repro.sh": repro("taste")}, "unpinned repro edit")
        self.assertNotEqual(subprocess.run(["bash", "-c", check], cwd=self.repo, env=self.env,
                                           capture_output=True, text=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
