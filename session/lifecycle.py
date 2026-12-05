from enum import Enum


class RunPhase(str, Enum):
    PREPARING = 'preparing'
    REHEARSING = 'rehearsing'
    CLOSED = 'closed'


class RehearsalError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def require_positive_integer(value, field):
    if type(value) is not int or value < 1:
        raise RehearsalError(400, f'invalid_{field}')
    return value


def read_run(db, run_id):
    row = db.execute(
        'SELECT run_id, name, phase, score_id FROM runs WHERE run_id = ?',
        (run_id,),
    ).fetchone()
    if row is None:
        raise RehearsalError(404, 'run_not_found')
    return row


def mark_rehearsing(db, run_id, score_id):
    change = db.execute(
        'UPDATE runs SET phase = ?, score_id = ? WHERE run_id = ? AND phase = ?',
        (RunPhase.REHEARSING.value, score_id, run_id, RunPhase.PREPARING.value),
    )
    if change.rowcount != 1:
        raise RehearsalError(409, 'run_already_opened')


def mark_closed(db, run_id):
    change = db.execute(
        'UPDATE runs SET phase = ? WHERE run_id = ? AND phase = ?',
        (RunPhase.CLOSED.value, run_id, RunPhase.REHEARSING.value),
    )
    if change.rowcount != 1:
        raise RehearsalError(409, 'run_not_rehearsing')
