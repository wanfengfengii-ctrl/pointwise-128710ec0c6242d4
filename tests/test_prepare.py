from tests.support import HttpCase


class TestPrepare(HttpCase):
    def test_preview_mix(self):
        self.create_run()
        revision = self.line()
        preview = self.preview(revision['revision'], {'A': 70, 'B': 1})
        self.assertEqual(preview['inputs'], {'A': 70, 'B': 1})
        self.assertEqual(preview['seats'], [
            {'seat': 'A', 'total': 70, 'output': 70},
            {'seat': 'B', 'total': 141, 'output': 127},
        ])
        self.assertEqual(preview['contributions'], [
            {'line': 'L', 'source': 'A', 'target': 'B', 'value': 140},
        ])
        self.assertEqual(self.issue('S', preview['preview'])['preview'], preview)

    def test_seat_order_and_create_conflict(self):
        self.assertEqual(self.create_run(seats=('B', 'A')), {
            'run': 'run', 'name': 'Read-through', 'seats': ['B', 'A'], 'phase': 'preparing',
        })
        self.post('/runs', {'run': 'run', 'name': 'Replacement', 'seats': ['C']}, 409)
        self.post('/runs', {'run': 'other', 'name': 'Bad seats', 'seats': ['B', 'B']}, 400)
        revision = self.line()
        preview = self.preview(revision['revision'], {'A': 4, 'B': 1})
        self.assertEqual(preview['seats'], [
            {'seat': 'B', 'total': 9, 'output': 9}, {'seat': 'A', 'total': 4, 'output': 4},
        ])
        self.assertEqual(self.issue('S', preview['preview'])['score']['seats'], ['B', 'A'])
        self.assertEqual(self.create_run('other')['seats'], ['A', 'B'])

    def test_line_identity_and_historical_revision(self):
        self.create_run(seats=('A', 'B', 'C'))
        first = self.line()
        samples = {'A': 10, 'B': 1, 'C': 3}
        original = self.preview(first['revision'], samples)
        self.line(target='C', status=400)
        self.line(line='foreign', target='D', status=400)
        for gain in (0, 3, -3, True, 1.0, None):
            with self.subTest(gain=gain):
                self.line(gain=gain, status=400)
        self.preview(first['revision'] + 1, samples, status=404)
        second = self.line(gain=-1)
        self.assertEqual(second['revision'], first['revision'] + 1)
        revised = self.preview(second['revision'], samples)
        self.assertEqual(revised['contributions'], [
            {'line': 'L', 'source': 'A', 'target': 'B', 'value': -10},
        ])
        previous = self.preview(first['revision'], samples)
        self.assertEqual(previous['contributions'], original['contributions'])
        self.assertEqual(previous['seats'], original['seats'])

    def test_fan_in_cancellation(self):
        self.create_run(seats=('C', 'B', 'A'))
        self.line('a', 'A', 'C', 2)
        revision = self.line('b', 'B', 'C', -2)
        preview = self.preview(revision['revision'], {'A': 100, 'B': 99, 'C': 5})
        self.assertEqual(preview['seats'][0], {'seat': 'C', 'total': 7, 'output': 7})
        self.assertEqual([(item['line'], item['value']) for item in preview['contributions']], [
            ('a', 200), ('b', -198),
        ])

    def test_source_output_and_parallel_lines(self):
        self.create_run(seats=('C', 'A', 'B', 'D'))
        self.line('bc', 'B', 'C', -1)
        self.line('ab2', 'A', 'B', 1)
        revision = self.line('ab1', 'A', 'B', 1)
        preview = self.preview(revision['revision'], {'A': 70, 'B': 1, 'C': 0, 'D': -9})
        self.assertEqual(preview['seats'], [
            {'seat': 'C', 'total': -127, 'output': -127},
            {'seat': 'A', 'total': 70, 'output': 70},
            {'seat': 'B', 'total': 141, 'output': 127},
            {'seat': 'D', 'total': -9, 'output': -9},
        ])
        self.assertEqual([(item['line'], item['value']) for item in preview['contributions']], [
            ('ab1', 70), ('ab2', 70), ('bc', -127),
        ])

    def test_preview_requires_exact_integer_samples(self):
        self.create_run()
        revision = self.line()['revision']
        for samples in ({'A': 1}, {'A': 1, 'B': 2, 'C': 3}, {'A': True, 'B': 2},
                        {'A': None, 'B': 2}, {'A': 1.0, 'B': 2}, {'A': '1', 'B': 2}, [1, 2]):
            with self.subTest(samples=samples):
                self.preview(revision, samples, status=400)
        self.issue('S', 1, status=404)
        self.assertEqual(self.preview(revision, {'A': 1, 'B': 2})['preview'], 1)

    def test_reject_cycle(self):
        self.create_run()
        acyclic = self.line()
        original = self.preview(acyclic['revision'], {'A': 5, 'B': 0})
        signed = self.issue('S', original['preview'])
        cyclic = self.line('back', 'B', 'A', 1)
        error = self.preview(cyclic['revision'], {'A': 5, 'B': 0}, status=409)
        self.assertEqual(error, {'error': 'feedback_cycle'})
        self.issue('unsaved', original['preview'] + 1, status=404)
        self.assertEqual(self.issue('S', original['preview']), signed)
        repeated = self.preview(acyclic['revision'], {'B': 0, 'A': 5})
        self.assertEqual(repeated['preview'], original['preview'] + 1)
        self.assertEqual(repeated['seats'], original['seats'])

    def test_reject_cycle_in_disconnected_component_and_self_loop(self):
        self.create_run(seats=('A', 'B', 'C', 'D'))
        self.line('cd', 'C', 'D', 1)
        self.line('ab', 'A', 'B', 1)
        revision = self.line('ba', 'B', 'A', 1)
        self.preview(revision['revision'], dict.fromkeys('ABCD', 0), status=409)
        self.issue('S', 1, status=404)
        self.create_run('self', ('A',))
        revision = self.line('loop', 'A', 'A', 1, run='self')
        self.preview(revision['revision'], {'A': 1}, run='self', status=409)
        self.issue('S', 1, run='self', status=404)

    def test_stale_preview(self):
        self.create_run()
        first = self.line()
        original = self.preview(first['revision'], {'A': 20, 'B': 1})
        signed = self.issue('S', original['preview'])
        current = self.line(gain=1)
        self.assertEqual(self.issue('S2', original['preview'], status=409), {'error': 'preview_is_stale'})
        self.open_run('S2', status=404)
        self.assertEqual(self.issue('S', original['preview']), signed)
        self.assertEqual(signed['score']['lines'][0]['gain'], 2)
        self.assertEqual(signed['preview'], original)
        new_preview = self.preview(current['revision'], {'A': 20, 'B': 1})
        self.issue('S', new_preview['preview'], status=409)
        self.assertEqual(self.issue('S2', new_preview['preview'])['score']['lines'][0]['gain'], 1)
        self.assertEqual(self.issue('S', original['preview']), signed)

    def test_run_scoped_draft_and_preview_lookups(self):
        self.create_run()
        self.create_run('other')
        revision = self.line()
        preview = self.preview(revision['revision'], {'A': 1, 'B': 0})
        self.preview(revision['revision'], {'A': 1, 'B': 0}, run='other', status=404)
        self.issue('S', preview['preview'], run='other', status=404)
        self.line(run='absent', status=404)
        self.preview(revision['revision'], {'A': 1, 'B': 0}, run='absent', status=404)
        self.issue('S', preview['preview'], run='absent', status=404)
