"""The board pull (tools/fleet.py) names a CEO whose status file was written by a kernel copy older than the count: its
book holds an intent without a whole merged and planned. The file is still written and copied, and the exit is unchanged.
Run as test_fleet.py runs the pull, with its stand-ins; only this file's own tests, never the ones Fleet holds."""
import json
import unittest

import test_fleet

FLAG = "its kernel copy is older than the count"
WAS = dict(intent="intents/a.md", title="A", percent=87, built=27, total=31, state="stuck", steps=[])
COUNTED = {**WAS, "merged": 3, "planned": 4, "grew": 0}
BOOK = dict(percent=87, built=27, total=31, says=None, age=None, refused=None, needs=[], fixes=None, missing=[], unbooked=[])


class OldCount(test_fleet.Fleet):
    def flagged(self, books, copies=()):
        """Pull one CEO per name of books, its status file's book that value (absent for the name "bare"), and return
        the names the pull flags, in the order it said them; every file must be written and the pull exit 0."""
        shop, entries = self.project(self.tmp / "shop"), []
        for name, b in books.items():
            told = json.loads(self.status_file(name))
            told.pop("book", None)
            path = self.tmp / f"{name}.json"
            path.write_text(json.dumps(told if name == "bare" else {**told, "book": b}))
            entries.append(dict(name=name, host="lab", folder=str(shop), python=self.fake(name, f"cat '{path}'")))
        done, lines = self.pull(dict(ceos=entries, copies=list(copies)))
        self.assertEqual(done.returncode, 0, lines)
        for name in books:
            self.assertEqual(json.loads((self.board / f"{name}.json").read_text())["ceo"], name)
        self.assertTrue(lines[-1].endswith(f": {len(books)} of {len(books)} CEOs pulled, {len(books)} status files"), lines)
        said = [line for line in lines if FLAG in line]
        self.assertEqual(said, [f"{line.split(':', 1)[0]}: {FLAG}" for line in said], "a flag line of another form")
        return [line.split(":", 1)[0] for line in said]

    def test_a_book_with_an_intent_without_a_whole_count_is_flagged_once_in_fleet_order(self):
        intents = {"old": [WAS], "half": [COUNTED, WAS], "flag": [{**COUNTED, "merged": True}],
                   "text": [{**COUNTED, "planned": "4"}], "minus": [{**COUNTED, "planned": -1}],
                   "float": [{**COUNTED, "merged": 3.0}], "none": [{**COUNTED, "planned": None}]}
        self.assertEqual(self.flagged({name: {**BOOK, "intents": i} for name, i in intents.items()}), list(intents))

    def test_a_counted_book_is_not_flagged(self):
        self.assertEqual(self.flagged({"new": {**BOOK, "intents": [COUNTED, {**COUNTED, "merged": 0, "planned": 0}]}}), [])

    def test_a_missing_book_is_not_flagged(self):
        self.assertEqual(self.flagged({"bare": None, "null": None}), [])

    def test_a_book_that_is_not_a_dict_is_not_flagged(self):
        self.assertEqual(self.flagged({"list": [WAS], "text": "book"}), [])

    def test_intents_that_are_not_a_list_or_are_empty_are_not_flagged(self):
        self.assertEqual(self.flagged({"empty": {**BOOK, "intents": []}, "dict": {**BOOK, "intents": {"a": WAS}},
                                       "gone": BOOK}), [])

    def test_elements_that_are_not_dicts_are_not_flagged(self):
        self.assertEqual(self.flagged({"odd": {**BOOK, "intents": ["intents/a.md", 3, None, [WAS]]}}), [])

    def test_a_flagged_file_is_still_copied(self):
        copies = [dict(ssh="board.example.com", folder=".ceo/board")]
        self.assertEqual(self.flagged({"old": {**BOOK, "intents": [WAS]}, "new": {**BOOK, "intents": [COUNTED]}}, copies),
                         ["old"])
        self.assertEqual(sorted(path.name for path in (self.there / ".ceo" / "board").iterdir()), ["new.json", "old.json"])


def load_tests(loader, tests, pattern):  # this file's own tests, never what OldCount inherits from Fleet
    return unittest.TestSuite(map(OldCount, sorted(n for n in vars(OldCount) if n.startswith("test_"))))


if __name__ == "__main__":
    unittest.main()
