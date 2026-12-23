"""Project .venv replay confinement and missing-module detection without host-side probing."""
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_agents
import ceo_review as review
from tools import replay_box
NOTE = "not replayed: %s missing in the box; cure: a .venv in the checkout that holds it"


def _make_chained_venv(root):
    """Build a server-shaped home Python runtime (via link + folder link) and untracked repo/.venv."""
    ver = "%d.%d" % sys.version_info[:2]
    home = root / "home"
    real = home / ".local" / "share" / "python" / f"cpython-{ver}.0"
    repo = root / "proj"
    extra = root / "extra"
    (real / "bin").mkdir(parents=True)
    (real / "lib").mkdir(parents=True)
    (home / ".local" / "bin").mkdir(parents=True)
    (extra / "hostonly").mkdir(parents=True)
    repo.mkdir(parents=True)
    shutil.copy2(os.path.realpath(sys.executable), real / "bin" / f"python{ver}")
    shutil.copytree(sysconfig.get_paths()["stdlib"], real / "lib" / f"python{ver}", symlinks=True)
    folder_link = home / ".local" / "share" / "python" / f"cpython-{ver}"
    folder_link.symlink_to(real)
    bin_link = home / ".local" / "bin" / f"python{ver}"
    bin_link.symlink_to(folder_link / "bin" / f"python{ver}")
    (home / ".secret").write_text("secret\n")
    (home / ".local" / "token").write_text("token\n")
    marker = root / "imported.marker"
    (extra / "hostonly" / "__init__.py").write_text(f"open({str(marker)!r}, 'w').write('RAN')\n")
    (extra / "hostonly" / "sub.py").write_text(f"open({str(marker)!r}, 'w').write('SUB')\n")
    env = dict(PATH="/usr/bin:/bin", HOME=str(home), LC_ALL="C", PYTHONDONTWRITEBYTECODE="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="T", GIT_COMMITTER_NAME="T",
               GIT_AUTHOR_EMAIL="t@localhost", GIT_COMMITTER_EMAIL="t@localhost")
    subprocess.run(["git", "-C", str(repo), "init", "-q", "-b", "main"], env=env, check=True)
    (repo / ".gitignore").write_text(".venv/\n")
    (repo / "brokenown.py").write_text("import nosuchlib_zq\n")
    (repo / "test_needs_hostonly.py").write_text("import hostonly\n")
    (repo / "test_buf.py").write_text(
        "import unittest\nclass T(unittest.TestCase):\n"
        "    def test_x(self):\n        print('hello')\n        import hostonly\n"
    )
    subprocess.run(["git", "-C", str(repo), "add", "-A"], env=env, check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "fixture"], env=env, check=True)
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          env=env, capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run([str(folder_link / "bin" / f"python{ver}"), "-m", "venv", "--without-pip", str(repo / ".venv")],
                   env=env, check=True)
    venv_pyver = repo / ".venv" / "bin" / f"python{ver}"
    if venv_pyver.exists() or venv_pyver.is_symlink():
        venv_pyver.unlink()
    venv_pyver.symlink_to(bin_link)
    (repo / "hostside.py").write_text(f"open({str(marker)!r}, 'w').write('HOSTSIDE')\nHOST_SIDE = 1\n")
    site = Path(subprocess.run(
        [str(repo / ".venv" / "bin" / "python"), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        env=env, capture_output=True, text=True, check=True).stdout.strip())
    (site / "venvonly").mkdir()
    (site / "venvonly" / "__init__.py").write_text("VALUE = 42\n")
    (site / "extra.pth").write_text(f"{extra}\n")
    host_ran = home / "host-ran"
    (site / "zz-mark.pth").write_text(f"import os; open({str(host_ran)!r}, 'w').close()\n")
    return dict(ver=ver, home=home, real=real, repo=repo, extra=extra, site=site, head=head,
                env=env, marker=marker, host_ran=host_ran, folder_link=folder_link, bin_link=bin_link)


class ReplayVenv(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()

    def _judge(self, repo, head, env, *commands):
        copy = repo / ".ceo" / "review" / "probe"
        copy.mkdir(parents=True, exist_ok=True)
        (copy / review.ANSWER).write_text(json.dumps(dict(summary="Checked", findings=[
            dict(claim="probe", command=cmd) for cmd in commands])))
        record = dict(commit=head, verdict="blocked", findings=[], survivors=[])
        with patch.dict(os.environ, env, clear=True), tempfile.TemporaryFile() as log, tempfile.TemporaryFile() as lock:
            why = review.judge(record, repo, copy, log, lock.fileno(), 60)
            log.seek(0)
            out = log.read().decode("utf-8", "replace")
        return why, record, out

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("bwrap", path=os.defpath), "Linux bwrap only")
    def test_project_venv_runs_read_only_with_chained_links_and_confines_host(self):
        fx = _make_chained_venv(self.root)
        repo, real, home, extra = fx["repo"], fx["real"], fx["home"], fx["extra"]
        host = subprocess.run(
            [str(repo / ".venv" / "bin" / "python"), "-c",
             "import os, sys; print(sys.prefix, sys.base_prefix, os.__file__)"],
            env=fx["env"], capture_output=True, text=True, check=True).stdout.strip()
        fx["host_ran"].unlink(missing_ok=True)
        why, rec, out = self._judge(
            repo, fx["head"], {**fx["env"], "LEAK_SECRET": "nope"},
            f"test \"$(command -v python)\" = '{repo}/.venv/bin/python' && python -V && "
            f"python3 -c 'import os, sys, venvonly; assert venvonly.VALUE == 42; "
            f"assert \"LEAK_SECRET\" not in os.environ; "
            f"sys.exit(\"%s %s %s\" % (sys.prefix, sys.base_prefix, os.__file__) != \"{host}\")'",
            f"! touch '{repo}/.venv/new' && ! touch '{real}/new' && ! cat '{home}/.secret' && "
            f"! cat '{home}/.local/token' && ! ls '{extra}' && ! test -e '{repo}/hostside.py' && touch inside",
        )
        self.assertEqual(why, "", out)
        self.assertEqual([(r["exit"], r["counts"]) for r in rec["findings"]], [(0, False), (0, False)], out)
        self.assertFalse(fx["host_ran"].exists(), "project Python ran on host")

        # Relative symlinks in the runtime chain also work identically inside the box.
        ver = fx["ver"]
        folder_link, bin_link = fx["folder_link"], fx["bin_link"]
        folder_link.unlink()
        folder_link.symlink_to(f"cpython-{ver}.0")
        bin_link.unlink()
        bin_link.symlink_to(f"../share/python/cpython-{ver}/bin/python{ver}")
        why2, rec2, out2 = self._judge(
            repo, fx["head"], fx["env"],
            "python -c 'import venvonly; assert venvonly.VALUE == 42'",
            f"! cat '{home}/.local/token'",
        )
        self.assertEqual(why2, "", out2)
        self.assertEqual([(r["exit"], r["counts"]) for r in rec2["findings"]], [(0, False), (0, False)], out2)
        self.assertFalse(fx["host_ran"].exists(), "project Python ran on host")

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("bwrap", path=os.defpath), "Linux bwrap only")
    def test_missing_module_counts_noting_it_without_host_probe_and_other_failures_count(self):
        fx = _make_chained_venv(self.root)
        repo, head, env = fx["repo"], fx["head"], fx["env"]
        for cmd, mod in (
            ("python3 -c 'import hostonly'", "hostonly"),
            ("python3 -c 'print(\"STDOUT_LINE\"); import hostonly'", "hostonly"),
            ("python3 -m hostonly", "hostonly"),
            ("python3 -m hostonly.sub", "hostonly"),
            ("python3 -m unittest test_needs_hostonly", "hostonly"),
            ("python3 -m unittest -b test_buf", "hostonly"),
            ("python3 -c 'import brokenown'", "nosuchlib_zq"),
            ("python3 -c 'import nosuchlib_zq'", "nosuchlib_zq"),
            ("python3 -c 'import hostside'", "hostside"),
            ("python3 -c 'import os.nosuch'", "os.nosuch"),
            ("python3 -m os.path.nosuch", "os.path.nosuch"),
            ("python3 -c 'import importlib.util; importlib.util.find_spec(\"json.decoder.x\")'", "json.decoder.x"),
        ):
            with self.subTest(blocked=cmd):
                why, rec, out = self._judge(repo, head, env, cmd)
                self.assertEqual((why, rec["verdict"]), ("", "fails"), out)  # bug 247: noted, counted, never blocked
                self.assertEqual([(r["counts"], r["replay"]) for r in rec["findings"]], [(True, NOTE % mod)], out)
        self.assertFalse(fx["host_ran"].exists(), "project Python ran on host")
        self.assertFalse(fx["marker"].exists(), "host module code executed")

        why, rec, out = self._judge(
            repo, head, env,
            "python3 -c 'import venvonly, sys; sys.exit(3)'",
            "python3 -c 'import os; os.nosuch'",
            "(python3 -c 'import hostonly' || true) && python3 -c 'raise AssertionError(1)'",
        )
        self.assertEqual(why, "", out)
        self.assertEqual(rec["verdict"], "fails")
        self.assertEqual([(r["exit"], r["counts"]) for r in rec["findings"]], [(3, True), (1, True), (1, True)], out)
        self.assertFalse(fx["host_ran"].exists(), "project Python ran on host")
        self.assertFalse(fx["marker"].exists(), "host module code executed")

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("bwrap", path=os.defpath), "Linux bwrap only")
    def test_without_venv_or_with_broken_venv_box_stays_unchanged_and_missing_module_counts(self):
        fx = _make_chained_venv(self.root)
        repo, head, env = fx["repo"], fx["head"], fx["env"]
        shutil.move(str(repo / ".venv"), str(self.root / "venv-away"))
        why, rec, out = self._judge(
            repo, head, env,
            'test "$PATH" = /opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin && '
            'test "$(command -v python3)" = /usr/bin/python3',
        )
        self.assertEqual(why, "", out)
        self.assertEqual([(r["exit"], r["counts"]) for r in rec["findings"]], [(0, False)], out)

        why_mod, rec_mod, out_mod = self._judge(repo, head, env, "python3 -c 'import sys; sys.path[:] = []; import json'")
        self.assertEqual((why_mod, rec_mod["verdict"]), ("", "fails"), out_mod)
        self.assertEqual([(r["counts"], r["replay"]) for r in rec_mod["findings"]], [(True, NOTE % "json")], out_mod)

        why_fail, rec_fail, out_fail = self._judge(repo, head, env, "exit 3")
        self.assertEqual((why_fail, rec_fail["verdict"]), ("", "fails"), out_fail)
        self.assertEqual([(r["exit"], r["counts"]) for r in rec_fail["findings"]], [(3, True)], out_fail)

        # A .venv without pyvenv.cfg or with only a dangling python link does not alter PATH or break python3.
        (repo / ".venv" / "bin").mkdir(parents=True)
        (repo / ".venv" / "bin" / "python3").symlink_to(self.root / "does-not-exist")
        for with_cfg in (False, True):
            if with_cfg:
                (repo / ".venv" / "pyvenv.cfg").write_text("home = /usr/bin\n")
            why, rec, out = self._judge(repo, head, env, 'test "$(command -v python3)" = /usr/bin/python3')
            self.assertEqual(why, "", out)
            self.assertEqual([(r["exit"], r["counts"]) for r in rec["findings"]], [(0, False)], out)

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("bwrap", path=os.defpath), "Linux bwrap only")
    def test_shared_symlink_with_kernel_interpreter_and_heal_retry_limit(self):
        fx = _make_chained_venv(self.root)
        repo, head, env = fx["repo"], fx["head"], fx["env"]
        for exe in (fx["bin_link"], fx["folder_link"] / "bin" / f"python{fx['ver']}"):
            with self.subTest(exe=exe):
                with patch.object(replay_box.sys, "executable", str(exe)), \
                        patch.object(replay_box.sys, "base_prefix", str(fx["real"])):
                    why, rec, out = self._judge(repo, head, env, "python -c 'import venvonly'")
                self.assertEqual(why, "", out)
                self.assertEqual([(r["exit"], r["counts"]) for r in rec["findings"]], [(0, False)], out)

        # A review blocked by an in-box start failure (exit 127) is retried once in total by heal().
        why = review.NO_REPLAY + replay_box.COMMAND_UNSTARTED + "127, which the shell gives a command it could not start"
        path = repo / ".ceo" / "runs" / "001-mod" / "review.json"
        path.parent.mkdir(parents=True)
        blocked = dict(order="orders/001-mod.md", verdict="blocked", reason=why, retries=[])
        path.write_text(json.dumps(blocked))
        with patch.dict(os.environ, env, clear=True), patch.object(ceo_agents, "now", return_value="2026-12-16T12:00:00+00:00"):
            ceo_agents.heal(repo)
            first = json.loads(path.read_text())
            self.assertEqual((first["verdict"], len(first["retries"])), ("retry", 1))
            path.write_text(json.dumps({**blocked, "retries": first["retries"]}))
            ceo_agents.heal(repo)
            self.assertEqual(json.loads(path.read_text())["verdict"], "blocked")
        with patch.dict(os.environ, env, clear=True), patch.object(ceo_agents, "now", return_value="2026-12-17T12:00:00+00:00"):
            ceo_agents.heal(repo)
            self.assertEqual(json.loads(path.read_text())["verdict"], "blocked")

    def _remake_venv(self, fx, python, *flags):
        venv = fx["repo"] / ".venv"
        shutil.rmtree(venv)
        subprocess.run([str(python), "-B", "-m", "venv", *flags, "--without-pip", str(venv)], env=fx["env"], check=True)
        site = subprocess.run([str(venv / "bin" / "python"), "-I", "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
                              env=fx["env"], capture_output=True, text=True, check=True).stdout.strip()
        (Path(site) / "venvonly.py").write_text("VALUE = 42\n")
        return venv

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("bwrap", path=os.defpath), "Linux bwrap only")
    def test_venv_from_a_python_copied_into_a_shared_user_folder_binds_the_executable_alone(self):
        fx = _make_chained_venv(self.root)
        home, ver = fx["home"], fx["ver"]
        (home / "bin").mkdir()
        shutil.copy2(os.path.realpath(sys.executable), home / "bin" / f"python{ver}")
        (home / "bin" / "other-tool").write_text("shared\n")
        self._remake_venv(fx, home / "bin" / f"python{ver}")
        with patch.dict(os.environ, {"HOME": str(home)}):
            args, _, _ = replay_box.venv_mount(fx["repo"], self.root / "checkout", ("/usr", "/bin", "/sbin", "/lib", "/lib64"))
        binds = [Path(args[i + 1]) for i, flag in enumerate(args) if flag == "--ro-bind"]
        self.assertEqual(binds, [home / "bin" / f"python{ver}"])
        why, rec, out = self._judge(
            fx["repo"], fx["head"], fx["env"],
            f"python -c 'import os, sys, venvonly; sys.exit(not os.__file__.startswith(sys.base_prefix))' && ! cat '{home}/bin/other-tool'")
        self.assertEqual(why, "", out)
        self.assertEqual([(r["exit"], r["counts"]) for r in rec["findings"]], [(0, False)], out)

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("bwrap", path=os.defpath), "Linux bwrap only")
    def test_copied_venv_made_through_a_shared_folder_link_runs_on_the_runtime_its_home_finds(self):
        # Its home is ~/.local/bin, which CPython walks up by name: no stdlib there, so the build's own prefix runs and
        # the installation the link in ~/.local/bin reaches is never loaded, nor bound.
        fx = _make_chained_venv(self.root)
        real = fx["real"]
        venv = self._remake_venv(fx, fx["bin_link"], "--copies")
        self.assertFalse((venv / "bin" / "python").is_symlink())
        with patch.dict(os.environ, fx["env"], clear=True):
            args, _, _ = replay_box.venv_mount(fx["repo"], self.root / "checkout", ("/usr", "/bin", "/sbin", "/lib", "/lib64"))
        binds = [Path(args[i + 1]) for i, flag in enumerate(args) if flag == "--ro-bind"]
        self.assertEqual(binds, [])
        host = subprocess.run([str(venv / "bin" / "python"), "-I", "-c", "import os, sys; print(sys.base_prefix, os.__file__)"],
                              env=fx["env"], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(Path(host.split()[0]).resolve(), Path(sys.base_prefix).resolve())
        why, rec, out = self._judge(
            fx["repo"], fx["head"], fx["env"],
            f"python -c 'import os, sys, venvonly; sys.exit(\"%s %s\" % (sys.base_prefix, os.__file__) != \"{host}\")'",
            f"! touch '{real}/new'")
        self.assertEqual(why, "", out)
        self.assertEqual([(r["exit"], r["counts"]) for r in rec["findings"]], [(0, False), (0, False)], out)

    @unittest.skipIf(sys.platform == "darwin" and sysconfig.get_config_var("PYTHONFRAMEWORK"),
                     "a copy of a macOS framework Python still finds the framework it was built in")
    def test_venv_runtime_is_found_from_its_home_by_name_never_from_where_its_links_lead(self):
        # CPython's prefix search starts at pyvenv.cfg's home and walks it up by name: an executable the venv links
        # into another installation, or a folder link in home, never makes that other installation the runtime.
        ver = "%d.%d" % sys.version_info[:2]
        env = dict(PATH="/usr/bin:/bin", HOME=str(self.root / "home"), LC_ALL="C", PYTHONDONTWRITEBYTECODE="1")
        def install(prefix):
            (prefix / "bin").mkdir(parents=True)
            shutil.copy2(os.path.realpath(sys.executable), prefix / "bin" / f"python{ver}")
            shutil.copytree(sysconfig.get_paths()["stdlib"], prefix / "lib" / f"python{ver}", symlinks=True)
            return prefix / "bin" / f"python{ver}"
        def mount(repo, made_by, link_to=None):
            subprocess.run([str(made_by), "-I", "-B", "-m", "venv", "--without-pip", str(repo / ".venv")], env=env, check=True)
            if link_to is not None:
                for name in ("python", "python3", f"python{ver}"): (repo / ".venv" / "bin" / name).unlink()
                (repo / ".venv" / "bin" / "python").symlink_to(link_to)
                (repo / ".venv" / "bin" / "python3").symlink_to("python")
            prefix = subprocess.run([str(repo / ".venv" / "bin" / "python"), "-I", "-c", "import sys; print(sys.base_prefix)"],
                                    env=env, capture_output=True, text=True, check=True).stdout.strip()
            (checkout := repo.parent / (repo.name + "-checkout")).mkdir()
            with patch.dict(os.environ, env, clear=True):
                args, _, _ = replay_box.venv_mount(repo, checkout, ("/usr", "/bin", "/sbin", "/lib", "/lib64"))
            return Path(prefix).resolve(), [Path(args[i + 1]) for i, flag in enumerate(args) if flag == "--ro-bind"]
        runtime, unrelated = install(self.root / "runtime"), install(self.root / "unrelated")
        (one := self.root / "one").mkdir()
        prefix, binds = mount(one, runtime, link_to=unrelated)
        self.assertEqual(prefix, self.root / "runtime")
        self.assertEqual(binds, [self.root / "runtime", unrelated])
        # home = <folder link>/bin, the link to a bin folder whose parent holds a stdlib CPython never looks in.
        (outer := self.root / "outer").mkdir()
        shutil.move(str(self.root / "unrelated" / "lib"), outer / "lib")
        (outer / "inner").mkdir()
        shutil.move(str(self.root / "unrelated" / "bin"), outer / "inner" / "bin")
        (self.root / "via").symlink_to(outer / "inner")
        (two := self.root / "two").mkdir()
        prefix, binds = mount(two, self.root / "via" / "bin" / f"python{ver}")
        self.assertEqual(prefix, Path(sys.base_prefix).resolve())
        self.assertEqual(binds, [outer / "inner" / "bin" / f"python{ver}"])

    def test_doctest_expecting_another_exception_blocks_only_when_it_got_a_missing_module(self):
        (folder := self.root / "doc").mkdir()
        expect = '    """\n    >>> f()\n    Traceback (most recent call last):\n    ...\n    KeyError: \'k\'\n    """\n'
        (folder / "dep.py").write_text(f"def f():\n{expect}    from ceo_doc_dep import thing\n")
        (folder / "other.py").write_text(f"def f():\n{expect}    raise ValueError('not a key')\n")
        (folder / "chained.py").write_text(f"def f():\n{expect}    try:\n        import ceo_doc_dep\n"
                                           "    except ImportError:\n        raise RuntimeError('real failure')\n")
        (folder / "printed.py").write_text(f"def f():\n{expect}    print('no exception at all')\n")
        (folder / "test_suite.py").write_text(
            "import doctest, dep\ndef load_tests(loader, tests, ignore):\n"
            "    tests.addTests(doctest.DocTestSuite(dep))\n    return tests\n")
        for args, want in (
            (("-m", "doctest", "dep.py"), "ceo_doc_dep"),
            (("-m", "unittest", "test_suite"), "ceo_doc_dep"),
            (("-m", "doctest", "other.py"), None),
            (("-m", "doctest", "chained.py"), None),
            (("-m", "doctest", "printed.py"), None),
        ):
            with self.subTest(args=args), tempfile.TemporaryFile() as log:
                process = subprocess.run([sys.executable, "-B", *args], cwd=folder, stdout=log, stderr=subprocess.STDOUT)
                self.assertEqual(process.returncode, 1)
                reason = replay_box.unstarted(process.returncode, log, 0)
                if want:
                    self.assertTrue(reason.startswith(replay_box.COMMAND_UNSTARTED) and repr(want) in reason, reason)
                else:
                    self.assertEqual(reason, "")

    def test_doctest_failures_block_only_when_each_is_a_missing_module_or_its_unbound_name(self):
        (folder := self.root / "doc").mkdir()
        (folder / "from_import.txt").write_text(">>> from ceo_doc_dep import thing\n>>> thing()\n1\n>>> 2\n2\n")
        (folder / "mixed.txt").write_text(">>> import ceo_doc_dep\n>>> 1 + 1\n3\n")
        (folder / "other_name.txt").write_text(">>> import ceo_doc_dep as dep\n>>> ceo_doc_dep.x\n1\n")
        (folder / "test_suite.py").write_text(
            "import doctest\ndef load_tests(loader, tests, ignore):\n"
            "    tests.addTests(doctest.DocFileSuite('from_import.txt'))\n    return tests\n")
        (folder / "mod.py").write_text('"""\n>>> import ceo_doc_dep.sub as s\n>>> s.f()\n"""\n')
        for args, want in (
            (("-m", "doctest", "from_import.txt"), "ceo_doc_dep"),
            (("-m", "doctest", "-v", "from_import.txt"), "ceo_doc_dep"),
            (("-m", "unittest", "test_suite"), "ceo_doc_dep"),
            (("-m", "doctest", "mod.py"), "ceo_doc_dep"),
            (("-m", "doctest", "mixed.txt"), None),
            (("-m", "doctest", "other_name.txt"), None),
        ):
            with self.subTest(args=args), tempfile.TemporaryFile() as log:
                process = subprocess.run([sys.executable, "-B", *args], cwd=folder, stdout=log, stderr=subprocess.STDOUT)
                self.assertEqual(process.returncode, 1)
                reason = replay_box.unstarted(process.returncode, log, 0)
                if want:
                    self.assertTrue(reason.startswith(replay_box.COMMAND_UNSTARTED) and repr(want) in reason, reason)
                else:
                    self.assertEqual(reason, "")

    def test_security_guards_refuse_protected_ancestors_and_symlink_loops(self):
        home = self.root / "u"
        repo = self.root / "r"
        folder = repo / ".ceo" / "review" / "s.replay"
        for d in (home / ".local" / "bin", home / "bin", repo, folder):
            d.mkdir(parents=True)
        with patch.dict(os.environ, {"HOME": str(home)}):
            protected = replay_box._protected(folder, repo)
            # No runtime tree is a home, a shared user folder, the repo or the root, whatever holds the landmark.
            for prefix in (home, home / ".local", repo, Path("/")):
                for start in (prefix, prefix / "bin"):
                    with self.subTest(prefix=prefix, start=start):
                        tree = replay_box.runtime_tree(start, ["9.1"], protected)
                        self.assertTrue(tree is None or not any(p.is_relative_to(tree) for p in protected), tree)
            (home / ".local" / "lib" / "python9.1").mkdir(parents=True)
            (home / ".local" / "lib" / "python9.1" / "os.py").write_text("")
            self.assertEqual(replay_box.runtime_tree(home / ".local" / "bin", ["9.1"], protected),
                             home.resolve() / ".local" / "lib" / "python9.1")
            self.assertIsNone(replay_box.runtime_tree(home / "bin", ["9.2"], protected))
            # Symlinked .venv pointing at home or repo is refused even if pyvenv.cfg exists.
            (home / "pyvenv.cfg").write_text("home = /usr/bin\n")
            (home / "bin" / "python").symlink_to(sys.executable)
            (repo / ".venv").symlink_to(home)
            self.assertEqual(replay_box.venv_mount(repo, folder, ("/usr", "/bin")), ([], None, None))
        # Symlink loop stops cleanly.
        a, b = self.root / "loop_a", self.root / "loop_b"
        a.symlink_to(b)
        b.symlink_to(a)
        self.assertEqual(replay_box._walk_links(a), (None, []))
        self.assertFalse(hasattr(replay_box, "host_module_failure"))
        self.assertFalse(Path(replay_box.__file__).with_name("replay_probe.py").exists())

    def test_missing_modules_parser_covers_python_unittest_pytest_and_rejects_false_positives(self):
        positive = [
            ("direct", "Traceback (most recent call last):\n  File '<string>', line 1\nModuleNotFoundError: No module named 'hostonly'\n", ["hostonly"]),
            ("runpy", "/tmp/p/.venv/bin/python: No module named pytest\n", ["pytest"]),
            ("runpy-sub", "/usr/bin/python3: Error while finding module specification for 'a.b' (ModuleNotFoundError: No module named 'a')\n", ["a"]),
            ("not-a-pkg", "ModuleNotFoundError: No module named 'os.nosuch'; 'os' is not a package\n", ["os.nosuch"]),
            ("runpy-not-a-pkg", "/usr/bin/python3: Error while finding module specification for 'os.path.x' (ModuleNotFoundError: "
                                "__path__ attribute not found on 'os.path' while trying to find 'os.path.x')\n", ["os.path.x"]),
            ("pytest-not-a-pkg", "=== FAILURES ===\n/a/test_x.py:2: ModuleNotFoundError: No module named 'os.x'; 'os' is not a package\n"
                                 "=== 1 failed in 0.01s ===\n", ["os.x"]),
            ("make-wrap", "ModuleNotFoundError: No module named 'hostonly'\nmake: *** [Makefile:2: test] Error 1\n", ["hostonly"]),
            ("subproc-wrap", "ModuleNotFoundError: No module named 'hostonly'\nTraceback (most recent call last):\n"
                             "  File 'x.py', line 1\nsubprocess.CalledProcessError: Command '['python3', '-c', 'import hostonly']' returned non-zero exit status 1.\n", ["hostonly"]),
            ("pytest-collect", "=== ERRORS ===\n___ ERROR collecting test_a.py ___\ntest_a.py:1: in <module>\n"
                               "    import hostonly\nE   ModuleNotFoundError: No module named 'hostonly'\n"
                               "=== short test summary info ===\nERROR test_a.py\n"
                               "!!! Interrupted: 1 error during collection !!!\n1 error in 0.05s\n", ["hostonly"]),
            ("pytest-long", "=== FAILURES ===\n___ test_x ___\n    def test_x():\n>       import hostonly\n"
                            "E       ModuleNotFoundError: No module named 'hostonly'\n\ntest_x.py:2: ModuleNotFoundError\n"
                            "--- Captured stdout call ---\nhello\n"
                            "=== short test summary info ===\nFAILED test_x.py::test_x - ModuleNotFoundError: No module named 'hostonly'\n"
                            "=== 1 failed in 0.02s ===\n", ["hostonly"]),
            ("pytest-line", "=== FAILURES ===\n/a/test_x.py:2: ModuleNotFoundError: No module named 'hostonly'\n"
                            "=== 1 failed in 0.01s ===\n", ["hostonly"]),
            ("pytest-native", "=== ERRORS ===\n___ ERROR collecting test_a.py ___\nTraceback (most recent call last):\n"
                              "  File 'test_a.py', line 1\nModuleNotFoundError: No module named 'hostonly'\n"
                              "=== 1 error in 0.01s ===\n", ["hostonly"]),
            ("pytest-conftest", "ImportError while loading conftest '/a/conftest.py'.\nconftest.py:1: in <module>\n"
                                "    import hostonly\nE   ModuleNotFoundError: No module named 'hostonly'\n", ["hostonly"]),
            ("chained", "Traceback (most recent call last):\n  File 'a.py', line 1\nKeyError: 'x'\n\n"
                        "During handling of the above exception, another exception occurred:\n\n"
                        "Traceback (most recent call last):\n  File 'b.py', line 1\nModuleNotFoundError: No module named 'hostonly'\n", ["hostonly"]),
            ("pytest-tb-no", "F\n=== short test summary info ===\n"
                             "FAILED test_x.py::test_x - ModuleNotFoundError: No module named 'hostonly'\n1 failed in 0.01s\n", ["hostonly"]),
        ]
        for label, text, want in positive:
            with self.subTest(positive=label):
                self.assertEqual(replay_box.missing_modules(text), want)
        negative = [
            ("not-a-pkg-then-assert", "ModuleNotFoundError: No module named 'os.nosuch'; 'os' is not a package\nAssertionError: x\n"),
            ("assert-mentions", "Traceback (most recent call last):\n  File 'x.py', line 1\n"
                                "    assert \"ModuleNotFoundError: No module named 'hostonly'\" == 'x'\nAssertionError\n"),
            ("swallowed-then-assert", "ModuleNotFoundError: No module named 'hostonly'\nAssertionError: real\n"),
            ("pytest-assert-diff", "=== FAILURES ===\n___ test_bad ___\n>       assert msg == 'x'\n"
                                   "E       AssertionError: assert ... == 'x'\nE         + ModuleNotFoundError: No module named 'hostonly'\n"
                                   "test_bad.py:2: AssertionError\n=== 1 failed in 0.02s ===\n"),
            ("pytest-mixed", "=== FAILURES ===\n___ test_a ___\nE   ModuleNotFoundError: No module named 'hostonly'\n"
                             "___ test_b ___\nE   AssertionError: boom\n=== 2 failed in 0.02s ===\n"),
            ("unittest-mixed", "=" * 70 + "\nERROR: test_a\n" + "-" * 70 + "\nModuleNotFoundError: No module named 'hostonly'\n"
                               + "=" * 70 + "\nFAIL: test_b\n" + "-" * 70 + "\nAssertionError: 1 != 2\n"
                               + "-" * 70 + "\nRan 2 tests in 0.001s\n\nFAILED (failures=1, errors=1)\n"),
            ("message-holds-tb", "Traceback (most recent call last):\n  File '<stdin>', line 18, in <module>\n"
                                "AssertionError: ceo_decisions.DECISIONS cannot be read under tmpk: Traceback (most recent call last):\n"
                                "  File '<string>', line 1, in <module>\nModuleNotFoundError: No module named 'ceo_decisions'\n"),
            ("assertion-colon", "AssertionError: No module named hostonly\n"),
        ]
        for label, text in negative:
            with self.subTest(negative=label):
                self.assertEqual(replay_box.missing_modules(text), [])


if __name__ == "__main__":
    unittest.main()
