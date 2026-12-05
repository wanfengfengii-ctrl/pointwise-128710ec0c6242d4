import json
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from session.server import make_server


class HttpCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='rehearsal-')
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / 'rehearsal.sqlite3'
        self.addCleanup(self.stop_server)
        self.server = None
        self.start_server()

    def start_server(self):
        self.server = make_server(self.database, port=0)
        self.port = self.server.server_port
        self.worker = threading.Thread(
            target=self.server.serve_forever,
            kwargs={'poll_interval': 0.02},
            daemon=True,
        )
        self.worker.start()

    def stop_server(self):
        if self.server is None:
            return
        self.server.shutdown()
        self.worker.join(timeout=5)
        self.server.server_close()
        self.server = None
        self.assertFalse(self.worker.is_alive())

    def reopen(self):
        self.stop_server()
        self.start_server()

    def raw_request(self, method, path, data=None):
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=15)) as connection:
            headers = {'Content-Type': 'application/json'} if data is not None else {}
            connection.request(method, path, body=data, headers=headers)
            response = connection.getresponse()
            self.assertEqual(response.getheader('Content-Type'), 'application/json; charset=utf-8')
            content = response.read()
            self.assertEqual(int(response.getheader('Content-Length')), len(content))
            return response.status, json.loads(content)

    def request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode('utf-8')
        return self.raw_request(method, path, data)

    def post(self, path, body, status=201):
        received, result = self.request('POST', path, body)
        self.assertEqual(received, status, (path, body, result))
        return result

    def get(self, path, status=200):
        received, result = self.request('GET', path)
        self.assertEqual(received, status, (path, result))
        return result

    def run_path(self, run, action):
        return f'/runs/{quote(run, safe="")}/{action}'

    def create_run(self, run='run', seats=('A', 'B'), name='Read-through'):
        return self.post('/runs', {'run': run, 'name': name, 'seats': list(seats)})

    def line(self, line='L', source='A', target='B', gain=2, run='run', status=201):
        return self.post(
            self.run_path(run, 'drafts'),
            {'line': line, 'source': source, 'target': target, 'gain': gain},
            status,
        )

    def preview(self, revision, inputs, run='run', status=201):
        return self.post(self.run_path(run, 'previews'), {'revision': revision, 'inputs': inputs}, status)

    def issue(self, score, preview, run='run', status=201):
        return self.post(self.run_path(run, 'scores'), {'score': score, 'preview': preview}, status)

    def open_run(self, score='S', run='run', status=200):
        return self.post(self.run_path(run, 'open'), {'score': score}, status)

    def tick(self, tick, inputs, run='run', status=200):
        return self.post(self.run_path(run, 'ticks'), {'tick': tick, 'inputs': inputs}, status)

    def finish(self, close='R', run='run', status=201):
        return self.post(self.run_path(run, 'close'), {'close': close}, status)

    def ready_to_play(self, run='run', gain=2):
        self.create_run(run)
        revision = self.line(gain=gain, run=run)
        preview = self.preview(revision['revision'], {'A': 0, 'B': 0}, run=run)
        issue = self.issue('S', preview['preview'], run=run)
        opened = self.open_run(run=run)
        self.assertEqual(opened['nextTick'], 1)
        self.assertEqual(opened['score'], issue['score'])
        return issue
