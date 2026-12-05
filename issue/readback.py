from issue.receipts import read_issue_receipt
from session.lifecycle import RehearsalError


def get_signed_score(db, run_id, score_id):
    receipt = read_issue_receipt(db, run_id, score_id)
    if receipt is None:
        raise RehearsalError(404, 'score_not_found')
    return receipt.score
