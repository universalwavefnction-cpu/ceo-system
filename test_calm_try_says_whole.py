"""A local try (no web address: a command or a path to open) is cut short on screen with the rest of its line, in the
lanes and in a project's opened detail alike; its words still say the whole command in their title, so the owner
can read it on hover. Drawn by Node with test_calm_column's helpers, its try rows written by `ceo.py need try`."""
import json
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

import test_calm_column as column
from book import Refused, need_row, now
from ceo_trial import keep_verdict, parse_verdict
from test_calm_column import book, every, feed, intent, need, one, status, words
from test_ceo import USED, hand
from test_trial import SHOP, TrialCase, order


@unittest.skipUnless(column.NODE, "node is not installed, and the app's column is drawn in it")
class TrySaysWhole(unittest.TestCase):
    draw = column.Column.draw

    def test_a_local_try_command_or_path_is_said_whole_in_the_title_of_its_words_in_both_places(self):
        script = "./tools/start-the-week.sh --profile 'Nine Hours' --open ~/Library/Application\\ Support/nine/week.json"
        path = "~/Documents/Weekly Reviews/Nine Hours — December.numbers"
        for how in (script, f"Open {path} in Numbers", "Open: " + path):
            with self.subTest(how=how):
                what = f"A long week of nine hours, each one planned — ready for you to try: {how} — every hour placed."
                board = feed(status("personal-soft", book(needs=[need("try", what, 60)], intents=[intent("The week", 1, 2, 60)])))
                root = self.draw(board, open_=("personal-soft",))[1]
                for place in ("lanes", "dasks"):
                    row = next(r for r in every(one(root, place), "ln") if r["attrs"].get("data-k") == "try")
                    lt = one(row, "lt")
                    self.assertEqual(words(lt), what, place)
                    self.assertEqual(lt["attrs"].get("title"), what, f"the try's words in {place} have no whole title")
                    self.assertIn(how.removeprefix("Open: "), lt["attrs"]["title"], f"the command is not whole in {place}")

    def test_a_local_try_too_long_or_on_many_lines_for_its_words_is_copied_whole_from_the_tick_to_both_places(self):
        """Its words fold lines and clip at 300 characters; the book row stays plain, the board reads the command whole
        (`opens`) from the kept verdict, and its button copies it, its title saying it whole: pipes, quotes and line breaks kept."""
        how = ("cd \"$HOME/Library/Mobile Documents/com~apple~CloudDocs/Documents/Weekly Reviews/2026\" &&\n"
               "ls December/*.numbers | sort | tail -n 2 | tr '\\n' '\\0' | xargs -0 open -a Numbers\n"
               + "open -a Numbers " + " ".join(f'"December/Nine Hours for the Week of December {d} (planned).numbers"' for d in (7, 14, 21)))
        case = TrialCase()
        try:
            case.setUp()
            (case.tmp / "home").mkdir()
            case.env.update(HOME=str(case.tmp / "home"), TMPDIR=str(case.tmp))
            case.set_trial_cmd("pass", key="worker")
            case.shop({"intents/shop.md": SHOP})
            (case.repo / ".ceo/trials").mkdir(parents=True, exist_ok=True)
            verdict = parse_verdict(json.dumps({"runs": True, "how_to_open": how, "saw": "The weeks opened."}))
            keep_verdict(case.repo, dict(verdict, intent="intents/shop.md", main=case.git("rev-parse", "main"), at=now(),
                                         valid=True, exit=0, error="", fix_order=""))
            handed = case.ceo(*hand(case, "Shop — ready for you to try", "--intent", "intents/shop.md"))
            self.assertEqual((handed.returncode, case.ceo("tick").returncode), (0, 0), handed.stderr)
            self.assertIsNotNone(case.show("intents/shop.closed"))
            row = [json.loads(r) for r in case.show("book.jsonl").splitlines() if '"need"' in r][-1]
            case.file({"intents/next.md": "# Next\n\n## Map\n### Next\n- plans/next.md — next\n  - Plan it #next\n",
                       "plans/next.md": "# Next\n- orders/002-next.md\n",
                       "orders/002-next.md": order("Plan it", "intents/next.md #next finishes")}, "File the next")  # a live project opens its detail
            reported = case.ceo("board", "--name", "p", "--host", "here")
            self.assertEqual(reported.returncode, 0, reported.stderr)
            board = json.loads(reported.stdout)
        finally:
            self.assertTrue(case.doCleanups())
        self.assertEqual(list(row), ["need", "id", "what", "intent", "used", "build", "at", "main"], "the book row gained a field")
        self.assertNotIn(how, row["what"], "the case is not one the words lose")
        self.assertEqual([n.get("opens") for n in board["book"]["needs"]], [how])
        root = self.draw(feed(board), open_=("p",))[1]
        for place in ("lanes", "dasks"):
            row = next(r for r in every(one(root, place), "ln") if r["attrs"].get("data-k") == "try")
            pill = one(row, "pill")
            self.assertEqual((pill["tag"], "disabled" in pill["attrs"], pill["attrs"].get("data-copy")), ("button", False, how), place)
            self.assertIn(how, pill["attrs"]["title"], place)

    def test_an_ask_try_at_a_local_path_copies_it_and_no_other_need_carries_a_command(self):
        path = "/Volumes/Work/personal-soft/app/src-tauri/target/release/bundle/macos/Nine Hours.app"
        board = feed(status("p", book(intents=[intent("Live", 1, 3, 60)]), asks=[("Try the week", 60, dict(kind="try", shows=path))]))
        pill = one(next(r for r in every(one(self.draw(board, lanes=["try"])[1], "lanes"), "ln") if r["attrs"].get("data-k") == "try"), "pill")
        copied = pill["attrs"].get("data-copy")
        self.assertEqual((f"open '{path}'" in copied, copied in pill["attrs"]["title"]), (True, True))
        for kind in ("taste", "blocker"):
            with self.assertRaises(Refused):
                need_row(kind, 1, "Look", now(), "0" * 40, shows="https://x.test/")
        self.assertEqual(list(need_row("try", 1, "Try", now(), "0" * 40, "intents/a.md", "", USED, "0" * 40)),
                         ["need", "id", "what", "intent", "used", "build", "at", "main"])

    def test_an_old_try_row_naming_no_intent_still_copies_its_whole_command_from_the_verdict_in_both_places(self):
        """A try row written before rows named their intent: the page finds it by the commit that closed it, and its
        kept verdict's command, which the folded words lose, is copied whole in the lanes and the project's detail."""
        how = "cd ~/dev/personal-soft && ./build.sh\nopen -a Numbers \"$HOME/Documents/Nine Hours — week.numbers\""
        case = TrialCase()
        try:
            case.setUp()
            (case.tmp / "home").mkdir()
            case.env.update(HOME=str(case.tmp / "home"), TMPDIR=str(case.tmp), PYTHONDONTWRITEBYTECODE="1")
            case.set_trial_cmd("pass", key="worker")
            case.shop({"intents/shop.md": SHOP})
            base, at = case.git("rev-parse", "main"), now()
            (case.repo / ".ceo/trials").mkdir(parents=True, exist_ok=True)
            verdict = parse_verdict(json.dumps({"runs": True, "how_to_open": how, "saw": "The week opened."}))
            keep_verdict(case.repo, dict(verdict, intent="intents/shop.md", main=base, at=at, valid=True, exit=0, error="", fix_order=""))
            what = f"Shop — ready for you to try: {' '.join(how.split())} — The week opened."  # as the tick wrote it then
            case.file({"intents/shop.closed": f"Built and closed by the tick at {at} on {base}.\n",
                       "book.jsonl": json.dumps(dict(need="try", id=1, what=what, at=at, main=base)) + "\n"}, "Close it, the row naming no intent")
            case.file({"intents/next.md": "# Next\n\n## Map\n### Next\n- plans/next.md — next\n  - Plan it #next\n",
                       "plans/next.md": "# Next\n- orders/002-next.md\n",
                       "orders/002-next.md": order("Plan it", "intents/next.md #next finishes")}, "File the next")
            self.assertEqual(case.ceo("tick").returncode, 0)
            reported = case.ceo("board", "--name", "p", "--host", "here")
            self.assertEqual(reported.returncode, 0, reported.stderr)
            board = json.loads(reported.stdout)
        finally:
            self.assertTrue(case.doCleanups())
        self.assertNotIn(how, what)
        self.assertEqual([(n.get("intent"), n.get("opens")) for n in board["book"]["needs"]], [("intents/shop.md", how)])
        root = self.draw(feed(board), open_=("p",))[1]
        for place in ("lanes", "dasks"):
            pill = one(next(r for r in every(one(root, place), "ln") if r["attrs"].get("data-k") == "try"), "pill")
            self.assertEqual((pill["tag"], "disabled" in pill["attrs"], pill["attrs"].get("data-copy")), ("button", False, how), place)

    def test_a_bare_path_in_a_home_folder_or_a_need_is_copied_as_a_command_terminal_runs(self):
        """A bare path, spaced, under ~ or absolute, from an ask or a need: what is copied runs in a shell and opens that
        path as one argument (a stub `open` records it); a command is copied as it is."""
        with tempfile.TemporaryDirectory() as tmp:
            home, bin_ = Path(tmp, "home"), Path(tmp, "bin")
            bundle, said = home / "Applications" / "Nine Hours.app", Path(tmp, "said")
            bundle.mkdir(parents=True); bin_.mkdir()
            (bin_ / "open").write_text(f'#!/bin/sh\nprintf "%s\\n" "$#" "$@" > {shlex.quote(str(said))}\n'); (bin_ / "open").chmod(0o755)
            env = dict(os.environ, HOME=str(home), PATH=f"{bin_}:{os.environ['PATH']}")
            for shown, from_need in (("~/Applications/Nine Hours.app", False), (str(bundle), True), ("open ~/'Applications/Nine Hours.app'", False)):
                with self.subTest(shown=shown, need=from_need):
                    one_try = need("try", "Try the week", 60) | {"opens": shown} if from_need else None
                    board = feed(status("p", book(needs=[one_try] if one_try else [], intents=[intent("Live", 1, 3, 60)]),
                                        asks=[] if from_need else [("Try the week", 60, dict(kind="try", shows=shown))]))
                    pill = one(next(r for r in every(one(self.draw(board, lanes=["try"])[1], "lanes"), "ln")
                                    if r["attrs"].get("data-k") == "try"), "pill")
                    copied = pill["attrs"]["data-copy"]
                    self.assertIn(copied, pill["attrs"]["title"])
                    said.unlink(missing_ok=True)
                    ran = subprocess.run(["bash", "-c", copied], env=env, cwd=tmp, capture_output=True, text=True)
                    self.assertEqual(ran.returncode, 0, ran.stderr)
                    self.assertEqual(said.read_text(), f"1\n{bundle}\n", f"{copied!r} does not open the bundle")

    def copied(self, shown, from_need):
        """What a try's button copies, drawn from a need's `opens` or an ask's `shows`."""
        one_try = need("try", "Try the week", 60) | {"opens": shown} if from_need else None
        board = feed(status("p", book(needs=[one_try] if one_try else [], intents=[intent("Live", 1, 3, 60)]),
                            asks=[] if from_need else [("Try the week", 60, dict(kind="try", shows=shown))]))
        row = next(r for r in every(one(self.draw(board, lanes=["try"])[1], "lanes"), "ln") if r["attrs"].get("data-k") == "try")
        return one(row, "pill")["attrs"]["data-copy"]

    def run_in(self, project, copied):
        """Runs what is copied in the project's folder, a stub `open` on PATH printing what it got; (exit, output)."""
        bin_ = project.parent / "bin"
        bin_.mkdir(exist_ok=True)
        (bin_ / "open").write_text('#!/bin/sh\nprintf "open %s\\n" "$@"\n'); (bin_ / "open").chmod(0o755)
        env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}")
        ran = subprocess.run(["bash", "-c", copied], env=env, cwd=project, capture_output=True, text=True)
        return ran.returncode, ran.stdout

    def test_a_tested_executable_with_arguments_is_copied_so_it_runs_with_them_never_opened(self):
        """A relative executable, with or without a leading ./ or arguments, runs as the trial ran it, from a need or an ask."""
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            (project / "tools").mkdir(parents=True)
            for script in (project / "launch.sh", project / "tools" / "week.sh"):
                script.write_text('#!/bin/sh\nprintf "ran %s\\n" "$*"\n'); script.chmod(0o755)
            for how, said in (("./launch.sh weekly", "ran weekly\n"), ("tools/week.sh 2026 December.numbers", "ran 2026 December.numbers\n"),
                              ("./launch.sh", "ran \n"), ("../project/tools/week.sh Monday", "ran Monday\n")):
                for from_need in (True, False):
                    with self.subTest(how=how, need=from_need):
                        self.assertEqual(self.run_in(project, self.copied(how, from_need)), (0, said))

    def test_a_project_relative_bundle_or_document_is_copied_as_a_command_that_opens_it(self):
        """A bundle or document under the project, with no leading ./, at its root or deeper, spaced: opened as one path."""
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            (project / "build" / "Nine Hours.app").mkdir(parents=True)
            (project / "Nine Hours.app").mkdir()
            (project / "docs").mkdir()
            (project / "docs" / "Week plan.numbers").write_text("sheet")
            for path in ("build/Nine Hours.app", "Nine Hours.app", "docs/Week plan.numbers", "./build/Nine Hours.app"):
                for from_need in (True, False):
                    with self.subTest(path=path, need=from_need):
                        self.assertEqual(self.run_in(project, self.copied(path, from_need)), (0, f"open {path}\n"))


    def test_a_spaced_hyphen_in_a_bundle_or_document_path_still_opens_it_as_one_path(self):
        """A ` - ` in a name is no option: the whole path, at the root or deeper, from a need or an ask, opens as one."""
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            (project / "Nine Hours - Preview.app").mkdir(parents=True)
            (project / "docs").mkdir()
            (project / "docs" / "Week - December.numbers").write_text("sheet")
            for path in ("Nine Hours - Preview.app", "docs/Week - December.numbers", "./Nine Hours - Preview.app"):
                for from_need in (True, False):
                    with self.subTest(path=path, need=from_need):
                        self.assertEqual(self.run_in(project, self.copied(path, from_need)), (0, f"open {path}\n"))

    def test_a_spaced_executable_launcher_runs_as_one_file_at_the_root_or_deeper(self):
        """A launcher whose path has spaces runs whole, never split at them, with or without a / in its path."""
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            (project / "tools" / "Week - launch").mkdir(parents=True)
            for name in ("Launch Week.command", "tools/Week - launch/Start the week.sh"):
                (project / name).write_text('#!/bin/sh\nprintf "ran %s\\n" "$0"\n'); (project / name).chmod(0o755)
            for path, said in (("Launch Week.command", "ran ./Launch Week.command\n"),
                               ("tools/Week - launch/Start the week.sh", "ran tools/Week - launch/Start the week.sh\n")):
                for from_need in (True, False):
                    with self.subTest(path=path, need=from_need):
                        self.assertEqual(self.run_in(project, self.copied(path, from_need)), (0, said))


if __name__ == "__main__":
    unittest.main()
