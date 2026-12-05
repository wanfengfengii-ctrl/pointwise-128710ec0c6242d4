from tests.support import HttpCase


class TestPersistence(HttpCase):
    def test_initialization_preserves_user_edits_and_originals(self):
        original = self.ready_to_play()
        take = self.tick(1, {'A': 70, 'B': 1})
        revision = self.line(gain=-2)
        amended = self.preview(revision['revision'], {'A': 40, 'B': 1})
        self.assertEqual(amended['seats'][1], {'seat': 'B', 'total': -79, 'output': -79})
        amended_issue = self.issue('amended', amended['preview'])

        self.reopen()
        self.reopen()
        self.post('/runs', {'run': 'run', 'name': 'Reset', 'seats': ['Reset']}, 409)
        self.assertEqual(self.issue('S', original['preview']['preview']), original)
        self.assertEqual(self.issue('amended', amended['preview']), amended_issue)
        restored = self.preview(revision['revision'], {'B': 1, 'A': 40})
        self.assertEqual(restored['contributions'], amended['contributions'])
        self.assertEqual(restored['seats'], amended['seats'])
        self.assertEqual(self.tick(1, {'B': 1, 'A': 70}), take)
        second = self.tick(2, {'A': 15, 'B': 0})
        self.assertEqual(second['score'], 'S')
        self.assertEqual(second['seats'][1]['output'], 30)
        review = self.finish()

        self.reopen()
        self.assertEqual(self.get('/reviews/R'), review)
        self.assertEqual(self.finish(), review)
        self.tick(3, {'A': 0, 'B': 0}, status=409)
        self.assertEqual(self.tick(2, {'A': 15, 'B': 0}), second)
        later = self.line('parallel', 'A', 'B', 1)
        self.assertEqual(later['revision'], revision['revision'] + 1)
        self.assertEqual([(line['line'], line['gain']) for line in later['lines']], [
            ('L', -2), ('parallel', 1),
        ])
        self.assertEqual(self.get('/reviews/R'), review)
