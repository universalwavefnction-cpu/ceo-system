"""STATUS.md's Held shows only what holds now: the stall row of a settled family goes though its record is already gone,
and a run's hold goes with its family; a planned row reads where its family stands; every line
outside Held is the owner's. Real files and git; no model is asked."""
import shutil
import unittest

import ceo
import test_stall_families  # by module: a test class imported by name would run its tests here too
import test_tick

ROUND_2, ROUND_3 = "001-first", "001-round-2"


class HeldSettled(test_tick.TickCase):
    round, ready, result, age, stops = (getattr(test_stall_families.Families, name)
                                        for name in ("round", "ready", "result", "age", "stops"))
    ALARM = "- `{}` is eligible and not started: worker login unavailable."

    def test_stall_row_with_no_record_leaves_when_its_family_merges(self):
        status, record = self.repo / "STATUS.md", self.repo / ".ceo/stalls" / f"{ROUND_2}.json"
        self.round(ROUND_2, ready=True)
        self.result(ROUND_2, state="failed")
        self.age()
        self.assertEqual(self.stops(), {ROUND_2})
        row = ceo.stall_line(ceo.read_json(record))
        self.assertIn(row, status.read_text().splitlines())
        self.round(ROUND_3, 2, ROUND_2)
        self.result(ROUND_3, state="done", merged=self.git("rev-parse", "main"))
        record.unlink()  # what an interrupted watch left: the row stays, its record is gone
        ceo.watch_stalls(self.repo)
        self.assertNotIn(row, status.read_text().splitlines())

    def test_stall_row_with_a_record_stays_once_whatever_watch_writes_it_again(self):
        status, record = self.repo / "STATUS.md", self.repo / ".ceo/stalls" / f"{ROUND_2}.json"
        self.round(ROUND_2, ready=True)
        self.result(ROUND_2, state="failed")
        self.age()
        self.assertEqual(self.stops(), {ROUND_2})
        row = ceo.stall_line(ceo.read_json(record))
        ceo.watch_stalls(self.repo)
        self.assertEqual(status.read_text().splitlines().count(row), 1)

    def test_a_settled_run_hold_is_read_in_held_alone_and_an_older_kernels_heading_is_the_owners(self):
        done, live = f"orders/{ROUND_3}.md", f"orders/{ROUND_2}.md"
        for heading in ("## Held", "## Needs attention"):
            with self.subTest(heading=heading):
                (self.repo / "STATUS.md").write_text(
                    f"# Status\n\n{heading}\n- `{done}` is held: fixture\n- `{live}` is held: fixture\n\n"
                    f"## Notes\n- `{done}` is held: the owner's own line\n")
                found = ceo.settled_holds(self.repo, {done: {"finished": True}, live: {}})
                self.assertEqual(found, [f"- `{done}` is held: fixture"] * (heading == "## Held"))

    def test_a_planned_round_reads_where_its_family_stands_whatever_it_recorded(self):
        planned = [self.round(slug) for slug in (ROUND_2, "002-first", "003-own")]
        self.round(ROUND_3, 2, ROUND_2)
        (self.repo / self.round("002-round-2", 2, "002-first")).with_suffix(".cut").touch()  # cut, and no round merged
        (self.repo / "orders/003-own.cut").touch()
        (self.repo / "plans").mkdir()
        (self.repo / "plans/steps.md").write_text("# Steps\nat once 3\n" + "".join(f"- {path}\n" for path in planned))
        self.git("add", "plans", "orders")
        self.git("commit", "-qm", "plan")
        self.result(ROUND_3, state="done", merged=self.git("rev-parse", "main"))
        for recorded, fields, verdict in (("nothing", None, None), ("a start", {}, None), ("a failure", dict(state="failed"), None),
                                          ("a blocked review", dict(state="done"), "blocked"), ("a failed review", dict(state="done"), "fails")):
            with self.subTest(recorded=recorded):
                for slug in (ROUND_2, "002-first"):
                    shutil.rmtree(self.run_dir(slug), ignore_errors=True)
                    if fields is not None:
                        self.result(slug, **fields)
                    if verdict:
                        ceo.write_json(self.run_dir(slug) / "review.json", dict(order=f"orders/{slug}.md", verdict=verdict, reason="r"))
                states = ceo.decide_plans(ceo.plan_snapshot(self.repo))["states"]
                self.assertEqual([states["plans/steps.md", path] for path in planned], ["merged", "cut", "cut"])
        (self.repo / f"orders/{ROUND_3}.cut").touch()  # its merged round cut after: the merge still reads first
        self.assertEqual(ceo.decide_plans(ceo.plan_snapshot(self.repo))["states"]["plans/steps.md", planned[0]], "merged")

    def test_lines_outside_held_are_the_owners_and_stay(self):
        status, live, fresh = self.repo / "STATUS.md", "- `orders/004-live.md` is held: live", "- `orders/005-new.md` is held: new"
        stop = "- `orders/001-round-3.md` is held: fixture"
        row = "- `001-first` held since 2026-12-01T10:00:00+00:00; last progress 2026-12-01T09:00:00+00:00 (failed)."
        alarm, refusal = self.ALARM.format("003-x"), "- `006-x` is filed and cannot start: the owner's own reminder"
        notes = "".join(f"{line}\n" for line in ("Orders: the owner's", "Health: the owner's", stop, row, alarm,
                                                 refusal, live, fresh, "Owner note."))
        for heading in ("## Notes", "## Needs attention"):  # an older kernel's heading is the owner's text now, as any other
            with self.subTest(heading=heading):
                status.write_text(f"# Status\nHealth: old\n\n## Held\n{stop}\n{row}\n{alarm}\n{live}\n\n{heading}\n{notes}")
                ceo.stamp(self.repo, [live, fresh], remove=[stop, row], anew=ceo.WATCHED, health="Health: new", orders="Orders: new")
                top, held, kept = status.read_text().split("\n## ")
                self.assertEqual(kept, f"{heading[3:]}\n{notes}", "a line outside Held was taken")
                self.assertEqual(held.splitlines(), ["Held", fresh, live])  # the copies under Notes write it still
                self.assertEqual(top, "# Status\nHealth: new\nOrders: new\n")  # the top block's kinds replaced there alone

    def test_a_line_said_again_goes_first_in_held_and_a_stalls_row_keeps_its_place(self):
        status, last, said = self.repo / "STATUS.md", "- `orders/004-live.md` is held: live", "- `006-x` is filed and cannot start: no title: mend it"
        stall = "- `001-first` held since 2026-12-01T10:00:00+00:00; last progress 2026-12-01T09:00:00+00:00 (failed)."
        status.write_text(f"# Status\n\n## Held\n{last}\n{stall}\n{said}\n")
        ceo.stamp(self.repo, [stall, said])
        self.assertEqual(status.read_text(), f"# Status\n\n## Held\n{said}\n{last}\n{stall}\n")

    def test_an_owners_line_keeps_the_end_it_was_written_with(self):
        status, row = self.repo / "STATUS.md", "- `001-first` stalled since 2026-12-01; see the incident notes."
        notes = f"## Notes\r\n{row}\r\nOwner note,\u2028on one line.\n".encode()
        status.write_bytes(f"# Status\r\n\r\n## Held\r\n{row}\r\n\r\n".encode() + notes)
        ceo.stamp(self.repo, ["- `orders/004-live.md` is held: live"], anew=ceo.WATCHED)
        self.assertEqual(status.read_bytes(), b"# Status\r\n\r\n## Held\r\n- `orders/004-live.md` is held: live\r\n\r\n" + notes)

    def test_a_first_held_section_leaves_the_owners_text_whole(self):
        status, row, top = self.repo / "STATUS.md", "- `orders/004-live.md` is held: live", b"# Status\n\n"
        held = f"## Held\n{row}\n".encode()
        fenced = b"## Notes\n```markdown\n## Example\n```\nUnended."
        returned = b"## Notes\nEnded by CR.\r## Follow-up\nUnended."
        bare, ended = b"Unended, under no heading.", b"## Notes\nEnded by CR.\r"
        for owners, made in ((fenced, held + b"\n" + fenced), (returned, held + b"\n" + returned),
                             (bare, held + b"\n## Notes\n\n" + bare), (ended, ended + b"\r" + held)):
            with self.subTest(owners=owners):
                status.write_bytes(top + owners)
                ceo.stamp(self.repo, [row])
                self.assertEqual(status.read_bytes(), top + made)

    def test_a_round_cap_refusal_settles_with_its_family(self):
        done, live = (f"- `orders/{slug}.md` not started: `ROUND: 4` exceeds `round_cap` 3." for slug in (ROUND_3, ROUND_2))
        (self.repo / "STATUS.md").write_text(f"# Status\n\n## Held\n{done}\n{live}\n")
        found = ceo.settled_holds(self.repo, {f"orders/{ROUND_3}.md": {"finished": True}, f"orders/{ROUND_2}.md": {}})
        self.assertEqual(found, [done])

    def test_an_alarm_leaves_held_in_the_pass_its_stall_record_goes(self):
        status, slugs = self.repo / "STATUS.md", (ROUND_2, "002-refused")
        for slug in slugs:
            self.round(slug, ready=True)
            self.result(slug, state="retry")
        self.age()
        for ready in (self.repo / ".ceo/ready" / f"{slug}.json" for slug in slugs):
            ceo.write_json(ready, {**ceo.read_json(ready), "reason": "worker login unavailable"})
        self.assertEqual(self.stops(), set(slugs))
        alarms = [self.ALARM.format(slug) for slug in slugs]
        self.assertEqual([alarm for alarm in alarms if alarm in status.read_text().splitlines()], alarms)
        self.round(ROUND_3, 2, ROUND_2)
        self.result(ROUND_3, state="done", merged=self.git("rev-parse", "main"))  # one family merges
        (self.repo / "orders/002-refused.cut").touch()  # and the other order is cut
        self.assertEqual(self.stops(), set())  # one pass drops both records
        self.assertEqual([alarm for alarm in alarms if alarm in status.read_text().splitlines()], [])

if __name__ == "__main__":
    unittest.main()
