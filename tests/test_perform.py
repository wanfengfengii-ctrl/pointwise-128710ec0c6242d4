from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.support import HttpCase


class TestPerform(HttpCase):
    def test_fixed_score(self):
        signed = self.ready_to_play()
        self.line(gain=1)
        take = self.tick(1, {'A': 20, 'B': 1})
        self.assertEqual(take['score'], signed['score']['score'])
        self.assertEqual(take['seats'][1], {'seat': 'B', 'total': 41, 'output': 41})

    def test_open_conflict_and_later_issue(self):
        self.ready_to_play()
        self.tick(1, {'A': 0, 'B': 0})
        revision = self.line(gain=1)
        preview = self.preview(revision['revision'], {'A': 20, 'B': 1})
        current = self.issue('S2', preview['preview'])
        self.assertEqual(current['preview']['seats'][1]['output'], 21)
        self.open_run('S2', status=409)
        take = self.tick(2, {'A': 20, 'B': 1})
        self.assertEqual(take['score'], 'S')
        self.assertEqual(take['seats'][1]['output'], 41)

    def test_foreign_score_cannot_open_run(self):
        self.ready_to_play()
        self.create_run('other')
        self.open_run(run='other', status=404)
        self.open_run(run='absent', status=404)
        revision = self.line(gain=-1, run='other')
        preview = self.preview(revision['revision'], {'A': 0, 'B': 0}, run='other')
        self.issue('S', preview['preview'], run='other')
        self.assertEqual(self.open_run(run='other')['nextTick'], 1)
        self.assertEqual(self.tick(1, {'A': 20, 'B': 1}, run='other')['seats'][1]['output'], -19)

    def test_source_output_in_live_chain(self):
        self.create_run(seats=('A', 'B', 'C'))
        self.line()
        revision = self.line('BC', 'B', 'C', -1)
        preview = self.preview(revision['revision'], dict.fromkeys('ABC', 0))
        self.issue('S', preview['preview'])
        self.open_run()
        take = self.tick(1, {'A': 70, 'B': 1, 'C': 0})
        self.assertEqual(take['seats'], [
            {'seat': 'A', 'total': 70, 'output': 70},
            {'seat': 'B', 'total': 141, 'output': 127},
            {'seat': 'C', 'total': -127, 'output': -127},
        ])

    def test_skip_tick(self):
        self.ready_to_play()
        samples = {'A': 3, 'B': 1}
        self.assertEqual(self.tick(2, samples, status=409), {'error': 'unexpected_tick'})
        self.tick(2**80, samples, status=409)
        self.assertEqual(self.tick(1, samples)['tick'], 1)
        self.assertEqual(self.tick(2, samples)['tick'], 2)
        self.assertEqual([item['tick'] for item in self.finish()['takes']], [1, 2])

    def test_invalid_samples_do_not_occupy_the_take(self):
        self.ready_to_play()
        for samples in ({'A': 1}, {'A': 1, 'B': 2, 'C': 3}, {'A': 1, 'B': False},
                        {'A': 1, 'B': None}, {'A': 1, 'B': 2.0}, None):
            with self.subTest(samples=samples):
                self.tick(1, samples, status=400)
        self.tick(True, {'A': 1, 'B': 2}, status=400)
        sample = 2**80
        take = self.tick(1, {'A': sample, 'B': 0})
        self.assertEqual(take['seats'], [
            {'seat': 'A', 'total': sample, 'output': 127},
            {'seat': 'B', 'total': 254, 'output': 127},
        ])
        self.assertEqual(self.tick(1, {'B': 0, 'A': sample}), take)

    def test_replay_tick(self):
        self.ready_to_play()
        first = self.tick(1, {'A': 4, 'B': 1})
        self.reopen()
        self.assertEqual(self.tick(1, {'B': 1, 'A': 4}), first)
        self.assertEqual(first['seats'][1], {'seat': 'B', 'total': 9, 'output': 9})
        self.assertEqual(self.tick(1, {'A': 1, 'B': 4}, status=409), {'error': 'tick_request_changed'})
        self.tick(1, {'A': 4, 'B': 2}, status=409)
        self.tick(1, {'A': 4, 'B': True}, status=400)
        self.assertEqual(self.tick(2, {'A': 1, 'B': 4})['tick'], 2)
        self.assertEqual(self.tick(1, {'A': 4, 'B': 1}), first)

    def test_concurrent_duplicate_tick_writes_once(self):
        self.ready_to_play()
        barrier = Barrier(2, timeout=5)
        path = self.run_path('run', 'ticks')

        def report(inputs):
            barrier.wait()
            return self.request('POST', path, {'tick': 1, 'inputs': inputs})

        with ThreadPoolExecutor(max_workers=2) as clients:
            first = clients.submit(report, {'A': 5, 'B': 1})
            second = clients.submit(report, {'B': 1, 'A': 5})
            first_status, first_receipt = first.result(timeout=20)
            second_status, second_receipt = second.result(timeout=20)
        self.assertEqual((first_status, second_status), (200, 200))
        self.assertEqual(first_receipt, second_receipt)
        self.assertEqual(first_receipt['seats'][1]['output'], 11)
        self.tick(2, {'A': 0, 'B': 0})
        self.assertEqual(self.finish()['takes'], [{'tick': 1, 'score': 'S'}, {'tick': 2, 'score': 'S'}])
