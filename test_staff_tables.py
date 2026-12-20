"""Order 968's two closed tables on app/ui/view.js, each row one scenario through test_staff_row's View page (stand-in
Tauri, no timers): Recipient is Table A, whom the line goes to after each read of the board and each click; Refusal is
Table B, a line refused by its member, held apart in the chat until the field is free."""
import json
import unittest

import test_staff_row

FILE = lambda *pairs: "[" + ", ".join(f'file("{c}", {m})' for c, m in pairs) + "]"
AB, ABG, K = FILE(("alpha", 1), ("beta", 1)), FILE(("alpha", 1), ("beta", 1), ("gamma", 1)), FILE(("kernel", 1))
STAFF = {"alpha": [{"name": "watch"}], "beta": [{"name": "researcher"}], "gamma": [{"name": "poster"}],
         "kernel": [{"name": "researcher"}]}
# whom(): "member <name>" or the CEO the chip names; held(): the held lines right after the chat's .rr, oldest first.
HELP = r"""
const who = () => { const m = /to (?:the ([\w-]+)|([\w-]+)(?:&#39;|')s CEO)/.exec(markup); return m ? (m[1] ? "member " + m[1] : m[2]) : null; };
const chat = () => markup.includes('class="mchat"');
const row = proj => click(".pr", {proj});
const pick = ceo => { click(".to"); click(".ch", {ceo}); };
const held = () => [...markup.matchAll(/<div class="rr">.*?<\/div>((?:<div class="me">[^<]*<\/div>)*)/g)].flatMap(m => [...m[1].matchAll(/<div class="me">([^<]*)<\/div>/g)].map(x => x[1]));
const terr = () => markup.includes('class="terr"');
const fold = () => { files = [file("alpha", 2), file("beta", 1)]; };
const ERR = "reach: refused: a member's line holds 1 to 300 characters, not all blank, and no control character";
const open = () => click(".ci", {member: "researcher"});
"""
L = ("Review the release draft for changes to the ship date. List which decisions still need the team's attention, check "
     "the source for every date and claim, and identify any dependency on a vendor. Group the results by project and "
     "include the decision date, the person who owns each action, and a link to the current plan.")
F = "Check the latest release notes."
# Table B's opening: L sent to the open researcher; then F typed and L refused (B4).
SENT = f"open(); type({json.dumps(L)}); enter(); await turn();"
B4 = SENT + f" type({json.dumps(F)}); runs[0].no(ERR); await turn();"


class Page:
    def see(self, files, script):
        return test_staff_row.View().page(STAFF, files, HELP + script)


class Recipient(unittest.TestCase, Page):
    """Table A: the open member, else the CEO picked, else the CEO kept, else home(); the crew and the chat follow."""

    def test_row_a1(self):
        self.assertEqual(self.see(AB, "return [who(), crew(), chat()];"), ["alpha", ["watch"], False])

    def test_row_a2(self):
        self.assertEqual(self.see(FILE(("alpha", 1), ("kernel", 1)), "return [who(), crew()];"), ["kernel", ["researcher"]])

    def test_row_a3(self):
        self.assertEqual(self.see(AB, """click(".ci", {member: "watch"}); await refresh(); await turn(); return [who(), chat()];"""),
                         ["member watch", True])

    def test_row_a4(self):
        got = self.see(AB, """click(".ci", {member: "watch"}); type("Check the captions"); fold(); await refresh(); await turn();
const kept = [who(), chat(), input.value]; enter(); await turn(); return [kept, sent("staff_run"), sent("tell")];""")
        self.assertEqual(got, [["member watch", True, "Check the captions"],
                               [{"ceo": "alpha", "name": "watch", "line": "Check the captions"}], []])

    def test_row_a5(self):
        got = self.see(AB, """type("Is the release ready?"); fold(); await refresh(); await turn(); const w = who(); enter(); await turn();
return [w, sent("tell").map(a => a.ceo)];""")
        self.assertEqual(got, ["alpha", ["alpha"]])

    def test_row_a6(self):
        self.assertEqual(self.see(AB, "fold(); await refresh(); await turn(); return [who(), crew()];"), ["beta", ["researcher"]])

    def test_row_a7(self):
        got = self.see(AB, """click(".ci", {member: "watch"}); type("half a line"); files = [file("beta", 1)]; await refresh(); await turn();
return [who(), crew(), chat(), input.value];""")
        self.assertEqual(got, ["beta", ["researcher"], False, "half a line"])

    def test_row_a8(self):
        got = self.see(ABG, """pick("gamma"); await turn(); const picked = who(); files = [file("alpha", 1), file("beta", 1)];
await refresh(); await turn(); return [picked, who(), crew()];""")
        self.assertEqual(got, ["gamma", "alpha", ["watch"]])

    def test_row_a9(self):
        got = self.see(AB, """pick("beta"); await turn(); files = [file("alpha", 1), file("beta", 2)]; await refresh(); await turn();
return [who(), crew()];""")
        self.assertEqual(got, ["beta", ["researcher"]])

    def test_row_a10(self):
        got = self.see(AB, """click(".ci", {member: "watch"}); row("beta"); await turn(); return [who(), crew(), chat()];""")
        self.assertEqual(got, ["beta", ["researcher"], False])

    def test_row_a11(self):
        self.assertEqual(self.see(AB, """click(".ci", {member: "watch"}); row("alpha"); await turn(); return [who(), chat()];"""),
                         ["member watch", True])

    def test_row_a12(self):
        self.assertEqual(self.see(AB, """pick("beta"); await turn(); row("alpha"); await turn(); return [who(), crew()];"""),
                         ["beta", ["researcher"]])

    def test_row_a13(self):
        got = self.see(AB, """row("beta"); await turn(); const opened = [who(), crew()]; row("beta"); await turn(); return [opened, who(), crew()];""")
        self.assertEqual(got, [["beta", ["researcher"]], "alpha", ["watch"]])

    def test_row_a14(self):
        got = self.see(AB, """click(".ci", {member: "watch"}); fold(); await refresh(); await turn(); click(".mb", {member: "watch"});
const closed = who(); await refresh(); await turn(); const kept = [who(), crew()]; row("beta"); await turn(); const opened = [who(), crew()];
row("beta"); await turn(); const shut = [who(), crew()]; type("Is the release ready?"); enter(); await turn();
return [closed, kept, opened, shut, sent("tell").map(a => a.ceo)];""")
        self.assertEqual(got, ["alpha", ["alpha", ["watch"]], ["beta", ["researcher"]], ["beta", ["researcher"]], ["beta"]])

    def test_row_a15(self):
        got = self.see(AB, """click(".ci", {member: "watch"}); pick("beta"); await turn(); return [who(), crew(), chat(), sent("staff").at(-1).ceo];""")
        self.assertEqual(got, ["beta", ["researcher"], False, "beta"])

    def test_row_a16(self):
        got = self.see(AB, """click(".to"); click(".ch", {ceo: "alpha", member: "watch"}); await turn(); type("Check it"); enter(); await turn();
return [who(), chat(), sent("staff_run")];""")
        self.assertEqual(got, ["member watch", True, [{"ceo": "alpha", "name": "watch", "line": "Check it"}]])

    def test_row_a17(self):
        got = self.see(AB, """click(".ci", {member: "watch"}); click(".mb", {member: "watch"}); await turn(); return [who(), chat(), crew()];""")
        self.assertEqual(got, ["alpha", False, ["watch"]])


class Refusal(unittest.TestCase, Page):
    """Table B: board kernel, member researcher; L a 330-character line its stand-in refuses, F a follow-up."""

    def test_row_b1(self):
        got = self.see(K, SENT + """ return [sent("staff_run"), input.value, markup.includes("<span>received</span>")];""")
        self.assertEqual(got, [[{"ceo": "kernel", "name": "researcher", "line": L}], "", True])

    def test_row_b2(self):
        got = self.see(K, """open(); type(" one "); enter(); type("two"); enter(); await turn(); return sent("staff_run").map(a => a.line);""")
        self.assertEqual(got, ["one", "two"])

    def test_row_b3(self):
        got = self.see(K, SENT + " runs[0].no(ERR); await turn(); return [input.value, terr(), held()];")
        self.assertEqual(got, [L, True, []])

    def test_row_b4(self):
        got = self.see(K, B4 + """ return [input.value, terr(), held(), sent("staff_run").length, markup.includes(ERR.replace("'", "&#39;"))];""")
        self.assertEqual(got, [F, True, [L], 1, True])

    def test_row_b5(self):
        self.assertEqual(self.see(K, B4 + ' type(""); await turn(); return [input.value, held()];'), [L, []])

    def test_row_b6(self):
        self.assertEqual(self.see(K, B4 + ' type("   "); await turn(); return [input.value, held()];'), [L, []])

    def test_row_b7(self):
        got = self.see(K, B4 + """ enter(); await turn(); return [sent("staff_run").map(a => a.line), input.value, held()];""")
        self.assertEqual(got, [[L, F], L, []])

    def test_row_b8(self):
        got = self.see(K, f"""open(); type({json.dumps(L)}); enter(); type({json.dumps(F)}); enter(); await turn(); runs[0].no(ERR); await turn();
return [sent("staff_run").map(a => a.line), input.value, held()];""")
        self.assertEqual(got, [[L, F], L, []])

    def test_row_b9(self):
        got = self.see(K, SENT + """ click(".mb", {member: "researcher"}); runs[0].no(ERR); await turn(); const shut = input.value;
open(); await turn(); return [shut, input.value, held()];""")
        self.assertEqual(got, ["", L, []])

    def test_row_b10(self):
        got = self.see(K, SENT + f""" click(".mb", {{member: "researcher"}}); runs[0].no(ERR); await turn(); type({json.dumps(F)});
open(); await turn(); return [input.value, held()];""")
        self.assertEqual(got, [F, [L]])

    def test_row_b11(self):
        got = self.see(K, f"""open(); type("first line"); enter(); type("second line"); enter(); await turn(); type({json.dumps(F)});
runs[0].no(ERR); runs[1].no(ERR); await turn(); const both = [input.value, held()]; type(""); await turn(); const one = [input.value, held()];
enter(); await turn(); return [both, one, input.value, held(), sent("staff_run").map(a => a.line)];""")
        self.assertEqual(got, [[F, ["first line", "second line"]], ["first line", ["second line"]], "second line", [],
                               ["first line", "second line", "first line"]])

    def test_held_lines_are_escaped_and_sit_between_the_reply_and_the_error(self):
        got = self.see(K, """open(); type("Check <b> & co"); enter(); await turn(); type("next"); runs[0].no(ERR); await turn();
return /<div class="rr">.*?<\\/div>(<div class="me">[^<]*<\\/div>)<div class="terr">/.exec(markup)?.[1];""")
        self.assertEqual(got, '<div class="me">Check &lt;b&gt; &amp; co</div>')


if __name__ == "__main__":
    unittest.main()
