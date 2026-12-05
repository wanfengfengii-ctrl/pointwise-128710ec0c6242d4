from dataclasses import dataclass

from review.summary import SeatSummary
from session.lifecycle import RehearsalError
from session.storage import decode_record, encode_record


@dataclass(frozen=True)
class ReviewRecord:
    close: str
    run: str
    score: str
    first_tick: int
    last_tick: int
    takes: tuple[tuple[int, str], ...]
    seats: tuple[SeatSummary, ...]

    def to_record(self):
        return {
            'close': self.close,
            'run': self.run,
            'score': self.score,
            'firstTick': self.first_tick,
            'lastTick': self.last_tick,
            'takes': [{'tick': tick, 'score': score} for tick, score in self.takes],
            'seats': [summary.to_record() for summary in self.seats],
        }


def _decode_review(row):
    if row is None:
        return None
    record = decode_record(row['record'])
    return ReviewRecord(
        close=record['close'],
        run=record['run'],
        score=record['score'],
        first_tick=record['firstTick'],
        last_tick=record['lastTick'],
        takes=tuple((ref['tick'], ref['score']) for ref in record['takes']),
        seats=tuple(
            SeatSummary(summary['seat'], summary['peak'], summary['clippedTicks'])
            for summary in record['seats']
        ),
    )


def store_review(db, review):
    db.execute(
        'INSERT INTO reviews (close_id, run_id, score_id, record) VALUES (?, ?, ?, ?)',
        (review.close, review.run, review.score, encode_record(review.to_record())),
    )


def read_review(db, close_id):
    row = db.execute('SELECT record FROM reviews WHERE close_id = ?', (close_id,)).fetchone()
    return _decode_review(row)


def read_run_review(db, run_id):
    row = db.execute('SELECT record FROM reviews WHERE run_id = ?', (run_id,)).fetchone()
    return _decode_review(row)


def get_review(db, close_id):
    review = read_review(db, close_id)
    if review is None:
        raise RehearsalError(404, 'review_not_found')
    return review.to_record()
