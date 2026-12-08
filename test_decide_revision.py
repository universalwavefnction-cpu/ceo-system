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
        original = 'orders/001-original.md'
        self.commit_order('001-original.md', order_text('test -f built'))
        self.commit_order('002-revised.md', '# Revised\n\nORDER: 002\nROUND: 1\n'
                          f'Revises: {original}\n' + order_text('test -f built').split('\n', 1)[1])
        self.path = 'orders/002-round-3.md'
        self.commit_order('002-round-3.md', '# Last round\n\nORDER: 002\nROUND: 3\n'
                          'REPLACES: orders/002-revised.md\n' + order_text('test -f built').split('\n', 1)[1])
        self.stall = dict(slug='002-round-3', since='initial', last_progress=1,
                          state='failed', last_log='The proof needs repair.')
        self.raw = json.dumps(dict(decision='revise', reason='Repair the proof with the same outcome.',
                                   order=order_text('test -f built', title='Repaired proof')))

    def apply(self, raw=None):
        with patch.dict(os.environ, self.env):
            return decisions.apply(self.repo, self.stall, raw or self.raw, timeout=10)

    def reply(self):
        decisions.decision_answer(self.repo, self.stall['slug'], dict(
            pick='answer', comment='Proceed with the further revision and the same outcome.'))

    def test_answered_refusal_files_revision_and_replays_once(self):
        refused = self.apply()
        self.assertEqual(refused['decision'], 'ask')
        self.assertIn('a second revised order needs the owner', refused['reason'])
        self.stall['since'] = 'asked'  # the CEO asks the owner itself: an answer to the kernel's question is not his
        asked = self.apply(json.dumps(dict(decision='ask', reason='It needs a second revision.',
                                           question='May 002 be revised again?', pick='Revise it once more.',
                                           why_yours='The signed intent allows one revision only.')))
        self.reply()
        words = decisions.records(self.repo, self.stall)['owner.json']['words']
        self.assertEqual(words[-1]['decision'], asked['id'])
        self.stall['since'] = 'answered'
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

    def test_earlier_answer_does_not_release_a_later_ask_with_the_same_question(self):
        first = self.apply()
        self.reply()
        self.stall['since'] = 'another-ask'
        asked = self.apply(json.dumps(dict(decision='ask', reason='The revised proposal needs approval.',
                                          question=first['question'], pick='Approve it.',
                                          why_yours='The signed intent allows one revision only.')))
        self.assertNotEqual(first['id'], asked['id'])
        self.stall['since'] = 'unanswered'
        result = self.apply()
        self.assertEqual(result['decision'], 'ask', result)
        self.assertIn('a second revised order needs the owner', result['reason'])
        self.assertFalse((self.repo / self.path).with_suffix('.cut').exists())
        self.assertFalse((self.repo / 'orders/003-repaired-proof.md').exists())

    def test_answer_on_another_order_does_not_release_this_revision(self):
        self.apply()
        other = {**self.stall, 'slug': '001-original', 'since': 'other-ask'}
        with patch.dict(os.environ, self.env):
            decisions.apply(self.repo, other, json.dumps(dict(decision='ask', reason='Need a decision.',
                                                             question='May this proceed?', pick='Proceed.',
                                                             why_yours='The signed intent is silent on it.')), timeout=10)
        decisions.decision_answer(self.repo, other['slug'], dict(pick='answer', comment='Proceed.'))
        self.stall['since'] = 'after-other-answer'
        result = self.apply()
        self.assertEqual(result['decision'], 'ask', result)
        self.assertIn('a second revised order needs the owner', result['reason'])
        self.assertFalse((self.repo / self.path).with_suffix('.cut').exists())
