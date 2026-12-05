import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler
from urllib.parse import unquote, urlsplit

from draft.preview import create_preview
from draft.revisions import apply_revision
from issue.eligibility import issue_score
from monitor.intake import submit_tick
from monitor.listen_packs import issue_listen_pack
from review.archive import get_review
from review.closing import close_run
from session.lifecycle import RehearsalError
from session.opening import open_run
from session.scenes import create_run
from session.storage import connect_database, encode_record


RUN_ACTIONS = {
    'drafts': (201, apply_revision),
    'previews': (201, create_preview),
    'scores': (201, issue_score),
    'open': (200, open_run),
    'ticks': (200, submit_tick),
    'close': (201, close_run),
}
MAX_REQUEST_BYTES = 1024 * 1024


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f'invalid JSON constant {value}')


class RehearsalHandler(BaseHTTPRequestHandler):
    database = None
    listen_slots = 4

    def do_POST(self):
        self._dispatch(self._post)

    def do_GET(self):
        self._dispatch(self._get)

    def _dispatch(self, operation):
        try:
            with closing(connect_database(self.database)) as db:
                status, result = operation(db)
        except RehearsalError as error:
            status, result = error.status, {'error': error.code}
        except sqlite3.Error as error:
            self.log_error('database request failed (%s)', type(error).__name__)
            status, result = 500, {'error': 'database_error'}
        self._reply(status, result)

    def _path(self):
        try:
            path = urlsplit(self.path).path
            if not path.startswith('/'):
                raise ValueError('expected an absolute path')
            return [unquote(part, errors='strict') for part in path[1:].split('/')]
        except ValueError as error:
            raise RehearsalError(400, 'invalid_path') from error

    def _body(self):
        try:
            size = int(self.headers.get('Content-Length', ''))
            if not 0 < size <= MAX_REQUEST_BYTES:
                raise ValueError('invalid body length')
            data = self.rfile.read(size)
            if len(data) != size:
                raise ValueError('incomplete body')
            body = json.loads(
                data.decode('utf-8'), object_pairs_hook=_unique_object,
                parse_constant=_reject_constant,
            )
        except (ValueError, RecursionError) as error:
            raise RehearsalError(400, 'invalid_json') from error
        if not isinstance(body, dict):
            raise RehearsalError(400, 'expected_json_object')
        return body

    def _post(self, db):
        path = self._path()
        if path == ['runs']:
            return 201, create_run(db, self._body())
        if len(path) == 3 and path[0] == 'runs' and path[1] and path[2] in RUN_ACTIONS:
            status, handler = RUN_ACTIONS[path[2]]
            return status, handler(db, path[1], self._body())
        if len(path) == 3 and path[0] == 'runs' and path[1] and path[2] == 'listen-packs':
            return 201, issue_listen_pack(db, path[1], self._body(), self.listen_slots)
        raise RehearsalError(404, 'route_not_found')

    def _get(self, db):
        path = self._path()
        if path == ['health']:
            return 200, {'status': 'ready'}
        if len(path) == 2 and path[0] == 'reviews' and path[1]:
            return 200, get_review(db, path[1])
        raise RehearsalError(404, 'route_not_found')

    def _reply(self, status, result):
        content = encode_record(result).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except ConnectionError:
            self.close_connection = True


def build_handler(database, *, listen_slots=4):
    class DatabaseHandler(RehearsalHandler):
        pass

    DatabaseHandler.database = database
    DatabaseHandler.listen_slots = listen_slots
    return DatabaseHandler
