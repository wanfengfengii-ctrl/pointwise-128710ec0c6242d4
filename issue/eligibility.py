from draft.preview import get_preview
from draft.revisions import get_current_revision
from issue.freeze import freeze_score
from issue.receipts import IssuedReceipt, matches_issue_request, read_issue_receipt, store_issue_receipt
from session.lifecycle import RehearsalError, read_run, require_positive_integer
from session.seats import read_seats, require_text
from session.storage import write_transaction


def issue_score(db, run_id, body):
    score_id = require_text(body.get('score'), 'score')
    preview_id = require_positive_integer(body.get('preview'), 'preview')
    with write_transaction(db):
        read_run(db, run_id)
        existing = read_issue_receipt(db, run_id, score_id)
        if existing is not None:
            if not matches_issue_request(existing, preview_id):
                raise RehearsalError(409, 'score_request_changed')
            original_preview = get_preview(db, run_id, existing.requested_preview)
            return {'score': existing.score.to_record(), 'preview': original_preview}

        preview = get_preview(db, run_id, preview_id)
        revision = get_current_revision(db, run_id)
        if revision is None or revision.revision != preview['revision']:
            raise RehearsalError(409, 'preview_is_stale')
        score = freeze_score(score_id, read_seats(db, run_id), revision, preview)
        store_issue_receipt(db, IssuedReceipt(preview_id, score))
        return {'score': score.to_record(), 'preview': preview}
