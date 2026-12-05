from session.lifecycle import RehearsalError


def start_progress(db, run_id):
    first = 1
    db.execute('INSERT INTO progress (run_id, next_tick) VALUES (?, ?)', (run_id, first))
    return first


def read_next_tick(db, run_id):
    row = db.execute('SELECT next_tick FROM progress WHERE run_id = ?', (run_id,)).fetchone()
    if row is None:
        raise RehearsalError(409, 'run_has_no_progress')
    return row['next_tick']


def advance_tick(db, run_id, tick):
    changed = db.execute(
        'UPDATE progress SET next_tick = next_tick + 1 WHERE run_id = ? AND next_tick = ?',
        (run_id, tick),
    )
    if changed.rowcount != 1:
        raise RehearsalError(409, 'unexpected_tick')
