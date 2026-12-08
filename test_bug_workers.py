"""Bug-fix orders select a configured builder whose reviewer permits it to start; no models run."""
import json
import subprocess
import sys
from pathlib import Path

from ceo import crew, default_worker, parse_order, read_json, settings, vendor_of
from test_tick import TickCase

KERNEL = Path(__file__).resolve().parent
FIX = "orders/002-bug-1-fix.md"


class Workers(TickCase):
    def setUp(self):
        super().setUp()
        example = (KERNEL / "HARNESSES.md").read_text().split("## Codex\n", 1)[1]
        self.config = example.split("```toml\n", 1)[1].split("```", 1)[0]
        self.template = (KERNEL / "routines/bug-fix.md").read_text()
        self.result = self.repo / ".ceo/runs/001-bug-1-reproduce/result.json"

    def prepare(self):
        (self.repo / "ceo.toml").write_text(self.config)
        (self.repo / "routines").mkdir()
        (self.repo / "routines/bug-fix.md").write_text(self.template)
        (self.repo / "bugs/1").mkdir(parents=True)
        (self.repo / "bugs/1.md").write_text("# Bug 1\n\n## Reported\n\n    Synthetic bug.\n")
        (self.repo / "bugs/1/repro.sh").write_text("#!/bin/sh\nexit 1\n")
        (self.repo / "bugs/1/repro.sh").chmod(0o755)
        order = "orders/001-bug-1-reproduce.md"
        (self.repo / order).write_text((KERNEL / "routines/bug-reproduce.md").read_text().replace("<n>", "1"))
        self.git("add", "--", ".gitignore", "ceo.toml", "routines/bug-fix.md", "bugs/1.md", "bugs/1/repro.sh", order)
        self.git("commit", "-qm", "Merged reproduction")
        self.merge = self.git("rev-parse", "HEAD")
        self.result.parent.mkdir(parents=True)
        self.result.write_text(json.dumps(dict(order=order, state="done", merged=self.merge)))

    def move(self):
        ran = subprocess.run([sys.executable, "-B", "-c",
                              "from pathlib import Path; from ceo_records import bug_moves; bug_moves(Path.cwd())"],
                             cwd=self.repo, env={**self.env, "PYTHONPATH": str(KERNEL)},
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        return ran.stdout

    def filed(self, expected="opus"):
        self.assertIn(f"{FIX} is filed and runs", self.move())
        text = self.git("show", f"main:{FIX}")
        self.assertEqual(parse_order(text)[2], expected)
        conf = settings(self.repo)
        worker, _ = crew(self.repo, text, default_worker(self.repo))
        self.assertEqual(worker, conf[f"workers.{expected}"])
        self.assertEqual(vendor_of(conf, worker), "claude")
        self.assertEqual(parse_order(text)[:2], parse_order(
            self.template.replace("<n>", "1").replace("<merge>", self.merge))[:2])
        self.assertEqual(self.git("diff", "--name-only", self.merge, "main"), FIX)
        self.assertEqual(read_json(self.result)["moved"], f"{FIX} is filed and runs")
        head = self.git("rev-parse", "HEAD")
        self.move()
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("status", "--porcelain", "-uall"), "")
        return text

    def test_a_committed_legacy_template_gets_a_worker_without_losing_its_words(self):
        self.template = self.template.replace("## Worker\n<worker>\n\n", "")
        self.prepare()
        text = self.filed()
        original = self.template.replace("<n>", "1").replace("<merge>", self.merge)
        self.assertEqual(text.replace("\n## Worker\nopus", "").strip(), original.strip())

    def test_a_legacy_template_ending_in_a_fence_the_parser_leaves_open_gets_a_worker(self):
        self.template = self.template.replace("## Worker\n<worker>\n\n", "")
        self.template += "\n```text\nAn example of work outside the order.\n  ```\n"  # parse_order() reads it open
        self.prepare()
        text = self.filed()
        original = self.template.replace("<n>", "1").replace("<merge>", self.merge)
        self.assertEqual(text.replace("## Worker\nopus\n\n", "", 1), original.rstrip("\n"))
        self.assertIn("## Worker\nopus\n\n## Not asked\n", text)

    def test_empty_and_malformed_unused_aliases_do_not_block_a_builder(self):
        self.config = self.config.replace('[workers]\n', '[workers]\nunused = ""\nbroken = "\\\""\n')
        self.prepare()
        self.filed()

    def test_a_preferred_builder_without_a_reviewer_yields_to_one_with_a_reviewer(self):
        self.config = self.config.replace('[workers]\n', '[workers]\nsonnet = "claude -p --model sonnet"\n')
        self.config = self.config.replace('\nclaude = ', '\nopus = ', 1)
        self.prepare()
        self.filed()

    def test_sonnet_is_preferred_when_both_builders_have_reviewers(self):
        self.config = self.config.replace('[workers]\n', '[workers]\nsonnet = "claude -p --model sonnet"\n')
        self.prepare()
        self.filed("sonnet")

    def test_an_explicit_project_worker_is_preserved(self):
        self.template = self.template.replace("<worker>", "opus")
        self.config = self.config.replace('[workers]\n', '[workers]\nsonnet = "claude -p --model sonnet"\n')
        self.prepare()
        self.filed()

    def test_a_missing_reviewer_leaves_the_fix_unfiled_until_configured(self):
        self.config = self.config.replace('\nclaude = "codex exec --dangerously-bypass-approvals-and-sandbox -"', '')
        self.prepare()
        self.assertIn("bug fixes need a Claude builder under [workers]", self.move())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.merge)
        self.assertNotIn(FIX, self.git("ls-tree", "-r", "--name-only", "main").splitlines())
        self.assertFalse(read_json(self.result).get("moved"))
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write('claude = "codex exec -"\n')
        self.git("add", "--", "ceo.toml")
        self.git("commit", "-qm", "Configure reviewer")
        original_merge = read_json(self.result)["merged"]
        self.assertIn(f"{FIX} is filed and runs", self.move())
        text = self.git("show", f"main:{FIX}")
        self.assertEqual(parse_order(text)[2], "opus")
        self.assertIn(original_merge, parse_order(text)[1])
        self.assertEqual(crew(self.repo, text)[1], "codex exec -")

    def test_the_kernels_template_under_the_codex_example_names_opus(self):
        self.prepare()
        self.filed()

    def test_a_named_builder_without_a_reviewer_yields_to_one_with_a_reviewer(self):
        self.template = self.template.replace("<worker>", "sonnet")
        self.config = self.config.replace('[workers]\n', '[workers]\nsonnet = "claude -p --model sonnet"\n')
        self.config = self.config.replace('\nclaude = ', '\nopus = ', 1)
        self.prepare()
        self.filed()

    def test_a_named_builder_missing_from_workers_yields_to_a_configured_one(self):
        self.template = self.template.replace("<worker>", "sonnet")
        self.prepare()
        self.filed()

    def fallback(self, heading):
        """File the fix from a template whose Worker sonnet, not under [workers], sits under heading."""
        self.template = self.template.replace("## Worker\n<worker>", heading + "\nsonnet", 1)
        self.prepare()
        text = self.filed()
        self.assertNotIn("sonnet", text)
        return text

    def test_a_spaced_worker_heading_yields_to_a_configured_builder(self):
        self.assertIn("\n##  Worker\nopus\n", self.fallback("##  Worker"))

    def test_a_fenced_worker_example_stays_and_the_real_worker_yields(self):
        example = "```markdown\n## Worker\nexample\n```\n"
        self.assertIn(f"{example}\n## Worker\nopus\n", self.fallback(f"{example}\n## Worker"))

    def test_a_named_builder_that_cannot_start_leaves_the_fix_unfiled_saying_why(self):
        self.template = self.template.replace("<worker>", "sonnet")
        self.config = self.config.replace('[workers]\n', '[workers]\nsonnet = "claude -p --model sonnet"\n')
        self.config = self.config.replace('\nclaude = "codex exec --dangerously-bypass-approvals-and-sandbox -"', '')
        self.prepare()
        said = self.move()
        for words in ("bug fixes need a Claude builder under [workers]", "Worker sonnet", "no reviewer is named for `sonnet`"):
            self.assertIn(words, said)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.merge)
        self.assertFalse(read_json(self.result).get("moved"))
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write('claude = "codex exec -"\n')
        self.git("commit", "-qam", "Configure reviewer")
        self.assertIn(f"{FIX} is filed and runs", self.move())
        text = self.git("show", f"main:{FIX}")
        self.assertEqual(parse_order(text)[2], "sonnet")
        self.assertEqual(crew(self.repo, text), ("claude -p --model sonnet", "codex exec -"))

    def add_neon(self, reviewed=True, sonnet=True):
        extra = 'sonnet = "claude -p --model sonnet"\n' if sonnet else ""
        self.config = self.config.replace('\n[reviewers]\n', f'\n{extra}neon = "neon --xhigh"\n[reviewers]\n', 1)
        if reviewed:
            self.config += 'google = "sol"\n'
        self.config += '[vendor]\nneon = "google"\n'

    def filed_neon(self, vendor="google", reviewer="sol"):
        self.assertIn(f"{FIX} is filed and runs", self.move())
        text = self.git("show", f"main:{FIX}")
        self.assertEqual(parse_order(text)[2], "neon")
        conf = settings(self.repo)
        worker, chosen_reviewer = crew(self.repo, text, default_worker(self.repo))
        self.assertEqual(worker, conf["workers.neon"])
        self.assertEqual(vendor_of(conf, worker), vendor)
        if reviewer is not None:
            self.assertEqual(chosen_reviewer, reviewer)
        self.assertEqual(parse_order(text)[:2], parse_order(
            self.template.replace("<n>", "1").replace("<merge>", self.merge))[:2])
        self.assertEqual(self.git("diff", "--name-only", self.merge, "main"), FIX)
        self.assertEqual(read_json(self.result)["moved"], f"{FIX} is filed and runs")
        head = self.git("rev-parse", "HEAD")
        self.move()
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("status", "--porcelain", "-uall"), "")
        return text

    def test_neon_is_preferred_over_sonnet_when_startable(self):
        self.add_neon()
        self.prepare()
        self.filed_neon()

    def test_a_legacy_template_without_a_worker_gets_neon(self):
        self.template = self.template.replace("## Worker\n<worker>\n\n", "")
        self.add_neon()
        self.prepare()
        self.filed_neon()

    def test_a_neon_refused_by_crew_yields_to_sonnet(self):
        self.add_neon(reviewed=False)
        self.prepare()
        self.filed("sonnet")

    def test_a_neon_with_same_vendor_reviewer_yields_to_sonnet(self):
        self.add_neon(reviewed=False)
        self.config = self.config.replace('\n[vendor]\n', '\ngoogle = "gemini"\n[vendor]\n', 1)
        self.prepare()
        self.filed("sonnet")

    def test_a_named_builder_missing_from_workers_gets_neon(self):
        self.template = self.template.replace("<worker>", "sonnet")
        self.add_neon(sonnet=False)
        self.prepare()
        text = self.filed_neon()
        self.assertNotIn("sonnet", text)

    def test_an_explicit_project_worker_is_preserved_when_neon_is_listed(self):
        self.template = self.template.replace("<worker>", "opus")
        self.add_neon()
        self.prepare()
        self.filed("opus")

    def test_a_non_neon_google_worker_is_not_chosen(self):
        self.config = self.config.replace('[workers]\n', '[workers]\nneon-high = "neon --high"\n', 1)
        self.config += 'google = "sol"\n[vendor]\nneon = "google"\n'
        self.prepare()
        self.filed("opus")

    def test_neon_is_accepted_with_any_vendor(self):
        self.config = self.config.replace(
            '\n[reviewers]\n',
            '\nsonnet = "claude -p --model sonnet"\nneon = "codex exec -"\n[reviewers]\n', 1)
        self.prepare()
        self.filed_neon(vendor="openai", reviewer=None)
