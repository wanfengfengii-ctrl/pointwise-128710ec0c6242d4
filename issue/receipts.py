from dataclasses import dataclass

from issue.freeze import SignedScore
from session.storage import decode_record, encode_record


@dataclass(frozen=True)
class IssuedReceipt:
    requested_preview: int
    score: SignedScore


def read_issue_receipt(db, run_id, score_id):
    row = db.execute(
        'SELECT preview_id, record FROM signed_scores WHERE run_id = ? AND score_id = ?',
        (run_id, score_id),
    ).fetchone()
    if row is None:
        return None
    return IssuedReceipt(row['preview_id'], SignedScore.from_record(decode_record(row['record'])))


def store_issue_receipt(db, receipt):
    score = receipt.score
    db.execute(
        'INSERT INTO signed_scores (run_id, score_id, preview_id, record) VALUES (?, ?, ?, ?)',
        (score.run, score.score, receipt.requested_preview, encode_record(score.to_record())),
    )


def matches_issue_request(receipt, preview_id):
    return receipt.requested_preview == preview_id
