"""The merge lane end to end: approved pieces travel together, up to ten in one check of the joined commit; a red
check of several is checked again in halves, so a bad piece is found alone and the sound ones land. Built on
test_door's scene: a bare origin, the fake gh, the stub worker and reviewer, and a stand-in gate.sh that writes, for
each run of the check, the pieces that check adds to main (its files 9nn-x.txt against origin/main) as one line."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import ceo_train
import test_door
from ceo_base import events

MODES = '''
elif mode in ("machinery", "clash"):  # its own file, and one line on gate.sh or a shared.txt every clash writes alike
    name = os.path.basename(os.getcwd()) + ".txt"
    other = "gate.sh" if mode == "machinery" else "shared.txt"
    open(name, "w").write(name + "\\n")
    open(other, "a").write("# written by " + name + "\\n")
    subprocess.run(["git", "add", name, other], check=True)
    subprocess.run(["git", "commit", "-qm", mode], check=True)
'''


class Train(test_door.DoorCase):
    def setUp(self):
        super().setUp()
        self.stub.write_text(test_door.STUB + MODES)
        self.held, self.ran = self.tmp / "held", self.tmp / "done-whens"

    def approve(self, names, gate="", workers={}):
        """The stand-in gate, then each name built by its worker (own unless workers names one) and reviewed, oldest
        first; its done-when writes its name to self.ran."""
        held = shlex.quote(str(self.held))
        self.gate(f"git diff --name-only origin/main HEAD -- '[0-9]*.txt' | sed 's/[.]txt$//' | tr '\\n' ' ' >> {held}\n"
                  f"echo >> {held}\n{gate}")
        for name in names:
            self.approved(name, worker=workers.get(name, "own"),
                          done_when=f"test -f {name}.txt && echo {name} >> {shlex.quote(str(self.ran))}")

    def approved(self, name, **how):
        self.reviewed(name, **how)
        self.assertEqual(self.read(name, "review.json").get("verdict"), "survives", name)

    def checked(self):
        """Each run of the check so far: the set of pieces it held."""
        return [set(line.split()) for line in self.held.read_text().splitlines()] if self.held.exists() else []

    def states(self):
        return {pr["head"].removeprefix("order/"): pr["state"] for pr in self.server()}

    def failures(self, name):
        return [one["what"] for one in self.read(name).get("door_failures", ())]

    def doors(self, done, most):
        """Doors until done() holds, at most most of them; what they said."""
        said = ""
        for _ in range(most):
            if done():
                break
            door = self.door()
            said += f"\n-- door exited {door.returncode}\n{door.stdout}{door.stderr}"
        return said[-4000:]

    def cut_gate(self, slug):
        """Gate lines that push slug's cut to origin's main from another checkout, writer(slug)'s, while a check holding
        slug runs and once: the owner's folder never holds the cut."""
        writer = shlex.quote(str(self.tmp / f"cut-{slug}"))
        return (f"if test -f {slug}.txt && test ! -f orders/{slug}.cut; then\n"
                f"    git -C {writer} push -q origin HEAD:refs/heads/main || exit 77\nfi")

    def writer(self, slug):
        """Once the pieces are approved: a clone of origin's main with orders/<slug>.cut committed on it."""
        writer = self.tmp / f"cut-{slug}"
        self.git("clone", "-q", str(self.origin), str(writer))
        (writer / "orders" / f"{slug}.cut").write_text("cut while its check ran\n")
        self.git("-C", str(writer), "add", f"orders/{slug}.cut")
        self.git("-C", str(writer), "commit", "-qm", f"Cut {slug}")

    def submodule(self):
        """repo-fixture, a tracked submodule: its file ready exists only where a done-when initializes it."""
        source = self.tmp / "source-repo"
        self.git("init", "-q", "-b", "main", str(source))
        (source / "ready").write_text("ready\n")
        self.git("-C", str(source), "add", "ready")
        self.git("-C", str(source), "commit", "-qm", "submodule content")
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(source), "repo-fixture")
        self.commit_all("track the submodule")


class Three(Train):
    def test_three_approved_pieces_land_after_one_run_of_the_check(self):
        names = ["981-a", "982-b", "983-c"]
        self.approve(names)
        before = self.ran.read_text().split()
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [set(names)], f"one door ran the check on {self.checked()}, not once on all three{said}")
        self.assertEqual(self.states(), dict.fromkeys(names, "MERGED"), said)
        for name in names:
            self.assertTrue(self.read(name).get("merged") and self.settled(name), f"{name} is not recorded merged and cleared{said}")
        self.assertEqual(sorted(self.ran.read_text().split()[len(before):]), names, "each piece's done-when did not run once at the door")
        tested = self.marks.read_text().split()[0]
        self.assertEqual(self.on_origin("refs/heads/main^{tree}"), self.on_origin(f"{tested}^{{tree}}"), "main is not the tree checked")


class OneBad(Train):
    """The stand-in gate is red whenever 982-bad.txt is in the tree."""
    def one_red(self, slug, before, review, branch, said):
        """The record of a single failed merge check today: door_failures alone added, one red of ./gate.sh; its review,
        its branch on origin and its open pull request kept; its last event a retry."""
        after = self.read(slug)
        self.assertEqual({key: value for key, value in after.items() if key != "door_failures"}, before, said)
        self.assertEqual([(one["what"], one["exit"]) for one in after.get("door_failures", ())], [("./gate.sh", 1)], said)
        self.assertEqual({k: v for k, v in self.read(slug, "review.json").items() if k != "posted"}, review, said)
        self.assertEqual(self.on_origin(f"refs/heads/order/{slug}"), branch, said)
        self.assertEqual(self.states()[slug], "OPEN", said)
        mine = [one["event"] for one in events(self.repo)[0] if one.get("slug") == slug]
        self.assertEqual(mine[-1:], ["retry"], said)
        return after["door_failures"][0]

    def kept(self, slug):
        return (self.read(slug), {k: v for k, v in self.read(slug, "review.json").items() if k != "posted"},
                self.on_origin(f"refs/heads/order/{slug}"))

    def test_a_single_bad_piece_at_the_door_reads_so_today(self):
        self.approve(["982-bad"], gate="[ ! -f 982-bad.txt ]")
        kept = self.kept("982-bad")
        said = self.doors(lambda: False, 1)
        self.one_red("982-bad", *kept, said)
        self.assertEqual(self.checked(), [{"982-bad"}], said)

    def test_a_red_train_lands_its_sound_pieces_and_records_the_bad_one_as_one_red(self):
        names = ["981-a", "982-bad", "983-c"]
        self.approve(names, gate="[ ! -f 982-bad.txt ]")
        kept = self.kept("982-bad")
        sound = lambda: {self.states()[name] for name in ("981-a", "983-c")} == {"MERGED"}
        said = self.doors(sound, 4)
        checks = self.checked()
        self.assertEqual(checks[:1], [set(names)], f"the first check held {checks[:1]}, not the train of three{said}")
        self.assertTrue(sound(), f"the sound pieces did not land: {self.states()}{said}")
        # Split (blueprint/Work.tla): the first half now, the second next, each split again when red.
        self.assertEqual(checks[:5], [set(names), {"981-a"}, {"982-bad", "983-c"}, {"982-bad"}, {"983-c"}],
                         f"the red train was not checked again in halves, the first now, the second next{said}")
        self.assertEqual(self.git("--git-dir", str(self.origin), "log", "--format=%H", "main", "--", "982-bad.txt"), "",
                         "main's history holds the bad piece")
        red = self.one_red("982-bad", *kept, said)
        tested = self.marks.read_text().split()
        self.assertEqual(checks[tested.index(red["joined"])], {"982-bad"}, f"its red was not a check of it alone: {checks}")
        self.reviewed("984-d")  # newer: its retry is still a check of it alone
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked()[len(checks)], {"982-bad"}, f"its retry held {self.checked()[len(checks):]}{said}")

    def test_a_red_check_splits_only_the_pieces_it_held(self):
        # 983-s cannot join beside 982-s, so the red check holds the other three; were 983-s split with them, it would
        # lead the second half, stop at its conflict with a main holding 982-s, and 984-bad would never be checked alone.
        first, sound, conflict, bad = "981-a", "982-s", "983-s", "984-bad"
        self.approve([first, sound, conflict, bad], gate=f"[ ! -f {bad}.txt ]", workers={sound: "clash", conflict: "clash"})
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [{first, sound, bad}, {first}, {sound, bad}, {sound}, {bad}], said)
        self.assertEqual(self.states(), {first: "MERGED", sound: "MERGED", conflict: "OPEN", bad: "OPEN"}, said)
        self.assertEqual(self.failures(bad), ["./gate.sh"], said)


class CutAboard(Train):
    def test_a_piece_cut_while_its_train_is_checked_does_not_land(self):
        names = ["981-a", "982-b", "983-c"]
        self.approve(names, gate=f"touch {shlex.quote(str(self.repo / 'orders' / '982-b.cut'))}")
        sound = lambda: {self.states()[name] for name in ("981-a", "983-c")} == {"MERGED"}
        said = self.doors(sound, 3)
        checks = self.checked()
        self.assertEqual(checks[:1], [set(names)], f"the first check held {checks[:1]}, not the train of three{said}")
        self.assertEqual(self.states()["982-b"], "OPEN", said)
        self.assertFalse(self.on_origin("refs/heads/main:982-b.txt"), f"the cut piece landed{said}")
        self.assertNotIn("merged", self.read("982-b"), said)
        self.assertEqual([one for one in checks[1:] if "982-b" in one], [], f"a later check held the cut piece: {checks}")
        self.assertTrue(sound(), f"the other two did not land: {self.states()}{said}")

    def test_a_rider_cut_during_a_red_check_joins_no_later_check(self):
        # The first check of the four cuts 984-c and is red on 983-bad; split, 984-c would ride the second half.
        first, sound, bad, cut = "981-a", "982-b", "983-bad", "984-c"
        cut_file = shlex.quote(str(self.repo / "orders" / f"{cut}.cut"))
        self.approve([first, sound, bad, cut], gate=f"! test -f {first}.txt || ! test -f {cut}.txt || touch {cut_file}\n[ ! -f {bad}.txt ]")
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [{first, sound, bad, cut}, {first, sound}, {bad}], said)
        self.assertEqual(self.states(), {first: "MERGED", sound: "MERGED", bad: "OPEN", cut: "OPEN"}, said)

    def test_a_rider_cut_on_origin_during_a_red_check_joins_no_later_check(self):
        # As above, its cut pushed to origin's main from another checkout: the door reads it there, fetched before each check.
        first, sound, bad, cut = "981-a", "982-b", "983-bad", "984-c"
        self.approve([first, sound, bad, cut], gate=f"{self.cut_gate(cut)}\n[ ! -f {bad}.txt ]")
        self.writer(cut)
        said = self.doors(lambda: False, 2)
        checks = self.checked()
        self.assertEqual(checks[:1], [{first, sound, bad, cut}], f"the first check held {checks[:1]}{said}")
        self.assertTrue(self.on_origin(f"refs/heads/main:orders/{cut}.cut"), f"the scene never cut {cut} on origin's main{said}")
        self.assertEqual([one for one in checks[1:] if cut in one], [], f"a check after its cut held {cut}: {checks}{said}")
        self.assertEqual(self.states(), {first: "MERGED", sound: "MERGED", bad: "OPEN", cut: "OPEN"}, said)
        self.assertFalse(self.on_origin(f"refs/heads/main:{cut}.txt"), f"the cut piece landed{said}")

    def test_a_rider_cut_on_origin_during_a_green_check_never_lands(self):
        # The check passes; the cut, on origin's main alone, refuses the push that holds it, fetched before it.
        names = ["981-a", "982-b", "983-c"]
        self.approve(names, gate=self.cut_gate("982-b"))
        self.writer("982-b")
        sound = lambda: {self.states()[name] for name in ("981-a", "983-c")} == {"MERGED"}
        said = self.doors(sound, 3)
        checks = self.checked()
        self.assertEqual(checks[:1], [set(names)], f"the first check held {checks[:1]}, not the train of three{said}")
        self.assertTrue(self.on_origin("refs/heads/main:orders/982-b.cut"), f"the scene never cut 982-b on origin's main{said}")
        self.assertEqual(self.states()["982-b"], "OPEN", f"the piece cut on origin's main landed{said}")
        self.assertFalse(self.on_origin("refs/heads/main:982-b.txt"), f"the cut piece landed{said}")
        self.assertEqual([one for one in checks[1:] if "982-b" in one], [], f"a later check held the cut piece: {checks}{said}")
        self.assertTrue(sound(), f"the other two did not land: {self.states()}{said}")

    def test_a_piece_cut_on_origin_while_its_check_runs_is_never_merged_by_a_later_door(self):
        # Bug 144: alone, its push is refused as main changed a record of its number; a later door's copy holds the cut,
        # which a read of the folder alone misses.
        self.approve(["981-a"], gate=self.cut_gate("981-a"))
        self.writer("981-a")
        said = self.doors(lambda: self.states()["981-a"] == "MERGED", 3)
        self.assertTrue(self.on_origin("refs/heads/main:orders/981-a.cut"), f"the scene never cut 981-a on origin's main{said}")
        self.assertEqual(self.checked()[:1], [{"981-a"}], said)
        self.assertEqual(self.states(), {"981-a": "OPEN"}, f"BUG 144: a later door merged the piece cut on origin's main{said}")
        self.assertFalse(self.on_origin("refs/heads/main:981-a.txt"), f"the cut piece landed{said}")
        self.assertNotIn("merged", self.read("981-a"), said)

    def test_a_cut_on_origin_blocks_an_order_filed_only_in_the_folder(self):
        first, cut = "981-a", "982-b"
        self.approve([first])
        order = f"orders/{cut}.md"  # committed in the owner's folder alone: origin's main holds its cut, never the order
        (self.repo / order).write_text(test_door.order_text(f"test -f {cut}.txt"))
        self.git("add", order)
        self.git("commit", "-qm", "File the second order in the owner's folder")
        self.assertEqual(self.ceo("run", order, "--worker", self.model("own")).returncode, 0)
        self.ceo("review", order, "--reviewer", self.model("clean"))
        self.assertEqual(self.read(cut, "review.json").get("verdict"), "survives")
        self.writer(cut)
        self.git("-C", str(self.tmp / f"cut-{cut}"), "push", "-q", "origin", "HEAD:refs/heads/main")
        self.assertFalse(self.on_origin(f"refs/heads/main:{order}") or (self.repo / "orders" / f"{cut}.cut").exists())
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [{first}], f"the piece cut on origin's main rode{said}")
        self.assertEqual(self.states(), {first: "MERGED", cut: "OPEN"}, said)
        self.assertFalse(self.on_origin(f"refs/heads/main:{cut}.txt"), f"the cut piece landed{said}")

    def test_a_cut_on_origin_of_a_rider_whose_slug_does_not_spell_its_file_leaves_the_rest_to_land(self):
        first, stem, cut = "981-a", "982-two--words", "982-two-words"  # slugify folds the double hyphen
        self.approve([first])
        self.commit_order(f"{stem}.md", test_door.order_text(f"test -f {cut}.txt"))
        for action, option, model in (("run", "--worker", "own"), ("review", "--reviewer", "clean")):
            ran = self.ceo(action, f"orders/{stem}.md", option, self.model(model))
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.writer(stem)
        self.git("-C", str(self.tmp / f"cut-{stem}"), "push", "-q", "origin", "HEAD:refs/heads/main")
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [{first}], f"the piece cut on origin's main rode{said}")
        self.assertEqual(self.states(), {first: "MERGED", cut: "OPEN"}, said)

    def test_a_cut_in_the_folder_stops_a_rider_whose_order_is_on_another_local_branch(self):
        first, cut = "981-a", "982-b"
        self.approve([first])
        order = f"orders/{cut}.md"  # committed on a local branch alone: neither the folder's main nor origin's holds it
        self.git("switch", "-qc", "local-filing")
        (self.repo / order).write_text(test_door.order_text(f"test -f {cut}.txt"))
        self.git("add", order)
        self.git("commit", "-qm", "File the second order on a local branch")
        self.assertEqual(self.ceo("run", order, "--worker", self.model("own")).returncode, 0)
        self.ceo("review", order, "--reviewer", self.model("clean"))
        self.assertEqual(self.read(cut, "review.json").get("verdict"), "survives")
        self.git("switch", "-q", "main")
        (self.repo / "orders" / f"{cut}.cut").write_text("cut in the owner's folder\n")
        self.assertFalse(self.on_origin(f"refs/heads/main:{order}") or (self.repo / order).exists())
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [{first}], f"the piece cut in the folder rode{said}")
        self.assertEqual(self.states(), {first: "MERGED", cut: "OPEN"}, said)
        self.assertFalse(self.on_origin(f"refs/heads/main:{cut}.txt"), f"the cut piece landed{said}")


class Eleven(Train):
    def test_a_train_holds_at_most_ten(self):
        names = [f"9{n:02d}-p" for n in range(60, 71)]
        self.approve(names)
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [set(names[:10])], f"the first door's checks held {self.checked()}{said}")
        self.assertEqual(self.states()[names[10]], "OPEN", said)
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [set(names[:10]), {names[10]}], said)
        self.assertEqual(self.states(), dict.fromkeys(names, "MERGED"), said)


class Machinery(Train):
    def test_a_piece_touching_gate_sh_rides_alone(self):
        names = ["981-a", "982-m", "983-c"]
        self.approve(names, workers={"982-m": "machinery"})
        said = self.doors(lambda: set(self.states().values()) == {"MERGED"}, 3)
        checks = self.checked()
        self.assertEqual(checks[:1], [{"981-a", "983-c"}], f"the first check held {checks[:1]}{said}")
        self.assertEqual([one for one in checks if "982-m" in one], [{"982-m"}], f"checks: {checks}{said}")
        self.assertEqual(self.states(), dict.fromkeys(names, "MERGED"), said)

    def test_a_piece_that_cannot_join_the_train_waits_and_the_rest_ride(self):
        names = ["981-a", "982-s", "983-s", "984-d"]
        self.approve(names, workers={"982-s": "clash", "983-s": "clash"})
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [{"981-a", "982-s", "984-d"}], said)
        self.assertEqual(self.states(), {"981-a": "MERGED", "982-s": "MERGED", "983-s": "OPEN", "984-d": "MERGED"}, said)


# 982-b's done-when, beside an unlanded 981-a, leaves {} in its checkout: what the check after it must never see.
BESIDE = "test -f 982-b.txt || exit 1\nif test -f 981-a.txt && ! git cat-file -e origin/main:981-a.txt 2>/dev/null; then\n    {}\nfi"


class Leftovers(Train):
    """Nothing a done-when leaves reaches another check of its train: each runs in a clone of the joined commit of its own."""
    def red_beside(self, gate, rider):
        """981-a, then 982-b with the done-when rider; the gate red on both unless it sees what rider left: the train's
        red, checked again in halves, lands 981-a and holds 982-b's red of ./gate.sh, alone."""
        self.approve([], gate=gate)
        self.approved("981-a")
        self.approved("982-b", done_when=BESIDE.format(rider))
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [{"981-a", "982-b"}, {"981-a"}, {"982-b"}], said)
        self.assertEqual(self.states(), {"981-a": "MERGED", "982-b": "OPEN"}, said)
        self.assertEqual(self.failures("982-b"), ["./gate.sh"], said)

    def test_the_gate_checks_the_tree_that_lands_not_what_a_done_when_left(self):
        self.red_beside("test ! -f 981-a.txt || test ! -f 982-b.txt || grep -qx tuned 982-b.txt", "printf 'tuned\\n' > 982-b.txt")

    def test_the_gate_cannot_use_a_nested_repository_a_done_when_made(self):
        self.red_beside("test ! -f 981-a.txt || test ! -f 982-b.txt || test -f repo-fixture/ready",
                        "git init -q repo-fixture && touch repo-fixture/ready")

    def test_the_gate_cannot_use_a_submodule_a_done_when_initialized(self):
        self.submodule()
        self.red_beside("test ! -f 981-a.txt || test ! -f 982-b.txt || test -f repo-fixture/ready",
                        "git -c protocol.file.allow=always submodule update --init repo-fixture")

    def lands_alone(self, first, second):
        """981-a with the done-when first, 982-b with second, which passes beside 981-a only on what first left: one door
        lands 981-a and holds 982-b's done-when red."""
        self.approve([])
        self.approved("981-a", done_when=first)
        self.approved("982-b", done_when=second)
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.states(), {"981-a": "MERGED", "982-b": "OPEN"}, said)
        self.assertFalse(self.on_origin("refs/heads/main:982-b.txt"), f"the piece that breaks beside 981-a landed{said}")
        self.assertEqual(self.failures("982-b"), ["its done-when block"], said)

    def test_each_done_when_runs_on_the_joined_tree_not_on_what_one_before_it_left(self):
        self.lands_alone("test -f 981-a.txt && touch left-by-981-a",
                         "test -f 982-b.txt && { test -e left-by-981-a || test ! -e 981-a.txt; }")

    def test_a_done_when_cannot_use_a_submodule_one_before_it_initialized(self):
        self.submodule()
        self.lands_alone("test -f 981-a.txt && { test ! -f 982-b.txt || git -c protocol.file.allow=always submodule update --init repo-fixture; }",
                         "test -f 982-b.txt && { test ! -f 981-a.txt || test -f repo-fixture/ready; }")

    def test_each_done_when_starts_at_the_joined_commit(self):
        # 981-a's done-when moves its checkout's HEAD off the joined commit; 982-b's done-when and the gate run on it still.
        self.approve([])
        self.approved("981-a", done_when="test -f 981-a.txt && { test ! -f 982-b.txt || git checkout -q --detach HEAD^1; }")
        self.approved("982-b")
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.checked(), [{"981-a", "982-b"}], said)
        self.assertEqual(self.states(), {"981-a": "MERGED", "982-b": "MERGED"}, said)


class Checkouts(Train):
    """A train's checks run each in a clone of its own, never in the copy that pushes, and none outlives the door."""
    def test_the_train_checks_python_pins_outside_the_push_clone(self):
        names = ["981-a", "982-b"]
        (self.repo / "requirements.txt").write_text("# No dependencies needed for this fixture\n")
        self.commit_all("Track requirements")
        self.approve(names)
        observer = self.tmp / "observe"
        observer.mkdir()
        python, marker = observer / "python3", observer / "pin-check-in-push-clone"
        python.write_text('#!/bin/sh\nif [ "${1:-}" = -c ] && [ -f requirements.txt ] && git remote get-url origin >/dev/null 2>&1; then\n'
                          f'    : > {shlex.quote(str(marker))}\nfi\nexec {shlex.quote(sys.executable)} "$@"\n')
        python.chmod(0o755)
        door = self.door(env={**self.env, "PATH": f"{observer}{os.pathsep}{self.env['PATH']}"})
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.checked(), [set(names)])
        self.assertIn("door: check fallback python3", (self.repo / ".ceo" / "runs" / "981-a" / "door.log").read_text(), "the pins check never ran")
        self.assertFalse(marker.exists(), "the train ran its Python pins check in the clone that pushes")

    def test_a_completed_train_leaves_no_checkout_though_its_checks_left_folders_read_only(self):
        self.left_locked(0o500)

    def test_a_completed_train_leaves_no_checkout_though_its_checks_left_folders_unsearchable(self):
        self.left_locked(0o400)  # read, but no search: what is inside cannot be reached until the folder's mode changes

    def left_locked(self, mode):
        """A train of two whose first done-when and gate each leave a nonempty folder of mode: the door removes both checkouts."""
        names, location = ["981-a", "982-b"], self.tmp / "gate-checkout"
        locked = f"mkdir mode-fixture && touch mode-fixture/file && chmod {mode:o} mode-fixture"
        self.approve([], gate=f"pwd > {shlex.quote(str(location))}\n{locked}")
        self.approved("981-a", done_when=f"test -f 981-a.txt && {{ test ! -f 982-b.txt || {{ {locked}; }}; }}")  # in the train alone
        self.approved("982-b")
        try:
            door = self.door()
            self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
            self.assertEqual(self.states(), dict.fromkeys(names, "MERGED"))
            checkout = Path(location.read_text().strip())
            self.assertTrue(checkout.is_relative_to(self.repo / ".ceo"), checkout)
            self.assertFalse(checkout.exists(), "the gate's read-only folder kept its checkout on disk")
            self.assertEqual([path.name for path in (self.repo / ".ceo").iterdir() if "door" in path.name], [],
                             "a check's read-only folder kept its checkout on disk, set aside")
        finally:
            subprocess.run(["chmod", "-R", "u+rwX", str(self.repo / ".ceo")], capture_output=True)

class Renamed(unittest.TestCase):
    def test_a_piece_that_renames_a_file_of_the_checks_machinery_rides_alone(self):
        with tempfile.TemporaryDirectory() as tmp, open(os.devnull) as lock:
            def git(*args):
                return subprocess.run(["git", "-C", tmp, "-c", "user.name=t", "-c", "user.email=t@localhost", *args],
                                      check=True, capture_output=True, text=True).stdout.strip()
            git("init", "-q", "-b", "main")
            for name in ("gate.sh", "notes.txt"):
                Path(tmp, name).write_text(f"{name}\n")
            git("add", "-A")
            git("commit", "-qm", "start")
            git("update-ref", "refs/remotes/origin/main", "HEAD")
            ridden = {}
            for old, new in (("notes.txt", "notes2.txt"), ("gate.sh", "gate2.sh")):
                git("checkout", "-q", "-B", new, "main")
                git("mv", old, new)
                git("commit", "-qm", f"rename {old}")
                ridden[old] = ceo_train.alone(Path(tmp), new, {"head": git("rev-parse", "HEAD")}, lock.fileno())
        self.assertEqual(ridden, {"notes.txt": False, "gate.sh": True})


SUITE_OBSERVE = r'''
import fcntl, json, os, subprocess, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ceo
report, repo, on_wait, *watch = sys.argv[2:]
suite, flock, waits, turns = Path(os.environ["CEO_HOME"]) / "suite.lock", fcntl.flock, [], []
seen = lambda: {s: json.loads((Path(repo) / ".ceo/runs" / s / "result.json").read_text()).get("conflicts", []) for s in watch}
def observe(fd, op):
    n = fd if isinstance(fd, int) else fd.fileno()
    if not op & fcntl.LOCK_EX or not os.path.samestat(os.fstat(n), suite.stat()): return flock(fd, op)
    snap = seen()
    try: flock(fd, op)
    except BlockingIOError:
        waits.append(snap)
        if on_wait and len(waits) == 1: subprocess.run(["sh", "-ec", on_wait], check=True)
        flock(busy, fcntl.LOCK_UN); raise
    turns.append(snap)
with suite.open("a") as busy:
    flock(busy, fcntl.LOCK_EX); fcntl.flock = observe
    code = ceo.main(["door", "--timeout", "60"])
    Path(report).write_text(json.dumps([waits, turns])); sys.exit(code)
'''


class BeforeTheWait(Train):
    def clash(self, names, clashing, advance=True):
        (self.repo / "shared.txt").write_text("base\n")
        self.commit_all("shared")
        self.approve(names, workers=dict.fromkeys(clashing, "clash"))
        if advance:
            (self.repo / "shared.txt").write_text("base\nmain\n")
            self.commit_all("conflict on main")

    def observed_door(self, watch, on_wait=""):
        report = self.tmp / "suite-report.json"
        ran = subprocess.run([sys.executable, "-B", "-c", SUITE_OBSERVE, str(test_door.KERNEL),
                              str(report), str(self.repo), on_wait, *watch],
                             cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=120)
        self.assertTrue(report.exists(), ran.stdout + ran.stderr)
        return ran, *json.loads(report.read_text())

    def test_conflicting_leaders_are_recorded_before_the_suite_lock_and_riders_land_in_one_turn(self):
        self.clash(["981-c1", "982-c2", "983-a", "984-b"], ["981-c1", "982-c2"])
        ran, waits, turns = self.observed_door(["981-c1", "982-c2"])
        self.assertEqual((ran.returncode, waits, len(turns)), (1, [{"981-c1": ["shared.txt"], "982-c2": ["shared.txt"]}], 1), ran.stdout + ran.stderr)
        self.assertEqual(self.checked(), [{"983-a", "984-b"}])
        self.assertEqual(self.states(), {"981-c1": "OPEN", "982-c2": "OPEN", "983-a": "MERGED", "984-b": "MERGED"})

    def test_when_every_piece_conflicts_the_door_never_waits_for_the_suite_lock(self):
        self.clash(["981-only"], ["981-only"])
        ran, waits, turns = self.observed_door(["981-only"])
        self.assertEqual((ran.returncode, waits, turns, self.checked()), (1, [], [], []), ran.stdout + ran.stderr)
        self.assertEqual(self.read("981-only")["conflicts"], ["shared.txt"])

    def test_a_conflict_arriving_during_the_suite_wait_still_lands_the_clean_riders_in_one_turn(self):
        self.clash(["981-lead", "982-a", "983-b"], ["981-lead"], advance=False)
        pusher = self.tmp / "wait-push"
        self.git("clone", "-q", str(self.origin), str(pusher))
        (pusher / "shared.txt").write_text("base\nduring-wait\n")
        self.git("-C", str(pusher), "commit", "-qam", "advance main during suite wait")
        ran, waits, turns = self.observed_door(["981-lead"], f"git -C {shlex.quote(str(pusher))} push -q origin HEAD:refs/heads/main")
        self.assertEqual((ran.returncode, waits, len(turns)), (1, [{"981-lead": []}], 1), ran.stdout + ran.stderr)
        self.assertEqual((self.read("981-lead")["conflicts"], self.checked()), (["shared.txt"], [{"982-a", "983-b"}]))
        self.assertEqual(self.states(), {"981-lead": "OPEN", "982-a": "MERGED", "983-b": "MERGED"})
        self.assertEqual(self.git("--git-dir", str(self.origin), "show", "main:shared.txt"), "base\nduring-wait")

    def test_a_rider_cut_during_the_suite_wait_is_dropped_before_the_gate_in_one_turn(self):
        self.approve(["981-a", "982-cut"])
        ran, waits, turns = self.observed_door(["981-a", "982-cut"], f"touch {shlex.quote(str(self.repo / 'orders/982-cut.cut'))}")
        self.assertEqual((ran.returncode, len(waits), len(turns)), (0, 1, 1), ran.stdout + ran.stderr)
        self.assertEqual((self.checked(), self.states()), ([{"981-a"}], {"981-a": "MERGED", "982-cut": "OPEN"}))


if __name__ == "__main__":
    unittest.main()
