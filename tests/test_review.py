from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.support import HttpCase


class TestReview(HttpCase):
    def test_actual_summary(self):
        self.ready_to_play()
        first = self.tick(1, {'A': 70, 'B': 1})
        second = self.tick(2, {'A': 15, 'B': 0})
        self.assertEqual((first['seats'][1]['total'], second['seats'][1]['output']), (141, 30))
        original = self.finish()
        self.assertEqual(original, {
            'close': 'R', 'run': 'run', 'score': 'S', 'firstTick': 1, 'lastTick': 2,
            'takes': [{'tick': 1, 'score': 'S'}, {'tick': 2, 'score': 'S'}],
            'seats': [
                {'seat': 'A', 'peak': 70, 'clippedTicks': 0},
                {'seat': 'B', 'peak': 127, 'clippedTicks': 1},
            ],
        })
        self.reopen()
        self.assertEqual(self.get('/reviews/R'), original)

    def test_clamp_boundary_and_last_take(self):
        self.ready_to_play(gain=1)
        first = self.tick(1, {'A': 126, 'B': 1})
        second = self.tick(2, {'A': -126, 'B': -1})
        third = self.tick(3, {'A': 125, 'B': 3})
        self.assertEqual([take['seats'][1]['total'] for take in (first, second, third)], [127, -127, 128])
        review = self.finish()
        self.assertEqual(review['seats'][1], {'seat': 'B', 'peak': 127, 'clippedTicks': 1})
        self.assertEqual(review['lastTick'], 3)
        self.assertEqual([take['tick'] for take in review['takes']], [1, 2, 3])

    def test_last_take_sets_peak_after_reopening(self):
        self.ready_to_play()
        self.tick(1, {'A': 15, 'B': 0})
        self.tick(2, {'A': 70, 'B': 1})
        original = self.finish()
        self.reopen()
        self.assertEqual(self.get('/reviews/R'), original)
        self.assertEqual(original['seats'][1], {'seat': 'B', 'peak': 127, 'clippedTicks': 1})
        self.assertEqual(original['takes'], [{'tick': 1, 'score': 'S'}, {'tick': 2, 'score': 'S'}])

    def test_close_requires_takes_and_preserves_progress(self):
        self.finish(run='missing', status=404)
        self.ready_to_play()
        self.assertEqual(self.finish(status=409), {'error': 'run_has_no_takes'})
        self.get('/reviews/R', status=404)
        self.tick(1, {'A': 4, 'B': 1})
        self.assertEqual(self.finish()['firstTick'], 1)

    def test_closed_run(self):
        self.ready_to_play()
        first = self.tick(1, {'A': 15, 'B': 0})
        original = self.finish()
        self.reopen()
        self.tick(2, {'A': 70, 'B': 1}, status=409)
        self.assertEqual(self.tick(1, {'B': 0, 'A': 15}), first)
        self.tick(1, {'A': 15, 'B': 1}, status=409)
        self.assertEqual(self.finish(), original)
        self.finish('other', status=409)
        self.get('/reviews/other', status=404)
        self.open_run(status=409)
        self.assertEqual(self.get('/reviews/R'), original)

    def test_global_close_key_and_run_isolation(self):
        self.ready_to_play()
        self.ready_to_play('other')
        self.tick(1, {'A': 15, 'B': 0})
        self.tick(1, {'A': 70, 'B': 1}, run='other')
        first = self.finish()
        self.assertEqual(first['seats'][1], {'seat': 'B', 'peak': 30, 'clippedTicks': 0})
        self.assertEqual(self.finish(run='other', status=409), {'error': 'close_id_already_used'})
        self.assertEqual(self.get('/reviews/R'), first)
        self.tick(2, {'A': 1, 'B': 0}, run='other')
        second = self.finish('Other-R', run='other')
        self.assertEqual(second['run'], 'other')
        self.assertEqual(second['lastTick'], 2)
        self.assertEqual(second['seats'][1], {'seat': 'B', 'peak': 127, 'clippedTicks': 1})

    def test_close_and_new_tick_serialize(self):
        self.ready_to_play()
        self.tick(1, {'A': 15, 'B': 0})
        barrier = Barrier(2, timeout=5)
        tick_path = self.run_path('run', 'ticks')
        close_path = self.run_path('run', 'close')
        later_inputs = {'A': 70, 'B': 1}

        def report(path, body):
            barrier.wait()
            return self.request('POST', path, body)

        with ThreadPoolExecutor(max_workers=2) as clients:
            tick_task = clients.submit(report, tick_path, {'tick': 2, 'inputs': later_inputs})
            close_task = clients.submit(report, close_path, {'close': 'R'})
            tick_status, tick_result = tick_task.result(timeout=20)
            close_status, review = close_task.result(timeout=20)

        self.assertEqual(close_status, 201)
        self.assertIn(tick_status, (200, 409))
        if tick_status == 200:
            self.assertEqual(review['takes'], [{'tick': 1, 'score': 'S'}, {'tick': 2, 'score': 'S'}])
            self.assertEqual(review['seats'][1], {'seat': 'B', 'peak': 127, 'clippedTicks': 1})
            self.assertEqual(self.tick(2, later_inputs), tick_result)
        else:
            self.assertEqual(tick_result, {'error': 'run_not_rehearsing'})
            self.assertEqual(review['takes'], [{'tick': 1, 'score': 'S'}])
            self.assertEqual(review['seats'][1], {'seat': 'B', 'peak': 30, 'clippedTicks': 0})
            self.tick(2, later_inputs, status=409)
        self.assertEqual(review['lastTick'], len(review['takes']))
        self.assertEqual(self.get('/reviews/R'), review)
