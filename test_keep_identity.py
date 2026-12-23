"""Keeper jobs belong to full repository paths, even when their folder names collide."""
import json
import plistlib
import subprocess
import sys
import unittest

from test_tick import CEO, TickCase


class KeepIdentity(TickCase):
    def keep(self, repo, platform, *flags):
        code = ("import os, runpy, sys, zoneinfo; sys.platform = sys.argv.pop(1); sys.argv = sys.argv[1:]; "
                "sys.path.insert(0, os.path.dirname(sys.argv[0])); "
                "runpy.run_path(sys.argv[0], run_name='__main__')")
        run = subprocess.run([sys.executable, "-B", "-c", code, platform, str(CEO), "keep", *flags],
                             cwd=repo, env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def jobs(self, home):
        return {p: p.read_bytes() for p in home.rglob("*") if p.suffix in (".plist", ".service", ".timer")}

    def test_same_and_normalized_folder_names_keep_separate_jobs_on_both_platforms(self):
        for platform in ("darwin", "linux"):
            for number, (first_name, name) in enumerate((("repo", "repo"), ("repo", "REPO"),
                                                       ("a" * 230, "a" * 230),
                                                       ("a" * 254 + "b", "a" * 254 + "c"))):
                with self.subTest(platform=platform, second=name):
                    home = self.tmp / f"{platform}-{number}"
                    home.mkdir()
                    self.env["HOME"] = str(home)
                    first, second = home / "first" / first_name, home / "second" / name
                    for repo in (first, second):
                        repo.mkdir(parents=True)
                        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)],
                                       env=self.env, check=True, capture_output=True, timeout=30)
                        (repo / ".ceo").mkdir()
                        (repo / ".ceo" / "tick.json").write_text(json.dumps({"every": 60, "worker": "true"}))
                        self.keep(repo, platform)
                        if repo == first:
                            before = self.jobs(home)
                    after = self.jobs(home)
                    per_repo = 2 if platform == "darwin" else 3
                    self.assertEqual(len(before), per_repo)
                    self.assertEqual(len(after), 2 * per_repo, "one project's keeper overwrote the other's")
                    self.assertEqual({p: after[p] for p in before}, before)
                    if platform == "darwin":
                        jobs = [plistlib.loads(data) for data in after.values()]
                        self.assertEqual(len({job["Label"] for job in jobs}), 2 * per_repo)
                        self.assertEqual({job["WorkingDirectory"] for job in jobs}, {str(first), str(second)})
                    else:
                        self.assertEqual({line for p, data in after.items() if p.suffix == ".service"
                                          for line in data.decode().splitlines()
                                          if line.startswith("WorkingDirectory=")},
                                         {f"WorkingDirectory={repo}" for repo in (first, second)})
                    self.keep(first, platform)
                    self.assertEqual(self.jobs(home), after, "a repeat keep changed the jobs")
                    (first / ".ceo" / "tick.json").write_text(json.dumps({"every": 90, "worker": "true"}))
                    self.keep(first, platform)
                    updated = self.jobs(home)
                    self.assertEqual(updated.keys(), after.keys())
                    self.assertNotEqual({p: updated[p] for p in before}, before)
                    other = {p: data for p, data in after.items() if p not in before}
                    self.assertEqual({p: updated[p] for p in other}, other)
                    self.keep(first, platform, "--remove")
                    self.assertEqual(self.jobs(home), other)
                    self.keep(first, platform, "--remove")
                    self.assertEqual(self.jobs(home), other)
                    self.keep(second, platform, "--remove")
                    self.assertEqual(self.jobs(home), {})


if __name__ == "__main__":
    unittest.main()
