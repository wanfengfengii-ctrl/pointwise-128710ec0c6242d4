import json
import unittest
from pathlib import Path

from tests.support import HttpCase


SAMPLE = Path(__file__).resolve().parents[1] / 'samples' / 'workday.json'


class TestWorkday(HttpCase):
    def test_workday(self):
        sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
        replies = {}
        for step in sample['steps']:
            with self.subTest(step=step['name']):
                if step.get('reopen'):
                    self.reopen()
                status, reply = self.request(step['method'], step['path'], step.get('body'))
                self.assertEqual(status, step['status'], reply)
                expected = step['expected']
                self.assertEqual({name: reply[name] for name in expected}, expected)
                replies[step['name']] = reply

        # A failed request assertion aborts this check before it emits observations.
        self.assertEqual(set(replies), {step['name'] for step in sample['steps']})
        preview = replies['preview']
        self.assertEqual(replies['issue']['preview'], preview)
        self.assertEqual(replies['open']['score'], replies['issue']['score'])
        self.assertEqual(replies['take1']['seats'], preview['seats'])
        self.assertEqual(replies['replay1'], replies['take1'])
        self.assertEqual(replies['readReview'], replies['close'])

        preview_expected = {'contribution': 140, 'total': 141, 'output': 127}
        preview_actual = {
            'contribution': preview['contributions'][0]['value'],
            'total': preview['seats'][1]['total'], 'output': preview['seats'][1]['output'],
        }
        live = replies['take1']
        live_expected = {'score': 'S', 'tick': 1, 'output': 127}
        live_actual = {'score': live['score'], 'tick': live['tick'], 'output': live['seats'][1]['output']}
        self.assertEqual(preview_actual, preview_expected)
        self.assertEqual(live_actual, live_expected)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'previewMix',
            'input': {'samples': preview['inputs'], 'line': replies['draft']['lines'][0]},
            'expected': preview_expected,
            'actual': preview_actual,
            'downstream_expected': live_expected,
            'downstream_actual': live_actual,
            'code_paths': ['draft/preview.py', 'draft/contributions.py', 'issue/eligibility.py', 'monitor/intake.py'],
            'oracle': 'A sends 70 times 2. Adding B local 1 yields 141, which clips to 127.',
        }, ensure_ascii=False))

        review = replies['close']
        summary_expected = {'seat': 'B', 'peak': 127, 'clippedTicks': 1}
        self.assertEqual(review['seats'][1], summary_expected)
        readback_expected = {'score': 'S', 'takes': [{'tick': 1, 'score': 'S'}, {'tick': 2, 'score': 'S'}]}
        readback = replies['readReview']
        readback_actual = {name: readback[name] for name in readback_expected}
        self.assertEqual(readback_actual, readback_expected)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'closeActual',
            'input': {'takes': [replies[name] for name in ('take1', 'take2')]},
            'expected': summary_expected,
            'actual': review['seats'][1],
            'downstream_expected': readback_expected,
            'downstream_actual': readback_actual,
            'code_paths': ['monitor/takes.py', 'review/coverage.py', 'review/summary.py', 'review/archive.py'],
            'oracle': 'B totals are 141 and 30. Only 141 exceeds 127 and the maximum absolute output is 127.',
        }, ensure_ascii=False))


if __name__ == '__main__':
    unittest.main()
