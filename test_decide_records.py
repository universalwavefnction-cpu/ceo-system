"""Decisions from stall records: seeded pure transformations, no network; real ticks are in test_decide_ticks."""
import json
import random
import unittest
from datetime import datetime
from pathlib import Path

import ceo
import ceo_decisions as decisions
from test_ceo import CEILING_GATE, order_text

AT = '2026-10-12T12:00:00+00:00'
ORDER = 'orders/001-stopped.md'
TEXT = '# Stopped\n\nORDER: 001\nROUND: 1\n' + order_text('test -f built').split('\n', 1)[1]
PLAN = '# Plan\n- orders/001-stopped.md — First\n- orders/002-next.md after 001 — Next\n- orders/003-last.md after 001, 002 — Last\n'
STALL = dict(slug='001-stopped', since=AT, last_progress=1, state='failed', last_log='The check failed')
SHELL_GATE = r"""set -e
printf '%s\n' 'pytest.mark.skip' | grep -Eq 'pytest\.(mark\.)?'
python3 -B -m unittest \
    test_probe
printf '%s\n' 'C:\cache' | grep -Eq 'C:\\cache'
"""


def answer(decision, **more):
    return json.dumps({
        'decision': decision, 'reason': 'The test needs a different implementation.',
        'order': order_text('test -f better', title='Better'), 'question': 'Which approach should continue?',
        'pick': 'Keep the first approach.', 'why_yours': 'The signed intent names neither approach.',
        'kind': 'taste', 'shows': 'drafts/mocks/approach.png', **more,
    })


def files():
    return {ORDER: TEXT, 'orders/002-next.md': TEXT, 'orders/003-last.md': TEXT,
            'orders/009-reserved.cut': '', 'plans/work.md': PLAN}


class Generated(unittest.TestCase):
    def test_a_merge_needs_a_run_whose_done_when_passed_and_names_each_counting_finding(self):
        records = {'result.json': dict(state='done', done_when_exit=0, head='a' * 40, pr=92),
                   'lock.json': dict(done_when='test -f built'),
                   'review.json': dict(commit='a' * 40, verdict='fails', findings=[
                       dict(claim='One  counting\nfinding', counts=True),
                       dict(claim='Another finding', counts=True), dict(claim='Not counted', counts=False)])}
        accepts = [dict(claim='One counting finding', why='The owner accepts this limit.'),
                   dict(claim='Another finding', why='This does not hold the order.')]
        raw, snapshot = answer('merge', accepts=accepts), files()
        before = json.dumps([records, snapshot], sort_keys=True)
        entry, writes = decisions.transform(raw, snapshot, STALL, 3, AT, records)
        self.assertEqual((entry['decision'], entry['head'], entry['accepts']), ('merge', 'a' * 40, accepts))
        self.assertEqual(decisions.entries(writes['decisions.md']), [entry])
        self.assertEqual(set(writes), {'decisions.md'})
        self.assertEqual(json.dumps([records, snapshot], sort_keys=True), before, 'the transformation mutated input')
        for key in ('accepts', 'head'):
            missing = {k: v for k, v in entry.items() if k != key}
            self.assertEqual(decisions.entries('- ' + json.dumps(missing)), [])
        errors = []  # bug 234: intent prose and a broken record are no records, each reported; the tick logs each once
        prose = '- Visitors find the hours.\n- ' + json.dumps(entry) + '\n- {"id": "x"\n'
        self.assertEqual((decisions.entries(prose, report=errors.append), [e.split(':')[1] for e in errors]), ([entry], ['1', '3']))
        invalid = []
        for name in records:
            invalid.append((f'no {name}', {k: v for k, v in records.items() if k != name}))
        for name, fields in [('result.json', ('state', 'done_when_exit', 'head', 'pr')),
                              ('lock.json', ('done_when',)), ('review.json', ('commit',))]:
            for field in fields:
                invalid.append((f'no {field}', {**records, name: {k: v for k, v in records[name].items() if k != field}}))
        for name, field, value in [('result.json', 'state', 'failed'), ('result.json', 'done_when_exit', 1),
                                    ('result.json', 'done_when_exit', False), ('result.json', 'head', ''),
                                    ('result.json', 'pr', 0), ('result.json', 'merged', 'b' * 40),
                                    ('result.json', 'cleared', AT),
                                    ('lock.json', 'done_when', ''), ('lock.json', 'done_when', ' \n'),
                                    ('review.json', 'commit', 'b' * 40)]:
            invalid.append((f'{field}={value!r}', {**records, name: {**records[name], field: value}}))
        for label, bad in invalid:
            with self.subTest(label=label):
                refused, changed = decisions.transform(raw, snapshot, STALL, 3, AT, bad)
                self.assertEqual(refused['decision'], 'ask')
                self.assertTrue(refused['reason'].startswith(decisions.REFUSED), refused)
                self.assertEqual(set(changed), {'decisions.md'})
        for wrong in (None, {}, [], accepts[:1], accepts + [dict(claim='extra', why='accepted')],
                      [dict(claim='One counting finding', why=''), accepts[1]],
                      [dict(claim='One counting finding'), accepts[1]]):
            with self.subTest(accepts=wrong):
                refused, _ = decisions.transform(answer('merge', accepts=wrong), snapshot, STALL, 3, AT, records)
                self.assertEqual(refused['decision'], 'ask')
                self.assertTrue(refused['reason'].startswith(decisions.REFUSED))
        clean = {**records, 'review.json': dict(commit='a' * 40, verdict='survives', findings=[])}
        passed, _ = decisions.transform(answer('merge', accepts=[]), snapshot, STALL, 3, AT, clean)
        self.assertEqual((passed['decision'], passed['accepts']), ('merge', []))
        # An existing decision replays even after the door has consumed its override.
        self.assertEqual(decisions.transform('{}', {**snapshot, **writes}, STALL, 3, AT), (entry, {}))

    def test_360_seeded_answers_and_every_round_obey_the_contract(self):
        covered = set()
        for seed in range(360):
            rng = random.Random(seed)
            kind = rng.choice(('round', 'revise', 'cut', 'ask', 'wait', 'broken', 'bad-order', 'fourth-revision'))
            covered.add(kind)
            cap = rng.randrange(1, 7)
            for round_ in range(1, cap + 3):
                snapshot = files()
                snapshot[ORDER] = TEXT.replace('ROUND: 1', f'ROUND: {round_}')
                occupied = rng.sample(range(10, 200), rng.randrange(1, 12))
                snapshot.update({f'orders/{n:03d}-taken.cut': '' for n in occupied})
                raw = answer(kind)
                if kind == 'broken':
                    raw = rng.choice(('{', '[]', 'null', '3', '{}', '{"decision":"round"}',
                                      '{"decision":"ask","reason":"x","question":7}'))
                if kind == 'bad-order':
                    raw = json.dumps(dict(decision='round', reason='retry', order='not an order'))
                if kind == 'fourth-revision':
                    snapshot['orders/000-rev1.md'] = TEXT.replace('ROUND:', 'Revises: orders/000-orig.md\nROUND:')
                    snapshot['orders/000-rev2.md'] = TEXT.replace('ROUND:', 'Revises: orders/000-rev1.md\nROUND:')
                    snapshot[ORDER] = snapshot[ORDER].replace('ROUND:', 'Revises: orders/000-rev2.md\nROUND:')
                    raw = answer('revise')
                saved = dict(snapshot)
                result, writes = decisions.transform(raw, snapshot, STALL, cap, AT)
                want = 'ask' if kind in ('broken', 'bad-order', 'fourth-revision') or kind == 'round' and round_ >= cap else kind
                self.assertEqual(result['decision'], want, (seed, round_, result))
                self.assertEqual(snapshot, saved, 'the pure function mutated its input')
                self.assertEqual(len(decisions.entries(writes['decisions.md'])), 1)
                self.assertEqual(decisions.entries(writes['decisions.md'])[0], result)
                self.assertEqual(result['stop'], STALL)
                changed = set(writes) - {'decisions.md'}
                if want == 'round':
                    target = f'orders/001-round-{round_ + 1}.md'
                    self.assertEqual(changed, {target})
                    self.assertEqual(decisions.header(writes[target], 'REPLACES'), ORDER)
                    self.assertEqual(decisions.header(writes[target], 'ROUND'), str(round_ + 1))
                    ceo.parse_order(writes[target])
                elif want == 'revise':
                    n = max(occupied) + 1
                    target = f'orders/{n:03d}-better.md'
                    self.assertEqual(changed, {target, ORDER[:-3] + '.cut', 'plans/work.md'})
                    self.assertEqual(writes['plans/work.md'], PLAN.replace(ORDER, target).replace('after 001', f'after {n:03d}'))
                    self.assertEqual(decisions.header(writes[target], 'ORDER'), f'{n:03d}')
                    self.assertEqual(decisions.header(writes[target], 'ROUND'), '1')
                    self.assertEqual(decisions.header(writes[target], 'Revises'), ORDER)
                    ceo.parse_order(writes[target])
                elif want == 'cut':
                    self.assertEqual(changed, {ORDER[:-3] + '.cut'})
                    self.assertEqual(writes[ORDER[:-3] + '.cut'], result['reason'] + '\n')
                else:
                    self.assertEqual(changed, set())
                if want == 'ask':
                    self.assertTrue(result['question'])
                repeated, more = decisions.transform(raw, {**snapshot, **writes}, STALL, cap, AT)
                self.assertEqual((repeated, more), (result, {}))
        self.assertEqual(len(covered), 8)

    def test_the_journal_keeps_its_newest_lines_under_a_project_ceiling(self):  # bug 242
        rows = [dict(id=str(n), order=ORDER, decision='cut', reason=str(n)) for n in range(250)]
        text = '# Decisions\n'
        for row in rows:
            text = decisions.journal(text, row)
        self.assertEqual(len(text.splitlines()), 200)
        self.assertTrue(text.startswith('# Decisions\n- '))
        self.assertEqual(decisions.entries(text), rows[-199:])

    def test_a_cut_on_main_retires_committed_archives_and_leaves_main_under_the_ceiling(self):  # bug 242
        import os, subprocess, tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as scratch, patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull,
                GIT_CONFIG_NOSYSTEM='1', CEO_HOME=f'{scratch}/ceo', TMPDIR=scratch), patch.object(tempfile, 'tempdir', scratch):
            repo = Path(scratch, 'project')
            run = lambda *args: ceo.git(*args, cwd=repo, check=True).stdout
            repo.mkdir()
            run('init', '-q', '-b', 'main', '--template=')
            (repo / '.gitignore').write_text('.ceo/\n')
            (repo / 'ceo.toml').write_text('test_cmd = "./gate.sh"\n')
            (repo / 'gate.sh').write_text(CEILING_GATE)
            (repo / 'gate.sh').chmod(0o755)
            (repo / 'orders').mkdir()
            (repo / ORDER).write_text(TEXT)
            (repo / 'drafts/dropped/old').mkdir(parents=True)
            for path in ('drafts/dropped/brief.md', 'drafts/dropped/old/brief.md'):
                (repo / path).write_text('Supporting detail.\n' * 600)
            run('add', '-A')
            run('commit', '-qm', 'Main with kernel archives over the ceiling')
            (repo / 'drafts/dropped/local.md').write_text('Not committed.\n')
            red = subprocess.run(['./gate.sh'], cwd=repo, capture_output=True, text=True)
            self.assertEqual(red.returncode, 42, red)
            entry = decisions.apply(repo, STALL, json.dumps(dict(decision='cut', reason='Superseded.')), timeout=30)
            self.assertEqual((entry['decision'], entry['reason']), ('cut', 'Superseded.'))
            self.assertEqual(run('ls-tree', '-r', '--name-only', 'main', '--', 'drafts'), '')
            self.assertEqual(run('show', 'main~1:drafts/dropped/old/brief.md'), 'Supporting detail.\n' * 600)
            self.assertEqual((repo / 'drafts/dropped/local.md').read_text(), 'Not committed.\n')
            green = subprocess.run(['./gate.sh'], cwd=repo, capture_output=True, text=True)
            self.assertEqual((green.returncode, green.stdout), (0, ''), green)

    def test_unrelated_draft_plan_does_not_prevent_revision(self):
        result, writes = decisions.transform(answer('revise'), {**files(), 'plans/draft.md': '# Undecided'}, STALL, 3, AT)
        self.assertEqual(result['decision'], 'revise')
        self.assertNotIn('plans/draft.md', writes)

    def test_revision_follows_all_round_ancestors_and_preserves_plan_prose(self):
        snapshot = files()
        path = 'orders/001-round-3.md'
        snapshot[path] = TEXT.replace('ROUND: 1', f'ROUND: 3\nREPLACES: {ORDER}')
        stall = {**STALL, 'slug': Path(path).stem}
        result, writes = decisions.transform(answer('revise'), snapshot, stall, 3, AT)
        self.assertEqual(result['decision'], 'revise')
        self.assertEqual(writes['plans/work.md'], PLAN.replace(ORDER, 'orders/010-better.md').replace('after 001', 'after 010'))
        snapshot[ORDER] = TEXT.replace('ROUND:', 'Revises: orders/000-old.md\nROUND:')
        result, writes = decisions.transform(answer('revise'), snapshot, stall, 3, AT)
        self.assertEqual(result['decision'], 'revise')
        snapshot['orders/000-rev1.md'] = TEXT.replace('ROUND:', 'Revises: orders/000-old.md\nROUND:')
        snapshot['orders/000-rev2.md'] = TEXT.replace('ROUND:', 'Revises: orders/000-rev1.md\nROUND:')
        snapshot[ORDER] = TEXT.replace('ROUND:', 'Revises: orders/000-rev2.md\nROUND:')
        result, writes = decisions.transform(answer('revise'), snapshot, stall, 3, AT)
        self.assertEqual(result['decision'], 'ask')
        self.assertEqual(set(writes), {'decisions.md'})

    def test_second_wait_is_ask_but_progress_allows_a_new_wait(self):
        result, writes = decisions.transform(answer('wait'), files(), STALL, 3, AT)
        progress = datetime.fromisoformat(AT).timestamp()
        stall = {**STALL, 'since': 'later', 'last_progress': progress}
        result, _ = decisions.transform(answer('wait'), {**files(), **writes}, stall, 3, AT)
        self.assertEqual(result['decision'], 'ask')
        result, _ = decisions.transform(answer('wait'), {**files(), **writes}, {**stall, 'last_progress': progress + 1}, 3, AT)
        self.assertEqual(result['decision'], 'wait')

    def test_owner_judgment_is_not_replaced_by_matches_in_any_record(self):
        text = 'live data on the server, version 2; cut the deployment rather than spend money'
        for kind in ('round', 'revise', 'cut', 'wait', 'ask'):
            raw = json.loads(answer(kind))
            raw['reason'] = text
            raw['order'] += '\n' + text
            snapshot = {**files(), ORDER: TEXT + '\n' + text,
                        'CEO.md': '## The owner is asked\n1. Money.\n2. A version going live on a server.'}
            result, _ = decisions.transform(json.dumps(raw), snapshot, {**STALL, 'last_log': text}, 3, AT)
            self.assertEqual(result['decision'], kind)

    def test_drafted_round_with_prose_keeps_number_and_cap(self):
        for value, current, expected in [('2 of 3. Builds on round 1 at b932822 ...', 1, 2),
                                         ('3 of 3', 1, 3), ('4 of 3', 1, None),
                                         ('2 of 3', 3, None), ('two of 3', 1, None),
                                         ('2.5 of 3', 1, None)]:
            with self.subTest(value=value, current=current):
                raw = json.loads(answer('round'))
                raw['order'] = TEXT.replace('ROUND: 1', f'ROUND: {value}')
                snapshot = {**files(), ORDER: TEXT.replace('ROUND: 1', f'ROUND: {current}')}
                result, writes = decisions.transform(json.dumps(raw), snapshot, STALL, 3, AT)
                if expected is None:
                    self.assertEqual(result['decision'], 'ask')
                    self.assertEqual(set(writes), {'decisions.md'})
                else:
                    self.assertEqual(result['decision'], 'round')
                    target = f'orders/001-round-{expected}.md'
                    self.assertEqual(decisions.header(writes[target], 'ROUND'), str(expected))
                    self.assertEqual(decisions.header(writes[target], 'REPLACES'), ORDER)
                    self.assertEqual(set(writes), {'decisions.md', target})

    def test_copied_gate_with_doubled_backslashes_is_refused_before_round_or_revision(self):
        drafts = [SHELL_GATE.replace('\\\n', '\\\\\n'),
                  SHELL_GATE.replace(r'pytest\.(mark\.)?', r'pytest\\.(mark\\.)?'),
                  SHELL_GATE.replace('\\', '\\\\')]
        for kind in ('round', 'revise'):
            for gate in drafts:
                with self.subTest(kind=kind, gate=gate):
                    raw = json.loads(answer(kind))
                    raw['order'] = order_text(gate)
                    snapshot = {**files(), ORDER: order_text(SHELL_GATE)}
                    result, writes = decisions.transform(json.dumps(raw), snapshot, STALL, 3, AT)
                    self.assertEqual(result['decision'], 'ask')
                    self.assertIn('backslashes', result['reason'])
                    self.assertEqual(set(writes), {'decisions.md'})

    def test_legitimate_escaping_in_unchanged_new_and_changed_gates_is_preserved(self):
        goal = r'Keep the literal \\ path and the \n text in the order.'
        for kind in ('round', 'revise'):
            for current, gate in [(SHELL_GATE, SHELL_GATE),
                                  ('test -f built', SHELL_GATE),
                                  (SHELL_GATE, SHELL_GATE.replace('test_probe', 'test_other'))]:
                with self.subTest(kind=kind, current=current, gate=gate):
                    raw = json.loads(answer(kind))
                    raw['order'] = order_text(gate, title='Better', goal=goal)
                    snapshot = {**files(), ORDER: order_text(current)}
                    result, writes = decisions.transform(json.dumps(raw), snapshot, STALL, 3, AT)
                    self.assertEqual(result['decision'], kind)
                    target = 'orders/001-round-2.md' if kind == 'round' else 'orders/010-better.md'
                    self.assertEqual(ceo.parse_order(writes[target])[1], ceo.parse_order(raw['order'])[1])
                    self.assertIn(goal, writes[target])

    def test_unreadable_old_gate_does_not_prevent_a_valid_draft(self):
        snapshot = {**files(), ORDER: TEXT.replace('## Done when', '## Old proof')}
        result, _ = decisions.transform(answer('round'), snapshot, STALL, 3, AT)
        self.assertEqual(result['decision'], 'round')

    def test_bad_headers_become_asks_and_a_filed_round_is_recorded(self):
        for snapshot, raw in [(files(), answer('round').replace('## Goal', 'ROUND: 999\n\n## Goal')),
                               ({**files(), ORDER: TEXT.replace('ROUND: 1', 'ROUND: nope')}, answer('round'))]:
            result, writes = decisions.transform(raw, snapshot, STALL, 3, AT)
            self.assertEqual(result['decision'], 'ask')
            self.assertEqual(set(writes), {'decisions.md'})
        result, writes = decisions.transform(answer('round'), {**files(), 'orders/001-round-2.md': TEXT}, STALL, 3, AT)
        self.assertEqual((result['decision'], set(writes)), ('round', {'decisions.md'}))
        self.assertTrue(result['reason'].startswith('orders/001-round-2.md is already filed: '), result['reason'])

    def test_last_object_handles_prose_fences_and_nested_json(self):
        final = dict(decision='cut', reason='A {brace} and an escaped "quote".', extra={'nested': True})
        text = 'Earlier: {"decision":"wait"}\n```json\n' + json.dumps(final, indent=2) + '\n```\n'
        self.assertEqual(json.loads(decisions.last_object(text)), final)
        for raw in ('', 'garbage', '{not json'):
            with self.assertRaises(ceo.Refused):
                decisions.last_object(raw)


if __name__ == '__main__':
    unittest.main()
