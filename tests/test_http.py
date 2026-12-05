from urllib.parse import quote

from tests.support import HttpCase


class TestHttp(HttpCase):
    def test_invalid_json_and_creation_arguments(self):
        for raw in (b'{broken', b'[]', b'{"run":"x","run":"y"}', b'{"value":NaN}', b'{"run":"\xff"}'):
            with self.subTest(raw=raw):
                status, result = self.raw_request('POST', '/runs', raw)
                self.assertEqual(status, 400)
                self.assertIn(result['error'], ('invalid_json', 'expected_json_object'))
        self.post('/runs', {}, 400)
        self.post('/runs', {'run': 'x', 'name': 'Test', 'seats': []}, 400)
        self.post('/runs', {'run': 'x', 'name': ' ', 'seats': ['A']}, 400)
        self.assertEqual(self.create_run('x')['phase'], 'preparing')

    def test_unknown_route_and_review(self):
        self.assertEqual(self.get('/missing', status=404), {'error': 'route_not_found'})
        self.assertEqual(self.get('/reviews/absent', status=404), {'error': 'review_not_found'})
        self.post('/runs/run/absent', {}, 404)

    def test_encoded_path_identifiers_and_unicode_seats(self):
        run = '东厅/甲组'
        close = '初演/原件'
        self.create_run(run, ('乙', '甲'), name='晚间剧目')
        revision = self.line('返听', '甲', '乙', -1, run=run)
        preview = self.preview(revision['revision'], {'甲': 8, '乙': 1}, run=run)
        self.issue('S', preview['preview'], run=run)
        self.open_run(run=run)
        take = self.tick(1, {'甲': 8, '乙': 1}, run=run)
        self.assertEqual(take['seats'][0], {'seat': '乙', 'total': -7, 'output': -7})
        review = self.finish(close, run=run)
        self.assertEqual(self.get(f'/reviews/{quote(close, safe="")}'), review)
