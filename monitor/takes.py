from dataclasses import dataclass

from draft.contributions import SeatMix
from monitor.mixing import TakeMix
from session.storage import SQLITE_INTEGER_MAX, decode_record, encode_record


@dataclass(frozen=True)
class Take:
    run: str
    tick: int
    inputs: dict[str, int]
    mix: TakeMix


def _take_from_row(row):
    facts = decode_record(row['facts'])
    seats = tuple(SeatMix(**record) for record in facts['seats'])
    return Take(row['run_id'], row['tick'], facts['inputs'], TakeMix(row['score_id'], seats))


def read_take(db, run_id, tick):
    if tick > SQLITE_INTEGER_MAX:
        return None
    row = db.execute(
        'SELECT run_id, tick, score_id, facts FROM takes WHERE run_id = ? AND tick = ?',
        (run_id, tick),
    ).fetchone()
    return _take_from_row(row) if row is not None else None


def store_take(db, take):
    facts = {
        'inputs': take.inputs,
        'seats': [mix.to_record() for mix in take.mix.seats],
    }
    db.execute(
        'INSERT INTO takes (run_id, tick, score_id, facts) VALUES (?, ?, ?, ?)',
        (take.run, take.tick, take.mix.score, encode_record(facts)),
    )


def list_takes(db, run_id):
    rows = db.execute(
        'SELECT run_id, tick, score_id, facts FROM takes WHERE run_id = ? ORDER BY tick',
        (run_id,),
    )
    return tuple(_take_from_row(row) for row in rows)


def take_receipt(take):
    return {
        'run': take.run,
        'tick': take.tick,
        'score': take.mix.score,
        'inputs': dict(take.inputs),
        'seats': [mix.to_record() for mix in take.mix.seats],
    }
