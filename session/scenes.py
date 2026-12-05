from session.lifecycle import RehearsalError, RunPhase
from session.seats import normalize_seat_ids, require_text, store_seats
from session.storage import write_transaction


def create_run(db, body):
    run_id = require_text(body.get('run'), 'run')
    name = require_text(body.get('name'), 'name')
    seats = normalize_seat_ids(body.get('seats'))
    phase = RunPhase.PREPARING.value
    with write_transaction(db):
        created = db.execute(
            'INSERT INTO runs (run_id, name, phase) VALUES (?, ?, ?) '
            'ON CONFLICT (run_id) DO NOTHING',
            (run_id, name, phase),
        )
        if created.rowcount != 1:
            raise RehearsalError(409, 'run_already_exists')
        store_seats(db, run_id, seats)
    return {'run': run_id, 'name': name, 'phase': phase, 'seats': list(seats)}
