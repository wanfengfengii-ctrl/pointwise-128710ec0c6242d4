from dataclasses import dataclass

from session.lifecycle import RehearsalError
from session.seats import require_text


@dataclass(frozen=True)
class Line:
    line: str
    source: str
    target: str
    gain: int

    def to_record(self):
        return {
            'line': self.line,
            'source': self.source,
            'target': self.target,
            'gain': self.gain,
        }


def validate_line(body, seats, identity):
    line_id = require_text(body.get('line'), 'line')
    source = require_text(body.get('source'), 'source')
    target = require_text(body.get('target'), 'target')
    gain = body.get('gain')
    if source not in seats or target not in seats:
        raise RehearsalError(400, 'unknown_line_endpoint')
    if type(gain) is not int or gain not in (-2, -1, 1, 2):
        raise RehearsalError(400, 'invalid_gain')
    if identity is not None and identity != (source, target):
        raise RehearsalError(400, 'line_endpoint_changed')
    return Line(line_id, source, target, gain)


def read_line_identity(db, run_id, line_id):
    row = db.execute(
        'SELECT source, target FROM line_identities WHERE run_id = ? AND line_id = ?',
        (run_id, line_id),
    ).fetchone()
    if row is None:
        return None
    return (row['source'], row['target'])


def record_line_identity(db, run_id, line):
    db.execute(
        'INSERT INTO line_identities (run_id, line_id, source, target) VALUES (?, ?, ?, ?)',
        (run_id, line.line, line.source, line.target),
    )
