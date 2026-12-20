"""The kernel's sentences say only the owner's words, read from its source: every string of its code that can reach
STATUS.md or a question, none picked by hand. A new sentence with a retired word fails here, wherever it is written."""
import ast
import re
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The words order 354 retired from what the owner reads, each a whole word, in any case.
RETIRED = re.compile(r"\b(waves?|maps?|rounds?|revisions?|stall(s|ed)?|stuck|parked|needs? attention|bells?|departments?"
                     r"|routines?|nights?|dreams?|cleaners?|sweeps?|board|rooms?|ears|doors?)\b", re.I)
PATTERN = {"compile", "match", "search", "fullmatch", "sub", "subn", "findall", "finditer", "split"}
LOGGED = {"print", "mark", "later", "git"}
COMMIT, JOB, NOTE, PROMPT, PHASE, LESSON, OLDER, DRY, STATE, DETAIL = (
    "a commit's message", "a line its job prints to its own log", "the morning note", "a model's prompt",
    "a mark found in a log, to name a phase", "a pattern a lesson is read by",
    "an older kernel's line, made to be found and removed", "what `ceo.py sweep --dry-run` prints",
    "a row's state, which stays a record's value", "a status row's detail for a CEO, never STATUS.md or a question")
# What the code holds with a retired word and never writes into STATUS.md or a question, each with its why.
KEPT = {("ceo_agents.py", "door: its done-when"): PHASE, ("ceo_agents.py", "door: ./gate.sh"): PHASE,
        ("ceo_agents.py", "door: push"): PHASE, ("ceo_agents.py", "night: tests"): PHASE,
        ("ceo_train.py", "the door of this repository is at work already"): JOB,
        ("ceo_join.py", "{}: its join round {}"): COMMIT, ("ceo_train.py", "{}: its fix round {}"): COMMIT,
        ("ceo_train.py", "the fix round of {}"): JOB, ("ceo_dream.py", "dream: snapshot"): COMMIT,
        ("ceo_findings.py", "the night of {}"): JOB, ("ceo_findings.py", "the night"): COMMIT,
        ("ceo_findings.py", "the night of {} is not filed yet: main here cannot move to it: {}"): JOB,
        ("ceo_findings.py", "the night of {}: "): JOB, ("ceo_findings.py", "Night {}: {}"): COMMIT,
        ("ceo_findings.py", "A fresh clone of main does not finish its own tests: `{}` runs past a quarter of the night."): NOTE,
        ("ceo_findings.py", "# The night of {}"): NOTE,
        ("ceo_findings.py", "The night looked at `main` at {} with {}. Each finding whose command fails in a clean clone goes "
                            "to the bug door, which reproduces and fixes it; nothing in this note asks you anything."): NOTE,
        ("ceo_findings.py", "The cleaner: {}."): NOTE, ("ceo_findings.py", "sent to the bug door: {}."): NOTE,
        ("ceo_findings.py", "not sent: {}; a later night sends it."): NOTE,
        ("ceo_findings.py", "ran past its {} s, a quarter of the night"): NOTE,
        ("ceo_night.py", "the model's answer in NIGHT.json cannot be read as findings"): JOB,
        ("ceo_night.py", "a night of this repository is at work"): JOB,
        ("ceo_night.py", "the night of {} has run: .ceo/night/{} exists"): JOB,
        ("ceo_night.py", "the night of {} is not on origin yet; the tick pushes it first"): JOB,
        ("ceo_night.py", "the night of {} was stopped by {}: .ceo/night/{}/result.json"): JOB,
        ("ceo_night.py", "no night in ceo.toml, only the cleaner: {}"): JOB,
        ("ceo_night.py", "the night of {}: {}; the morning note is {}"): JOB,
        ("ceo_night.py", "ran past its {} s, a quarter of the night."): NOTE, ("ceo_night.py", "night: tests"): PHASE,
        ("ceo_records.py", "merge door|the door|a door|its door|kernel's door|door's|door run"): LESSON,
        ("ceo_records.py", "the sweep|a sweep|its sweep|kernel's sweep|sweep's"): LESSON,
        ("ceo_records.py", r"(?:fix|join) rounds?|round \d+"): LESSON,
        ("ceo_status.py", "no stalled order is"): OLDER, ("ceo_status.py", " stalled since "): OLDER,
        ("ceo_status.py", " not started: ROUND: "): OLDER, ("ceo_tick.py", "the sweep would free"): DRY,
        ("ceo_heartbeat.py", "{}; the sweep ran: {}"): "a heartbeat event line, never STATUS.md or a question",
        ("desk.py", "needs attention"): STATE,
        ("desk.py", "the kernel will file the next round; {}"): DETAIL}

def sentences(path):
    """Each string path's code can say: an f-string whole, its values as {}, or a string of more than one word on one
    line; never a docstring, a pattern for re, a match for a line (a comparison, what .replace finds), a command's help,
    a line for the terminal, a log or git (print, mark, later, git), or a commit's message."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parent = {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    skip = {id(part) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for part in node.values}
    skip |= {id(node.body[0].value) for node in ast.walk(tree) if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef))
             and node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            text = "".join(part.value if isinstance(part, ast.Constant) else "{}" for part in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            text = node.value
        else:
            continue
        if " " not in text or "\n" in text:  # a word is a name; a text of lines is a prompt, an order or a note
            continue
        child, above, said = node, parent.get(id(node)), True
        while above is not None and said:
            name = getattr(above, "func", None) and (getattr(above.func, "id", None) or getattr(above.func, "attr", ""))
            said = not (isinstance(above, ast.Compare) or isinstance(above, ast.keyword) and above.arg == "help"
                        or name in LOGGED or name == "commit_files" and above.args[3:4] == [child]
                        or name in PATTERN and getattr(above.func, "value", None) is not None
                        and getattr(above.func.value, "id", "") == "re" and above.args[:1] == [child]
                        or name == "replace" and above.args[:1] == [child])
            child, above = above, parent.get(id(above))
        if said:
            yield node.lineno, text

def kernel():
    """(file name, line, sentence) of each sentence of each of the kernel's own top-level files."""
    return [(path.name, line, text) for path in sorted(HERE.glob("*.py")) if not path.name.startswith("test_")
            for line, text in sentences(path)]

class Words(unittest.TestCase):
    def test_no_sentence_the_kernel_can_write_says_a_retired_word_but_the_kept_texts(self):
        found = [f"{name}:{line}: {text!r}" for name, line, text in kernel() if (name, text) not in KEPT
                 and RETIRED.search(re.sub(r"\S*/\S*", "", re.sub(r"`[^`\n]*`", "", text)))]
        self.assertFalse(found, "the kernel's sentences that say a retired word:\n" + "\n".join(sorted(found)))

    def test_every_kept_text_is_still_in_the_code_with_its_why(self):
        held = {(name, text) for name, _, text in kernel()}
        self.assertEqual(sorted(set(KEPT) - held), [], "a kept text the code no longer holds: drop its row")
        self.assertTrue(all(KEPT.values()), "a kept text without its why")

    def test_the_owners_own_sentences_are_among_those_read(self):
        read = [text for _, _, text in kernel()]
        self.assertGreater(len(read), 600)
        for one in ("How should this stop proceed: {}?", "- `{}` held since {}; last progress {} ({}).",
                    "Job: the clean-up at {}, freed", "Job: the bug hunt of {}, {}: [{}]({})", "- `{}` not started: {}.",
                    "Cannot reproduce: drop, or add detail?"):
            self.assertIn(one, read, f"the sentence {one!r} is not read")

    def test_a_retired_word_in_a_new_sentence_is_found(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "one.py"
            path.write_text('def one(slug):\n    return f"`{slug}` is stuck in a round"\n', encoding="utf-8")
            said = [text for _, text in sentences(path)]
        self.assertEqual(said, ["`{}` is stuck in a round"])
        self.assertTrue(RETIRED.search(re.sub(r"`[^`\n]*`", "", said[0])))

if __name__ == "__main__":
    unittest.main()
