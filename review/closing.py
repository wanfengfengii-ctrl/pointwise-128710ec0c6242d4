from review.archive import ReviewRecord, read_review, read_run_review, store_review
from review.coverage import collect_coverage
from review.summary import summarize_takes
from session.lifecycle import RehearsalError, RunPhase, mark_closed, read_run
from session.seats import read_seats, require_text
from session.storage import write_transaction


def close_run(db, run_id, body):
    close_id = require_text(body.get('close'), 'close')
    with write_transaction(db):
        run = read_run(db, run_id)
        previous = read_run_review(db, run_id)
        if previous is not None:
            if previous.close != close_id:
                raise RehearsalError(409, 'run_already_closed')
            return previous.to_record()
        if read_review(db, close_id) is not None:
            raise RehearsalError(409, 'close_id_already_used')
        if run['phase'] != RunPhase.REHEARSING.value:
            raise RehearsalError(409, 'run_not_rehearsing')

        coverage = collect_coverage(db, run_id, run['score_id'])
        summary = summarize_takes(read_seats(db, run_id), coverage)
        review = ReviewRecord(
            close=close_id,
            run=run_id,
            score=coverage.score,
            first_tick=coverage.first_tick,
            last_tick=coverage.last_tick,
            takes=coverage.references(),
            seats=summary,
        )
        store_review(db, review)
        mark_closed(db, run_id)
        return review.to_record()
