"""Only taste, blocker and try asks reach the owner; everything else stays with the deciding CEO."""
import json
import os
import shlex
import sys
import time
import unittest
from datetime import datetime
from unittest.mock import patch

import ceo
import ceo_asks
import ceo_decisions as decisions
from test_ceo import order_text
from test_decide_records import AT, STALL, answer, files
from test_tick import TickCase

PICK = "Ship the short total now."
WHY = "The signed intent leaves this choice open."


def make_ask(**more):
    return json.dumps(dict(
        decision="ask",
        reason="A choice arose on this stop.",
        question="Which option should stand?",
        pick=PICK,
        why_yours=WHY,
        **more,
    ))


def order_with(title, head=""):
    return f"# {title}\n\n{head}\n" + order_text("test -f built", title=title).split("\n", 1)[1]


class AskKinds(TickCase):
    def decide(self, slug, script_body):
        script = self.tmp / f"{slug}.py"
        script.write_text(script_body)
        conf = self.repo / "ceo.toml"
        conf.write_text("".join(l for l in conf.read_text().splitlines(True) if not l.startswith("ceo ="))
                        + "ceo = " + json.dumps(shlex.join([sys.executable, str(script)])) + "\n")
        stall = dict(slug=slug, since=ceo.now(), last_progress=time.time() - 600, state="failed", last_log="")
        folder = self.repo / ".ceo" / "decisions" / decisions.identity(stall)
        folder.mkdir(parents=True)
        ceo.write_json(folder / "stall.json", stall)
        ran = self.ceo("decide", decisions.identity(stall), "--timeout", "60")
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return folder

    def test_missing_or_invalid_kind_shows_act_and_bad_joins_are_refused_without_owner(self):
        cases = [
            ({}, ("kind",)),
            ({"kind": ""}, ("kind",)),
            ({"kind": "   "}, ("kind",)),
            ({"kind": "other"}, ("kind",)),
            ({"kind": 7}, ("kind",)),
            ({"kind": "taste"}, ("shows",)),
            ({"kind": "taste", "shows": ""}, ("shows",)),
            ({"kind": "taste", "shows": "   "}, ("shows",)),
            ({"kind": "taste", "shows": "a.png\nb.png"}, ("shows",)),
            ({"kind": "taste", "shows": "x" * 501}, ("shows",)),
            ({"kind": "try"}, ("shows",)),
            ({"kind": "try", "shows": ""}, ("shows",)),
            ({"kind": "try", "shows": "http://127.0.0.1:5173/\nextra"}, ("shows",)),
            ({"kind": "blocker"}, ("act",)),
            ({"kind": "blocker", "act": ""}, ("act",)),
            ({"kind": "blocker", "act": "   "}, ("act",)),
            ({"kind": "blocker", "act": "step 1\nstep 2"}, ("act",)),
            ({"kind": "blocker", "act": "y" * 201}, ("act",)),
        ]
        for extra, fields in cases:
            with self.subTest(extra=extra):
                entry, writes = decisions.transform(make_ask(**extra), files(), STALL, 3, AT)
                self.assertTrue(entry["reason"].startswith(decisions.REFUSED), entry)
                self.assertFalse(ceo.asks_owner(entry), entry)
                self.assertNotIn("owner", entry["reason"].lower())
                for field in fields:
                    self.assertIn(field, entry["reason"])
                for word in ("round", "revise", "cut", "merge", "wait"):
                    self.assertIn(word, entry["reason"].lower())
                for key in ceo_asks.FIELDS:
                    self.assertNotIn(key, entry)
                self.assertEqual(set(writes), {"decisions.md"})

    def test_valid_taste_try_and_blocker_asks_are_kept_everywhere_and_old_rows_stay_intact(self):
        good = [
            ("001-taste", dict(kind="taste", shows="drafts/mocks/home.png"), "shows", "drafts/mocks/home.png"),
            ("002-try", dict(kind="try", shows="http://127.0.0.1:5173/"), "shows", "http://127.0.0.1:5173/"),
            ("003-blocker", dict(kind="blocker", act="Sign in to the build server's Claude account"),
             "act", "Sign in to the build server's Claude account"),
        ]
        for slug, extra, key, val in good:
            self.commit_order(f"{slug}.md", order_text("test -f built", title=f"Order {slug}"))
            payload = make_ask(**extra)
            self.decide(slug, f"import sys\nsys.stdin.read()\nprint({payload!r})\n")
        self.commit_order("004-old.md", order_text("test -f built", title="Old"))
        ceo.wait_on(self.repo, "004-old", {
            "order": "orders/004-old.md", "title": "004-old", "question": "Old question?",
            "detail": "Asked before the three kinds.", "decision": "old-1", "choices": ceo.DECIDE_CHOICES,
        })
        self.commit_order("005-pick-only.md", order_text("test -f built", title="Pick only"))
        ceo.wait_on(self.repo, "005-pick-only", {
            "order": "orders/005-pick-only.md", "title": "005-pick-only", "question": "Earlier pick question?",
            "detail": "Asked before kinds.", "decision": "old-2", "choices": ceo.DECIDE_CHOICES,
            "pick": PICK, "why_yours": WHY,
        })
        self.idle_tick()
        journal = {one["order"]: one for one in decisions.entries((self.repo / "decisions.md").read_text())}
        status_rows = {one["slug"]: one for one in json.loads(self.ceo("status", "--json").stdout)["rows"]}
        status_md = (self.repo / "STATUS.md").read_text()
        for slug, extra, key, val in good:
            entry = journal[f"orders/{slug}.md"]
            self.assertTrue(ceo.asks_owner(entry), entry)
            self.assertEqual((entry.get("kind"), entry.get(key)), (extra["kind"], val))
            waiting = ceo.read_json(self.repo / ".ceo" / "waiting" / f"{slug}.json")
            self.assertTrue(ceo.asks_owner(waiting), waiting)
            self.assertEqual((waiting.get("kind"), waiting.get(key)), (extra["kind"], val))
            row = status_rows[slug]
            self.assertEqual((row["state"], row.get("kind"), row.get(key)), ("waiting", extra["kind"], val))
            line = next(l for l in status_md.splitlines() if f"ceo.py answer {slug} " in l)
            self.assertIn(f"kind: {extra['kind']}", line)
            self.assertIn(f"{key}: {val}", line)
            self.assertIn(f"pick: {PICK}", line)
            self.assertIn(f"why yours: {WHY}", line)
        # Boundary lengths: 500 chars for shows, 200 chars for act.
        for extra in ({"kind": "taste", "shows": "s" * 500}, {"kind": "blocker", "act": "a" * 200}):
            entry, _ = decisions.transform(make_ask(**extra), files(), STALL, 3, AT)
            self.assertFalse(entry["reason"].startswith(decisions.REFUSED), entry)
            self.assertTrue(ceo.asks_owner(entry), entry)
        # Old-form rows stay unchanged and keep their formatting.
        self.assertTrue(ceo.asks_owner(ceo.read_json(self.repo / ".ceo" / "waiting" / "004-old.json")))
        self.assertEqual((status_rows["004-old"]["state"], status_rows["004-old"].get("kind")), ("waiting", None))
        old_line = next(l for l in status_md.splitlines() if "ceo.py answer 004-old " in l)
        self.assertIn(f"({ceo_asks.OLD})", old_line)
        pick_line = ceo_asks.said("005-pick-only", {"005-pick-only": {"pick": PICK, "why_yours": WHY, "decision": "old-2"}}, True)
        self.assertEqual(pick_line, f" (pick: {PICK}; why yours: {WHY})")

    def test_each_kind_shows_only_its_own_detail_and_the_journal_keeps_both(self):
        asks = [
            ("001-blocker", dict(kind="blocker", act="Sign in to the dashboard.", shows="mocks/a.png\nmocks/b.png"),
             "act", "Sign in to the dashboard.", "shows"),
            ("002-try", dict(kind="try", shows="http://127.0.0.1:5173/", act="Send the code.\nThen wait."),
             "shows", "http://127.0.0.1:5173/", "act"),
        ]
        for slug, extra, key, val, other in asks:
            self.commit_order(f"{slug}.md", order_text("test -f built", title=f"Order {slug}"))
            entry, writes = decisions.transform(make_ask(**extra), files(), STALL, 3, AT)
            self.assertTrue(ceo.asks_owner(entry), entry)
            record = decisions.entries(writes["decisions.md"])[-1]
            self.assertEqual((record.get(key), record.get(other)), (val, extra[other]), record)
            payload = make_ask(**extra)
            self.decide(slug, f"import sys\nsys.stdin.read()\nprint({payload!r})\n")
        # A row written before kept() dropped the other detail still shows only its kind's.
        self.commit_order("003-taste.md", order_text("test -f built", title="Taste"))
        ceo.wait_on(self.repo, "003-taste", {
            "order": "orders/003-taste.md", "title": "003-taste", "question": "Which look?", "detail": "Pick a look.",
            "decision": "e" * 64, "choices": ceo.DECIDE_CHOICES, "pick": PICK, "why_yours": WHY,
            "kind": "taste", "shows": "mocks/compact.png", "act": "Sign in.",
        })
        asks.append(("003-taste", {"kind": "taste"}, "shows", "mocks/compact.png", "act"))
        self.idle_tick()
        status_rows = {one["slug"]: one for one in json.loads(self.ceo("status", "--json").stdout)["rows"]}
        status_md = (self.repo / "STATUS.md").read_text()
        for slug, extra, key, val, other in asks:
            if slug != "003-taste":
                waiting = ceo.read_json(self.repo / ".ceo" / "waiting" / f"{slug}.json")
                self.assertEqual((waiting.get(key), waiting.get(other)), (val, None), waiting)
            self.assertEqual((status_rows[slug].get(key), status_rows[slug].get(other)), (val, None), status_rows[slug])
            line = next(l for l in status_md.splitlines() if f"ceo.py answer {slug} " in l)
            self.assertIn(f"kind: {extra['kind']}; {key}: {val}; pick: {PICK}", line)
            self.assertNotIn(f"{other}:", line)

    def test_the_journal_keeps_every_field_of_an_accepted_ask_stripped(self):
        cases = [
            dict(kind="blocker", act="  Sign in to the build dashboard.  ", shows="  artifacts/dashboard-login.png\n"),
            dict(kind="taste", shows="\tmocks/compact.png ", act=" Open the mock in Safari. "),
            dict(kind="try", shows="http://127.0.0.1:5173/", act="Send the code.\nThen wait."),
        ]
        for extra in cases:
            raw = json.dumps({**json.loads(make_ask(**extra)), "pick": f"  {PICK}\n", "why_yours": f" {WHY} "})
            entry, writes = decisions.transform(raw, files(), STALL, 3, AT)
            self.assertTrue(ceo.asks_owner(entry), entry)
            record = decisions.entries(writes["decisions.md"])[-1]
            sent = {**extra, "pick": PICK, "why_yours": WHY}
            for key in ceo_asks.FIELDS:
                self.assertEqual(record.get(key), sent[key].strip() if key in sent else None, (key, record))
            self.assertEqual({k: v for k, v in record.items() if k in ceo_asks.FIELDS},
                             {k: v for k, v in entry.items() if k in ceo_asks.FIELDS})

    def test_the_journal_replays_an_accepted_ask_whose_fields_hold_unicode_line_breaks(self):
        for brk in (" ", " ", "\x85"):
            raw = json.dumps(dict(decision="ask", reason=f"The dashboard stopped.{brk}It wants a sign-in.",
                                  question=f"Can you sign in?{brk}Today?", kind="blocker", pick=PICK, why_yours=WHY,
                                  act="Sign in to the dashboard.", shows=f"a.png{brk}b.png"))
            entry, writes = decisions.transform(raw, files(), STALL, 3, AT)
            self.assertTrue(ceo.asks_owner(entry), entry)
            errors = []
            self.assertEqual(decisions.entries(writes["decisions.md"], report=errors.append), [entry], errors)
            self.assertEqual(len([l for l in writes["decisions.md"].splitlines() if l.startswith("- ")]), 1)
            later, more = decisions.transform(answer("cut"), {**files(), **writes}, {**STALL, "since": "later"}, 3, AT)
            self.assertEqual(decisions.entries(more["decisions.md"], report=errors.append), [entry, later], errors)
        old = "# Decisions\n- " + json.dumps({**entry, "act": "Sign in. Send the code."}, ensure_ascii=False) + "\n"
        self.assertEqual(decisions.entries(old)[0]["act"], "Sign in. Send the code.")

    def test_records_split_by_any_line_break_replay_in_order_whole(self):
        first, _ = decisions.transform(answer("ask", kind="try", shows="build/index.html", act="Open it."), files(), STALL, 3, AT)
        second, _ = decisions.transform(answer("ask", kind="blocker", act="Sign in. - Send the code."),
                                        files(), {**STALL, "slug": "002-next"}, 3, AT)
        third, _ = decisions.transform(answer("cut"), files(), {**STALL, "slug": "003-last"}, 3, AT)
        for sep in (" ", "\x85", "\v", "\f", "\x1c", "\x1d", "\x1e", "\r", "\r\n"):
            for dump in (json.dumps, lambda one: json.dumps(one, ensure_ascii=False)):
                errors, records = [], (first, second, third)
                journal = "# Decisions\n- " + (sep + "- ").join(map(dump, records)) + "\n"
                self.assertEqual(decisions.entries(journal, report=errors.append), list(records), (repr(sep), errors))
                self.assertEqual(errors, [])
                broken = journal.replace("- " + dump(second), '- {"id": "x"' + sep + "- " + dump(second))
                self.assertEqual(decisions.entries(broken, report=errors.append), list(records), (repr(sep), errors))
                self.assertEqual(errors[0].split(": ")[0], "decisions.md:3", errors)

    def test_real_decider_recovers_on_second_chance_after_invalid_ask(self):
        self.commit_order("001-stopped.md", order_text("test -f built", title="Stopped"))
        seen_briefs = self.tmp / "briefs.jsonl"
        body = (
            "import json, sys\nfrom pathlib import Path\n"
            f"log = Path({str(seen_briefs)!r})\n"
            "brief = sys.stdin.read()\n"
            "n = len(log.read_text().splitlines()) + 1 if log.exists() else 1\n"
            "with log.open('a') as f: f.write(json.dumps(brief) + '\\n')\n"
            f"print({make_ask()!r} if n == 1 else json.dumps({{'decision': 'cut', 'reason': 'Took own pick.'}}))\n"
        )
        folder = self.decide("001-stopped", body)
        briefs = [json.loads(line) for line in seen_briefs.read_text().splitlines()]
        self.assertEqual(len(briefs), 2)
        refusal_line = briefs[1].split("The kernel refused your last answer:", 1)[1].split("\n", 1)[0]
        self.assertIn("kind", refusal_line)
        self.assertNotIn("owner", refusal_line.lower())
        self.assertEqual(ceo.read_json(folder / "applied.json")["decision"], "cut")
        self.assertTrue((self.repo / "orders" / "001-stopped.cut").is_file())
        self.assertFalse((self.repo / ".ceo" / "waiting" / "001-stopped.json").exists())

    def test_second_wait_refusal_names_other_decisions_and_no_owner(self):
        _, waited = decisions.transform(answer("wait"), files(), STALL, 3, AT)
        later = {**STALL, "since": "later", "last_progress": datetime.fromisoformat(AT).timestamp()}
        entry, writes = decisions.transform(answer("wait"), {**files(), **waited}, later, 3, AT)
        self.assertTrue(entry["reason"].startswith(decisions.REFUSED), entry)
        self.assertFalse(ceo.asks_owner(entry), entry)
        self.assertNotIn("owner", entry["reason"].lower())
        for word in ("round", "revise", "cut", "merge"):
            self.assertIn(word, entry["reason"].lower())
        self.assertEqual(set(writes), {"decisions.md"})

    def test_revision_cap_allows_revisions_1_to_3_and_refuses_fourth_even_with_owner_answer(self):
        snap = {
            "orders/001-orig.md": order_with("Orig", "ORDER: 001\nROUND: 1"),
            "orders/002-rev1.md": order_with("Rev 1", "ORDER: 002\nROUND: 1\nRevises: orders/001-orig.md"),
            "orders/002-round-2.md": order_with("Rev 1 r2", "ORDER: 002\nROUND: 2\nREPLACES: orders/002-rev1.md"),
        }
        self.assertEqual(decisions.revision_count(snap, "orders/001-orig.md"), 0)
        self.assertEqual(decisions.revision_count(snap, "orders/002-round-2.md"), 1)
        rev2 = json.dumps(dict(decision="revise", reason="Second revision.", order=order_text("test -f v2", title="Rev 2")))
        entry, writes = decisions.transform(rev2, snap, {**STALL, "slug": "002-round-2"}, 3, AT, records={})
        self.assertEqual(entry["decision"], "revise", entry)
        self.assertIn("orders/002-round-2.cut", writes)

        snap["orders/003-rev2.md"] = order_with("Rev 2", "ORDER: 003\nROUND: 1\nRevises: orders/002-round-2.md")
        self.assertEqual(decisions.revision_count(snap, "orders/003-rev2.md"), 2)
        rev3 = json.dumps(dict(decision="revise", reason="Third revision.", order=order_text("test -f v3", title="Rev 3")))
        entry, writes = decisions.transform(rev3, snap, {**STALL, "slug": "003-rev2"}, 3, AT, records={})
        self.assertEqual(entry["decision"], "revise", entry)

        snap["orders/004-rev3.md"] = order_with("Rev 3", "ORDER: 004\nROUND: 1\nRevises: orders/003-rev2.md")
        snap["orders/004-round-2.md"] = order_with("Rev 3 r2", "ORDER: 004\nROUND: 2\nREPLACES: orders/004-rev3.md")
        self.assertEqual(decisions.revision_count(snap, "orders/004-round-2.md"), 3)
        # Missing Revise target still counts, and a cycle terminates safely.
        missing = {"orders/002-a.md": order_with("A", "Revises: orders/001-gone.md")}
        self.assertEqual(decisions.revision_count(missing, "orders/002-a.md"), 1)
        cycle = {
            "orders/001-a.md": order_with("A", "Revises: orders/002-b.md"),
            "orders/002-b.md": order_with("B", "Revises: orders/001-a.md"),
        }
        self.assertEqual(decisions.revision_count(cycle, "orders/001-a.md"), 2)

        stall4 = {**STALL, "slug": "004-round-2"}
        rev4 = json.dumps(dict(decision="revise", reason="Fourth revision.", order=order_text("test -f v4", title="Rev 4")))
        entry, writes = decisions.transform(rev4, snap, stall4, 3, AT, records={})
        self.assertTrue(entry["reason"].startswith(decisions.REFUSED), entry)
        self.assertFalse(ceo.asks_owner(entry), entry)
        self.assertNotIn("owner", entry["reason"].lower())
        self.assertIn("cut", entry["reason"].lower())
        self.assertEqual(set(writes), {"decisions.md"})

        prior_ask = dict(id="a" * 64, time=AT, order="orders/004-round-2.md", stop=stall4, decision="ask",
                         reason="Prior ask", question="Keep going?", kind="blocker", act="Sign in", pick=PICK, why_yours=WHY)
        snap_answered = {**snap, "decisions.md": "- " + json.dumps(prior_ask) + "\n"}
        rec_answered = {"owner.json": {"words": [{"decision": "a" * 64, "answer": "Go ahead."}]}}
        entry, writes = decisions.transform(rev4, snap_answered, stall4, 3, AT, records=rec_answered)
        self.assertTrue(entry["reason"].startswith(decisions.REFUSED), entry)
        self.assertEqual(set(writes), {"decisions.md"})

        cut, cut_writes = decisions.transform(
            json.dumps(dict(decision="cut", reason="Three revisions spent.")), snap, stall4, 3, AT, records={}
        )
        self.assertEqual(cut["decision"], "cut")
        self.assertIn("orders/004-round-2.cut", cut_writes)

    def test_decider_prompt_states_the_three_kinds_and_drops_ask_forcing_rules(self):
        self.commit_order("001-stopped.md", order_text("test -f built", title="Stopped"))
        stall = dict(slug="001-stopped", since=ceo.now(), last_progress=time.time() - 600, state="failed", last_log="")
        with patch.dict(os.environ, self.env):
            prompt = decisions.brief(self.repo, decisions.snapshot(self.repo, "main"), stall).decode().split("Quoted records:", 1)[0]
        self.assertNotIn("A second revision needs the owner", prompt)
        self.assertNotIn("Money, a version going live, and everything OWNER.md or CEO.md reserves for the owner MUST be ask", prompt)
        self.assertNotIn("MUST be ask", prompt)
        self.assertNotIn("is still an ask", prompt)
        for token in ("taste", "blocker", "try", "shows", "act", "live client service"):
            self.assertIn(token, prompt)


if __name__ == "__main__":
    unittest.main()
