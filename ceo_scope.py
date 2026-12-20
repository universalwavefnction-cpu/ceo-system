"""Scoping carried review finding checks so fixed-commit git diffs judge only this family's own change."""
import posixpath, re, shlex
from ceo_base import Refused
from ceo_scope_cmd import (
    _DIFF_ARG, _DIFF_WRAP_PREFIX, _MKTEMP_RE, _SAME_CWD_RE, _SAME_GIT_DIR_RE, _TAIL_MARK,
    _cmd_head, _git_scratch_target, _nested_shell_script, _update_dir, _var_path_parts,
)
from ceo_scope_shell import (
    NON_LF, _ARRAY_HEAD, _ASSIGN, _EMPTY_BASE, _LEAD_KW, _PLUS_ASSIGN, _PURE_WORD, _Q_ANSI, _Q_BTICK,
    _RANGE_PIN, _base_test_sense, _is_dash_expr, _is_head, _literal_word, _parse_rev_word, _pin_kind,
    _resolve_base_body, _scan_word_fallbacks, _scope_expr, _unquote_delim, _unquote_shell_word, bash_quote,
)

_ROUND_OPEN = re.compile(
    r"(?:git merge-base --is-ancestor [0-9a-fA-F]{7,64} HEAD \|\| \{ echo \"the run's head [0-9a-fA-F]{7,64} is not merged into this head\"; exit 1; \}"
    r"|if git merge-base --is-ancestor [0-9a-fA-F]{7,64} HEAD 2>/dev/null; then echo \"the old head [0-9a-fA-F]{7,64} is merged into this head\"; exit 1; fi)(?:\n|\Z)"
)
_FINDING_END = re.compile(r' \|\| \{ echo "finding [0-9]+ of the review still holds"; exit 1; \}(?:\n|\Z)')


def _fb_edits_for(fb_entry, maybe_rev=None):
    specs, assigned, _, _ = fb_entry
    return [(d0, d1, f"$({_resolve_base_body(pin, is_hash, maybe_rev)})") for d0, d1, pin, is_hash in specs], assigned


def _diff_revs(cmd, words, sub_idx, vars_map, comsub_ends, clobbered, wrapped):
    """(revs, dash) of a repository git diff: each revision word (start, end, raw, parsed) and whether `--` ends them;
    None when it is no diff or a --no-index one."""
    if sub_idx >= len(words) or _literal_word(cmd[words[sub_idx][0]:words[sub_idx][1]]) != "diff":
        return None
    k, revs, dash = sub_idx + 1, [], False
    while k < len(words):
        s, e = words[k]; raw = cmd[s:e]; opt = _literal_word(raw)
        if opt == "--" or _is_dash_expr(raw) or (wrapped and opt == _TAIL_MARK):
            dash = True; break
        if opt == "--no-index":
            return None
        if opt is not None and opt.startswith("-") and opt != "-":
            k += 2 if opt in _DIFF_ARG else 1; continue
        revs.append((s, e, raw, _parse_rev_word(raw, vars_map, s, comsub_ends, clobbered)))
        k += 1
    return revs, dash


def _diff_edits(cmd, words, git_idx, sub_idx, vars_map, word_fb, comsub_ends, clobbered_ceo_base, wrapped=False):
    revs, dash = _diff_revs(cmd, words, sub_idx, vars_map, comsub_ends, clobbered_ceo_base, wrapped) or ([], False)
    if not revs:
        return [], set()

    def wrap_tail(entry):
        if wrapped:
            return []
        gs = words[git_idx][0]
        return [(gs, gs, _DIFF_WRAP_PREFIX), (entry[0], entry[0], f"{_TAIL_MARK} ")]

    def materialize(entry, maybe_rev=None):
        s, e, _, p = entry
        if p[0] in ("deferred_scoped", "deferred_range", "deferred_blob"):
            return list(p[1]), set()
        if p[0] in ("scoped", "scoped_range", "scoped_blob"):
            return [], set()
        if (s, e) in word_fb and word_fb[s, e][0]:
            return _fb_edits_for(word_fb[s, e], maybe_rev)
        if p[0] == "pin":
            return [(s, e, _scope_expr(p[1], p[2], maybe_rev=maybe_rev))], set()
        if p[0] == "range":
            left, dots, right = p[1:]
            repl = f"{_scope_expr(*left)}{dots}{right}" if isinstance(left, tuple) else f"{left}{dots}{_scope_expr(*right)}"
            return [(s, e, repl)], set()
        if p[0] == "blob":
            return [(s, e, f"{_scope_expr(*p[1])}:{shlex.quote(p[2])}")], set()
        return [], set()

    s0, e0, r0, p0 = revs[0]
    if (len(revs) == 1 or not dash) and p0 and p0[0] in ("range", "scoped_range", "deferred_range"):
        out, done = materialize(revs[0])
        if not dash and len(revs) >= 2:
            out.extend(wrap_tail(revs[1]))
        return out, done
    if len(revs) == 2 and p0 and revs[1][3]:
        p1 = revs[1][3]
        if p0[0] in ("blob", "deferred_blob") and p1[0] == "head_blob" and p0[2] == p1[1]:
            return materialize(revs[0])
        if p0[0] == "head_blob" and p1[0] in ("blob", "deferred_blob") and p0[1] == p1[2]:
            return materialize(revs[1])
    if len(revs) >= 2 and (len(revs) == 2 or not dash):
        s1, e1, r1, p1 = revs[1]
        for entry, pb in ((revs[0], p1), (revs[1], p0)):
            pa = entry[3]
            if pa and pa[0] in ("pin", "scoped", "deferred_scoped") and pb and pb[0] == "head":
                out, done = materialize(entry)
                if not dash and len(revs) >= 3:
                    out.extend(wrap_tail(revs[2]))
                return out, done
        if not dash and p0 and p0[0] in ("pin", "scoped", "deferred_scoped"):
            if p1 and p1[0] in ("pin", "explicit_pin", "scoped", "deferred_scoped", "range", "scoped_range",
                                "deferred_range", "explicit_range", "blob", "scoped_blob", "deferred_blob",
                                "explicit_blob", "head_blob"):
                return [], set()
            if p1 and p1[0] == "lit":
                if ".." in p1[1] and (m := _RANGE_PIN.fullmatch(p1[1])) and any(_is_head(x) or _pin_kind(x) for x in (m[1], m[3])):
                    return [], set()
                out, done = materialize(revs[0], maybe_rev=("lit", p1[1]))
                out.extend(wrap_tail(revs[1]))
                return out, done
            if p1 is None:
                if p0[0] == "scoped":
                    return wrap_tail(revs[1]), set()
                if _PURE_WORD.fullmatch(r1):
                    out, done = materialize(revs[0], maybe_rev=("dyn", r1))
                    out.extend(wrap_tail(revs[1]))
                    return out, done
        return [], set()
    if len(revs) == 1 and p0 and p0[0] in ("pin", "deferred_scoped"):
        return materialize(revs[0])
    return [], set()


def _diff_unsafe(cmd, words, sub_idx, vars_map, comsub_ends, clobbered, wrapped=False):
    """Return True if a repository git diff cannot be proven scoped or comparing fixed non-HEAD commits/snapshots."""
    revs, dash = _diff_revs(cmd, words, sub_idx, vars_map, comsub_ends, clobbered, wrapped) or ([], False)
    if not revs:
        return False
    if any(p is None for *_, p in revs):
        return True
    tags = [p[0] for *_, p in revs]
    if all(t in ("lit", "head", "head_blob") for t in tags):
        return False
    if not clobbered and all(t in ("scoped", "scoped_range", "scoped_blob", "head", "head_blob", "lit") for t in tags):
        return False
    if len(revs) == 2 and tags[0] in ("pin", "explicit_pin") and tags[1] in ("pin", "explicit_pin"):
        return False
    if not dash and len(revs) >= 2 and tags[0] in ("pin", "explicit_pin") and tags[1] in ("pin", "explicit_pin") and all(t == "lit" for t in tags[2:]):
        return False
    if len(revs) == 2:
        p0, p1 = revs[0][3], revs[1][3]
        if p0[0] in ("blob", "explicit_blob") and p1[0] == "head_blob" and p0[2] != p1[1]:
            return False
        if p0[0] == "head_blob" and p1[0] in ("blob", "explicit_blob") and p0[1] != p1[2]:
            return False
        if p0[0] in ("blob", "explicit_blob") and p1[0] in ("blob", "explicit_blob", "lit"):
            return False
        if p0[0] == "lit" and p1[0] in ("blob", "explicit_blob"):
            return False
    return True


def _scan_shell(cmd, start=0, stop_paren=False, depth=0, changed_dir="same", vars_map=None,
                clobbered_ceo_base=False, audit=None, scratch_dirs=None, prev_dir=None, dir_stack=None):
    i, n, words, edits, heredocs, redir = start, len(cmd), [], [], [], False
    case_depth, case_pat, cond_depth, after_or, after_and = 0, False, 0, False, False
    vmap, comsub_ends, if_stack, last_sense, list_guard = dict(vars_map or {}), {}, [], None, None
    scratch = scratch_dirs if scratch_dirs is not None else set()
    dstack, cond_dirs, list_dir_before = list(dir_stack or ()), [], None

    def cur_guard():
        if list_guard is not None and cond_depth == 0:
            return list_guard
        if len(if_stack) == 1 and cond_depth == 1 and not after_and and not after_or:
            sense, phase, _ = if_stack[0]
            if sense is not None and phase == "then":
                return sense
            if sense is not None and phase == "else":
                return "nonempty" if sense == "empty" else "empty"
        return None

    def reset_list():
        nonlocal after_or, after_and, list_guard, last_sense, list_dir_before, changed_dir
        after_or = after_and = False; list_guard = last_sense = None
        if list_dir_before is not None:
            if list_dir_before != changed_dir and changed_dir == "other":
                changed_dir = "unknown"
            list_dir_before = None

    def apply_assigns(seq, word_fb, guard, in_same_repo):
        nonlocal clobbered_ceo_base
        cond = cond_depth > 0 or after_or or after_and
        for ws, we in seq:
            raw_w = cmd[ws:we]
            if pm := _PLUS_ASSIGN.match(raw_w):
                vmap.pop(pm[1], None)
                if pm[1] == "CEO_ORDER_BASE":
                    clobbered_ceo_base = True
                continue
            if not (m := _ASSIGN.match(raw_w)):
                continue
            name, vraw = m[1], m[2]
            if vraw.startswith("("):
                vmap.pop(name, None)
                if name == "CEO_ORDER_BASE":
                    clobbered_ceo_base = True
                continue
            val_off = ws + len(name) + 1
            fb = word_fb.get((ws, we))
            if fb and fb[0]:
                def_edits = tuple(_fb_edits_for(fb)[0])
                p = _parse_rev_word(vraw, vmap, val_off, comsub_ends, clobbered_ceo_base)
                if not cond and p and p[0] in ("pin", "range", "scoped", "scoped_range"):
                    vmap[name] = ("deferred_range", def_edits) if p[0] in ("range", "scoped_range") else ("deferred_scoped", def_edits)
                else:
                    vmap.pop(name, None)
                for avar in fb[1]:
                    if not cond: vmap[avar] = ("deferred_scoped", def_edits)
                    else: vmap.pop(avar, None)
                continue
            if fb and fb[3]:
                vmap.pop(name, None)
                for bvar in fb[3]:
                    vmap.pop(bvar, None)
                continue
            if not cond and name != "CEO_ORDER_BASE":
                if _MKTEMP_RE.fullmatch(vraw):
                    vmap[name] = ("other_dir",); continue
                if changed_dir == "same" and _SAME_CWD_RE.fullmatch(vraw):
                    vmap[name] = ("same_dir",); continue
                if changed_dir == "same" and _SAME_GIT_DIR_RE.fullmatch(vraw):
                    vmap[name] = ("same_git_dir",); continue
            if name != "CEO_ORDER_BASE" and not clobbered_ceo_base and _EMPTY_BASE.fullmatch(vraw):
                ceo_val = vmap.get("CEO_ORDER_BASE")
                if ceo_val and ceo_val[0] in ("scoped", "deferred_scoped"):
                    vmap[name] = ceo_val; continue
                cur = vmap.get(name)
                if cond and guard == "nonempty" and cur and cur[0] == "cond_pin":
                    vmap[name] = ("pin", cur[1], cur[2])
                elif cond and guard == "nonempty" and cur and cur[0] == "pin":
                    pass
                elif not cond or (guard == "nonempty" and name not in vmap):
                    vmap[name] = ("ceo_base",)
                else:
                    vmap.pop(name, None)
                continue
            p = _parse_rev_word(vraw, vmap, val_off, comsub_ends, clobbered_ceo_base)
            if fb and fb[2] and not cond:
                for svar in fb[2]:
                    vmap[svar] = ("scoped",)
            if name == "CEO_ORDER_BASE":
                if p and p[0] in ("scoped", "deferred_scoped") and (not cond or guard == "empty"):
                    vmap["CEO_ORDER_BASE"] = p
                elif p and p[0] == "pin" and guard == "empty" and not clobbered_ceo_base and in_same_repo:
                    vmap["CEO_ORDER_BASE"] = ("deferred_scoped", ((val_off, we, _scope_expr(p[1], p[2])),))
                else:
                    clobbered_ceo_base = True
                    vmap["CEO_ORDER_BASE"] = ("explicit", p[1], p[2]) if p and p[0] == "pin" else ("explicit",)
                continue
            if p and p[0] in ("scoped", "scoped_range", "deferred_scoped", "deferred_range"):
                if not cond: vmap[name] = p
                else: vmap.pop(name, None)
            elif p and p[0] == "pin":
                if not cond or (guard == "empty" and vmap.get(name) == ("ceo_base",)):
                    vmap[name] = ("pin", p[1], p[2])
                elif cond and guard == "empty" and name not in vmap:
                    vmap[name] = ("cond_pin", p[1], p[2])
                elif cond:
                    vmap[name] = ("ambig",)
                else:
                    vmap.pop(name, None)
            elif p and p[0] in ("lit", "head") and not cond:
                vmap[name] = p
            else:
                vmap.pop(name, None)

    def flush():
        nonlocal changed_dir, prev_dir, case_depth, case_pat, cond_depth, last_sense, clobbered_ceo_base, list_dir_before
        if not words:
            return
        in_case_pat, k, neg = case_pat, 0, False
        while k < len(words):
            kw = _literal_word(cmd[words[k][0]:words[k][1]])
            if kw == "function" and k + 1 < len(words):
                k += 2; continue
            if kw not in _LEAD_KW:
                break
            if kw == "if":
                if_stack.append([None, "cond", 0]); cond_depth += 1; cond_dirs.append(changed_dir)
            elif kw == "then" and if_stack:
                if_stack[-1][1] = "then"
            elif kw == "else" and if_stack:
                if_stack[-1][1] = "else"
                if cond_dirs: changed_dir = cond_dirs[-1]
            elif kw == "elif" and if_stack:
                if_stack[-1] = [None, "cond", 0]
                if cond_dirs: changed_dir = cond_dirs[-1]
            elif kw in ("while", "until"):
                cond_depth += 1; cond_dirs.append(changed_dir)
            elif kw == "!":
                neg = not neg
            k += 1
        first = _literal_word(cmd[words[k][0]:words[k][1]]) if k < len(words) else None
        if first == "case":
            case_depth += 1; case_pat = True; cond_depth += 1; cond_dirs.append(changed_dir)
        elif first == "esac" and case_depth:
            case_depth -= 1; case_pat = False; cond_depth = max(0, cond_depth - 1)
            if cond_dirs and (old := cond_dirs.pop()) != changed_dir and changed_dir == "other":
                changed_dir = "unknown"
        elif first in ("for", "select"):
            cond_depth += 1; cond_dirs.append(changed_dir)
            if k + 1 < len(words) and (vn := _literal_word(cmd[words[k + 1][0]:words[k + 1][1]])):
                vmap.pop(vn, None)
                if vn == "CEO_ORDER_BASE":
                    clobbered_ceo_base = True
        elif first == "fi":
            if if_stack:
                if_stack.pop()
            cond_depth = max(0, cond_depth - 1)
            if cond_dirs and (old := cond_dirs.pop()) != changed_dir and changed_dir == "other":
                changed_dir = "unknown"
        elif first == "done":
            cond_depth = max(0, cond_depth - 1)
            if cond_dirs and (old := cond_dirs.pop()) != changed_dir and changed_dir == "other":
                changed_dir = "unknown"
        elif first in ("unset", "read", "mapfile", "readarray"):
            for s, e in words[k + 1:]:
                if vn := _literal_word(cmd[s:e]):
                    vmap.pop(vn, None)
                    if vn == "CEO_ORDER_BASE":
                        clobbered_ceo_base = True
        elif first == "printf" and k + 2 < len(words) and _literal_word(cmd[words[k + 1][0]:words[k + 1][1]]) == "-v":
            if vn := _literal_word(cmd[words[k + 2][0]:words[k + 2][1]]):
                vmap.pop(vn, None)
                if vn == "CEO_ORDER_BASE":
                    clobbered_ceo_base = True
        sense = None if in_case_pat else _base_test_sense(cmd, words, k, neg, vmap, clobbered_ceo_base)
        if if_stack and if_stack[-1][1] == "cond" and k < len(words):
            if if_stack[-1][2] == 0:
                if_stack[-1][0] = sense
            else:
                if_stack[-1][0] = None
            if_stack[-1][2] += 1
        git_idx, sub_idx, prog, repo_scope, cmd_clobbers, wrapped, unknown_opt = _cmd_head(
            cmd, words, vmap, scratch, changed_dir)
        cond = cond_depth > 0 or after_or or after_and
        if not in_case_pat and prog in ("cd", "pushd", "popd"):
            if (after_and or after_or) and list_dir_before is None:
                list_dir_before = changed_dir
            changed_dir, prev_dir = _update_dir(cmd, words, git_idx, prog, vmap, scratch, changed_dir, prev_dir, dstack)
        elif not in_case_pat and prog == "git" and not unknown_opt and (st := _git_scratch_target(cmd, words, sub_idx)):
            kind_s, dest = st
            if kind_s == "init" and (dest is None or _literal_word(dest) in ("", ".", "./")):
                if repo_scope in ("same_sub", "unknown") and git_idx + 1 == sub_idx:
                    changed_dir = "other"
            elif dest:
                if (parts := _var_path_parts(dest)) and not parts[1]:
                    if not cond: vmap[parts[0]] = ("other_dir",)
                elif (dlit := _literal_word(dest)) is not None and dlit and not dlit.startswith(("/", "~")):
                    norm = posixpath.normpath(dlit)
                    if norm != "." and not norm.startswith(".."):
                        scratch.add(norm)
        in_same = repo_scope in ("same", "same_sub")
        guard = cur_guard()
        is_assign_stmt = first in ("export", "local", "readonly", "declare", "typeset") or (
            k < len(words) and all(_ASSIGN.match(cmd[s:e]) or _PLUS_ASSIGN.match(cmd[s:e]) for s, e in words[k:])
        )
        word_fb = {}
        if in_same and not in_case_pat:
            fb_clobbered = clobbered_ceo_base or (cmd_clobbers and not is_assign_stmt)
            for ws, we in words:
                fb = _scan_word_fallbacks(cmd, ws, we, vmap, comsub_ends, fb_clobbered)
                if fb[0] or fb[2] or fb[3]:
                    word_fb[ws, we] = fb
        is_diff = prog == "git" and not unknown_opt and sub_idx < len(words) and _literal_word(cmd[words[sub_idx][0]:words[sub_idx][1]]) == "diff"
        if audit is not None and not in_case_pat and repo_scope != "other":
            if unknown_opt:
                if (prog == "git" or re.search(r"\bgit\b", cmd)) and re.search(r"\bdiff\b", cmd):
                    audit.append("git-opt")
            elif is_diff and _diff_unsafe(cmd, words, sub_idx, vmap, comsub_ends, clobbered_ceo_base or cmd_clobbers, wrapped):
                audit.append("diff")
            elif prog == "git" and sub_idx < len(words) and _literal_word(cmd[words[sub_idx][0]:words[sub_idx][1]]) is None:
                sub_parsed = _parse_rev_word(cmd[words[sub_idx][0]:words[sub_idx][1]], vmap, words[sub_idx][0], comsub_ends, clobbered_ceo_base)
                if sub_parsed == ("lit", "diff") or ((sub_parsed is None or (sub_parsed[0] == "lit" and sub_parsed[1].startswith("-"))) and "diff" in cmd):
                    audit.append("git-dyn")
            elif not wrapped and depth < 16 and (nested := _nested_shell_script(cmd, words, sub_idx, prog)):
                if nested[0] == "lit":
                    _scan_shell(nested[1], 0, False, depth + 1, repo_scope, None, clobbered_ceo_base or cmd_clobbers, audit, scratch)
                elif re.search(r"\bgit\b", cmd) and re.search(r"\bdiff\b", cmd):
                    audit.append("nested-dyn")
        if is_diff and in_same and not in_case_pat and not (clobbered_ceo_base or cmd_clobbers):
            de, done_vars = _diff_edits(cmd, words, git_idx, sub_idx, vmap, word_fb, comsub_ends, clobbered_ceo_base, wrapped)
            edits.extend(de)
            for var in done_vars:
                vmap[var] = ("scoped",)
        elif is_assign_stmt:
            apply_assigns(words[k + 1:] if first in ("export", "local", "readonly", "declare", "typeset") else words[k:], word_fb, guard, in_same)
        else:
            for ws, we in words:
                if fb := word_fb.get((ws, we)):
                    if fb[0] and fb[1]:
                        def_edits = tuple(_fb_edits_for(fb)[0])
                        for avar in fb[1]:
                            if not cond: vmap[avar] = ("deferred_scoped", def_edits)
                            else: vmap.pop(avar, None)
                    for svar in fb[2]:
                        if not cond: vmap[svar] = ("scoped",)
                        else: vmap.pop(svar, None)
                    for bvar in fb[3]:
                        vmap.pop(bvar, None)
        if is_diff:
            for ws, we in words:
                if fb := word_fb.get((ws, we)):
                    for svar in fb[2]:
                        if not cond: vmap[svar] = ("scoped",)
                        else: vmap.pop(svar, None)
                    for bvar in fb[3]:
                        vmap.pop(bvar, None)
        if sense is not None:
            last_sense = sense
        elif not is_assign_stmt:
            last_sense = None
        words.clear()

    def comsub(at):  # a nested $(...), <(...) or >(...) from at, scanned to its end: its edits kept, its end recorded
        end, sub = _scan_shell(cmd, at + 2, True, depth + 1, changed_dir, vmap, clobbered_ceo_base, audit, scratch, prev_dir, dstack)
        comsub_ends[at] = end; edits.extend(sub)
        return end

    def skip_expr(p, mode, level=0):  # '"' for "...", '}' for ${...}, ')' for $((...))
        if level >= 32:
            return n
        p += 1 if mode == '"' else 2 if mode == "}" else 3
        nest = 2 if mode == ")" else 1
        while p < n:
            c = cmd[p]
            if c == "\\": p += 2
            elif cmd[p:p + 3] == "$((": p = skip_expr(p, ")", level + 1)
            elif cmd[p:p + 2] == "$(" and depth < 32:
                p = comsub(p)
            elif cmd[p:p + 2] == "${": p = skip_expr(p, "}", level + 1)
            elif c == "`": p = m.end() if (m := _Q_BTICK.match(cmd, p)) else n
            elif mode == '"':
                p += 1
                if c == '"': return p
            elif c == "'": p = n if (j := cmd.find("'", p + 1)) < 0 else j + 1
            elif cmd[p:p + 2] == "$'": p = m.end() if (m := _Q_ANSI.match(cmd, p)) else n
            elif c == '"': p = skip_expr(p, '"', level + 1)
            elif mode == "}":
                p += 1
                if c == "}": return p
            else:
                if c == "(": nest += 1
                elif c == ")":
                    nest -= 1
                    if nest == 0: return p + 1
                p += 1
        return n

    def skip_array(p):
        start_p = p
        p += 1
        while p < n:
            c = cmd[p]
            if c == ")": return p + 1
            if c == "\\": p = min(p + 2, n)
            elif c == "'": p = n if (j := cmd.find("'", p + 1)) < 0 else j + 1
            elif cmd[p:p + 2] == "$'": p = m.end() if (m := _Q_ANSI.match(cmd, p)) else n
            elif c == '"': p = skip_expr(p, '"')
            elif cmd[p:p + 3] == "$((": p = skip_expr(p, ")")
            elif cmd[p:p + 2] == "$(" and depth < 32:
                p = comsub(p)
            elif cmd[p:p + 2] == "${": p = skip_expr(p, "}")
            elif c == "`": p = m.end() if (m := _Q_BTICK.match(cmd, p)) else n
            elif c == "#" and (p == start_p + 1 or cmd[p - 1] in " \t\n"):
                p = n if (nl := cmd.find("\n", p)) < 0 else nl
            else: p += 1
        return n

    def read_word():
        nonlocal i
        ws = i
        while i < n and cmd[i] not in " \t\r\n;|&()<>":
            if cmd[i] == "'": i = n if (j := cmd.find("'", i + 1)) < 0 else j + 1
            elif cmd[i:i + 2] == "$'": i = m.end() if (m := _Q_ANSI.match(cmd, i)) else n
            elif cmd[i] == '"': i = skip_expr(i, '"')
            elif cmd[i:i + 3] == "$((": i = skip_expr(i, ")")
            elif cmd[i:i + 2] == "$(" and depth < 32:
                i = comsub(i)
            elif cmd[i:i + 2] == "${": i = skip_expr(i, "}")
            elif cmd[i] == "`": i = m.end() if (m := _Q_BTICK.match(cmd, i)) else n
            elif cmd[i] == "\\": i = min(i + 2, n)
            else: i += 1
        if i < n and cmd[i] == "(" and _ARRAY_HEAD.fullmatch(cmd[ws:i]):
            i = skip_array(i)
        return ws, i

    while i < n:
        c = cmd[i]
        if c in " \t\r": i += 1
        elif cmd[i:i + 2] == "\\\n": i += 2
        elif c == "#": i = n if (nl := cmd.find("\n", i)) < 0 else nl
        elif c == "\n":
            had = bool(words); flush(); redir = False
            if had:
                reset_list()
            i += 1
            for delim, strip_tabs in heredocs:
                while i < n:
                    nl = cmd.find("\n", i); line = cmd[i:n if nl < 0 else nl]; i = n if nl < 0 else nl + 1
                    if (line.lstrip("\t") if strip_tabs else line) == delim:
                        break
            heredocs.clear()
        elif c in ";&|":
            if cmd[i:i + 2] == "&>":
                redir = True; i += 3 if cmd[i:i + 3] == "&>>" else 2
            else:
                flush(); redir = False
                if cmd[i:i + 3] == ";;&":
                    i += 3; case_pat = bool(case_depth); reset_list()
                    if cond_dirs: changed_dir = cond_dirs[-1]
                elif cmd[i:i + 2] in (";;", ";&"):
                    i += 2; case_pat = bool(case_depth); reset_list()
                    if cond_dirs: changed_dir = cond_dirs[-1]
                elif cmd[i:i + 2] == "||":
                    i += 2; after_or = True
                    list_guard = ("empty" if last_sense == "nonempty" else "nonempty") if last_sense else None
                elif cmd[i:i + 2] == "&&":
                    i += 2; after_and = True
                    list_guard = last_sense
                elif cmd[i:i + 2] == "|&":
                    i += 2; reset_list()
                else:
                    if c in ";|":
                        reset_list()
                    i += 1
        elif c == "(":
            flush(); redir = False
            if not case_pat and depth < 32:
                i, sub = _scan_shell(cmd, i + 1, True, depth + 1, changed_dir, vmap, clobbered_ceo_base, audit, scratch, prev_dir, dstack)
                edits.extend(sub)
            else:
                i += 1
        elif c == ")":
            flush(); redir = False; i += 1
            if case_pat: case_pat = False
            elif stop_paren: return i, edits
        elif c in "<>":
            if cmd[i:i + 2] in ("<(", ">(") and depth < 32:
                ws = i
                i = comsub(ws)
                if not redir:
                    words.append((ws, i))
                redir = False
            elif cmd[i:i + 3] == "<<<": redir = True; i += 3
            elif cmd[i:i + 2] == "<<":
                strip_tabs = cmd[i:i + 3] == "<<-"; i += 3 if strip_tabs else 2
                while i < n and cmd[i] in " \t": i += 1
                ds, de = read_word()
                if (delim := _unquote_delim(cmd[ds:de])) is not None:
                    heredocs.append((delim, strip_tabs))
                redir = False
            else:
                i += 2 if cmd[i:i + 2] in (">>", "<&", ">&", "<>", ">|") else 1; redir = True
        else:
            ws, we = read_word()
            if ws == we:
                i += 1; continue
            if not redir and cmd[ws:we].isdigit() and i < n and cmd[i] in "<>":
                continue
            if redir: redir = False
            else: words.append((ws, we))
    flush()
    return i, edits


def check_carried(command):
    """Refuse a carried finding command when any repository git diff base cannot be proven safe or scoped."""
    problems = []
    _scan_shell(command, audit=problems)
    if problems:
        raise Refused("carried git diff base cannot be followed safely from the command text")


def scope_command(command):
    """Scope fixed-commit git diff findings to CEO_ORDER_BASE at the door or HEAD's merge-base with main (bugs/229)."""
    edits = list(dict.fromkeys(_scan_shell(command)[1]))
    if not edits:
        return command
    for start, end, repl in sorted(edits, reverse=True):
        command = command[:start] + repl + command[end:]
    return command


def scope_block(block):
    """Scope every carried review finding check at the top of block, leaving the order's own done-when untouched."""
    pos, out = 0, []
    while pos < len(block):
        if m := _ROUND_OPEN.match(block, pos):
            out.append(m[0]); pos = m.end()
        elif block[pos] == "\n":
            out.append("\n"); pos += 1
        elif block.startswith("bash -c ", pos) and (got := _unquote_shell_word(block, pos + 8)) and (end := _FINDING_END.match(block, got[1])):
            scoped = scope_command(got[0])
            out.append(block[pos:end.end()] if scoped == got[0] else f"bash -c {bash_quote(scoped)}{end[0]}")
            pos = end.end()
        else:
            out.append(block[pos:]); break
    return "".join(out)
