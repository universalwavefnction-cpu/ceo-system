"""An owner answer releases its revision ask, without releasing a later unanswered ask."""
import json
import os
import unittest
from unittest.mock import patch

import ceo_decisions as decisions
from test_ceo import order_text
from test_decide_records import AT, STALL, TEXT, answer, files
from test_tick import TickCase


class RevisionPlans(unittest.TestCase):
    def test_revision_renumbers_afters_in_other_plans_not_their_prose_or_broken_plans(self):
        other, odd = '# B\n- orders/004-b.md after 001, 002 — after 001\n', '- orders/005-c.md after 001\n'
        _, writes = decisions.transform(answer('revise'), {**files(), 'plans/b.md': other, 'plans/odd.md': odd}, STALL, 3, AT)
        self.assertEqual(writes['plans/b.md'], other.replace('after 001,', 'after 010,'))
        self.assertNotIn('plans/odd.md', writes)


class UnbuiltRound(unittest.TestCase):
    """A round its worker refused as written wrong before building is not spent: its correction keeps the ROUND."""
    WRONG = 'its order is written wrong: its worker says its done-when cannot pass: the list omits a file'

    def correction(self, cap, **records):
        return decisions.transform(answer('round'), {**files(), 'orders/001-round-2.md': TEXT.replace('ROUND: 1', 'ROUND: 2')},
                                   {**STALL, 'slug': '001-round-2'}, cap, AT, records)

    def test_a_refusal_before_building_keeps_its_round_and_files_beside_the_refused_order(self):
        refused = {'result.json': dict(state='failed', reason=self.WRONG, head='a' * 40), 'lock.json': dict(base='a' * 40)}
        entry, writes = self.correction(2, **refused)
        self.assertEqual(entry['decision'], 'round')
        name = 'orders/001-round-2-try-2.md'
        self.assertIn('ROUND: 2\nREPLACES: orders/001-round-2.md', writes[name])
        self.assertEqual(self.correction(1, **refused)[0]['decision'], 'ask')

    def test_a_correction_that_names_the_next_round_still_takes_the_refused_one(self):
        refused = {'result.json': dict(state='failed', reason=self.WRONG, head='a' * 40), 'lock.json': dict(base='a' * 40)}
        drafted = json.loads(answer('round'))
        drafted['order'] = drafted['order'].replace('\n## Goal', 'ROUND: 3\n\n## Goal', 1)  # the next round, not the refused one
        drafted = json.dumps(drafted)
        entry, writes = decisions.transform(drafted, {**files(), 'orders/001-round-2.md': TEXT.replace('ROUND: 1', 'ROUND: 2')},
                                            {**STALL, 'slug': '001-round-2'}, 2, AT, refused)
        self.assertEqual(entry['decision'], 'round', entry)
        self.assertIn('ROUND: 2\nREPLACES: orders/001-round-2.md', writes['orders/001-round-2-try-2.md'])

    def test_a_run_that_built_something_or_failed_otherwise_spends_its_round(self):
        built = {'result.json': dict(state='failed', reason=self.WRONG, head='b' * 40), 'lock.json': dict(base='a' * 40)}
        ordinary = {'result.json': dict(state='failed', reason='its test does not pass.', head='a' * 40),
                    'lock.json': dict(base='a' * 40)}
        kept = {'result.json': dict(state='failed', reason=self.WRONG, head='a' * 40, resumed_from='order/001-round-2-cut-1'),
                'lock.json': dict(base='a' * 40, resumed_from='order/001-round-2-cut-1')}  # the repair an earlier worker kept
        for records in (built, ordinary, kept, {}):
            entry, writes = self.correction(2, **records)
            self.assertEqual(entry['decision'], 'ask', records)
            self.assertIn('round_cap', entry['reason'])
            self.assertIn('ROUND: 3\nREPLACES: orders/001-round-2.md', self.correction(3, **records)[1]['orders/001-round-3.md'])


class RevisionAnswer(TickCase):
    def setUp(self):
        super().setUp()
        body = order_text('test -f built').split('\n', 1)[1]
        self.commit_order('001-original.md', order_text('test -f built'))
        self.commit_order('002-revised.md', '# Revised\n\nORDER: 002\nROUND: 1\n'
                          'Revises: orders/001-original.md\n' + body)
        self.path = 'orders/002-round-3.md'
        self.commit_order('002-round-3.md', '# Last round\n\nORDER: 002\nROUND: 3\n'
                          'REPLACES: orders/002-revised.md\n' + body)
        self.stall = dict(slug='002-round-3', since='initial', last_progress=1,
                          state='failed', last_log='The proof needs repair.')
        self.raw = json.dumps(dict(decision='revise', reason='Repair the proof with the same outcome.',
                                   order=order_text('test -f built', title='Repaired proof')))

    def apply(self, raw=None, stall=None):
        with patch.dict(os.environ, self.env):
            return decisions.apply(self.repo, stall or self.stall, raw or self.raw, timeout=10)

    def reply(self, slug=None):
        decisions.decision_answer(self.repo, slug or self.stall['slug'], dict(
            pick='answer', comment='Proceed with the further revision and the same outcome.'))

    def test_second_and_third_revisions_proceed_without_owner_and_replay_once(self):
        result = self.apply()
        self.assertEqual(result['decision'], 'revise', result)
        target = 'orders/003-repaired-proof.md'
        text = self.git('show', f'main:{target}')
        self.assertEqual(decisions.header(text, 'Revises'), self.path)
        self.assertEqual(decisions.header(text, 'ORDER'), '003')
        self.assertEqual(decisions.header(text, 'ROUND'), '1')
        self.assertTrue((self.repo / target).is_file())
        self.assertTrue((self.repo / self.path).with_suffix('.cut').is_file())
        self.assertFalse((self.repo / '.ceo/waiting/002-round-3.json').exists())
        head = self.git('rev-parse', 'main')
        self.assertEqual(self.apply(), result)
        self.assertEqual(self.git('rev-parse', 'main'), head)
        third_stall = {**self.stall, 'slug': '003-repaired-proof', 'since': 'third'}
        third = self.apply(json.dumps(dict(decision='revise', reason='Third revision.',
                                           order=order_text('test -f built', title='Third proof'))), third_stall)
        self.assertEqual(third['decision'], 'revise', third)
        self.assertTrue((self.repo / 'orders/004-third-proof.md').is_file())

    def test_fourth_revision_is_refused_even_with_owner_answer_and_cut_is_accepted(self):
        body = order_text('test -f built').split('\n', 1)[1]
        self.commit_order('003-rev2.md', '# Rev 2\n\nORDER: 003\nROUND: 1\nRevises: orders/002-round-3.md\n' + body)
        self.commit_order('004-rev3.md', '# Rev 3\n\nORDER: 004\nROUND: 1\nRevises: orders/003-rev2.md\n' + body)
        self.commit_order('004-round-2.md', '# Rev 3 r2\n\nORDER: 004\nROUND: 2\nREPLACES: orders/004-rev3.md\n' + body)
        stall4 = {**self.stall, 'slug': '004-round-2', 'since': 'fourth'}
        refused = self.apply(stall=stall4)
        self.assertEqual(refused['decision'], 'ask', refused)
        self.assertTrue(refused['reason'].startswith(decisions.REFUSED), refused)
        self.assertNotIn('owner', refused['reason'].lower())
        self.assertIn('cut', refused['reason'].lower())
        self.assertFalse((self.repo / 'orders/004-round-2.cut').exists())
        self.assertFalse((self.repo / 'orders/005-repaired-proof.md').exists())
        asked = self.apply(json.dumps(dict(decision='ask', reason='A login blocks this.', question='Please sign in?',
                                           pick='Retry after sign-in.', why_yours='Only the owner holds the login.',
                                           kind='blocker', act='Sign in to the build host')),
                           {**stall4, 'since': 'asked'})
        self.assertEqual(asked['decision'], 'ask', asked)
        self.reply('004-round-2')
        still_refused = self.apply(stall={**stall4, 'since': 'after-answer'})
        self.assertEqual(still_refused['decision'], 'ask', still_refused)
        self.assertTrue(still_refused['reason'].startswith(decisions.REFUSED), still_refused)
        self.assertFalse((self.repo / 'orders/005-repaired-proof.md').exists())
        cut = self.apply(json.dumps(dict(decision='cut', reason='Cap of 3 revisions reached.')),
                         {**stall4, 'since': 'cut-it'})
        self.assertEqual(cut['decision'], 'cut', cut)
        self.assertTrue((self.repo / 'orders/004-round-2.cut').is_file())
