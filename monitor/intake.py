from issue.readback import get_signed_score
from monitor.mixing import mix_take
from monitor.progression import advance_tick, read_next_tick
from monitor.takes import Take, read_take, store_take, take_receipt
from session.lifecycle import RehearsalError, RunPhase, read_run, require_positive_integer
from session.seat_samples import normalize_samples, samples_by_seat
from session.seats import read_seats
from session.storage import write_transaction


def submit_tick(db, run_id, body):
    tick = require_positive_integer(body.get('tick'), 'tick')
    with write_transaction(db):
        run = read_run(db, run_id)
        seats = read_seats(db, run_id)
        samples = normalize_samples(seats, body.get('inputs'))
        inputs = samples_by_seat(seats, samples)
        existing = read_take(db, run_id, tick)
        if existing is not None:
            if existing.inputs != inputs:
                raise RehearsalError(409, 'tick_request_changed')
            return take_receipt(existing)

        if run['phase'] != RunPhase.REHEARSING.value:
            raise RehearsalError(409, 'run_not_rehearsing')
        if tick != read_next_tick(db, run_id):
            raise RehearsalError(409, 'unexpected_tick')
        score = get_signed_score(db, run_id, run['score_id'])
        take = Take(run_id, tick, inputs, mix_take(score, samples))
        store_take(db, take)
        advance_tick(db, run_id, tick)
        return take_receipt(take)
