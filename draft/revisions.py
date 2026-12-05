from dataclasses import dataclass

from draft.lines import Line, read_line_identity, record_line_identity, validate_line
from session.lifecycle import RehearsalError, read_run
from session.seats import read_seats, require_text
from session.storage import SQLITE_INTEGER_MAX, decode_record, encode_record, write_transaction


@dataclass(frozen=True)
class DraftRevision:
    run: str
    revision: int
    lines: tuple[Line, ...]

    def to_record(self):
        return {
            'run': self.run,
            'revision': self.revision,
            'lines': [line.to_record() for line in self.lines],
        }


def _from_row(row):
    return DraftRevision(
        row['run_id'], row['revision'],
        tuple(Line(**record) for record in decode_record(row['lines'])),
    )


def get_revision(db, run_id, revision):
    row = None
    if revision <= SQLITE_INTEGER_MAX:
        row = db.execute(
            'SELECT run_id, revision, lines FROM draft_revisions '
            'WHERE run_id = ? AND revision = ?',
            (run_id, revision),
        ).fetchone()
    if row is None:
        raise RehearsalError(404, 'revision_not_found')
    return _from_row(row)


def get_current_revision(db, run_id):
    row = db.execute(
        'SELECT run_id, revision, lines FROM draft_revisions WHERE run_id = ? '
        'ORDER BY revision DESC LIMIT 1',
        (run_id,),
    ).fetchone()
    return _from_row(row) if row is not None else None


def apply_revision(db, run_id, body):
    with write_transaction(db):
        read_run(db, run_id)
        line_id = require_text(body.get('line'), 'line')
        identity = read_line_identity(db, run_id, line_id)
        line = validate_line(body, read_seats(db, run_id), identity)
        current = get_current_revision(db, run_id)
        lines = {old.line: old for old in current.lines} if current else {}
        lines[line.line] = line
        number = current.revision + 1 if current else 1
        revision = DraftRevision(run_id, number, tuple(lines[key] for key in sorted(lines)))
        if identity is None:
            record_line_identity(db, run_id, line)
        record = revision.to_record()
        db.execute(
            'INSERT INTO draft_revisions (run_id, revision, lines) VALUES (?, ?, ?)',
            (run_id, number, encode_record(record['lines'])),
        )
    return record
