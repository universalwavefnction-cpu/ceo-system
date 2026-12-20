"""Decisions from stall records: real asynchronous ticks of a stub CEO, no network."""
import json
import os
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_decisions as decisions
from test_ceo import kernel_patch, order_text
from test_decide_records import AT, ORDER, PLAN, SHELL_GATE, STALL, TEXT, answer, files
from test_tick import TickCase

STUB = r'''
import json, os, sys, time
from pathlib import Path
from unittest.mock import patch
mode, ready, release, supplied, count, captured = sys.argv[1:]
brief = sys.stdin.read()
Path(captured).write_text(brief)
p = Path(count)
n = int(p.read_text()) + 1 if p.exists() else 1
p.write_text(str(n))
Path(ready).write_text(str(os.getpid()))
while not Path(release).exists():
    time.sleep(.02)
if mode == 'hang':
    time.sleep(60)
elif mode == 'garbage':
    print('not json')
elif mode == 'invalid-json':
    Path('DECISION.json').write_text('not json')
elif mode == 'stdout':
    print('{"decision":"wait","reason":"Earlier answer"}\nThe records have been read.\n' + Path(supplied).read_text())
    print('{"decision":"ask","reason":"stderr is not stdout","question":"Wrong stream?"}', file=sys.stderr)
elif mode == 'silent':
    pass
elif mode == 'refused-api' and n == 1:
    print('{}')
elif mode in ('api', 'refused-api') or mode == 'retry' and n == 1:
    print('{"type":"result","terminal_reason":"api_error","result":"test outage"}')
else:
    print(Path(supplied).read_text())
'''


class RealTicks(TickCase):
    def setUp(self):
        super().setUp()
        self.stub.write_text(STUB)
        self.ready, self.payload, self.count, self.captured = (self.tmp / n for n in ('ready', 'payload', 'count', 'brief'))
        self.commit_order('001-stopped.md', TEXT)
        for name in ('002-next.md', '003-last.md'):
            (self.repo / 'orders' / name).write_text(TEXT)
        (self.repo / 'orders/009-reserved.cut').touch()
        (self.repo / 'plans').mkdir()
        (self.repo / 'plans/work.md').write_text(PLAN)
        (self.repo / 'CEO.md').write_text('Only the owner approves money and a version going live.\n')
        owner = Path(self.env['CEO_HOME'])
        owner.mkdir(exist_ok=True)
        (owner / 'OWNER.md').write_text('The owner wants proof from records.\n')
        self.run_dir('001-stopped').mkdir(parents=True)
        (self.run_dir('001-stopped') / 'result.json').write_text(json.dumps(dict(state='failed', reason='test failed')))
        (self.run_dir('001-stopped') / 'review.json').write_text(json.dumps(dict(verdict='fails', findings=[dict(claim='bad output')])) )
        self.stall = {**STALL, 'since': ceo.now(), 'last_progress': time.time() + 30}
        self.stall_path = self.repo / '.ceo/stalls/001-stopped.json'
        self.stall_path.parent.mkdir()
        ceo.write_json(self.stall_path, self.stall)
        # Preexisting stalls remain input even while the model is held; no new worker starts.
        self.configure('answer')
        self.git('add', 'orders', 'plans', 'CEO.md', 'ceo.toml')
        self.git('commit', '-qm', 'records')

    def configure(self, mode):
        command = self.model(mode, str(self.ready), str(self.release), str(self.payload), str(self.count), str(self.captured))
        (self.repo / 'ceo.toml').write_text('disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nnight = ""\ncleaner = ""\nstall_minutes = 1\nceo = ' + json.dumps(command) + '\n')

    def age(self):
        # Keep the order stalled: eligible since, and its records untouched since, old (whole, as the ISO time
        # keeps it exactly), the stall's last progress; an Order 43 record.
        old, ready = int(time.time()) - 120, self.repo / '.ceo/ready'
        ready.mkdir(exist_ok=True)
        ceo.write_json(ready / '001-stopped.json',
                       dict(since=datetime.fromtimestamp(old, timezone.utc).isoformat(), reason='', passes=0))
        for path in self.run_dir('001-stopped').glob('*'):
            os.utime(path, (old, old))
        self.stall['last_progress'] = old
        ceo.write_json(self.stall_path, self.stall)

    def launch(self, kind, mode='answer', timeout=75, raw=None):
        self.payload.write_text(answer(kind) if raw is None else raw)
        self.configure(mode)
        self.age()
        start = time.monotonic()
        self.idle_tick('--timeout', str(timeout))
        self.assertLess(time.monotonic() - start, 60, 'tick waited for a held CEO')
        self.wait_for(self.ready.exists, 'CEO began')
        self.folder = self.repo / '.ceo/decisions' / decisions.identity(self.stall)
        self.addCleanup(self.wait_for, lambda: (self.folder / 'applied.json').exists() and not any(
            ceo.held(path) for path in (self.repo / '.ceo/decisions').glob('*/launch')), 'owned CEOs finished')
        self.addCleanup(self.release.touch)
        self.assertFalse((self.repo / 'decisions.md').exists())

    def finish(self):
        self.release.touch()
        self.wait_for(lambda: (self.folder / 'applied.json').exists(), 'decision applied')
        self.assertEqual(len(decisions.entries((self.repo / 'decisions.md').read_text())), 1)
        self.assertEqual(self.git('show', 'main:decisions.md'), (self.repo / 'decisions.md').read_text().strip())
        return ceo.read_json(self.folder / 'applied.json')

    def test_round(self):
        self.launch('round')
        self.assertEqual(self.finish()['decision'], 'round')
        self.assertEqual(decisions.header(self.git('show', 'main:orders/001-round-2.md'), 'REPLACES'), ORDER)
        brief = self.captured.read_text()
        for expected in ('$CEO_HOME/OWNER.md', 'CEO.md', 'plans/work.md', ORDER, 'result.json', 'review.json', 'bad output', 'stall', 'decisions.md'):
            self.assertIn(expected, brief)

    def test_revise(self):
        self.launch('revise')
        self.assertEqual(self.finish()['decision'], 'revise')
        self.assertTrue((self.repo / 'orders/001-stopped.cut').exists())
        self.assertTrue((self.repo / 'orders/010-better.md').exists())
        self.assertEqual((self.repo / 'plans/work.md').read_text(), PLAN.replace(ORDER, 'orders/010-better.md').replace('after 001', 'after 010'))
        snap = ceo.plan_snapshot(self.repo)
        self.assertEqual(ceo.decide_plans(snap)['start'], ['orders/010-better.md'])

    def test_second_draft_with_doubled_backslashes_records_ask_without_an_order(self):
        self.commit_order('001-stopped.md', order_text(SHELL_GATE))
        base = self.git('rev-parse', 'main')
        raw = json.loads(answer('round'))
        raw['order'] = order_text(SHELL_GATE.replace('\\\n', '\\\\\n'))
        self.launch('round', raw=json.dumps(raw))
        result = self.finish()
        self.assertEqual(result['decision'], 'ask')
        self.assertIn('backslashes', result['reason'])
        self.assertEqual(self.count.read_text(), '2')
        self.assertEqual(self.git('diff', '--name-only', base, 'main'), 'decisions.md')
        self.assertFalse((self.repo / 'orders/001-round-2.md').exists())
        self.assertEqual(ceo.read_json(self.folder / 'refused.json')['answer'], raw)
        self.assertIn('one second chance', self.captured.read_text())

    def test_cut(self):
        self.launch('cut')
        result = self.finish()
        self.assertEqual(result['decision'], 'cut')
        self.assertEqual((self.repo / 'orders/001-stopped.cut').read_text().strip(), result['reason'])

    def test_stdout_answer_is_saved_and_applied(self):
        self.launch('cut', 'stdout')
        self.assertEqual(self.finish()['decision'], 'cut')
        self.assertEqual(json.loads((self.folder / 'DECISION.json').read_text()), json.loads(self.payload.read_text()))

    def test_silent_ceo_becomes_one_ask(self):
        self.launch('cut', 'silent')
        self.assertEqual(self.finish()['decision'], 'ask')
        self.assertEqual(self.count.read_text(), '1')
        self.assertTrue((self.repo / '.ceo/waiting/001-stopped.json').exists())

    def test_live_data_on_the_server_version_2_is_still_cut(self):
        (self.repo / ORDER).write_text(TEXT + '\nlive data on the server, version 2\n')
        self.git('add', ORDER)
        self.git('commit', '-qm', 'order mentions a version')
        self.launch('cut', 'stdout')
        self.assertEqual(self.finish()['decision'], 'cut')

    def test_origin_ahead_replays_its_decision_without_local_main_entry(self):
        self.age()
        origin = self.tmp / 'origin.git'
        self.git('init', '-q', '--bare', '-b', 'main', str(origin))
        self.git('remote', 'add', 'origin', str(origin))
        self.git('push', '-q', '-u', 'origin', 'main')
        initial = self.git('rev-parse', 'main')
        other = self.tmp / 'other'
        self.git('clone', '-q', str(origin), str(other))
        entry, writes = decisions.transform(answer('cut'), files(), self.stall, 3, AT)
        for name, text in writes.items():
            (other / name).write_text(text)
        self.git('-C', str(other), 'add', 'decisions.md', ORDER[:-3] + '.cut')
        self.git('-C', str(other), 'commit', '-qm', 'remote decision')
        self.git('-C', str(other), 'push', '-q', 'origin', 'main')
        with patch.dict(os.environ, self.env):
            self.assertEqual(decisions.apply(self.repo, self.stall, answer('round')), entry)
        self.assertEqual(self.git('rev-parse', 'main'), initial)
        self.assertEqual(len(decisions.entries(self.git('show', 'origin/main:decisions.md'))), 1)
        self.idle_tick()
        folder = self.repo / '.ceo/decisions' / decisions.identity(self.stall)
        self.wait_for(lambda: (folder / 'applied.json').exists(), 'remote decision replayed')
        self.assertEqual(ceo.read_json(folder / 'applied.json'), entry)
        self.assertFalse(self.count.exists(), 'the recorded decision called the CEO again')

    def test_apply_read_error_records_one_ask(self):
        with patch.dict(os.environ, self.env), patch.object(decisions, 'snapshot', side_effect=OSError('records unreadable')):
            entry = decisions.apply(self.repo, self.stall, answer('cut'))
        self.assertEqual(entry['decision'], 'ask')
        self.assertIn('records unreadable', entry['reason'])
        self.assertEqual(decisions.entries(self.git('show', 'main:decisions.md')), [entry])
        self.assertEqual(ceo.read_json(self.repo / '.ceo/waiting/001-stopped.json')['decision'], entry['id'])

    def test_unwritable_main_leaves_decision_pending(self):
        with patch.dict(os.environ, self.env), kernel_patch('record_on_main', side_effect=ceo.Refused('main unavailable')):
            with self.assertRaisesRegex(ceo.Refused, 'main unavailable'):
                decisions.apply(self.repo, self.stall, answer('cut'))
        self.assertFalse((self.repo / '.ceo/waiting/001-stopped.json').exists())
        self.assertFalse((self.repo / 'decisions.md').exists())
        # The answer the decider printed stays beside its stop with no receipt: the next pass applies it, unasked.
        self.age()
        folder = self.repo / '.ceo/decisions' / decisions.identity(self.stall)
        folder.mkdir(parents=True)
        ceo.write_json(folder / 'stall.json', self.stall)
        (folder / 'DECISION.json').write_text(answer('cut') + '\n')
        self.idle_tick()
        self.wait_for(lambda: (folder / 'applied.json').exists(), 'the kept answer applied on the next pass')
        self.assertEqual(ceo.read_json(folder / 'applied.json')['decision'], 'cut')
        self.assertFalse(self.count.exists(), 'the decider was asked again for the answer it gave')
        self.assertEqual(decisions.entries(self.git('show', 'main:decisions.md'))[0]['decision'], 'cut')
        self.assertTrue((self.repo / 'orders/001-stopped.cut').exists())

    def test_ask(self):
        self.launch('ask')
        self.assertEqual(self.finish()['decision'], 'ask')
        waiting = ceo.read_json(self.repo / '.ceo/waiting/001-stopped.json')
        self.assertEqual(waiting['question'], 'Which approach should continue?')
        rows = json.loads(self.ceo('status', '--json').stdout)['rows']
        self.assertEqual((rows[0]['state'], rows[0]['question']), ('waiting', waiting['question']))

    def test_terminal_events_clear_only_the_earlier_stop_question(self):
        self.launch('ask')
        entry = self.finish()
        waiting = self.repo / '.ceo/waiting/001-stopped.json'
        saved = waiting.read_bytes()
        for kind in ('done', 'failed', 'cut', 'merged'):
            with self.subTest(event=kind):
                waiting.write_bytes(saved)
                ceo.event(self.repo, kind, '001-stopped', 'The run reached a new state.')
                self.idle_tick()
                self.assertFalse(waiting.exists(), f'{kind} left the old question waiting')
                self.idle_tick()
                self.assertFalse(waiting.exists(), 'the cleared ask was replayed')
        self.assertEqual(decisions.entries(self.git('show', 'main:decisions.md')), [entry])

    def test_current_question_survives_progress_and_other_orders_finishing(self):
        self.launch('ask')
        self.finish()
        waiting = self.repo / '.ceo/waiting/001-stopped.json'
        saved = waiting.read_bytes()
        at = datetime.fromtimestamp(self.stall['last_progress'] - 1, timezone.utc).isoformat()
        ceo.event(self.repo, 'failed', '001-stopped', 'The failure this ask is about.', at=at)
        for kind in ('waiting', 'moving', 'stalled', 'started', 'reviewed', 'wait'):
            ceo.event(self.repo, kind, '001-stopped', 'Progress within the current run.')
        (self.run_dir('001-stopped') / 'worker.log').write_text('Still working.\n')
        ceo.event(self.repo, 'done', '002-next', 'Another order finished.')
        self.idle_tick()
        self.assertEqual(waiting.read_bytes(), saved)

    def test_run_finishing_while_ceo_answers_expires_the_late_ask(self):
        self.launch('ask')
        ceo.event(self.repo, 'done', '001-stopped', 'Finished while the CEO was answering.')
        self.finish()
        self.idle_tick()
        self.assertFalse((self.repo / '.ceo/waiting/001-stopped.json').exists())

    def test_legacy_ask_without_stall_record_expires_after_its_timestamp(self):
        self.launch('ask')
        self.finish()
        (self.folder / 'stall.json').unlink()
        waiting = self.repo / '.ceo/waiting/001-stopped.json'
        saved = waiting.read_bytes()
        ceo.event(self.repo, 'failed', '001-stopped', 'The failure predates the ask.', at=AT)
        self.idle_tick()
        self.assertEqual(waiting.read_bytes(), saved)
        ceo.event(self.repo, 'done', '001-stopped', 'The run finished after the ask.')
        self.idle_tick()
        self.assertFalse(waiting.exists())

    def test_terminal_event_preserves_nondecision_waiting_rows(self):
        waiting = self.repo / '.ceo/waiting/001-stopped.json'
        for extra in ({'spins': []}, {'bug': 13}):
            with self.subTest(waiting=extra):
                ceo.wait_on(self.repo, '001-stopped', {'order': ORDER, 'question': 'An owner choice is still needed.', **extra})
                saved = waiting.read_bytes()
                ceo.event(self.repo, 'done', '001-stopped', 'The worker finished.')
                self.idle_tick()
                self.assertEqual(waiting.read_bytes(), saved)

    def test_the_owners_word_on_a_stop_its_ceo_asked_about_reaches_the_next_brief(self):
        self.launch('ask')
        self.assertEqual(self.finish()['decision'], 'ask')
        waiting = self.repo / '.ceo/waiting/001-stopped.json'
        self.assertEqual(ceo.read_json(waiting)['choices'], ceo.DECIDE_CHOICES)
        said = self.ceo('answer', '001-stopped', 'answer', '--comment', 'The feed follows the network.')
        self.assertEqual(said.returncode, 0, said.stderr)
        self.idle_tick()
        self.assertFalse(waiting.exists(), 'the ask the owner answered still waits for his word')
        with patch.dict(os.environ, self.env):
            brief = decisions.brief(self.repo, decisions.snapshot(self.repo, 'main'), self.stall).decode()
        self.assertIn('The feed follows the network.', brief)

    def test_the_owners_cut_of_a_stop_its_ceo_asked_about_is_recorded_on_main(self):
        self.launch('ask')
        self.assertEqual(self.finish()['decision'], 'ask')
        waiting = self.repo / '.ceo/waiting/001-stopped.json'  # a row written before the choices were
        ceo.write_json(waiting, {key: value for key, value in ceo.read_json(waiting).items()
                                 if key != 'choices'})
        said = self.ceo('answer', '001-stopped', 'cut', '--comment', 'Another round is not worth it.')
        self.assertEqual(said.returncode, 0, said.stderr)
        self.idle_tick()
        self.assertFalse((self.repo / '.ceo/waiting/001-stopped.json').exists())
        self.assertIn('Another round is not worth it', self.git('show', 'main:orders/001-stopped.cut'))

    def test_wait_and_second_wait(self):
        self.launch('wait')
        self.assertEqual(self.finish()['decision'], 'wait')
        self.assertFalse(self.stall_path.exists())
        self.idle_tick()
        self.assertFalse(self.stall_path.exists(), 'wait did not grant another interval')
        config = self.repo / 'ceo.toml'
        config.write_text(config.read_text().replace('stall_minutes = 1', 'stall_minutes = 0'))
        self.idle_tick()
        self.wait_for(lambda: len(decisions.entries((self.repo / 'decisions.md').read_text())) == 2, 'second wait escalated')
        self.assertEqual(decisions.entries((self.repo / 'decisions.md').read_text())[-1]['decision'], 'ask')

    def test_wait_does_not_mark_an_unstarted_order_as_run(self):
        for path in self.run_dir('001-stopped').glob('*'):
            path.unlink()
        self.run_dir('001-stopped').rmdir()
        self.launch('wait')
        self.assertEqual(self.finish()['decision'], 'wait')
        self.assertFalse(ceo.run_recorded(self.repo, '001-stopped'))

    def test_brief_carries_exactly_the_last_50_entries_as_quoted_data(self):
        history = [{"id": str(n), "order": 'orders/999-other.md', "decision": 'cut', "reason": str(n)}
                   for n in range(60)]
        (self.repo / 'decisions.md').write_text(''.join('- ' + json.dumps(one) + '\n' for one in history))
        self.git('add', 'decisions.md')
        self.git('commit', '-qm', 'prior decisions')
        with patch.dict(os.environ, self.env):
            raw = decisions.brief(self.repo, decisions.snapshot(self.repo, 'main'), self.stall).decode()
        data = json.loads(raw.split('Quoted records:\n', 1)[1])
        self.assertEqual(data['decisions.md'], history[-50:])
        self.assertEqual(data['stall'], self.stall)
        self.assertEqual(data[ORDER], TEXT)
        self.assertIn('The owner wants proof', data['$CEO_HOME/OWNER.md'])
        self.assertIn('Use no tool', raw)
        self.assertIn('Print exactly one JSON object as the last thing on stdout', raw)

    def test_hang_becomes_one_ask(self):
        self.launch('wait', 'hang', 2)
        result = self.finish()
        self.assertEqual(result['decision'], 'ask')
        self.assertIn('timed out', result['reason'])
        self.assertEqual(self.count.read_text(), '1')

    def test_garbage_becomes_one_ask(self):
        self.launch('cut', 'garbage')
        self.assertEqual(self.finish()['decision'], 'ask')
        self.assertEqual(self.count.read_text(), '1')

    def test_unparseable_file_becomes_one_ask(self):
        self.launch('cut', 'invalid-json')
        result = self.finish()
        self.assertEqual(result['decision'], 'ask')
        self.assertIn('CEO answer refused', result['reason'])
        self.assertEqual(self.count.read_text(), '1')

    def assert_api_error_retries_next_tick(self, mode, attempts):
        self.launch('round', mode)
        self.release.touch()
        self.wait_for(lambda: not any(ceo.held(self.folder / name) for name in ('launch', 'lock')),
                      'CEO deferred its api error')
        self.assertEqual(self.count.read_text(), str(attempts))
        for path in (self.folder / 'applied.json', self.repo / 'decisions.md',
                     self.repo / '.ceo/waiting/001-stopped.json'):
            self.assertFalse(path.exists(), f'api error left a decision at {path}')
        self.configure('answer')
        self.idle_tick()
        self.assertEqual(self.finish()['decision'], 'round')
        self.assertEqual(self.count.read_text(), str(attempts + 1))
        self.assertFalse((self.folder / 'retry.json').exists())
        self.assertTrue((self.repo / 'orders/001-round-2.md').exists())
        self.assertFalse((self.repo / '.ceo/waiting/001-stopped.json').exists())

    def test_api_error_retries_once_then_retries_next_tick(self):
        self.assert_api_error_retries_next_tick('api', 2)

    def test_api_error_on_corrected_answer_retries_next_tick(self):
        self.assert_api_error_retries_next_tick('refused-api', 3)

    def test_api_error_stays_pending_then_a_later_tick_applies_the_answer(self):
        self.launch('cut', 'api')
        config = self.repo / 'ceo.toml'
        isolation = f'\n[isolation]\n{Path(sys.executable).name} = ""\n'
        config.write_text(config.read_text() + isolation)
        model = ceo.settings(self.repo)['ceo']
        # A login success before the failed decision cannot release its retry.
        ceo.write_json(self.repo / '.ceo/login.json', {model: [time.time() - 60, '']})
        self.release.touch()
        self.wait_for(lambda: not ceo.held(self.folder / 'launch') and not ceo.held(self.folder / 'lock'),
                      'CEO left its API failure pending')
        self.assertIn('api error after one retry', ceo.read_json(self.folder / 'retry.json')['reason'])
        self.assertEqual(self.count.read_text(), '2')
        self.assertFalse((self.folder / 'applied.json').exists())
        self.assertFalse((self.repo / 'decisions.md').exists())
        self.assertFalse((self.repo / '.ceo/waiting/001-stopped.json').exists())
        self.commit_order('004-independent.md', order_text('true'))
        self.tick()  # the decision backs off; unrelated work can still start
        self.assertEqual(self.count.read_text(), '2')
        self.wait_for(self.run_dir('004-independent').exists, 'unrelated order started')
        self.assertNotIn('LOGIN FAILED', (self.repo / 'STATUS.md').read_text())
        self.configure('answer')
        config.write_text(config.read_text() + isolation)
        model = ceo.settings(self.repo)['ceo']
        ceo.write_json(self.repo / '.ceo/login.json', {model: [time.time(), '']})
        self.tick()
        self.assertEqual(self.finish()['decision'], 'cut')
        self.assertEqual(self.count.read_text(), '3')
        self.assertFalse((self.folder / 'retry.json').exists())

    def test_api_retry_can_answer(self):
        self.launch('cut', 'retry')
        self.assertEqual(self.finish()['decision'], 'cut')
        self.assertEqual(self.count.read_text(), '2')

    def test_three_passes_and_restart_keep_one_decision(self):
        self.launch('round')
        for _ in range(3):
            self.idle_tick()
        self.assertEqual(self.count.read_text(), '1')
        self.finish()
        for _ in range(3):
            self.idle_tick()
        self.assertEqual(self.count.read_text(), '1')
        self.assertEqual(len(decisions.entries((self.repo / 'decisions.md').read_text())), 1)
        (self.folder / 'applied.json').unlink()
        self.idle_tick()
        self.wait_for(lambda: (self.folder / 'applied.json').exists(), 'journal replay')
        self.assertEqual(self.count.read_text(), '1')
        self.assertEqual(len(decisions.entries((self.repo / 'decisions.md').read_text())), 1)


if __name__ == '__main__':
    unittest.main()
