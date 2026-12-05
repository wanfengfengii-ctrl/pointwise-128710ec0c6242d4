from issue.readback import get_signed_score
from monitor.progression import start_progress
from session.lifecycle import RunPhase, mark_rehearsing, read_run
from session.seats import require_text
from session.storage import write_transaction


def open_run(db, run_id, body):
    score_id = require_text(body.get('score'), 'score')
    with write_transaction(db):
        read_run(db, run_id)
        score = get_signed_score(db, run_id, score_id)
        mark_rehearsing(db, run_id, score.score)
        next_tick = start_progress(db, run_id)
    return {
        'run': run_id,
        'phase': RunPhase.REHEARSING.value,
        'score': score.to_record(),
        'nextTick': next_tick,
    }
