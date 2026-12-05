from draft.contributions import calculate_direct_mix
from draft.revisions import get_revision
from draft.topology import FeedbackCycle
from session.lifecycle import RehearsalError, read_run, require_positive_integer
from session.seat_samples import normalize_samples, samples_by_seat
from session.seats import read_seats
from session.storage import SQLITE_INTEGER_MAX, decode_record, encode_record, write_transaction


def create_preview(db, run_id, body):
    revision_id = require_positive_integer(body.get('revision'), 'revision')
    with write_transaction(db):
        read_run(db, run_id)
        revision = get_revision(db, run_id, revision_id)
        seats = read_seats(db, run_id)
        samples = normalize_samples(seats, body.get('inputs'))
        try:
            mixes, contributions = calculate_direct_mix(seats, revision.lines, samples)
        except FeedbackCycle as error:
            raise RehearsalError(409, 'feedback_cycle') from error

        preview_id = db.execute(
            'SELECT COALESCE(MAX(preview_id), 0) + 1 FROM previews WHERE run_id = ?',
            (run_id,),
        ).fetchone()[0]
        record = {
            'run': run_id,
            'preview': preview_id,
            'revision': revision_id,
            'inputs': samples_by_seat(seats, samples),
            'seats': [mix.to_record() for mix in mixes],
            'contributions': list(contributions),
        }
        db.execute(
            'INSERT INTO previews (run_id, preview_id, revision, record) VALUES (?, ?, ?, ?)',
            (run_id, preview_id, revision_id, encode_record(record)),
        )
    return record


def get_preview(db, run_id, preview_id):
    row = None
    if preview_id <= SQLITE_INTEGER_MAX:
        row = db.execute(
            'SELECT record FROM previews WHERE run_id = ? AND preview_id = ?',
            (run_id, preview_id),
        ).fetchone()
    if row is None:
        raise RehearsalError(404, 'preview_not_found')
    return decode_record(row['record'])
