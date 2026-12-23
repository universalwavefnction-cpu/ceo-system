"""Scoping carried review finding checks so a pinned git diff judges only this family's own change (bugs/229): a diff
between HEAD (or the working tree) and a commit the command names gets the family's own base. The command is read as
shell, never simulated, and a diff whose base or repository cannot be followed is refused."""
import copy, re, shlex
from ceo_base import Refused, git, rev

NON_LF = re.compile(r"[\r\v\f\x1c-\x1e\x85\u2028\u2029]")
# The top of a carried block: a line opening a round, a blank line, or a check as bash_quote() wrote it.
_CARRIED = re.compile(
    r"(?:git merge-base --is-ancestor [0-9a-fA-F]{7,64} HEAD \|\| \{ echo \"the run's head [0-9a-fA-F]{7,64} is not merged into this head\"; exit 1; \}"
    r"|if git merge-base --is-ancestor [0-9a-fA-F]{7,64} HEAD 2>/dev/null; then echo \"the old head [0-9a-fA-F]{7,64} is merged into this head\"; exit 1; fi)(?:\n|\Z)"
    r"|\n|bash -c (?:\$'(?P<ansi>(?:\\(?:[0-3][0-7]{2}|[nr\\'])|[^'\\])*)'|(?P<plain>(?:'[^']*'|\"'\"|[\w@%+=:,./-])+))"
    r"(?P<end> \|\| \{ echo \"finding [0-9]+ of the review still holds\"; exit 1; \}(?:\n|\Z))"
)
_SYNTAX = re.compile(
    r"(?P<blank>[ \t\r]+|\\\n|#[^\n]*)"
    r"|(?P<heredoc>[0-9]*<<(?P<tabs>-?)[ \t]*(?:['\"](?P<end>[^'\"\n]+)['\"]|\\?(?P<word>[A-Za-z_][\w.-]*)))"
    r"|(?P<redirect>&>>?|[0-9]*(?:<<<|<>|<&|>>|>&|>\||[<>](?!\()))"
    r"|(?P<operator>;;&|;;|;&|&&|\|\||\|&|[;&|\n])|(?P<paren>[()])"
)
_LITERAL = re.compile(r"'[^']*'?|\$'(?:\\.|[^'\\])*'?", re.S)
_BACKTICKS = re.compile(r"`(?:\\.|[^`\\])*`?", re.S)
_ASSIGN = re.compile(r"([A-Za-z_]\w*)(\+?=)(.*)", re.S)
_OPENERS = {"if", "while", "until", "{", "case", "for", "select", "function"}
_CLOSERS = {"fi", "done", "}", "esac"}
_LEADERS = _OPENERS | _CLOSERS | set("then elif else do ! time command exec env export local readonly".split())
_PRINTERS = {"echo", "grep", "rg"}  # their words are text, never run
_SHELL = r"\b(?:ba|da|z|k)?sh\b"
_RUNS_TEXT = re.compile(rf"\beval\b|{_SHELL}(?:\s.*)?\s-\w*c\b", re.S)
_HIDDEN_DIFF = re.compile(r"\bgit\b[^\n;|&]*\bdiff\b")
_BASE_READ = re.compile(r"\$CEO_ORDER_BASE\b|\$\{CEO_ORDER_BASE(?::?-|\})")
# Expansions whose value the text shows, the scoper's own base and a new directory among them.
_SCOPED, _UNKNOWN = "\0base", "\0"
_EXPANSION = re.compile(
    r"'[^']*'|(?P<scoped>\$\(b=\$\{CEO_ORDER_BASE:-\}; .*?;; esac; fi\)|\$\{CEO_ORDER_BASE:-[\w./^~]+\})"
    r"|(?P<fresh>\$\(mktemp\b[^()]*\))|\$(?P<brace>\{)?(?P<name>[A-Za-z_]\w*)(?(brace)\})", re.S
)
_GIT_FLAGS = {"--no-pager", "-P", "-p", "--paginate", "--no-optional-locks", "--literal-pathspecs"}
_DIFF_VALUED = {"-S", "-G", "-O", "-I", "-l", "--output", "--diff-filter", "--find-object", "--anchored"}  # a value follows
# What a revision names: a pin is a commit to scope, an odd one cannot be followed, no match is a path or another name.
_COMMIT = r"(?:HEAD|@|(?:refs/(?:heads|remotes/origin)/|origin/)?main|[0-9a-fA-F]{7,64})"
_REVISION = re.compile(
    rf"(?P<scoped>{_SCOPED})|(?P<head>(?:HEAD|@)(?:[\^~]0)*(?:\^\{{(?:commit|tree)?\}})?)"
    rf"|(?P<pin>{_COMMIT}(?:[\^~][0-9]*)*(?:\^\{{(?:commit)?\}})?)|(?P<odd>\^?{_COMMIT}(?:[\^~@{{:].*)?|.*\0.*)", re.S
)
_RANGE = re.compile(r"(.*?)(\.\.\.?)(.*)", re.S)


def bash_quote(text):
    """Shell-quote text for bash -c, keeping any fence or non-LF break on one ANSI-C line so Done when stays exact."""
    if not any(line.startswith("```") for line in text.splitlines()) and not NON_LF.search(text):
        return shlex.quote(text)
    escaped = text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "\\r")
    return "$'" + NON_LF.sub(lambda m: "".join(f"\\{byte:03o}" for byte in m[0].encode()), escaped) + "'"


def _scope_expr(pin):
    """Shell word for CEO_ORDER_BASE at the door, else HEAD's newest merge-base with main when valid, else pin."""
    # A commit main does not hold yet (a carried parent's) is never rewound to an older main.
    guard = f" && git merge-base --is-ancestor {pin} $b 2>/dev/null" if re.match("[0-9a-fA-F]{7}", pin) else ""
    return (
        '"$(b=${CEO_ORDER_BASE:-}; if [ -n "$b" ] && git merge-base --is-ancestor "$b" HEAD 2>/dev/null; then printf %s "$b"; else '
        "IFS=; set -f; b=$(git merge-base refs/remotes/origin/main HEAD 2>/dev/null || :); m=$(git merge-base refs/heads/main HEAD 2>/dev/null || :); "
        "case $m in (?*) case $b in (?*) if git merge-base --is-ancestor $b $m 2>/dev/null; then b=$m; fi;; (*) b=$m;; esac;; esac; "
        f'h=$(git rev-parse HEAD 2>/dev/null || :); case $b in (?*) if test x$b != x$h{guard}; then printf %s $b; else printf %s {pin}; fi;; (*) printf %s {pin};; esac; fi)"'
    )


class _Shell:
    """One reading of a command, and what the shell it has reached knows; a copy reads each subshell."""
    def __init__(self, cmd):
        self.cmd, self.edits, self.refusals = cmd, [], []  # lists shared with every subshell; an edit answers its refusal
        self.where = "here"  # the repository git runs in: here, other or unknown
        self.values = {}  # each variable whose one value the text shows
        self.clobbered = False  # CEO_ORDER_BASE may no longer be the door's
        self.nesting = self.cases = 0  # open if, loop, function and case blocks
        self.joined = ";"  # the operator before the command being read
        self.listed_cd = False  # a cd after && holds only until its list ends
        try:
            self.read()
        except RecursionError:
            self.edits, self.refusals = [], ["nested too deeply"]

    def subshell(self, i):
        inner = copy.copy(self)
        inner.values, inner.nesting, inner.cases, inner.joined = dict(self.values), 0, 0, ";"
        return inner.read(i, True)

    def read(self, i=0, nested=False):
        """Read commands from i to the end, or past the parenthesis that closes a subshell; return where it stopped."""
        words, heredocs, target = [], [], False
        while i < len(self.cmd):
            start, m = i, _SYNTAX.match(self.cmd, i)
            i = m.end() if m else self.skip(i)
            if not m:
                words += [] if target else [(start, i)]
                target = False
            elif m["heredoc"]:
                heredocs.append(m)
            elif m["redirect"]:
                target = True
            elif not m["blank"]:
                if words or m[0] != "\n":  # a blank line may stand inside a list
                    self.command(words, m[0])
                words, target = [], False
                if m[0] == "\n":
                    i, heredocs = self.skip_heredocs(i, heredocs), []
                elif m[0] == "(":
                    i = self.subshell(i)
                elif m[0] == ")" and nested and not self.cases:  # inside a case it ends a pattern
                    return i
        self.command(words, ";")
        return i

    def skip_heredocs(self, i, heredocs):
        for m in heredocs:
            end = "^" + "\t*" * len(m["tabs"]) + re.escape(m["end"] or m["word"]) + "$"
            found = re.compile(end, re.M).search(self.cmd, i)
            body = self.cmd[i:found.start() if found else None]
            line = self.cmd[self.cmd.rfind("\n", 0, m.start()) + 1:m.start()]
            if not found or m["word"] and "$(" in body or re.search(_SHELL, line):  # some of it may run
                self.refusals += _Shell(body).refusals
            i = found.end() if found else len(self.cmd)
        return i

    def skip(self, i, stop="", quoted=False):
        """The end of the word at i, or past the stop that closes a "..." or ${...}; subshells inside are read."""
        while i < len(self.cmd):
            two = self.cmd[i:i + 2]
            if two == "$(" or not stop and two in ("<(", ">("):
                i = self.subshell(i + 2)
            elif two[0] in (stop or " \t\r\n;|&()<>"):
                return i + len(stop)
            elif two == "${":
                i = self.skip(i + 2, "}", quoted)
            elif two[0] == '"':
                i = self.skip(i + 1, '"', True)
            elif m := not quoted and _LITERAL.match(self.cmd, i) or _BACKTICKS.match(self.cmd, i):
                self.refusals += [m[0]] if two[0] == "`" and _HIDDEN_DIFF.search(m[0]) else []
                i = m.end()
            else:
                i += 2 if two[0] == "\\" else 1
        return len(self.cmd)

    def value(self, word):
        """The text a word stands for, _UNKNOWN when that does not show or may be several words."""
        def known(m):
            return _SCOPED if m["scoped"] and not self.clobbered else "/new" if m["fresh"] else self.values.get(m["name"], m[0])
        try:
            words = shlex.split(_EXPANSION.sub(known, word))
        except ValueError:
            return _UNKNOWN
        return words[0] if len(words) == 1 and not set("$`(\n") & set(words[0]) else _UNKNOWN

    def place(self, where, word):
        """The repository reached from where by a cd to word: a relative path stays, unless it may climb out."""
        value = self.value(word)
        if "/" in (value[:1], word.strip("\"'")[:1]):
            return "other"
        return "unknown" if not value or re.search(r"^[-~]|\.\.|\0", value) else where

    def command(self, words, operator):
        """Follow one simple command; operator ends it."""
        raws, k, where, assigned = [self.cmd[start:end] for start, end in words], 0, self.where, []
        while k < len(raws) and (raws[k] in _LEADERS or _ASSIGN.match(raws[k])):
            self.nesting += (raws[k] in _OPENERS) - (raws[k] in _CLOSERS)
            self.cases += (raws[k] == "case") - (raws[k] == "esac")
            assigned += filter(None, [_ASSIGN.match(raws[k])])
            k += 1
        maybe = self.nesting or self.joined in ("||", "|", "|&") or operator in ("|", "|&", "&")
        program = self.value(raws[k]).rsplit("/", 1)[-1] if k < len(raws) else ""
        self.clobbered |= program not in _PRINTERS and "CEO_ORDER_BASE" in _BASE_READ.sub("", " ".join(raws))
        for name, sign, word in (m.groups() for m in assigned):
            if name in ("GIT_DIR", "GIT_WORK_TREE"):
                where = "other" if self.place(where, word) == "other" else "unknown"
            elif k == len(raws):
                # A variable set twice, or only on some path, is not followed.
                known = not maybe and self.joined != "&&" and sign == "=" and len(re.findall(rf"\b{name}\+?=", self.cmd)) == 1
                self.values[name] = known and self.value(word) or _UNKNOWN
        if program == "git":
            self.git(words[k + 1:], raws[k + 1:], where)
        elif program in ("cd", "pushd", "popd"):
            where = self.place(where, raws[-1]) if program == "cd" and k + 1 < len(raws) else "unknown"
            self.listed_cd |= self.joined == "&&" and where != self.where
        elif k < len(raws) and program not in _PRINTERS:
            text = " ".join(raws[k:])
            runs = _RUNS_TEXT.search(text) and _HIDDEN_DIFF.search(self.cmd if re.search(r'\s"?\$', text) else text)
            if where != "other" and (runs or "diff" in raws[k:] and ("git" in raws[k:] or program == _UNKNOWN)):
                self.refusals.append(text)
            # read, unset, for and their like set the names they are given.
            self.values.update(dict.fromkeys(self.values.keys() & set(raws[k:]), _UNKNOWN))
        if k == len(raws) or program in ("cd", "pushd", "popd"):
            self.where = "unknown" if maybe and where != self.where else where
        if self.listed_cd and operator not in ("&&", "|", "|&", "("):
            self.where, self.listed_cd = "unknown", False
        self.joined = operator

    def git(self, words, raws, where):
        """Follow git's own options, then scope a diff of this repository or refuse one that cannot be followed."""
        k, values = 0, [self.value(raw) for raw in raws]
        while k < len(raws) and values[k][:1] in ("-", _UNKNOWN):
            if raws[k] == "-C" and k + 1 < len(raws):
                where = self.place(where, raws[k + 1])
            elif raws[k] != "-c" and raws[k] not in _GIT_FLAGS:
                self.refusals += raws[k:k + 1] if where != "other" and "diff" in self.cmd else []
                return
            k += 1 if raws[k] in _GIT_FLAGS else 2
        if values[k:k + 1] in (["init"], ["clone"]) and where == "here" and not values[-1].startswith("/"):
            self.where = "unknown"  # a new repository may now stand at any relative path
        if values[k:k + 1] != ["diff"] or where == "other" or "--no-index" in raws:
            return
        k, ends = k + 1, []  # each revision compared, with its word: a..b names two
        while k < len(raws) and raws[k] != "--":
            if not re.match(r"[\"']?--?[A-Za-z]", raws[k]):
                span = _RANGE.fullmatch(values[k])
                ends += [(span[1] or "HEAD", k), (span[3] or "HEAD", k)] if span else [(values[k], k)]
            k += 2 if values[k] in _DIFF_VALUED else 1
        kinds = [m.lastgroup if (m := _REVISION.fullmatch(revision)) else "other" for revision, _ in ends]
        if set(kinds) <= {"head", "other", "scoped"} or kinds[:2] == ["pin", "pin"] and set(kinds[2:]) <= {"other"}:
            return  # nothing left pinned, or two fixed commits whatever the family did
        self.refusals.append(" ".join(raws))
        if where == "here" and not self.clobbered and kinds in (["pin"], ["pin", "head"], ["head", "pin"]):
            pin, k = ends[kinds.index("pin")]
            self.edits.append((*words[k], values[k].replace(pin, _scope_expr(pin))))


def check_carried(command):
    """Refuse a carried finding command when any repository git diff base cannot be proven safe or scoped."""
    if _Shell(command).refusals:
        raise Refused("carried git diff base cannot be followed safely from the command text")


def scope_command(command):
    """Scope fixed-commit git diff findings to CEO_ORDER_BASE at the door or HEAD's merge-base with main (bugs/229)."""
    for start, end, base in sorted(_Shell(command).edits, reverse=True):
        command = command[:start] + base + command[end:]
    return command


def scope_block(block):
    """Scope every carried review finding check at the top of block, leaving the order's own done-when untouched."""
    pos, out = 0, []
    while m := _CARRIED.match(block, pos):
        command = shlex.split(m["plain"])[0] if m["plain"] else ""
        if m["ansi"]:
            command = m["ansi"].encode().decode("unicode_escape").encode("latin-1").decode("utf-8", "surrogateescape")
        scoped = scope_command(command)
        out.append(m[0] if scoped == command else f"bash -c {bash_quote(scoped)}{m['end']}")
        pos = m.end()
    return "".join(out) + block[pos:]


def carried_base(where, carried):
    """The carried parent's head while it is an ancestor of HEAD in where and not on main, else None."""
    head = carried.get("head") if isinstance(carried, dict) else carried
    if not isinstance(head, str) or not re.fullmatch(r"[0-9a-fA-F]{4,64}", head := head.strip()):
        return None
    if not (head := rev(where, head)) or git("merge-base", "--is-ancestor", head, "HEAD", cwd=where).returncode:
        return None
    main = rev(where, "refs/remotes/origin/main") or rev(where, "refs/heads/main")
    return None if main and not git("merge-base", "--is-ancestor", head, main, cwd=where).returncode else head


def carried_env(where, carried, env=None):
    """env (or {}) with CEO_ORDER_BASE set to carried_base(where, carried), or without it when none."""
    out = {k: v for k, v in ({} if env is None else env).items() if k != "CEO_ORDER_BASE"}
    if base := carried_base(where, carried):
        out["CEO_ORDER_BASE"] = base
    return out
