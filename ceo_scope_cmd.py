"""Command-head, repository-scope, and diff-wrapper helpers for carried review finding scoping."""
import posixpath, re, shlex
from ceo_scope_shell import _ASSIGN, _LEAD_KW, _literal_word

_GIT_OPTS = {
    "--no-pager", "-P", "-p", "--paginate", "--no-replace-objects", "--no-optional-locks",
    "--literal-pathspecs", "--glob-pathspecs", "--noglob-pathspecs", "--icase-pathspecs",
    "--bare", "--no-lazy-fetch", "--no-advice",
}
_GIT_ARG_OPTS = {"-c", "--config-env", "--namespace", "--super-prefix", "--attr-source"}
_GIT_EQ_OPTS = ("--exec-path=", "--config-env=", "--namespace=", "--super-prefix=", "--attr-source=")
_GIT_INIT_ARGS = {"-b", "--initial-branch", "--template", "--separate-git-dir", "--object-format", "--ref-format"}
_GIT_CLONE_ARGS = {
    "-o", "--origin", "-b", "--branch", "-u", "--upload-pack", "--reference", "--reference-if-able",
    "--separate-git-dir", "--depth", "--shallow-since", "--shallow-exclude", "-c", "--config",
    "--server-option", "-j", "--jobs", "--filter", "--bundle-uri", "--template",
}
_DIFF_ARG = {
    "-S", "-G", "-O", "-I", "-l", "--output", "--diff-filter", "--src-prefix", "--dst-prefix", "--line-prefix",
    "--diff-algorithm", "--word-diff-regex", "--anchored", "--ignore-matching-lines", "--find-object",
    "--rotate-to", "--skip-to", "--ws-error-highlight", "--color-moved-ws", "--inter-hunk-context",
    "--stat-width", "--stat-name-width", "--stat-graph-width", "--stat-count",
    "--output-indicator-new", "--output-indicator-old", "--output-indicator-context",
}
_TAIL_MARK = "--ceo-scope-tail--"
_DIFF_WRAP = (
    f'g=$1; n=$#; m=0; s=0; while [ "$n" -gt 0 ]; do a=$1; shift; n=$((n-1)); '
    f'if [ "$m" -eq 0 ]; then if [ "$a" = {_TAIL_MARK} ]; then m=1; else set -- "$@" "$a"; fi; '
    f'elif [ "$s" -eq 2 ]; then set -- "$@" "$a"; '
    f'elif [ "$s" -eq 1 ]; then s=0; set -- "$@" "$a"; '
    f'else case "$a" in '
    f'(--) s=2; set -- "$@" "$a";; '
    f'({"|".join(sorted(_DIFF_ARG))}) s=1; set -- "$@" "$a";; '
    f'(-?*) set -- "$@" "$a";; '
    f'(*) if case "$a" in (""|-) false;; (*) "$g" rev-parse --verify --quiet "${{a}}^{{tree}}" >/dev/null 2>&1;; esac; '
    f'then set -- "$@" "$a"; else s=2; set -- "$@" -- "$a"; fi;; '
    f'esac; fi; done; exec "$@"'
)
_DIFF_WRAP_PREFIX = f"sh -c {shlex.quote(_DIFF_WRAP)} _ "
_SAME_CWD_RE = re.compile(
    r'^(?:(?:\$PWD|\$\{PWD\})(?:/\.?|/)?|"(?:\$PWD|\$\{PWD\})(?:/\.?|/)?"'
    r'|\$\(\s*(?:pwd(?:\s+-[LP])?|git\s+rev-parse\s+--show-toplevel)\s*\)'
    r'|"\$\(\s*(?:pwd(?:\s+-[LP])?|git\s+rev-parse\s+--show-toplevel)\s*\)"'
    r'|`(?:pwd(?:\s+-[LP])?|git\s+rev-parse\s+--show-toplevel)`'
    r'|"`(?:pwd(?:\s+-[LP])?|git\s+rev-parse\s+--show-toplevel)`")$'
)
_SAME_GIT_DIR_RE = re.compile(
    r'^(?:(?:\$PWD|\$\{PWD\}|\$\(\s*pwd(?:\s+-[LP])?\s*\))/\.git/?'
    r'|"(?:\$PWD|\$\{PWD\}|\$\(\s*pwd(?:\s+-[LP])?\s*\))/\.git/?"'
    r'|\$\(\s*git\s+rev-parse\s+--(?:absolute-)?git-dir\s*\)'
    r'|"\$\(\s*git\s+rev-parse\s+--(?:absolute-)?git-dir\s*\)")$'
)
_MKTEMP_RE = re.compile(r'^(?:"?\$\(\s*mktemp\b[^)]*\)"?|"?`mktemp\b[^`]*`"?)$')
_VAR_PATH_RE = re.compile(
    r'^(?:"(?:\$([A-Za-z_][A-Za-z0-9_]*)|\$\{([A-Za-z_][A-Za-z0-9_]*)\})(/[^"$`\\]*)"'
    r'|"(?:\$([A-Za-z_][A-Za-z0-9_]*)|\$\{([A-Za-z_][A-Za-z0-9_]*)\})"(/[^ \t\r\n;|&()<>$`\'"\\]*)?'
    r'|(?:\$([A-Za-z_][A-Za-z0-9_]*)|\$\{([A-Za-z_][A-Za-z0-9_]*)\})(/[^ \t\r\n;|&()<>$`\'"\\]*)?)$'
)


def _split_eq_opt(raw, prefix):
    if raw.startswith(prefix):
        return raw[len(prefix):]
    if raw.startswith('"' + prefix) and raw.endswith('"'):
        return '"' + raw[len(prefix) + 1:]
    return None


def _var_path_parts(raw):
    if not (m := _VAR_PATH_RE.fullmatch(raw)):
        return None
    var = next(g for g in (m[1], m[2], m[4], m[5], m[7], m[8]) if g is not None)
    suf = next((g for g in (m[3], m[6], m[9]) if g is not None), "")
    return var, suf


def _classify_lit_path(val, scratch_dirs, kind):
    if val == "":
        return ("same", True) if kind == "dir" else ("other", False)
    if val.startswith(("/", "~")):
        return "other", False
    norm = posixpath.normpath(val)
    if norm == ".." or norm.startswith("../"):
        return "other", True
    if kind == "git_dir":
        if norm == ".git":
            return "same", True
        if scratch_dirs and any(norm == sd or norm == f"{sd}/.git" or norm.startswith(sd + "/") for sd in scratch_dirs):
            return "other", True
        return "unknown", True
    if norm == ".":
        return "same", True
    if scratch_dirs and any(norm == sd or norm.startswith(sd + "/") for sd in scratch_dirs):
        return "other", True
    return "same_sub", True


def _classify_path(raw, vmap=None, scratch_dirs=None, kind="dir"):
    """Classify a repo/dir word as (scope, is_relative); scope in same/same_sub/cwd/other/unknown."""
    if (lit := _literal_word(raw)) is not None:
        return _classify_lit_path(lit, scratch_dirs, kind)
    if kind == "git_dir":
        if _SAME_GIT_DIR_RE.fullmatch(raw):
            return "cwd", False
    elif _SAME_CWD_RE.fullmatch(raw):
        return "cwd", False
    if vmap and (parts := _var_path_parts(raw)):
        var, suf = parts
        bound = vmap.get(var)
        if bound == ("other_dir",):
            return "other", False
        if bound == ("same_git_dir",) and kind == "git_dir" and suf in ("", "/"):
            return "same", False
        if bound == ("same_dir",):
            if kind == "git_dir":
                return ("same", False) if suf in ("/.git", "/.git/") else ("unknown", False)
            if suf in ("", "/", "/."):
                return "same", False
            sc, _ = _classify_lit_path(suf.lstrip("/"), scratch_dirs, kind)
            return sc, False
        if bound and bound[0] == "lit":
            return _classify_lit_path(bound[1] + suf, scratch_dirs, kind)
    unq = raw[1:-1] if len(raw) >= 2 and raw[0] == '"' == raw[-1] else raw
    if unq.startswith(("/", "~")):
        return "other", False
    if unq.startswith("../"):
        return "other", True
    return "unknown", False


def _combine_dir(cur, scope, is_rel):
    if scope == "cwd":
        return cur
    if not is_rel:
        return scope
    if cur == "other":
        return "other"
    if cur == "unknown":
        return "other" if scope == "other" else "unknown"
    if cur == "same_sub":
        return "same_sub" if scope in ("same", "same_sub") else "unknown"
    return scope


def _is_diff_wrap(cmd, words, k):
    if k + 3 >= len(words):
        return None
    raw = lambda j: cmd[words[j][0]:words[j][1]]
    if (_literal_word(raw(k)) == "sh" and _literal_word(raw(k + 1)) == "-c"
            and _literal_word(raw(k + 2)) == _DIFF_WRAP and _literal_word(raw(k + 3)) == "_"):
        return k + 4
    return None


def _cmd_head(cmd, words, vmap=None, scratch_dirs=None, changed_dir="same"):
    """Parse leading keywords, env/git global options, and our wrapper; return (git_idx, sub_idx, prog, repo_scope, clobbers_base, wrapped, unknown_opt)."""
    k, dir_scope, gd_scope, wt_scope = 0, changed_dir, None, None
    clobbers_base, wrapped, unknown_opt, n = False, False, False, len(words)
    raw = lambda j: cmd[words[j][0]:words[j][1]]
    while k < n:
        r = raw(k); lit = _literal_word(r)
        if lit == "function" and k + 1 < n:
            k += 2
        elif lit == "command":
            k += 1
            while k < n and (el := _literal_word(raw(k))) in ("-p", "-v", "-V", "--"):
                if el in ("-v", "-V"):
                    return k, k, None, "other", clobbers_base, False, False
                k += 1
                if el == "--":
                    break
        elif lit == "exec":
            k += 1
            while k < n:
                el = _literal_word(raw(k))
                if el in ("-l", "--"):
                    k += 1
                    if el == "--": break
                elif el == "-c":
                    clobbers_base = True; gd_scope = wt_scope = None; k += 1
                elif el == "-a":
                    k += 2
                else:
                    break
        elif lit == "time":
            k += 1
            if k < n and _literal_word(raw(k)) in ("-p", "--"):
                k += 1
        elif lit in _LEAD_KW:
            k += 1
        elif m := _ASSIGN.match(r):
            if m[1] == "CEO_ORDER_BASE": clobbers_base = True
            elif m[1] == "GIT_DIR": gd_scope = _classify_path(m[2], vmap, scratch_dirs, "git_dir")
            elif m[1] == "GIT_WORK_TREE": wt_scope = _classify_path(m[2], vmap, scratch_dirs, "work_tree")
            k += 1
        elif lit in ("env", "/usr/bin/env", "/bin/env"):
            k += 1
            while k < n:
                er = raw(k); el = _literal_word(er)
                if el in ("-i", "-", "-0", "--ignore-environment", "--null", "-v", "--debug", "--"):
                    if el in ("-i", "-", "--ignore-environment"):
                        clobbers_base = True; gd_scope = wt_scope = None
                    k += 1
                    if el == "--": break
                elif em := _ASSIGN.match(er):
                    if em[1] == "CEO_ORDER_BASE": clobbers_base = True
                    elif em[1] == "GIT_DIR": gd_scope = _classify_path(em[2], vmap, scratch_dirs, "git_dir")
                    elif em[1] == "GIT_WORK_TREE": wt_scope = _classify_path(em[2], vmap, scratch_dirs, "work_tree")
                    k += 1
                elif el in ("-u", "--unset"):
                    if k + 1 < n:
                        uv = _literal_word(raw(k + 1))
                        if uv == "CEO_ORDER_BASE": clobbers_base = True
                        elif uv == "GIT_DIR": gd_scope = None
                        elif uv == "GIT_WORK_TREE": wt_scope = None
                    k += 2
                elif el is not None and (el.startswith("--unset=") or (el.startswith("-u") and len(el) > 2)):
                    uv = el.split("=", 1)[1] if el.startswith("--unset=") else el[2:]
                    if uv == "CEO_ORDER_BASE": clobbers_base = True
                    elif uv == "GIT_DIR": gd_scope = None
                    elif uv == "GIT_WORK_TREE": wt_scope = None
                    k += 1
                elif el in ("-C", "--chdir"):
                    dir_scope = _combine_dir(dir_scope, *_classify_path(raw(k + 1), vmap, scratch_dirs, "dir")) if k + 1 < n else "unknown"
                    k += 2
                elif (cv := _split_eq_opt(er, "--chdir=")) is not None:
                    dir_scope = _combine_dir(dir_scope, *_classify_path(cv, vmap, scratch_dirs, "dir")); k += 1
                elif el is not None and el.startswith("-C") and len(el) > 2:
                    dir_scope = _combine_dir(dir_scope, *_classify_lit_path(el[2:], scratch_dirs, "dir")); k += 1
                elif el is not None and el.startswith("-"):
                    unknown_opt = True; break
                else:
                    break
        else:
            break
    if (wk := _is_diff_wrap(cmd, words, k)) is not None:
        wrapped = True; k = wk
    git_idx = k
    prog = _literal_word(raw(k)) if k < n else None
    if prog is None and k < n and vmap and (parts := _var_path_parts(raw(k))) and not parts[1]:
        if (b := vmap.get(parts[0])) and b[0] == "lit":
            prog = b[1]
    if prog and prog.startswith("/") and prog.rsplit("/", 1)[-1] in ("git", "bash", "sh", "zsh", "dash"):
        prog = prog.rsplit("/", 1)[-1]
    sub = k + 1 if prog == "git" else k
    while prog == "git" and sub < n:
        sr = raw(sub); opt = _literal_word(sr)
        if opt is None:
            if (gd := _split_eq_opt(sr, "--git-dir=")) is not None:
                gd_scope = _classify_path(gd, vmap, scratch_dirs, "git_dir"); sub += 1; continue
            if (wt := _split_eq_opt(sr, "--work-tree=")) is not None:
                wt_scope = _classify_path(wt, vmap, scratch_dirs, "work_tree"); sub += 1; continue
            if sr.startswith(_GIT_EQ_OPTS):
                sub += 1; continue
            break
        if not opt.startswith("-"):
            break
        if opt in _GIT_OPTS or opt.startswith(_GIT_EQ_OPTS):
            sub += 1
        elif opt in _GIT_ARG_OPTS:
            sub += 2
        elif opt == "-C":
            dir_scope = _combine_dir(dir_scope, *_classify_path(raw(sub + 1), vmap, scratch_dirs, "dir")) if sub + 1 < n else "unknown"
            sub += 2
        elif opt == "--git-dir":
            gd_scope = _classify_path(raw(sub + 1), vmap, scratch_dirs, "git_dir") if sub + 1 < n else ("unknown", False)
            sub += 2
        elif opt.startswith("--git-dir="):
            gd_scope = _classify_lit_path(opt[10:], scratch_dirs, "git_dir"); sub += 1
        elif opt == "--work-tree":
            wt_scope = _classify_path(raw(sub + 1), vmap, scratch_dirs, "work_tree") if sub + 1 < n else ("unknown", False)
            sub += 2
        elif opt.startswith("--work-tree="):
            wt_scope = _classify_lit_path(opt[12:], scratch_dirs, "work_tree"); sub += 1
        else:
            unknown_opt = True; break
    parts_s = [dir_scope]
    for ov in (gd_scope, wt_scope):
        if ov is not None:
            parts_s.append(_combine_dir(dir_scope, *ov))
    if "other" in parts_s:
        scope = "other"
    elif "unknown" in parts_s:
        scope = "unknown"
    else:
        scope = dir_scope
    return git_idx, sub, prog, scope, clobbers_base, wrapped, unknown_opt


def _update_dir(cmd, words, k, prog, vmap, scratch_dirs, changed_dir, prev_dir, dir_stack):
    """Return (new_changed_dir, new_prev_dir) after a cd, pushd, or popd command."""
    raw = lambda j: cmd[words[j][0]:words[j][1]]
    j, n, no_cd = k + 1, len(words), False
    if prog == "cd":
        while j < n and (opt := _literal_word(raw(j))) in ("-L", "-P", "-e", "-@", "--"):
            j += 1
            if opt == "--": break
        if j >= n:
            return "other", changed_dir
        arg = raw(j)
        if _literal_word(arg) == "-":
            return (prev_dir or "unknown"), changed_dir
        return _combine_dir(changed_dir, *_classify_path(arg, vmap, scratch_dirs, "dir")), changed_dir
    while j < n and (opt := _literal_word(raw(j))) in ("-n", "--"):  # pushd and popd alike
        no_cd |= opt == "-n"; j += 1
        if opt == "--": break
    if no_cd:
        return changed_dir, prev_dir
    if prog == "pushd":
        if j >= n:
            if dir_stack:
                top = dir_stack.pop(); dir_stack.append(changed_dir)
                return top, changed_dir
            return "unknown", changed_dir
        arg = raw(j); lit = _literal_word(arg)
        if lit and re.fullmatch(r"[+-][0-9]+", lit):
            return "unknown", changed_dir
        dir_stack.append(changed_dir)
        return _combine_dir(changed_dir, *_classify_path(arg, vmap, scratch_dirs, "dir")), changed_dir
    return (dir_stack.pop() if dir_stack else "unknown"), changed_dir


def _git_scratch_target(cmd, words, sub_idx):
    """Return ('init', dest_raw_or_None) or ('clone', dest_raw_or_None) for git init/clone, else None."""
    if sub_idx >= len(words):
        return None
    raw = lambda j: cmd[words[j][0]:words[j][1]]
    sub = _literal_word(raw(sub_idx))
    if sub not in ("init", "clone"):
        return None
    arg_opts = _GIT_INIT_ARGS if sub == "init" else _GIT_CLONE_ARGS
    j, pos, n = sub_idx + 1, [], len(words)
    while j < n:
        opt = _literal_word(raw(j))
        if opt == "--":
            pos.extend(raw(m) for m in range(j + 1, n)); break
        if opt is not None and opt.startswith("-") and opt != "-":
            j += 2 if opt in arg_opts else 1; continue
        pos.append(raw(j)); j += 1
    if sub == "init":
        return "init", (pos[0] if pos else None)
    return "clone", (pos[1] if len(pos) >= 2 else None)


def _nested_shell_script(cmd, words, sub_idx, prog):
    """Return ('lit', script) or ('dyn', '') when words[sub_idx:] is eval or bash/sh -c, else None."""
    if prog == "eval":
        args = [cmd[s:e] for s, e in words[sub_idx + 1:]]
        if not args:
            return None
        lits = [_literal_word(a) for a in args]
        return ("lit", " ".join(lits)) if all(x is not None for x in lits) else ("dyn", "")
    if prog not in ("bash", "sh", "zsh", "dash"):
        return None
    j = sub_idx + 1
    while j < len(words):
        opt = _literal_word(cmd[words[j][0]:words[j][1]])
        if opt is None or opt == "--" or not opt.startswith(("-", "+")) or opt in ("-", "+"):
            return None
        if opt in ("-o", "+o", "--rcfile", "--init-file"):
            j += 2; continue
        if opt.startswith("-") and not opt.startswith("--") and "c" in opt[1:]:
            if j + 1 >= len(words):
                return None
            lit = _literal_word(cmd[words[j + 1][0]:words[j + 1][1]])
            return ("lit", lit) if lit is not None else ("dyn", "")
        j += 1
    return None
