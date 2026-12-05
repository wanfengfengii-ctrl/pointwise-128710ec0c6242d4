from session.lifecycle import RehearsalError


def require_text(value, field):
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise RehearsalError(400, f'invalid_{field}')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise RehearsalError(400, f'invalid_{field}') from error
    return value


def normalize_seat_ids(value):
    if not isinstance(value, list) or not value:
        raise RehearsalError(400, 'invalid_seats')
    seats = tuple(require_text(seat, 'seat') for seat in value)
    if len(set(seats)) != len(seats):
        raise RehearsalError(400, 'duplicate_seat')
    return seats


def store_seats(db, run_id, seats):
    db.executemany(
        'INSERT INTO seats (run_id, seat_id, position) VALUES (?, ?, ?)',
        ((run_id, seat, position) for position, seat in enumerate(seats)),
    )


def read_seats(db, run_id):
    rows = db.execute(
        'SELECT seat_id FROM seats WHERE run_id = ? ORDER BY position',
        (run_id,),
    )
    return tuple(row['seat_id'] for row in rows)
