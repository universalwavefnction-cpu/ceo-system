"""The rings contract, clause by clause, through the real phone line on a scratch CEO home and a pinned clock."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from test_telegram_line import EAR, OWNER, TOKEN, StandIn, row
DAY, NEXT = "2026-11-10", "2026-11-11"
OWED = "Money: an owed line is past its date. The book shows which one."
SECRET = ("Acme Example Client", "12 345.67")  # made up: only data.json holds them, and no line may
class Rings(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="rings-check-")
        self.addCleanup(scratch.cleanup)
        self.home, self.api = Path(scratch.name), StandIn(self)
        self.modules = self.home / "modules"
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("TELEGRAM_")
                    and not key.lower().endswith("_proxy") and key != "PYTHONPATH"}
        self.env.update(CEO_HOME=str(self.home), TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_OWNER_ID=str(OWNER),
                        TELEGRAM_API=self.api.url, NO_PROXY="*")
    def drawer(self, name, manifest):
        (folder := self.modules / name).mkdir(parents=True)
        (folder / "manifest.json").write_text(manifest)
        (folder / "data.json").write_text(json.dumps(dict(
            made_at=DAY + "T09:00:00+03:00", true_until=NEXT + "T09:00:00+03:00", summary=" owes ".join(SECRET),
            rows=[dict(label=SECRET[0], value=SECRET[1], state="late")])))
    def titled(self, name, title):
        self.drawer(name, json.dumps(dict(name=name, title=title, version=1)))
    def append(self, name, raw):
        with open(self.modules / name / "rings.jsonl", "ab") as file:
            file.write(raw)
    def ring(self, name, key, line):
        self.append(name, json.dumps(dict(key=key, made_at=DAY + "T10:00:00+03:00", line=line)).encode() + b"\n")
    def board(self, rows=()):
        (self.home / "board").mkdir(exist_ok=True)
        (self.home / "board" / "alpha.json").write_text(json.dumps(dict(
            ceo="alpha", status=dict(rows=list(rows)), wave=dict(plans=[], orders=[], every=[]), bells=[])))
    def told(self, at):
        """One real pass of the phone line at the local time at, its digests moved to 23:58 and 23:59, and what it
        sent; the timeout guards against a hang only."""
        before = len(self.api.snapshot()[1])
        done = subprocess.run([sys.executable, "-B", str(EAR), "--once", "--now", at, "--morning", "23:58",
                               "--evening", "23:59"],
                              env=self.env, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
        self.assertEqual((done.returncode, done.stderr), (0, ""), at)
        sent = self.api.snapshot()[1][before:]
        self.assertTrue(all(one["chat_id"] == OWNER for one in sent), sent)
        self.assertFalse([one for one in sent if any(word in one["text"] for word in SECRET)], "a line told the data")
        return [one["text"] for one in sent]
    def test_first_sight_is_silent_and_each_later_key_is_sent_once_as_the_drawers_title_and_its_line(self):
        self.titled("money", "Money")
        self.titled("burn", "Burn")
        self.ring("money", "owed-1", OWED)
        self.ring("money", "owed-2", OWED)
        self.assertEqual(self.told(DAY + "T10:00:00"), [], "the first sight of a drawer was told")
        self.ring("money", "owed-3", OWED)
        self.assertEqual(self.told(DAY + "T10:05:00"), ["Money · " + OWED])
        self.assertEqual(self.told(DAY + "T10:10:00"), [], "a ring was sent twice")
        self.ring("money", "owed-3", "Money: the same key again.")
        self.ring("money", "owed-1", "Money: a key the first sight recorded.")
        self.assertEqual(self.told(DAY + "T10:15:00"), [], "a key seen before was sent")
        self.ring("burn", "burn-1", "Burn: the week runs hot.")  # burn had no rings file at its first sight
        self.assertEqual(self.told(DAY + "T10:20:00"), ["Burn · Burn: the week runs hot."])
    def test_a_key_is_one_drawers_twice_in_a_pass_is_one_ring_and_no_title_to_read_is_the_folders_name(self):
        self.titled("alpha", "Alpha drawer")
        self.drawer("beta", '{"name": "beta", "title": ')  # a torn manifest
        self.titled("gamma", chr(0x200B) + " ")  # a title with no letter or digit
        self.titled(".hidden", "Hidden")  # a dot folder is no drawer
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        for name in ("gamma", "beta", "alpha", ".hidden"):
            self.ring(name, "same", f"{name}: one ring.")
        self.ring("alpha", "same", "alpha: the same key in the same pass.")
        self.assertEqual(self.told(DAY + "T10:05:00"),
                         ["Alpha drawer · alpha: one ring.", "beta · beta: one ring.", "gamma · gamma: one ring."])
        self.assertEqual(self.told(DAY + "T10:10:00"), [])
    def test_outside_nine_to_eight_a_ring_waits_and_goes_at_the_first_pass_inside(self):
        self.titled("money", "Money")
        self.assertEqual(self.told(DAY + "T19:00:00"), [])
        self.ring("money", "owed-1", OWED)
        self.assertEqual(self.told(DAY + "T19:59:00"), ["Money · " + OWED], "a ring inside the hours waited")
        self.ring("money", "owed-2", "Money: made in the evening.")
        for at in (DAY + "T20:00:00", DAY + "T23:30:00", NEXT + "T00:30:00", NEXT + "T08:59:00"):
            self.assertEqual(self.told(at), [], f"a ring was sent at {at}")
        self.assertEqual(self.told(NEXT + "T09:00:00"), ["Money · Money: made in the evening."])
        self.assertEqual(self.told(NEXT + "T09:05:00"), [])
    def test_a_torn_wrong_typed_blank_or_over_long_line_is_skipped_and_never_holds_up_the_lines_after_it(self):
        self.titled("money", "Money")
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        for bad in (b'{"key": "torn", "line": "half', b"not json at all", b'["key", "line"]', b'"a string"', b"{}",
                    b'{"key": 7, "line": "a number for a key"}', b'{"key": "", "line": "an empty key"}',
                    b'{"key": "no-line"}', b'{"key": "list", "line": ["words"]}', b'{"key": "blank", "line": "   "}',
                    b'\xff\xfe{"key": "bytes", "line": "not UTF-8"}', b"",
                    json.dumps(dict(key="long", line="x" * 161)).encode()):
            self.append("money", bad + b"\n")
        self.ring("money", "edge", "y" * 160)
        self.ring("money", "good", "Money: the line after the bad ones.")
        self.append("money", b'{"key": "tail", "line": "Money: wri')  # a ring caught half written
        self.assertEqual(self.told(DAY + "T10:05:00"),
                         ["Money · " + "y" * 160, "Money · Money: the line after the bad ones."])
        self.append("money", b'tten in two parts."}\n')
        self.assertEqual(self.told(DAY + "T10:10:00"), ["Money · Money: written in two parts."])
        self.assertEqual(self.told(DAY + "T10:15:00"), [])
    def test_rings_share_the_days_four_lines_and_one_past_the_four_is_counted_into_the_digest_never_sent(self):
        self.board()
        self.titled("money", "Money")
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        self.board([row(f"00{n}-ask", sentence=f"Ask {n}.", question=f"Question {n}?") for n in (1, 2, 3)])
        for n in (1, 2, 3):
            self.ring("money", f"owed-{n}", f"Money: ring {n}.")
        lines = self.told(DAY + "T10:30:00")
        self.assertEqual(len(lines), 4, lines)
        self.assertTrue(all(f" asks you: Question {n}? " in lines[n - 1] for n in (1, 2, 3)), lines)
        self.assertEqual(lines[3], "Money · Money: ring 1.")
        self.ring("money", "owed-4", "Money: ring 4.")
        self.assertEqual(self.told(DAY + "T10:40:00"), [], "a fifth line went out in one day")
        [digest] = self.told(DAY + "T23:58:00")
        self.assertTrue(digest.endswith("\nand 3 more events"), digest)
        self.assertEqual(self.told(NEXT + "T10:00:00"), [], "a ring past the four was sent on a later day")
        self.ring("money", "owed-5", "Money: ring 5.")
        self.assertEqual(self.told(NEXT + "T10:05:00"), ["Money · Money: ring 5."])
    def test_with_no_modules_folder_or_no_drawer_in_it_the_phone_line_sends_what_it_sends_today(self):
        self.board()
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        self.board([row("001-ask", sentence="Ask 1.", question="Question 1?")])
        self.assertEqual(self.told(DAY + "T10:05:00"),
                         ["alpha · “Ask 1” asks you: Question 1? · no open plan · 1 question waits for you"])
        self.modules.mkdir()
        (self.modules / "notes.txt").write_text("a file is no drawer\n")
        (self.modules / "odd" / "rings.jsonl").mkdir(parents=True)  # a folder where the file would be
        self.assertEqual(self.told(DAY + "T10:10:00"), [])
        self.board([row("001-ask", sentence="Ask 1.", question="Question 1?"),
                    row("002-ask", sentence="Ask 2.", question="Question 2?")])
        self.assertEqual(self.told(DAY + "T10:15:00"),
                         ["alpha · “Ask 2” asks you: Question 2? · no open plan · 2 questions wait for you"])
    def seen(self, name):
        return json.loads((self.home / "telegram-line.json").read_text(encoding="utf-8"))["drawers"][name]["rings"]
    def keys(self, name, keys):
        """The drawer's rings.jsonl made to hold exactly keys, in order."""
        (self.modules / name / "rings.jsonl").write_bytes(b"".join(
            json.dumps(dict(key=key, line=OWED)).encode() + b"\n" for key in keys))
    def test_of_the_keys_the_file_no_longer_holds_the_newest_500_are_kept_besides_the_ones_it_holds(self):
        self.titled("money", "Money")
        keys = [f"k{n}" for n in range(502)]
        self.keys("money", keys)
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        self.assertEqual(self.seen("money"), keys, "the first sight pruned")
        self.keys("money", keys[-1:])
        self.assertEqual(self.told(DAY + "T10:05:00"), [])
        self.assertEqual(self.seen("money"), keys[1:])
        self.keys("money", keys[2:4])  # the file holds two of the seen keys: they stay, and 500 absent ones with them
        self.assertEqual(self.told(DAY + "T10:10:00"), [])
        self.assertEqual(self.seen("money"), keys[1:])
        self.keys("money", ["fresh"])
        self.assertEqual(self.told(DAY + "T10:15:00"), ["Money · " + OWED])
        self.assertEqual(self.seen("money"), keys[2:] + ["fresh"])
    def test_a_pass_outside_the_hours_prunes_what_it_read_and_tells_and_records_no_ring(self):
        self.titled("money", "Money")
        keys = [f"k{n}" for n in range(501)]
        self.keys("money", keys)
        self.assertEqual(self.told(DAY + "T19:55:00"), [])
        self.keys("money", [])
        self.assertEqual(self.told(DAY + "T20:00:00"), [])
        self.assertEqual(self.seen("money"), keys[1:])
        self.keys("money", ["late"])
        self.assertEqual(self.told(NEXT + "T08:55:00"), [])
        self.assertEqual(self.seen("money"), keys[1:], "a ring outside the hours was recorded")
        self.assertEqual(self.told(NEXT + "T09:00:00"), ["Money · " + OWED])
    def test_a_title_of_a_character_that_is_neither_letter_nor_digit_is_the_folders_name(self):
        self.titled("money", "½")  # a vulgar fraction counts as a number to isalnum(), but is no digit
        self.titled("burn", "²Ⅰ")  # a superscript and a roman numeral
        self.titled("kernel", "٣")  # an Arabic-Indic digit is one
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        for name in ("money", "burn", "kernel"):
            self.ring(name, "new", name)
        self.assertEqual(self.told(DAY + "T10:05:00"), ["burn · burn", "٣ · kernel", "money · money"])
    def test_a_ring_line_goes_whole_after_a_long_folder_name(self):
        name, line = "money-" + "x" * 134, "y" * 160
        self.drawer(name, "{}")
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        self.ring(name, "new", line)
        self.assertEqual(self.told(DAY + "T10:05:00"), [f"{name} · {line}"])
        self.drawer("a b", json.dumps(dict(title="")))  # a folder name with a space is folded, not cut away
        self.assertEqual(self.told(DAY + "T10:10:00"), [])
        self.ring("a b", "new", "z " * 80)
        self.assertEqual(self.told(DAY + "T10:15:00"), ["a b · " + "z " * 79 + "z"])
    def test_a_link_in_place_of_a_drawers_manifest_or_rings_is_never_followed(self):
        self.titled("money", "Money")
        self.titled("burn", "Burn")
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        money, burn = (self.modules / name for name in ("money", "burn"))
        (money / "data.json").write_text(json.dumps(dict(title="Title found only in drawer data")))
        (money / "manifest.json").unlink()
        (money / "manifest.json").symlink_to("data.json")
        self.ring("money", "owed", OWED)
        (burn / "data.json").write_text(json.dumps(dict(key="unexpected", line="Line found only in drawer data.")) + "\n")
        (burn / "rings.jsonl").symlink_to("data.json")
        self.assertEqual(self.told(DAY + "T10:05:00"), ["money · " + OWED])
    def test_a_link_that_leads_nowhere_or_a_pipe_is_a_file_that_cannot_be_read_so_the_drawer_is_not_first_seen(self):
        self.titled("money", "Money")
        rings = self.modules / "money" / "rings.jsonl"
        rings.symlink_to("missing.jsonl")
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        self.assertNotIn("money", json.loads((self.home / "telegram-line.json").read_text(encoding="utf-8"))["drawers"])
        rings.unlink()
        os.mkfifo(rings)  # a read of it would wait for a writer for ever
        self.assertEqual(self.told(DAY + "T10:02:00"), [])
        rings.unlink()
        self.ring("money", "old", "Already in the drawer when its file first became readable.")
        self.assertEqual(self.told(DAY + "T10:05:00"), [])
        self.ring("money", "new", OWED)
        self.assertEqual(self.told(DAY + "T10:10:00"), ["Money · " + OWED])
    def test_an_entry_of_the_modules_folder_that_cannot_be_followed_is_no_drawer_and_spoils_no_other(self):
        self.titled("money", "Money")
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        self.ring("money", "owed", OWED)
        blocked = self.home / "blocked"
        blocked.mkdir()
        self.addCleanup(blocked.chmod, 0o700)  # runs before the scratch folder is removed
        (blocked / "file").touch()
        blocked.chmod(0)
        for name in (".ignored", "unreachable"):
            (self.modules / name).symlink_to("../blocked/file")
        try:
            (self.modules / ".ignored").stat()
        except PermissionError:  # a user who may search any folder has no such entry to prove
            self.assertEqual(self.told(DAY + "T10:05:00"), ["Money · " + OWED])
    def test_the_bare_words_nan_and_infinity_are_no_json_in_a_ring_or_a_manifest(self):
        self.drawer("money", '{"title": "Title from an invalid manifest", "version": Infinity}')
        self.assertEqual(self.told(DAY + "T10:00:00"), [])
        self.append("money", b'{"key": "owed", "made_at": NaN, "line": "Invalid row."}\n')
        self.append("money", b'{"key": "minus", "made_at": -Infinity, "line": "Invalid row."}\n')
        self.ring("money", "owed", OWED)
        self.assertEqual(self.told(DAY + "T10:05:00"), ["money · " + OWED])
if __name__ == "__main__":
    unittest.main()
