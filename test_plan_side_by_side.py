"""A plan with no `at once` line builds side by side up to ceo.toml's `at_once` (default 4)."""
import unittest
from pathlib import Path

import ceo
from ceo import Refused, decide_plans, held, parse_plan, plan_at_once, plan_snapshot
from test_ceo import order_text
from test_tick import TickCase


class SideBySide(TickCase):
    def setUp(self):
        super().setUp()
        home = Path(self.env["CEO_HOME"])
        home.mkdir(parents=True, exist_ok=True)
        (home / "machine.toml").write_text("memory_budget_gb = 512\n")
        (self.repo / "plans").mkdir()
        self.addCleanup(self.release_and_wait)

    def release_and_wait(self):
        self.release.touch()
        ceo_dir = self.repo / ".ceo"
        self.wait_for(
            lambda: not any(held(p) for p in [*(ceo_dir / "locks").glob("*"), *(ceo_dir / "plan-starts").glob("*")])
            and not any(ceo.groups_alive(ceo.read_json(p)) for p in (ceo_dir / "locks").glob("*.json")),
            "started workers exited",
        )

    def make_orders(self, count=5):
        paths = []
        for i in range(1, count + 1):
            path = f"orders/{i:03d}-job.md"
            (self.repo / path).write_text(order_text(f"test -f built-{i}", title=f"Job {i}"))
            paths.append(path)
        return paths

    def set_at_once(self, line=""):
        base = "".join(
            row for row in (self.repo / "ceo.toml").read_text().splitlines(True)
            if not row.startswith("at_once")
        )
        (self.repo / "ceo.toml").write_text(f"{line}\n{base}" if line else base)

    def test_a_plan_without_at_once_starts_four_orders_and_holds_the_fifth_in_a_real_tick(self):
        paths = self.make_orders(5)
        (self.repo / "plans" / "wave.md").write_text(
            "# Wave\n" + "".join(f"- {path} — Job {i}.\n" for i, path in enumerate(paths, 1))
        )
        self.git("add", "-A")
        self.git("commit", "-qm", "five independent orders with no at once")
        out = self.tick("--worker", self.model("wait", str(self.tmp / "pid"), str(self.release)))
        started = [line for line in out.splitlines() if line.startswith("ceo: started the run of ")]
        self.assertEqual(started, [f"ceo: started the run of {path}" for path in paths[:4]])
        for path in paths[:4]:
            self.wait_for((self.tmp / f"pid-{Path(path).stem}").exists, f"{path} worker started")
        decision = decide_plans(plan_snapshot(self.repo))
        self.assertEqual(decision["start"], [])
        self.assertEqual(decision["states"]["plans/wave.md", paths[4]], "waiting for its plan's slot")
        self.assertIn(f"`{paths[4]}` — Job 5. — waiting for its plan's slot", (self.repo / "STATUS.md").read_text())
        self.release.touch()
        for path in paths[:4]:
            slug = Path(path).stem
            self.wait_for(lambda s=slug: (self.run_dir(s) / "result.json").exists(), f"{slug} finished")

    def test_ceo_toml_at_once_and_plan_at_once_and_after_dependencies(self):
        paths = self.make_orders(5)
        lines = "".join(f"- {path} — Job {i}.\n" for i, path in enumerate(paths, 1))
        (self.repo / "plans" / "wave.md").write_text("# Wave\n" + lines)
        self.git("add", "-A")
        self.git("commit", "-qm", "filed plan with no at once")
        source = self.git("rev-parse", "HEAD")

        # Absent at_once defaults to 4.
        self.assertEqual(plan_at_once(self.repo), 4)
        self.assertEqual(decide_plans(plan_snapshot(self.repo, source))["start"], paths[:4])

        # Changing ceo.toml applies on the next pass to an already-filed plan with no edit to the plan.
        self.set_at_once("at_once = 2")
        self.assertEqual(decide_plans(plan_snapshot(self.repo, source))["start"], paths[:2])
        self.assertEqual(
            decide_plans(plan_snapshot(self.repo, source))["states"]["plans/wave.md", paths[2]],
            "waiting for its plan's slot",
        )
        self.set_at_once("at_once = 6")
        self.assertEqual(decide_plans(plan_snapshot(self.repo, source))["start"], paths)

        # A plan's own `at once <n>` overrides ceo.toml both downward and upward.
        self.set_at_once("at_once = 3")
        (self.repo / "plans" / "wave.md").write_text("# Wave\nat once 1\n" + lines)
        self.assertEqual(decide_plans(plan_snapshot(self.repo))["start"], paths[:1])
        self.set_at_once("at_once = 2")
        (self.repo / "plans" / "wave.md").write_text("# Wave\nat once 5\n" + lines)
        self.assertEqual(decide_plans(plan_snapshot(self.repo))["start"], paths)

        # `after` still holds dependent orders back even when plan slots are open.
        self.set_at_once()
        (self.repo / "plans" / "wave.md").write_text(
            "# Wave\n"
            f"- {paths[0]} — Job 1.\n"
            f"- {paths[1]} after 001 — Job 2.\n"
            f"- {paths[2]} — Job 3.\n"
            f"- {paths[3]} after 003 — Job 4.\n"
            f"- {paths[4]} — Job 5.\n"
        )
        decision = decide_plans(plan_snapshot(self.repo))
        self.assertEqual(decision["start"], [paths[0], paths[2], paths[4]])
        self.assertEqual(decision["states"]["plans/wave.md", paths[1]], "waiting for 001")
        self.assertEqual(decision["states"]["plans/wave.md", paths[3]], "waiting for 003")

    def test_invalid_at_once_in_ceo_toml_is_refused_with_one_sentence_naming_the_key(self):
        paths = self.make_orders(2)
        (self.repo / "plans" / "wave.md").write_text(f"# Wave\n- {paths[0]} — Job 1.\n- {paths[1]} — Job 2.\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "two orders")
        for bad in ("at_once = 0", "at_once = -2", "at_once = 1.5", "at_once = 2.0",
                    'at_once = "2"', "at_once = true", "at_once = false", 'at_once = ["2"]'):
            with self.subTest(bad=bad):
                self.set_at_once(bad)
                with self.assertRaises(Refused) as err:
                    plan_snapshot(self.repo)
                message = str(err.exception)
                self.assertIn("at_once", message)
                self.assertEqual(len(message.splitlines()), 1, message)
                ran = self.ceo("tick", "--worker", self.model("build"))
                self.assertEqual(ran.returncode, 0, ran.stderr)
                messages = [line for line in ran.stderr.splitlines() if "at_once" in line]
                self.assertEqual(len(messages), 1, ran.stderr)
                self.assertNotIn("started the run", ran.stdout)
        self.assertFalse((self.repo / ".ceo" / "runs").exists())

        # Invalid at_once is refused even when every plan names its own `at once` or no plan exists.
        self.set_at_once("at_once = 0")
        (self.repo / "plans" / "wave.md").write_text(f"# Wave\nat once 1\n- {paths[0]} — Job 1.\n")
        with self.assertRaisesRegex(Refused, "at_once"):
            plan_snapshot(self.repo)
        (self.repo / "plans" / "wave.md").unlink()
        with self.assertRaisesRegex(Refused, "at_once"):
            plan_snapshot(self.repo)

    def test_at_once_tables_and_dotted_keys_are_refused_while_unrelated_tables_keep_default(self):
        paths = self.make_orders(2)
        (self.repo / "plans" / "wave.md").write_text(f"# Wave\n- {paths[0]} — Job 1.\n- {paths[1]} — Job 2.\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "two orders")
        base = (self.repo / "ceo.toml").read_text()
        for bad in (
            "[at_once]\nslots = 2\n",
            "[at_once]\n",
            '[at_once]\n[workers]\nbuild = "echo"\n',
            "[at_once.sub]\nslots = 2\n",
            "[at_once.sub]\n",
            "at_once.slots = 2\n",
            "at_once = 2\n[at_once]\nslots = 2\n",
            "at_once = 2\n[at_once]\n",
            "at_once = 2\nat_once.slots = 2\n",
        ):
            with self.subTest(bad=bad):
                (self.repo / "ceo.toml").write_text(base + "\n" + bad)
                with self.assertRaises(Refused) as err:
                    plan_snapshot(self.repo)
                message = str(err.exception)
                self.assertIn("at_once", message)
                self.assertEqual(len(message.splitlines()), 1, message)
        for unrelated in ("[other]\nat_once = 2\n", "[at_once_extra]\nslots = 2\n", "at_once_extra = 2\n"):
            with self.subTest(unrelated=unrelated):
                (self.repo / "ceo.toml").write_text(base + "\n" + unrelated)
                self.assertEqual(plan_snapshot(self.repo)["plans"]["plans/wave.md"]["limit"], 4)

    def test_tick_reports_invalid_at_once_once_across_lists_tables_unreadable_values_and_open_intents(self):
        paths = self.make_orders(2)
        (self.repo / "plans" / "wave.md").write_text(f"# Wave\n- {paths[0]} — Job 1.\n- {paths[1]} — Job 2.\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "two orders")
        base = (self.repo / "ceo.toml").read_text()
        cases = (
            "at_once = [1, 2]\n",
            "at_once = [true, false]\n",
            'at_once = [1, "2"]\n',
            "at_once = {slots = 2}\n",
            "at_once = 2026-12-16\n",
            "at_once = foo\n",
            "[at_once]\nslots = 2\n",
            "[at_once]\n",
        )
        for with_intent in (False, True):
            if with_intent:
                (self.repo / "intents").mkdir()
                (self.repo / "intents" / "work.md").write_text(
                    "# Work\n\n## Map\n### Stage\n- plans/wave.md — Work.\n"
                )
                self.git("add", "-A")
                self.git("commit", "-qm", "open intent")
            for bad in cases + (("at_once = 0\n",) if with_intent else ()):
                with self.subTest(with_intent=with_intent, bad=bad):
                    (self.repo / "ceo.toml").write_text(base + "\n" + bad)
                    ran = self.ceo("tick", "--worker", self.model("build"))
                    self.assertEqual(ran.returncode, 0, ran.stderr)
                    messages = [line for line in ran.stderr.splitlines() if "at_once" in line]
                    self.assertEqual(len(messages), 1, ran.stderr)
                    self.assertEqual(ran.stdout, "", ran.stdout)
        self.assertFalse((self.repo / ".ceo" / "runs").exists())

    def test_unreadable_plan_keeps_limit_one_and_holds_its_orders_and_floors_still_gate_starts(self):
        paths = self.make_orders(3)
        self.set_at_once("at_once = 5")
        (self.repo / "plans" / "broken.md").write_text(f"# Broken\n- {paths[0]}\n- {paths[1]}\n- malformed\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "broken plan")
        snap = plan_snapshot(self.repo)
        self.assertEqual(snap["plans"]["plans/broken.md"]["limit"], 1)
        self.assertIn("error", snap["plans"]["plans/broken.md"])
        decision = decide_plans(snap)
        self.assertEqual(decision["start"], [])
        self.assertEqual(decision["alone"], [paths[2]])

        # A capacity floor still stops starts even when four plan slots are free.
        (self.repo / "plans" / "broken.md").write_text(
            "# Valid\n" + "".join(f"- {path} — Job {i}.\n" for i, path in enumerate(paths, 1))
        )
        conf = (self.repo / "ceo.toml").read_text().replace("disk_floor_gb = 0", "disk_floor_gb = 1000000")
        (self.repo / "ceo.toml").write_text(conf)
        self.git("add", "-A")
        self.git("commit", "-qm", "valid plan under disk floor")
        out = self.tick("--worker", self.model("build"))
        self.assertNotIn("started the run", out)
        self.assertIn("below the disk floor", out)

    def test_parse_plan_default_and_docs_match(self):
        text = "# Wave\n- orders/001-a.md — A.\n- orders/002-b.md — B.\n"
        self.assertEqual(parse_plan(text)["limit"], 4)
        self.assertEqual(parse_plan(text, default=2)["limit"], 2)
        self.assertEqual(parse_plan(text.replace("# Wave\n", "# Wave\nat once 1\n"), default=6)["limit"], 1)
        for bad in (0, -1, True, False, 1.5, "2"):
            with self.assertRaisesRegex(Refused, "at_once"):
                parse_plan(text, default=bad)
        root = Path(__file__).resolve().parent
        ref = (root / "REFERENCE.md").read_text(encoding="utf-8")
        self.assertNotIn("(default 1)", ref)
        self.assertIn("at_once", ref)
        guide = (root / "orders" / "README.md").read_text(encoding="utf-8")
        self.assertIn("at_once", guide)
        self.assertEqual(len(guide.splitlines()), 7)


if __name__ == "__main__":
    unittest.main()
