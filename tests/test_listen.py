import json
import threading
from contextlib import closing
from http.client import HTTPConnection

from monitor.listen_box import make_server as make_box
from session.server import make_server as make_console
from tests.support import HttpCase


class ListenCase(HttpCase):
    def setUp(self):
        super().setUp()
        self.start_box(4)

    def start_box(self, slots):
        if getattr(self, 'box', None) is not None:
            self.box.shutdown()
            self.box_thread.join(timeout=5)
            self.box.server_close()
        self.box = make_box(port=0, slots=slots)
        self.box_port = self.box.server_port
        self.box_thread = threading.Thread(
            target=self.box.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        self.box_thread.start()

    def tearDown(self):
        if getattr(self, 'box', None) is not None:
            self.box.shutdown()
            self.box_thread.join(timeout=5)
            self.box.server_close()
            self.box = None
        super().tearDown()

    def port_request(self, port, method, path, body=None):
        with closing(HTTPConnection('127.0.0.1', port, timeout=15)) as connection:
            data = None if body is None else json.dumps(body).encode('utf-8')
            headers = {'Content-Type': 'application/json'} if data is not None else {}
            connection.request(method, path, body=data, headers=headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())

    def box_call(self, method, path, body=None):
        return self.port_request(self.box_port, method, path, body)

    def load(self, pack, status=200):
        received, reply = self.box_call('POST', '/load', pack)
        self.assertEqual(received, status, reply)
        return reply

    def listen(self, mode, pack='P', run='study', status=200):
        received, reply = self.box_call(
            'POST', '/listen', {'run': run, 'pack': pack, 'mode': mode})
        self.assertEqual(received, status, reply)
        return reply

    def seed(self, run='study', lines=(('A', 'B', 2), ('A', 'C', 2), ('A', 'D', 2),
                                      ('E', 'D', 1)), values=None,
             seats=('A', 'B', 'C', 'D', 'E'), score='S'):
        self.create_run(run, seats)
        revision = None
        for index, (source, target, gain) in enumerate(lines):
            revision = self.line(f'L{index}', source, target, gain, run=run)
        self.values = dict(values or dict(A=20, B=1, C=2, D=127, E=0))
        preview = self.preview(revision['revision'], self.values, run=run)
        self.issue(score, preview['preview'], run=run)
        self.open_run(score, run=run)
        return self.tick(1, self.values, run=run), preview

    def pack(self, body, status=201, run='study'):
        return self.post(f'/runs/{run}/listen-packs', body, status)

    def default_issue(self):
        return {'pack': 'P', 'tick': 1, 'seats': ['B', 'C', 'D'], 'mute': 'A'}


def seat_outputs(take):
    return {item['seat']: item['output'] for item in take['seats']}


class TestListenPackIssue(ListenCase):
    def test_original_and_muted_tracks_in_four_slots(self):
        take, preview = self.seed()
        self.assertEqual(seat_outputs(take),
                         {'A': 20, 'B': 41, 'C': 42, 'D': 127, 'E': 0})
        self.assertEqual(preview['seats'][3], {'seat': 'D', 'total': 167, 'output': 127})
        pack = self.pack(self.default_issue())
        self.assertEqual((pack['run'], pack['pack'], pack['tick'], pack['score']),
                         ('study', 'P', 1, 'S'))
        self.assertEqual(len(pack['bundle']['slots']), 4)
        self.load(pack)
        self.assertEqual(self.listen('original')['outputs'], {'B': 41, 'C': 42, 'D': 127})
        self.assertEqual(self.listen('mute')['outputs'], {'B': 1, 'C': 2, 'D': 127})

    def test_mute_propagates_to_downstream_listen_seat(self):
        self.create_run('chain', ('A', 'B', 'C'))
        self.line('AB', 'A', 'B', 2, run='chain')
        revision = self.line('BC', 'B', 'C', -1, run='chain')
        values = dict(A=30, B=5, C=0)
        preview = self.preview(revision['revision'], values, run='chain')
        self.issue('S', preview['preview'], run='chain')
        self.open_run(run='chain')
        take = self.tick(1, values, run='chain')
        self.assertEqual(seat_outputs(take), {'A': 30, 'B': 65, 'C': -65})
        pack = self.pack({'pack': 'C', 'tick': 1, 'seats': ['C'], 'mute': 'A'}, run='chain')
        # Both tracks recompute from dry A and dry B, one slot each.
        self.assertEqual(len(pack['bundle']['slots']), 2)
        self.load(pack)
        self.assertEqual(self.listen('original', 'C', 'chain')['outputs'], {'C': -65})
        self.assertEqual(self.listen('mute', 'C', 'chain')['outputs'], {'C': -5})

    def test_directly_listened_seats_use_dry_samples(self):
        self.create_run('pair', ('X', 'Y'))
        revision = self.line('XY', 'X', 'Y', 1, run='pair')
        values = dict(X=7, Y=0)
        preview = self.preview(revision['revision'], values, run='pair')
        self.issue('S', preview['preview'], run='pair')
        self.open_run(run='pair')
        self.tick(1, values, run='pair')
        pack = self.pack({'pack': 'Q', 'tick': 1, 'seats': ['X', 'Y'], 'mute': 'X'}, run='pair')
        # Two dry samples (X, Y) suffice for every track, so no product is needed.
        self.assertEqual(len(pack['bundle']['slots']), 2)
        self.load(pack)
        self.assertEqual(self.listen('original', 'Q', 'pair')['outputs'], {'X': 7, 'Y': 7})
        self.assertEqual(self.listen('mute', 'Q', 'pair')['outputs'], {'X': 0, 'Y': 0})

    def test_equal_tracks_share_one_product_slot(self):
        self.create_run('flat', ('X', 'W'))
        revision = self.line('WX', 'W', 'X', 1, run='flat')
        preview = self.preview(revision['revision'], {'X': 0, 'W': 5}, run='flat')
        self.issue('S', preview['preview'], run='flat')
        self.open_run(run='flat')
        self.tick(1, {'X': 0, 'W': 5}, run='flat')
        # W hears 5 from W regardless of X: original == muted, one shared slot.
        pack = self.pack({'pack': 'S1', 'tick': 1, 'seats': ['W'], 'mute': 'X'}, run='flat')
        self.assertEqual(len(pack['bundle']['slots']), 1)
        self.load(pack)
        for mode in ('original', 'mute'):
            self.assertEqual(self.listen(mode, 'S1', 'flat')['outputs'], {'W': 5})

    def test_issuance_works_before_and_after_close(self):
        take, _ = self.seed()
        before = self.pack(self.default_issue())
        review = self.finish(run='study')
        after = self.pack(dict(self.default_issue(), pack='P2'))
        self.assertNotEqual(before['pack'], after['pack'])
        self.assertEqual(review['seats'][3], {'seat': 'D', 'peak': 127, 'clippedTicks': 1})

    def test_products_used_when_cheaper_than_dry_chain(self):
        # A -> B -> C -> D -> E, all gains 1; E needs the whole chain to
        # recompute, so two product slots beat five dry ones.
        seats = ('A', 'B', 'C', 'D', 'E')
        self.create_run('long', seats)
        revision = None
        for index, (source, target) in enumerate(zip(seats, seats[1:])):
            revision = self.line(f'L{index}', source, target, 1, run='long')
        values = dict(A=10, B=0, C=0, D=0, E=0)
        preview = self.preview(revision['revision'], values, run='long')
        self.issue('S', preview['preview'], run='long')
        self.open_run(run='long')
        self.tick(1, values, run='long')
        pack = self.pack({'pack': 'E', 'tick': 1, 'seats': ['E'], 'mute': 'A'}, run='long')
        self.assertEqual(len(pack['bundle']['slots']), 2)
        self.assertEqual(pack['bundle']['metadata']['dry'], [])
        self.load(pack)
        self.assertEqual(self.listen('original', 'E', 'long')['outputs'], {'E': 10})
        self.assertEqual(self.listen('mute', 'E', 'long')['outputs'], {'E': 0})

    def test_listening_seat_may_be_the_muted_seat(self):
        self.seed()
        pack = self.pack({'pack': 'M', 'tick': 1, 'seats': ['A'], 'mute': 'A'})
        self.load(pack)
        self.assertEqual(self.listen('original', 'M')['outputs'], {'A': 20})
        self.assertEqual(self.listen('mute', 'M')['outputs'], {'A': 0})

    def test_reissue_uses_issuance_capacity(self):
        self.seed()
        original = self.pack(self.default_issue())
        small = make_console(self.database, port=0, listen_slots=1)
        worker = threading.Thread(target=small.serve_forever,
                                  kwargs={'poll_interval': 0.02}, daemon=True)
        worker.start()
        try:
            status, reply = self.port_request(
                small.server_port, 'POST', '/runs/study/listen-packs', self.default_issue())
            self.assertEqual((status, reply), (201, original))
        finally:
            small.shutdown()
            worker.join(timeout=5)
            small.server_close()

    def test_retry_rejected_number_after_capacity_grows(self):
        self.seed()
        small = make_console(self.database, port=0, listen_slots=2)
        worker = threading.Thread(target=small.serve_forever,
                                  kwargs={'poll_interval': 0.02}, daemon=True)
        worker.start()
        try:
            body = self.default_issue()
            status, reply = self.port_request(
                small.server_port, 'POST', '/runs/study/listen-packs', body)
            self.assertEqual(status, 409)
        finally:
            small.shutdown()
            worker.join(timeout=5)
            small.server_close()
        # The same pack number was never recorded, so it can be retried.
        self.assertEqual(self.pack(self.default_issue())['pack'], 'P')

    def test_muted_seat_keeps_incoming_contributions(self):
        # X -> M (mute) -> B, gains 1.  Muting M only removes M's local input;
        # X's contribution reaching M still flows to B.
        self.create_run('feed', ('X', 'M', 'B'))
        self.line('XM', 'X', 'M', 1, run='feed')
        revision = self.line('MB', 'M', 'B', 1, run='feed')
        values = dict(X=10, M=3, B=0)
        preview = self.preview(revision['revision'], values, run='feed')
        self.issue('S', preview['preview'], run='feed')
        self.open_run(run='feed')
        take = self.tick(1, values, run='feed')
        self.assertEqual(seat_outputs(take), {'X': 10, 'M': 13, 'B': 13})
        pack = self.pack({'pack': 'F', 'tick': 1, 'seats': ['B'], 'mute': 'M'}, run='feed')
        self.load(pack)
        self.assertEqual(self.listen('original', 'F', 'feed')['outputs'], {'B': 13})
        self.assertEqual(self.listen('mute', 'F', 'feed')['outputs'], {'B': 10})

    def test_recompute_clamps_at_each_stage(self):
        # A -> B gain 2, B -> C gain 1.  B clips at 127 before C sums it.
        self.create_run('clip', ('A', 'B', 'C'))
        self.line('AB', 'A', 'B', 2, run='clip')
        revision = self.line('BC', 'B', 'C', 1, run='clip')
        values = dict(A=70, B=0, C=0)
        preview = self.preview(revision['revision'], values, run='clip')
        self.issue('S', preview['preview'], run='clip')
        self.open_run(run='clip')
        take = self.tick(1, values, run='clip')
        self.assertEqual(seat_outputs(take), {'A': 70, 'B': 127, 'C': 127})
        pack = self.pack({'pack': 'K', 'tick': 1, 'seats': ['C'], 'mute': 'A'}, run='clip')
        self.load(pack)
        self.assertEqual(self.listen('original', 'K', 'clip')['outputs'], {'C': 127})
        self.assertEqual(self.listen('mute', 'K', 'clip')['outputs'], {'C': 0})

    def test_upstream_listen_seat_feeds_downstream_in_both_tracks(self):
        # A -> B -> C, gains 2 and -1.  B is listened and also feeds C.
        self.create_run('relay', ('A', 'B', 'C'))
        self.line('AB', 'A', 'B', 2, run='relay')
        revision = self.line('BC', 'B', 'C', -1, run='relay')
        values = dict(A=15, B=4, C=0)
        preview = self.preview(revision['revision'], values, run='relay')
        self.issue('S', preview['preview'], run='relay')
        self.open_run(run='relay')
        take = self.tick(1, values, run='relay')
        self.assertEqual(seat_outputs(take), {'A': 15, 'B': 34, 'C': -34})
        pack = self.pack({'pack': 'T', 'tick': 1, 'seats': ['B', 'C'], 'mute': 'A'},
                         run='relay')
        self.assertEqual(len(pack['bundle']['slots']), 3)  # dry A, B, C
        self.load(pack)
        self.assertEqual(self.listen('original', 'T', 'relay')['outputs'],
                         {'B': 34, 'C': -34})
        self.assertEqual(self.listen('mute', 'T', 'relay')['outputs'],
                         {'B': 4, 'C': -4})

    def test_zero_valued_dry_sample_still_occupies_a_slot(self):
        # E contributes 0 but is upstream of B, so its dry slot is still needed.
        self.create_run('zero', ('A', 'B', 'E'))
        self.line('AB', 'A', 'B', 2, run='zero')
        revision = self.line('EB', 'E', 'B', 1, run='zero')
        values = dict(A=4, B=1, E=0)
        preview = self.preview(revision['revision'], values, run='zero')
        self.issue('S', preview['preview'], run='zero')
        self.open_run(run='zero')
        take = self.tick(1, values, run='zero')
        self.assertEqual(seat_outputs(take), {'A': 4, 'B': 9, 'E': 0})
        pack = self.pack({'pack': 'Z', 'tick': 1, 'seats': ['B', 'E'], 'mute': 'A'},
                         run='zero')
        self.assertEqual(len(pack['bundle']['slots']), 3)  # A, B, E (zero)
        self.assertEqual(pack['bundle']['slots'], [4, 1, 0])
        self.load(pack)
        self.assertEqual(self.listen('original', 'Z', 'zero')['outputs'],
                         {'B': 9, 'E': 0})
        self.assertEqual(self.listen('mute', 'Z', 'zero')['outputs'],
                         {'B': 1, 'E': 0})

    def test_pack_numbers_are_unique_within_the_run(self):
        self.seed()
        self.seed('second', lines=(('A', 'B', 2),))
        first = self.pack({'pack': 'P', 'tick': 1, 'seats': ['B'], 'mute': 'A'}, run='study')
        second = self.pack({'pack': 'P', 'tick': 1, 'seats': ['B'], 'mute': 'A'},
                           run='second')
        self.assertNotEqual(first['run'], second['run'])
        self.assertEqual(first['pack'], second['pack'])

    def test_reissue_is_stable_across_restart_and_seat_order(self):
        self.seed()
        original = self.pack(self.default_issue())
        self.reopen()
        self.assertEqual(self.pack(self.default_issue()), original)
        self.assertEqual(self.pack({'pack': 'P', 'tick': 1, 'mute': 'A',
                                    'seats': ['D', 'C', 'B']}), original)
        self.assertEqual(self.pack(dict(self.default_issue(), mute='E'), 409),
                         {'error': 'pack_request_changed'})
        self.assertEqual(self.pack(dict(self.default_issue(), tick=2), 409),
                         {'error': 'pack_request_changed'})
        self.assertEqual(self.pack(dict(self.default_issue(), pack='Q')),
                         self.pack(dict(self.default_issue(), pack='Q')))

    def test_unknown_references_are_404(self):
        self.seed()
        self.pack(dict(self.default_issue(), tick=2), 404)
        self.pack(dict(self.default_issue(), mute='Z'), 404)
        self.pack(dict(self.default_issue(), seats=['B', 'Z']), 404)
        self.pack(self.default_issue(), run='absent', status=404)

    def test_invalid_fields_are_400(self):
        self.seed()
        for body in ({'tick': 1, 'seats': ['B'], 'mute': 'A'},
                     dict(self.default_issue(), pack=' '),
                     dict(self.default_issue(), pack=1),
                     dict(self.default_issue(), tick=0),
                     dict(self.default_issue(), tick=True),
                     dict(self.default_issue(), mute=''),
                     dict(self.default_issue(), mute=1),
                     dict(self.default_issue(), seats=[]),
                     dict(self.default_issue(), seats=['B', 'B']),
                     dict(self.default_issue(), seats='B'),
                     dict(self.default_issue(), seats=[1])):
            with self.subTest(body=body):
                self.pack(body, 400)

    def test_console_capacity_rejection_does_not_consume_number(self):
        self.seed()
        small = make_console(self.database, port=0, listen_slots=1)
        worker = threading.Thread(target=small.serve_forever,
                                  kwargs={'poll_interval': 0.02}, daemon=True)
        worker.start()
        try:
            for pack in ('P', 'P2'):
                status, reply = self.port_request(
                    small.server_port, 'POST', '/runs/study/listen-packs',
                    dict(self.default_issue(), pack=pack))
                self.assertEqual((status, reply), (409, {'error': 'listen_pack_capacity_exceeded'}))
        finally:
            small.shutdown()
            worker.join(timeout=5)
            small.server_close()
        # The rejected pack number was never recorded.
        self.assertEqual(self.pack(self.default_issue())['pack'], 'P')

    def test_seat_limit_is_five(self):
        seats = ('A', 'B', 'C', 'D', 'E', 'F')
        self.create_run('wide', seats)
        revision = self.line('AB', 'A', 'B', 2, run='wide')
        values = dict.fromkeys(seats, 0)
        values['A'] = 1
        preview = self.preview(revision['revision'], values, run='wide')
        self.issue('S', preview['preview'], run='wide')
        self.open_run(run='wide')
        self.tick(1, values, run='wide')
        self.pack({'pack': 'W', 'tick': 1, 'seats': ['B'], 'mute': 'A'},
                  status=409, run='wide')
        # Requests to a six-seat run are refused before any number is taken.
        self.pack({'pack': 'W', 'tick': 1, 'seats': ['B'], 'mute': 'A'},
                  status=409, run='wide')


class TestListenBox(ListenCase):
    def setUp(self):
        super().setUp()
        self.seed()
        self.pack_record = self.pack(self.default_issue())
        self.load(self.pack_record)

    def test_load_returns_reference_and_listen_returns_outputs(self):
        receipt = self.load(self.pack_record)
        self.assertEqual(receipt, {'run': 'study', 'pack': 'P', 'tick': 1, 'score': 'S'})
        reply = self.listen('original')
        self.assertEqual(reply, {'run': 'study', 'pack': 'P', 'tick': 1, 'score': 'S',
                                 'mode': 'original', 'outputs': {'B': 41, 'C': 42, 'D': 127}})
        # Repeated selection is allowed and stays stable.
        self.assertEqual(self.listen('original'), reply)
        self.assertEqual(self.listen('mute')['outputs'], {'B': 1, 'C': 2, 'D': 127})

    def test_load_rejects_malformed_records(self):
        for body in ({}, {'run': 'study'}, dict(self.pack_record, tick='1'),
                     {'run': 'study', 'pack': 'P', 'tick': 1, 'score': 'S',
                      'bundle': {'slots': [1, True]}},
                     {'run': 'study', 'pack': 'P', 'tick': 1, 'score': 'S',
                      'bundle': {'slots': [], 'metadata': {}}}):
            with self.subTest(body=body):
                self.load(body, status=400)

    def test_unfulfillable_bundle_is_409_and_keeps_previous(self):
        broken = json.loads(json.dumps(self.pack_record))
        broken['bundle']['metadata']['dry'] = [entry for entry in
                                               broken['bundle']['metadata']['dry']
                                               if entry['seat'] != 'A']
        self.load(broken, status=409)
        # The earlier pack is still loaded.
        self.assertEqual(self.listen('mute')['outputs'], {'B': 1, 'C': 2, 'D': 127})

    def test_unknown_pack_and_invalid_mode(self):
        self.listen('mute', 'Q', status=404)
        self.listen('mute', 'P', 'other', status=404)
        self.listen('side', status=400)

    def test_capacity_is_checked_at_load(self):
        self.start_box(3)
        self.load(self.pack_record, status=409)
        # Nothing was installed.
        self.listen('mute', status=404)
        self.start_box(4)
        self.load(self.pack_record)
        self.assertEqual(self.listen('mute')['outputs'], {'B': 1, 'C': 2, 'D': 127})

    def test_loading_a_new_pack_replaces_the_old_one(self):
        self.load(self.pack_record)
        self.reopen()
        second = self.pack(dict(self.default_issue(), pack='P2'))
        self.load(second)
        self.listen('mute', 'P', status=404)  # old pack is gone
        self.assertEqual(self.listen('mute', 'P2')['outputs'], {'B': 1, 'C': 2, 'D': 127})
