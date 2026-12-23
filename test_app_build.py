"""tools/app.sh keeps the builder's home folder and the checkout's own path out of the app it builds, and refuses a
bundle that still holds either before anything is signed; the bundle it checks is the one it signs. A copy of the
script runs in a scratch tree against stand-ins for cargo, swiftc, security, codesign, xcrun and uname: no Rust, keychain,
notary service, menu bar or network."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEP = "\x1f"  # what separates the flags in CARGO_ENCODED_RUSTFLAGS
BUNDLE = "app/src-tauri/target/release/bundle/macos/CEO.app"
CLEAN = "/build/.cargo/registry/src/index.crates.io-0/tauri-2.12.5/src/lib.rs"

STAND_INS = {  # first on PATH; cargo writes the bundle the case names, xcrun fails so nothing is notarized
    "cargo": r"""#!/bin/sh
echo "cargo $*" >> "$CALLS"
if [ "$1 $2" = "tauri build" ]; then
  printf '%s' "${CARGO_ENCODED_RUSTFLAGS-}" > "$FLAGS"
  app="$PWD/src-tauri/target/release/bundle/macos/CEO.app/Contents"
  mkdir -p "$app/MacOS"
  printf 'bin\000panicked at %s\000' "$IN_BINARY" > "$app/MacOS/ceo-app"
  printf '<plist>%s</plist>\n' "$IN_PLIST" > "$app/Info.plist"
fi
""",
    "security": """#!/bin/sh
echo '  1) 0123456789ABCDEF0123456789ABCDEF01234567 "Developer ID Application: Test Maker (TEAM000000)"'
echo '     1 valid identities found'
""",
    "codesign": '#!/bin/sh\necho "codesign $*" >> "$CALLS"\n',
    "swiftc": '#!/bin/sh\necho "swiftc $*" >> "$CALLS"\n',
    "xcrun": '#!/bin/sh\necho "xcrun $*" >> "$CALLS"\nexit 1\n',
    "uname": "#!/bin/sh\necho Darwin\n",
}
SIGNING_CARGO = STAND_INS["cargo"] + r"""
if [ "$1 $2" = "tauri build" ] && [ -n "${APPLE_SIGNING_IDENTITY:-}" ]; then  # the bundler signs, unless told not to
  for arg in "$@"; do
    if [ "$arg" = --no-sign ]; then exit 0; fi
  done
  codesign --sign "$APPLE_SIGNING_IDENTITY" "${app%/Contents}"
fi
"""
UNSET = ("CEO_HOME", "CEO_KERNEL", "CARGO_HOME", "RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "CEO_APP_IDENTITY", "CEO_APP_NOTARY_PROFILE")


class AppBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shelf = tempfile.TemporaryDirectory()  # the stand-ins read the case from the environment: one set serves all
        cls.bin = Path(cls.shelf.name).resolve()
        for name, text in STAND_INS.items():
            cls.script(cls.bin / name, text)

    @classmethod
    def tearDownClass(cls):
        cls.shelf.cleanup()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()  # physical, as cargo sees it
        self.home = self.work / "builder"  # beside the tree, not around it
        self.tree = self.work / "kernel copy"  # the space is why the flags travel encoded
        for folder in (self.home, self.tree / "tools", self.tree / "app"):
            folder.mkdir(parents=True)
        shutil.copy(ROOT / "tools" / "app.sh", self.tree / "tools" / "app.sh")
        # never the repository's own: that one would overwrite the owner's plugin
        self.script(self.tree / "tools" / "menubar.sh", '#!/bin/sh\ntouch "$MENUBAR"\n')
        self.remaps = SEP.join((f"--remap-path-prefix={self.home}=/build", f"--remap-path-prefix={self.tree}=/src"))

    @staticmethod
    def script(path, text):
        path.write_text(text)
        path.chmod(0o755)

    def build(self, binary=CLEAN, plist="CEO", **env):
        base = {key: value for key, value in os.environ.items() if key not in UNSET}
        base.update(HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}", CALLS=str(self.work / "calls"),
                    FLAGS=str(self.work / "flags"), MENUBAR=str(self.work / "menubar"),
                    IN_BINARY=binary, IN_PLIST=plist, **env)
        return subprocess.run(["bash", str(self.tree / "tools" / "app.sh")], env=base, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=60)

    def calls(self):
        path = self.work / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def flags(self):
        return (self.work / "flags").read_text(encoding="utf-8")

    def test_a_clean_bundle_passes_and_ends_with_the_apps_path(self):
        done = self.build()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines()[-1], str(self.tree / BUNDLE))
        self.assertTrue([line for line in self.calls() if line.startswith("codesign ")], "the bundle was not verified")
        self.assertTrue((self.work / "menubar").exists(), "the menu bar plugin was not installed")

    def test_cargo_builds_with_the_two_remaps_alone_when_the_caller_sets_no_flags(self):
        self.build()
        self.assertEqual(self.flags(), self.remaps)

    def test_the_callers_rustflags_come_first_split_at_spaces(self):
        (self.tree / "app" / "icon.svg").write_text("")  # a `*` flag word must stay a `*`, not name this file
        self.build(RUSTFLAGS="\t-C  debuginfo=0 *\t ")
        self.assertEqual(self.flags(), SEP.join(["-C", "debuginfo=0", "*", self.remaps]))

    def test_a_tab_inside_a_rustflags_word_stays_in_it_as_cargo_keeps_it(self):
        (self.tree / "app" / "native\tlibraries").mkdir()
        flag = "-Lnative=native\tlibraries"
        done = self.build(RUSTFLAGS=f"  {flag}  -C debuginfo=0 ")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.flags(), SEP.join([flag, "-C", "debuginfo=0", self.remaps]))

    def test_every_unicode_blank_at_a_pieces_ends_goes_as_cargo_trims_it(self):
        blanks = "\u0085\u00a0\u1680\u2000\u200a\u2028\u2029\u202f\u205f\u3000\t\n"
        for locale in ("C", "en_US.UTF-8"):
            for blank in blanks:
                with self.subTest(locale=locale, blank=f"U+{ord(blank):04X}"):
                    done = self.build(LC_ALL=locale, RUSTFLAGS=f"{blank}-C debuginfo=0{blank} {blank}{blank} -Lnative=a{blank}b")
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertEqual(self.flags().split(SEP)[:-2], ["-C", "debuginfo=0", f"-Lnative=a{blank}b"])

    def test_trims_nonbreaking_space_as_cargo_does_in_the_c_locale(self):
        done = self.build(LC_ALL="C", RUSTFLAGS="\u00a0-C debuginfo=0\u00a0")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.flags().split(SEP)[:-2], ["-C", "debuginfo=0"])

    def test_the_callers_encoded_flags_come_first_as_given_and_win_over_rustflags(self):
        given = SEP.join(["-C", "link-arg=a b"])  # a space inside one flag survives
        self.build(CARGO_ENCODED_RUSTFLAGS=given, RUSTFLAGS="-C debuginfo=0")
        self.assertEqual(self.flags(), given + SEP + self.remaps)

    def refused(self, done, file, path):
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn(f"{file} holds {path}", done.stderr)
        signed = [line for line in self.calls() if line.startswith(("codesign ", "xcrun "))]
        self.assertEqual(signed, [], "a leaking bundle went on to signing")
        self.assertFalse((self.work / "menubar").exists(), "a leaking bundle went on to the menu bar")

    def test_the_home_path_inside_the_binary_fails(self):
        done = self.build(binary=f"{self.home}/.cargo/registry/src/index.crates.io-0/tauri-2.12.5/src/lib.rs")
        self.refused(done, "Contents/MacOS/ceo-app", self.home)

    def test_the_checkout_path_inside_another_file_fails(self):
        done = self.build(plist=f"{self.tree}/app/src-tauri/src/main.rs")
        self.refused(done, "Contents/Info.plist", self.tree)

    def stand_in(self, name, text):  # for this test alone: the shelf is shared
        self.script(self.bin / name, text)
        self.addCleanup(self.script, self.bin / name, STAND_INS[name])

    def signing_bundler(self):  # Tauri signs while it bundles, as the real one does
        self.stand_in("cargo", SIGNING_CARGO)

    def test_the_bundler_never_signs_a_leaking_bundle(self):
        self.signing_bundler()
        done = self.build(binary=f"{self.home}/panic.rs")
        self.refused(done, "Contents/MacOS/ceo-app", self.home)

    def test_a_clean_bundle_is_signed_once_with_the_hardened_runtime_after_the_helper_in_it(self):
        self.signing_bundler()
        done = self.build()
        self.assertEqual(done.returncode, 0, done.stderr)
        signed = [line for line in self.calls() if " --sign " in line]
        self.assertEqual(len(signed), 2, signed)
        for line, part in zip(signed, (self.tree / BUNDLE / "Contents/MacOS/listen", self.tree / BUNDLE)):  # the checked app, last
            self.assertIn("--options runtime", line)
            self.assertIn("--entitlements src-tauri/entitlements.plist", line)  # else the Mac gives it no microphone
            self.assertIn("Developer ID Application: Test Maker (TEAM000000)", line)
            self.assertTrue(line.endswith(f" {part}"), line)
        built = [line.split()[0] for line in self.calls() if line.startswith(("cargo tauri build", "swiftc "))]
        self.assertEqual(built, ["swiftc", "cargo"], "a second build is a bundle nothing checked, and the helper is there before it")
        self.assertNotIn(str(self.tree), next(line for line in self.calls() if line.startswith("swiftc ")), "the helper would hold the checkout's path")

    def test_a_signing_rebuild_could_not_put_a_home_path_in_what_codesign_receives(self):
        self.stand_in("cargo", STAND_INS["cargo"] + r'''
if [ "$1 $2" = "tauri build" ] && [ -n "$APPLE_SIGNING_IDENTITY" ]; then  # a build that signs adds a leak of its own
  for arg in "$@"; do
    if [ "$arg" = --no-sign ]; then exit 0; fi
  done
  printf 'bin\000panicked at %s\000' "$HOME/generated.rs" > "$app/MacOS/ceo-app"
  codesign --sign "$APPLE_SIGNING_IDENTITY" "$(dirname "$app")"
fi
''')
        self.stand_in("codesign", STAND_INS["codesign"] + r'''
for bundle in "$@"; do :; done
case " $* " in
  *" --sign "*)
    if grep -aFq -e "$HOME" "$bundle/Contents/MacOS/ceo-app"; then
      echo 'codesign received a leaking bundle' >> "$CALLS"
    fi
    ;;
esac
''')
        done = self.build()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("codesign --force", "\n".join(self.calls()), "the bundle was not signed")
        self.assertNotIn("codesign received a leaking bundle", self.calls())

    def stale_app(self):  # an older build's app, sorting before CEO.app
        stale = self.tree / Path(BUNDLE).parent / "AAA.app"
        (stale / "Contents").mkdir(parents=True)
        (stale / "Contents" / "Info.plist").write_text("<plist>Old app</plist>")
        return stale

    def test_an_older_app_beside_the_new_one_is_not_the_one_checked(self):
        self.stale_app()
        done = self.build(binary=f"{self.home}/panic.rs")
        self.refused(done, "Contents/MacOS/ceo-app", self.home)

    def test_an_older_app_beside_the_new_one_is_not_the_one_returned(self):
        self.stale_app()
        done = self.build()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines()[-1], str(self.tree / BUNDLE))

    def test_the_app_finds_its_kernel_by_the_ceo_homes_file_and_holds_no_built_path_to_it(self):
        sources = "\n".join(path.read_text() for path in sorted((ROOT / "app/src-tauri/src").glob("*.rs")))
        built_in = re.findall(r'\b(?:option_)?env!\(\s*"(CARGO_MANIFEST_\w+|OUT_DIR|CARGO_TARGET_TMPDIR|CARGO_BIN_EXE_\w*)"', sources)
        self.assertEqual(built_in, [], "the app names a build path Cargo would write into its binary")
        self.assertIn('ceo_home.join("kernel-checkout")', sources)
        for env, ceo in (({}, self.home / ".ceo"), ({"CEO_HOME": ""}, self.home / ".ceo"),
                         ({"CEO_HOME": "~/elsewhere"}, self.home / "elsewhere"), ({"CEO_HOME": str(self.work / "ceo")}, self.work / "ceo")):
            with self.subTest(env=env):
                done = self.build(binary="/src/app/src-tauri", **env)  # the remapped checkout path passes the check
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual((ceo / "kernel-checkout").read_text(), f"{self.tree}\n")
                self.assertEqual(sorted(one.name for one in ceo.iterdir()), ["kernel-checkout"])
        for left in (self.home / ".ceo" / "kernel-checkout", self.work / "calls", self.work / "menubar"):
            left.unlink()
        self.refused(self.build(binary=f"{self.tree}/app/src-tauri"), "Contents/MacOS/ceo-app", self.tree)
        self.assertFalse((self.home / ".ceo" / "kernel-checkout").exists(), "a refused bundle named the kernel anyway")

    def test_a_build_leaves_a_kernel_already_named_and_replaces_one_that_is_gone(self):
        ceo, kernel = self.work / "ceo", self.work / "real kernel"
        (kernel / "tools").mkdir(parents=True)
        (kernel / "tools" / "reach.py").write_text("")
        ceo.mkdir()
        file, older = ceo / "kernel-checkout", ceo / "app-kernel"  # an older app's second file: it stays as it is
        older.write_text("/a/deleted clone\n")
        for named, left in ((kernel, kernel), (self.work / "deleted clone", self.tree)):
            with self.subTest(named=named):
                file.write_text(f"{named}\n")
                done = self.build(CEO_HOME=str(ceo))
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual([one.read_text() for one in (file, older)], [f"{left}\n", "/a/deleted clone\n"])
                self.assertEqual(done.stdout.splitlines()[-1], str(self.tree / BUNDLE))


if __name__ == "__main__":
    unittest.main()
